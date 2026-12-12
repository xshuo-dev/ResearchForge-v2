"""Durable task engine (V2 P3).

This module is the L3 authority for a task's durable lifecycle. It does **not**
execute agents: it registers tasks, owns the durable state machine, persists
checkpoints, enforces idempotency, holds worker leases, recovers after a crash,
and replays events.

It is a *layer on top of* the existing ``tasks`` / ``runs`` / ``events`` tables
(``runtime/sidecar/store.py``), not a second task system. ``tasks.state`` keeps
the legacy vocabulary used by the supervisor and UI; the durable vocabulary
lives in the additive ``tasks.durable_state`` column (migration v22).

Guarantees are deliberately scoped:

* Local (SQLite) transitions are transactional. A task state change and its
  audit event either both happen or neither does.
* External side effects are **not** exactly-once. They are recorded with an
  explicit ``pending`` / ``committed`` / ``failed`` / ``unknown`` status and an
  unknown outcome must be reconciled by a human or a provider query before the
  invocation is retried. The engine never claims exactly-once for a remote API.
"""

from __future__ import annotations
import sys

import hashlib
import json
import logging
import os
import re
import socket
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable

CHECKPOINT_MAX_BYTES = 64 * 1024

#: Normalised key names that always mean a secret. Keys such as ``prompt_tokens``
#: must survive, so the check is exact/whitelist-based rather than substring-based.
_SENSITIVE_EXACT = frozenset(
    {
        "apikey",
        "accesskey",
        "secretkey",
        "clientsecret",
        "privatekey",
        "token",
        "secret",
        "password",
        "credential",
        "authorization",
        "cookie",
    }
)
_SENSITIVE_SUFFIXES = ("apikey", "accesstoken", "refreshtoken", "clientsecret", "privatekey", "password", "credential")

_EFFECT_STATUSES = frozenset({"pending", "committed", "failed", "unknown"})
_TOOL_STATUSES = frozenset({"pending", "succeeded", "failed", "unknown"})

#: Audit-event writes are best-effort: they must never break control flow. When
#: they do fail (disk full, lock timeout, corrupt event row) the failure is
#: counted and logged here so it is visible instead of silently swallowed.
_LOG = logging.getLogger("researchforge.durable")


# ------------------------------------------------------------------- errors

_log = logging.getLogger(__name__)
class DurableError(RuntimeError):
    """A durable-engine operation was refused for a specific, stable reason."""

    def __init__(self, code: str, message: str, *, task_id: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.task_id = task_id


class IllegalDurableTransition(DurableError):
    def __init__(self, task_id: str, src: "DurableState", dst: "DurableState") -> None:
        super().__init__(
            "ILLEGAL_TRANSITION",
            f"task {task_id}: illegal durable transition {src.value} -> {dst.value}",
            task_id=task_id,
        )
        self.src = src
        self.dst = dst


# ------------------------------------------------------------- state machine
class DurableState(str, Enum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    CHECKPOINTED = "CHECKPOINTED"
    RETRY_WAIT = "RETRY_WAIT"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    INTERRUPTED = "INTERRUPTED"


#: ``INTERRUPTED`` is deliberately **not** terminal: it is the recovery entry.
#: A crashed attempt may be resumed from its last valid checkpoint. Only a
#: verified success, a definitive failure, or an operator cancellation is final.
TERMINAL_DURABLE = frozenset(
    {DurableState.SUCCEEDED, DurableState.FAILED, DurableState.CANCELLED}
)

#: Legal transitions. ``RUNNING``/``CHECKPOINTED`` self-loops are allowed so a
#: heartbeat or repeated checkpoint is idempotent rather than illegal.
DURABLE_ALLOWED: dict[DurableState, frozenset[DurableState]] = {
    DurableState.PENDING: frozenset(
        {DurableState.QUEUED, DurableState.CANCELLED, DurableState.FAILED, DurableState.INTERRUPTED}
    ),
    DurableState.QUEUED: frozenset(
        {DurableState.RUNNING, DurableState.RETRY_WAIT, DurableState.CANCELLED,
         DurableState.FAILED, DurableState.INTERRUPTED}
    ),
    DurableState.RUNNING: frozenset(
        {DurableState.CHECKPOINTED, DurableState.RETRY_WAIT, DurableState.SUCCEEDED,
         DurableState.FAILED, DurableState.CANCELLED, DurableState.INTERRUPTED,
         DurableState.RUNNING}
    ),
    DurableState.CHECKPOINTED: frozenset(
        {DurableState.QUEUED, DurableState.RUNNING, DurableState.RETRY_WAIT, DurableState.SUCCEEDED,
         DurableState.FAILED, DurableState.CANCELLED, DurableState.INTERRUPTED,
         DurableState.CHECKPOINTED}
    ),
    DurableState.RETRY_WAIT: frozenset(
        {DurableState.QUEUED, DurableState.RUNNING, DurableState.CANCELLED,
         DurableState.FAILED, DurableState.INTERRUPTED}
    ),
    DurableState.SUCCEEDED: frozenset(),
    DurableState.FAILED: frozenset(),
    DurableState.CANCELLED: frozenset(),
    DurableState.INTERRUPTED: frozenset(
        {DurableState.QUEUED, DurableState.RETRY_WAIT, DurableState.CANCELLED, DurableState.FAILED}
    ),
}

#: durable state -> legacy ``tasks.state`` value (so existing consumers are untouched).
LEGACY_STATE: dict[DurableState, str] = {
    DurableState.PENDING: "created",
    DurableState.QUEUED: "queued",
    DurableState.RUNNING: "running",
    DurableState.CHECKPOINTED: "running",
    DurableState.RETRY_WAIT: "queued",
    DurableState.SUCCEEDED: "completed",
    DurableState.FAILED: "failed",
    DurableState.CANCELLED: "cancelled",
    DurableState.INTERRUPTED: "interrupted",
}

_LEGACY_TO_DURABLE: dict[str, DurableState] = {
    "created": DurableState.PENDING,
    "pending": DurableState.PENDING,
    "queued": DurableState.QUEUED,
    "running": DurableState.RUNNING,
    "waiting_approval": DurableState.RUNNING,
    "waiting_for_confirmation": DurableState.RUNNING,
    "paused": DurableState.CHECKPOINTED,
    "cancelling": DurableState.RUNNING,
    "completed": DurableState.SUCCEEDED,
    "failed": DurableState.FAILED,
    "cancelled": DurableState.CANCELLED,
    "failed_cancellation": DurableState.FAILED,
    "interrupted": DurableState.INTERRUPTED,
}

#: Event type -> durable state it implies during replay.
_EVENT_TO_DURABLE: dict[str, DurableState] = {
    "task.created": DurableState.PENDING,
    "task.ready": DurableState.QUEUED,
    "task.started": DurableState.RUNNING,
    "task.retrying": DurableState.RETRY_WAIT,
    "task.checkpointed": DurableState.CHECKPOINTED,
    "task.resumed": DurableState.QUEUED,
    "task.completed": DurableState.SUCCEEDED,
    "task.failed": DurableState.FAILED,
    "task.cancelled": DurableState.CANCELLED,
    "task.interrupted": DurableState.INTERRUPTED,
}


# ------------------------------------------------------------------ helpers
def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_sensitive(key: Any) -> bool:
    normalised = re.sub(r"[^a-z0-9]", "", str(key).lower())
    return normalised in _SENSITIVE_EXACT or normalised.endswith(_SENSITIVE_SUFFIXES)


def sanitize(value: Any, _depth: int = 0) -> Any:
    """Return a JSON-safe copy with secret-looking values redacted."""
    if _depth > 8:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {
            str(key): ("[redacted]" if _is_sensitive(key) else sanitize(item, _depth + 1))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        items = [sanitize(item, _depth + 1) for item in value]
        if isinstance(value, set):
            items = sorted(items, key=repr)
        return items
    return repr(value)


# ------------------------------------------------------------------ records
@dataclass(frozen=True)
class Checkpoint:
    checkpoint_id: str
    task_id: str
    run_id: str
    attempt: int
    version: int
    event_seq: int
    state: DurableState
    payload: dict[str, Any]
    sha256: str
    created_at: str
    valid: bool
    event_id: str = ""
    event_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "task_id": self.task_id,
            "run_id": self.run_id,
            "attempt": self.attempt,
            "version": self.version,
            "event_seq": self.event_seq,
            "durable_state": self.state.value,
            "payload": self.payload,
            "sha256": self.sha256,
            "created_at": self.created_at,
            "valid": self.valid,
            "event_id": self.event_id,
            "event_hash": self.event_hash,
        }


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_s: float = 1.0
    max_delay_s: float = 60.0
    jitter_ratio: float = 0.0

    def delay(self, attempt: int) -> float:
        """Exponential backoff for the next try after ``attempt`` failed."""
        exponent = max(0, int(attempt) - 1)
        raw = min(self.max_delay_s, self.base_delay_s * (2 ** exponent))
        if self.jitter_ratio:
            raw *= 1 + self.jitter_ratio
        return round(raw, 3)

    def should_retry(self, attempt: int, *, retryable: bool = True) -> bool:
        return bool(retryable) and int(attempt) < int(self.max_attempts)


@dataclass(frozen=True)
class ResumePlan:
    task_id: str
    state: DurableState
    checkpoint: Checkpoint | None
    attempt: int
    events_after_checkpoint: tuple[dict[str, Any], ...] = ()
    next_attempt: int = 1


def checkpoint_digest(
    task_id: str,
    run_id: str,
    attempt: int,
    version: int,
    event_seq: int,
    state: DurableState,
    payload: dict[str, Any],
    event_hash: str = "",
) -> str:
    document = {
        "task_id": task_id,
        "run_id": run_id,
        "attempt": int(attempt),
        "version": int(version),
        "event_seq": int(event_seq),
        "state": state.value,
        "payload": payload,
    }
    # v22 checkpoints had no event binding. Omitting an empty value keeps their
    # digests verifiable while new checkpoints bind themselves to the event log.
    if event_hash:
        document["event_hash"] = event_hash
    body = canonical_json(document)
    return sha256_text(body)


# ------------------------------------------------------------------- engine
class DurableTaskEngine:
    #: R-4: lease ownership and fencing tokens are enforced with SQLite's
    #: ``BEGIN IMMEDIATE`` serialization against a single database file. That
    #: gives mutual exclusion within one process and, at best, one writer per
    #: machine sharing that file. It is *not* a cross-host lease: two hosts
    #: opening the same file bypass each other's exclusion entirely. See the
    #: capability declaration exposed by ``lease_isolation_scope()``.
    LEASE_ISOLATION_SCOPE = "single-process-or-single-writer-per-database-file"

    def __init__(
        self,
        store: Any,
        *,
        retry_policy: RetryPolicy | None = None,
        worker_id: str | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.retry_policy = retry_policy or RetryPolicy()
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self._clock = clock or _utcnow
        # Tokens this engine obtained from ``acquire``. A caller may also pass an
        # explicit token; the task row remains the authority either way.
        self._lease_tokens: dict[str, int] = {}
        # Explicit ``worker_id`` values used for a task (for example a resumer
        # different from this engine's default). Later calls that omit
        # ``worker_id`` continue as that owner instead of tripping over their own
        # lease.
        self._lease_owners: dict[str, str] = {}
        self._lease_lock = threading.RLock()
        # R-3: number of audit event writes that could not be persisted. Kept on
        # the engine (not in the database) so it never depends on the store it
        # was failing to write to.
        self._audit_write_failures = 0

    # ------------------------------------------------------------- internals
    @staticmethod
    def _state_from_values(durable_state: Any, legacy_state: Any) -> DurableState:
        raw = str(durable_state or "")
        if raw:
            try:
                return DurableState(raw)
            except ValueError:
                pass
        return _LEGACY_TO_DURABLE.get(str(legacy_state or ""), DurableState.PENDING)

    def _append_event_tx(
        self,
        conn: sqlite3.Connection,
        task_id: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        run_id: str = "",
        at: str | None = None,
        seq: int | None = None,
    ) -> int:
        """Append one event inside the caller's transaction.

        The engine allocates its own sequence under the same ``BEGIN IMMEDIATE``
        transaction as the state change it documents. A failed state write
        therefore cannot leave a misleading audit event behind.
        """
        result = self.store.append_event_tx(
            conn,
            task_id=task_id,
            run_id=run_id or "",
            seq=seq,
            at=at or _iso(self._clock()),
            event_type=event_type,
            payload=sanitize(payload),
            raw_event_type="durable.engine",
        )
        return int(result["seq"])

    def _authorize_write(
        self,
        conn: sqlite3.Connection,
        task_id: str,
        *,
        worker_id: str | None = None,
        fencing_token: int | None = None,
        allow_interrupted: bool = False,
        allow_terminal: bool = False,
        claim: bool = True,
        ttl_s: float = 60.0,
    ) -> int:
        """Validate (or acquire) the write lease inside the caller's transaction.

        This is the single gate every durable mutation calls. A task with no lease
        auto-acquires one for the calling worker; once a lease exists only the
        owner presenting the current fencing token may write, and an expired lease
        must be re-acquired (which increments the token and invalidates the old
        worker). A token that is no longer current is always rejected, even if the
        lease has since expired or been taken over.

        R-2 -- deliberate lease-exempt write paths.

        Three writers intentionally bypass this gate. They are *cleanup and repair*
        semantics, not task progress, and must run from a process that discovered
        the problem rather than from the holder of the task lease:

        * ``recover()`` -- the authority that *advances* ``fencing_token``
          (``fencing_token = COALESCE(fencing_token, 0) + 1``) and releases an
          expired lease. Requiring a lease here would deadlock recovery, because
          the fencing token it writes is exactly what invalidates the old holder.
        * ``latest_checkpoint()`` -- quarantines a checkpoint whose integrity
          check failed by setting ``task_checkpoints.valid = 0``. The writer is
          the reader that detected corruption, and the checkpoint is not task
          progress.
        * ``Store.recover_dags()`` -- legacy DAG path that marks abandoned DAG
          runs/nodes ``interrupted``; it touches ``tasks.state`` directly and is
          owned by the store, not the durable engine.

        These paths do not mutate ``tasks`` progress columns, never re-execute a
        tool, and never touch ``tool_invocations`` / ``external_effects`` in a way
        that could re-run an ``unknown`` side effect. Do not "fix" them into
        requiring a lease without re-examining the recovery semantics above.
        """
        row = conn.execute(
            "SELECT state, durable_state, lease_owner, lease_expires_at, fencing_token "
            "FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
        current = self._state_from_values(row["durable_state"], row["state"])
        if current in TERMINAL_DURABLE and not allow_terminal:
            raise DurableError(
                "TASK_TERMINAL",
                f"task {task_id} is terminal ({current.value})",
                task_id=task_id,
            )
        if current is DurableState.INTERRUPTED and not allow_interrupted:
            raise DurableError(
                "TASK_INTERRUPTED",
                f"task {task_id} is INTERRUPTED; resume it before writing",
                task_id=task_id,
            )
        with self._lease_lock:
            owner = worker_id or self._lease_owners.get(task_id) or self.worker_id
            supplied = (
                int(fencing_token)
                if fencing_token is not None
                else self._lease_tokens.get(task_id)
            )
        row_token = int(row["fencing_token"] or 0)
        lease_owner = str(row["lease_owner"] or "")
        expires = _parse_ts(row["lease_expires_at"])
        now = self._clock()
        if lease_owner:
            if supplied is not None and supplied < row_token:
                raise DurableError(
                    "FENCING_TOKEN_STALE",
                    f"task {task_id}: fencing token {supplied} is older than {row_token}",
                    task_id=task_id,
                )
            if expires is None or expires <= now:
                raise DurableError(
                    "LEASE_EXPIRED",
                    f"task {task_id} lease held by {lease_owner!r} has expired; re-acquire it",
                    task_id=task_id,
                )
            if lease_owner != owner:
                raise DurableError(
                    "LEASE_NOT_HELD",
                    f"task {task_id} is leased by {lease_owner!r}, not {owner!r}",
                    task_id=task_id,
                )
            if supplied is None:
                raise DurableError(
                    "FENCING_TOKEN_REQUIRED",
                    f"task {task_id}: the lease holder must present its fencing token",
                    task_id=task_id,
                )
            if supplied != row_token:
                raise DurableError(
                    "FENCING_TOKEN_STALE",
                    f"task {task_id}: fencing token {supplied} != current {row_token}",
                    task_id=task_id,
                )
            self.store.remember_lease(task_id, lease_owner, row_token)
            return row_token
        # No live holder: the caller may claim the task. A token older than the
        # stored fence is still rejected (for example after recovery bumped the
        # fence and cleared the lease); a token ahead of the row can only come
        # from a transaction this engine started and then rolled back, so the
        # claim below re-establishes it instead of poisoning the engine.
        if supplied is not None and supplied < row_token:
            raise DurableError(
                "FENCING_TOKEN_STALE",
                f"task {task_id}: fencing token {supplied} is older than {row_token}",
                task_id=task_id,
            )
        if not claim:
            # Audit-only writes (reconciliation) do not take ownership. There is
            # no holder to fence out, and claiming here would let a post-mortem
            # write block the next resumer for a full TTL.
            return row_token
        new_token = row_token + 1
        expires_at = _iso(now + timedelta(seconds=max(1.0, ttl_s)))
        conn.execute(
            "UPDATE tasks SET lease_owner = ?, lease_expires_at = ?, fencing_token = ?, "
            "updated_at = ? WHERE task_id = ?",
            (owner, expires_at, new_token, _iso(now), task_id),
        )
        with self._lease_lock:
            self._lease_tokens[task_id] = new_token
            self._lease_owners[task_id] = owner
        self.store.remember_lease(task_id, owner, new_token)
        return new_token

    # ---------------------------------------------------------- registration
    def register(
        self,
        project_id: str,
        title: str,
        kind: str = "agent",
        *,
        task_id: str | None = None,
        idempotency_key: str | None = None,
        request: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register a task with its idempotency record and first event atomically."""
        clean_title = str(title or "").strip()
        if not clean_title:
            raise DurableError("INVALID_TASK", "title must not be empty")
        if not str(project_id or "").strip():
            raise DurableError("INVALID_TASK", "project_id must not be empty")
        try:
            self.store.get_project(project_id)
        except Exception as exc:  # noqa: BLE001 - store error type is implementation detail
            _log.debug("suppressed exception at %s:%d: %s", __name__, 561, sys.exc_info()[1])
            raise DurableError(
                "PROJECT_UNKNOWN",
                f"project {project_id!r} does not exist: {exc}",
            ) from exc
        key = str(idempotency_key).strip() if idempotency_key is not None else ""
        clean_task_id = str(task_id).strip() if task_id is not None else ""
        request_body = request if request is not None else {"title": clean_title, "kind": kind}
        request_hash = sha256_text(canonical_json(request_body))
        resolved_id = clean_task_id or f"task_{uuid.uuid4().hex[:12]}"
        now = _iso(self._clock())
        conn = self.store.conn
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                if key:
                    found = conn.execute(
                        "SELECT * FROM task_idempotency WHERE project_id = ? AND idempotency_key = ?",
                        (project_id, key),
                    ).fetchone()
                    if found is not None:
                        if str(found["request_hash"]) != request_hash:
                            raise DurableError(
                                "IDEMPOTENCY_CONFLICT",
                                f"idempotency key {key!r} was already used with a different request",
                                task_id=str(found["task_id"]),
                            )
                        task_row = conn.execute(
                            "SELECT * FROM tasks WHERE task_id = ?", (found["task_id"],)
                        ).fetchone()
                        if task_row is None:
                            raise DurableError(
                                "IDEMPOTENCY_ORPHAN",
                                f"idempotency record points at missing task {found['task_id']!r}",
                                task_id=str(found["task_id"]),
                            )
                        return {"task": dict(task_row), "duplicate": True}
                existing = conn.execute(
                    "SELECT * FROM tasks WHERE task_id = ?", (resolved_id,)
                ).fetchone()
                if existing is not None:
                    if str(existing["project_id"]) != project_id:
                        raise DurableError(
                            "TASK_ID_CONFLICT",
                            f"task id {resolved_id!r} already belongs to another project",
                            task_id=resolved_id,
                        )
                    return {"task": dict(existing), "duplicate": True}
                conn.execute(
                    "INSERT INTO tasks "
                    "(task_id, project_id, title, state, kind, created_at, updated_at, "
                    "durable_state, attempt_count, idempotency_key) "
                    "VALUES (?, ?, ?, 'created', ?, ?, ?, ?, 0, ?)",
                    (
                        resolved_id,
                        project_id,
                        clean_title,
                        kind,
                        now,
                        now,
                        DurableState.PENDING.value,
                        key or None,
                    ),
                )
                if key:
                    conn.execute(
                        "INSERT INTO task_idempotency "
                        "(project_id, idempotency_key, task_id, request_hash, created_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (project_id, key, resolved_id, request_hash, now),
                    )
                self._append_event_tx(
                    conn,
                    resolved_id,
                    "task.created",
                    {"durable_state": DurableState.PENDING.value, "kind": kind},
                    at=now,
                )
        except sqlite3.IntegrityError as exc:
            raise DurableError(
                "TASK_REGISTRATION_CONFLICT",
                f"task {resolved_id!r} could not be registered: {exc}",
                task_id=resolved_id,
            ) from exc
        return {"task": self.store.get_task(resolved_id), "duplicate": False}

    def _find_idempotent(self, project_id: str, key: str) -> dict[str, Any] | None:
        row = self.store.conn.execute(
            "SELECT * FROM task_idempotency WHERE project_id = ? AND idempotency_key = ?",
            (project_id, key),
        ).fetchone()
        return dict(row) if row is not None else None

    # ----------------------------------------------------------- state model
    def state(self, task_id: str) -> DurableState:
        task = self.store.get_task(task_id)
        return self._state_from_values(task.get("durable_state"), task.get("state"))

    def transition(
        self,
        task_id: str,
        target: DurableState | str,
        *,
        run_id: str = "",
        error: str | None = None,
        reason: str | None = None,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> DurableState:
        target = DurableState(target) if not isinstance(target, DurableState) else target
        if target is DurableState.CHECKPOINTED:
            raise DurableError(
                "CHECKPOINT_REQUIRED",
                "CHECKPOINTED is only reachable through write_checkpoint(); "
                "a state label without a checkpoint row is a phantom checkpoint",
                task_id=task_id,
            )
        now = _iso(self._clock())
        conn = self.store.conn
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT state, durable_state FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            current = self._state_from_values(row["durable_state"], row["state"])
            if target not in DURABLE_ALLOWED[current]:
                raise IllegalDurableTransition(task_id, current, target)
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
                allow_interrupted=True,
            )
            legacy = LEGACY_STATE[target]
            clear_lease = target in TERMINAL_DURABLE or target in {
                DurableState.INTERRUPTED,
            }
            conn.execute(
                "UPDATE tasks SET state = ?, durable_state = ?, updated_at = ?, "
                "error = COALESCE(?, error), "
                "cancel_reason = CASE WHEN ? IS NOT NULL THEN ? ELSE cancel_reason END, "
                "lease_owner = CASE WHEN ? THEN NULL ELSE lease_owner END, "
                "lease_expires_at = CASE WHEN ? THEN NULL ELSE lease_expires_at END, "
                "next_retry_at = CASE WHEN ? = ? THEN next_retry_at ELSE NULL END "
                "WHERE task_id = ?",
                (
                    legacy,
                    target.value,
                    now,
                    error,
                    reason if target == DurableState.CANCELLED else None,
                    reason if target == DurableState.CANCELLED else None,
                    int(clear_lease),
                    int(clear_lease),
                    target.value,
                    DurableState.RETRY_WAIT.value,
                    task_id,
                ),
            )
            payload: dict[str, Any] = {"durable_state": target.value, "from": current.value}
            if run_id:
                payload["run_id"] = run_id
            if reason:
                payload["reason"] = reason
            if error:
                payload["error"] = error
            self._append_event_tx(
                conn,
                task_id,
                self._event_for(target),
                payload,
                run_id=run_id,
                at=now,
            )
        return target

    @staticmethod
    def _event_for(target: DurableState) -> str:
        return {
            DurableState.PENDING: "task.created",
            DurableState.QUEUED: "task.ready",
            DurableState.RUNNING: "task.started",
            DurableState.CHECKPOINTED: "task.checkpointed",
            DurableState.RETRY_WAIT: "task.retrying",
            DurableState.SUCCEEDED: "task.completed",
            DurableState.FAILED: "task.failed",
            DurableState.CANCELLED: "task.cancelled",
            DurableState.INTERRUPTED: "task.interrupted",
        }[target]

    # ------------------------------------------------------------ checkpoint
    def write_checkpoint(
        self,
        task_id: str,
        *,
        run_id: str = "",
        attempt: int | None = None,
        event_seq: int | None = None,
        payload: dict[str, Any] | None = None,
        state: DurableState | str = DurableState.CHECKPOINTED,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> Checkpoint:
        target = DurableState(state) if not isinstance(state, DurableState) else state
        if target is not DurableState.CHECKPOINTED:
            raise DurableError(
                "INVALID_CHECKPOINT_STATE",
                "a checkpoint records the CHECKPOINTED state; use the task state for any other marker",
                task_id=task_id,
            )
        cleaned = sanitize(payload or {})
        body = canonical_json(cleaned)
        if len(body.encode("utf-8")) > CHECKPOINT_MAX_BYTES:
            raise DurableError(
                "CHECKPOINT_TOO_LARGE",
                f"checkpoint payload exceeds {CHECKPOINT_MAX_BYTES} bytes; store a reference, not the context",
                task_id=task_id,
            )
        conn = self.store.conn
        now = _iso(self._clock())
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
            )
            task_row = conn.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task_row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            task = dict(task_row)
            current = self._state_from_values(task.get("durable_state"), task.get("state"))
            if target not in DURABLE_ALLOWED[current]:
                raise IllegalDurableTransition(task_id, current, target)
            resolved_attempt = int(
                attempt if attempt is not None else (task.get("attempt_count") or 0)
            )
            if resolved_attempt < 0:
                raise DurableError(
                    "INVALID_ATTEMPT",
                    "checkpoint attempt must be >= 0",
                    task_id=task_id,
                )
            if resolved_attempt < int(task.get("attempt_count") or 0):
                raise DurableError(
                    "CHECKPOINT_ATTEMPT_REGRESSION",
                    f"checkpoint attempt {resolved_attempt} is older than task attempt "
                    f"{task.get('attempt_count') or 0}",
                    task_id=task_id,
                )
            if resolved_attempt > int(task.get("attempt_count") or 0) + 1:
                raise DurableError(
                    "ATTEMPT_GAP",
                    f"checkpoint attempt {resolved_attempt} skips past "
                    f"{int(task.get('attempt_count') or 0) + 1}",
                    task_id=task_id,
                )
            if run_id:
                belongs = conn.execute(
                    "SELECT 1 FROM runs WHERE run_id = ? AND task_id = ?",
                    (run_id, task_id),
                ).fetchone()
                if belongs is None:
                    raise DurableError(
                        "RUN_UNKNOWN",
                        f"run {run_id!r} does not belong to task {task_id}",
                        task_id=task_id,
                    )
            last_row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS last FROM events WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            last_seq = int(last_row["last"] or 0)
            # A checkpoint's event_seq is the sequence of its own
            # ``task.checkpointed`` event, not an arbitrary older row. That is the
            # only way "state at event_seq" can truthfully be CHECKPOINTED.
            resolved_seq = last_seq + 1
            if event_seq is not None and int(event_seq) != resolved_seq:
                raise DurableError(
                    "CHECKPOINT_SEQ_INVALID",
                    f"checkpoint event_seq {int(event_seq)} must equal the new event "
                    f"sequence {resolved_seq}; a checkpoint cannot point at older history",
                    task_id=task_id,
                )
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM task_checkpoints WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            version = int(row["v"] or 0) + 1
            checkpoint = Checkpoint(
                checkpoint_id=f"ckpt_{uuid.uuid4().hex[:16]}",
                task_id=task_id,
                run_id=run_id,
                attempt=resolved_attempt,
                version=version,
                event_seq=resolved_seq,
                state=target,
                payload=cleaned,
                sha256="",
                created_at=now,
                valid=True,
            )
            # The event is inserted first so the checkpoint can bind its digest to
            # the exact event bytes. Both writes are in this transaction.
            event_seq_written = self._append_event_tx(
                conn,
                task_id,
                "task.checkpointed",
                {
                    "checkpoint_id": checkpoint.checkpoint_id,
                    "version": version,
                    "event_seq": resolved_seq,
                    "durable_state": target.value,
                },
                run_id=run_id,
                at=now,
                seq=resolved_seq,
            )
            if int(event_seq_written) != resolved_seq:
                raise DurableError(
                    "CHECKPOINT_EVENT_MISMATCH",
                    f"checkpoint event landed at seq {event_seq_written}, expected {resolved_seq}",
                    task_id=task_id,
                )
            event_row = conn.execute(
                "SELECT event_id, content_hash, type, payload FROM events "
                "WHERE task_id = ? AND seq = ?",
                (task_id, resolved_seq),
            ).fetchone()
            if event_row is None or str(event_row["type"]) != "task.checkpointed":
                raise DurableError(
                    "CHECKPOINT_EVENT_MISMATCH",
                    "the checkpoint event was not found at its declared sequence",
                    task_id=task_id,
                )
            try:
                event_payload = json.loads(str(event_row["payload"]))
            except (TypeError, json.JSONDecodeError) as exc:
                raise DurableError(
                    "CHECKPOINT_EVENT_MISMATCH",
                    "the checkpoint event payload is unreadable",
                    task_id=task_id,
                ) from exc
            if str(event_payload.get("checkpoint_id") or "") != checkpoint.checkpoint_id:
                raise DurableError(
                    "CHECKPOINT_EVENT_MISMATCH",
                    "the checkpoint event does not reference this checkpoint id",
                    task_id=task_id,
                )
            event_hash = str(event_row["content_hash"] or "")
            digest = checkpoint_digest(
                task_id,
                run_id,
                resolved_attempt,
                version,
                resolved_seq,
                target,
                cleaned,
                event_hash=event_hash,
            )
            checkpoint = Checkpoint(
                checkpoint_id=checkpoint.checkpoint_id,
                task_id=checkpoint.task_id,
                run_id=checkpoint.run_id,
                attempt=checkpoint.attempt,
                version=checkpoint.version,
                event_seq=checkpoint.event_seq,
                state=checkpoint.state,
                payload=checkpoint.payload,
                sha256=digest,
                created_at=checkpoint.created_at,
                valid=True,
                event_id=str(event_row["event_id"] or ""),
                event_hash=event_hash,
            )
            conn.execute(
                "INSERT INTO task_checkpoints (checkpoint_id, task_id, run_id, attempt, version, "
                "event_seq, durable_state, payload, sha256, created_at, valid, event_id, event_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (
                    checkpoint.checkpoint_id,
                    task_id,
                    run_id,
                    checkpoint.attempt,
                    version,
                    checkpoint.event_seq,
                    target.value,
                    body,
                    digest,
                    checkpoint.created_at,
                    checkpoint.event_id,
                    checkpoint.event_hash,
                ),
            )
            conn.execute(
                "UPDATE tasks SET state = ?, checkpoint_id = ?, durable_state = ?, "
                "attempt_count = ?, updated_at = ? "
                "WHERE task_id = ?",
                (
                    LEGACY_STATE[target],
                    checkpoint.checkpoint_id,
                    target.value,
                    checkpoint.attempt,
                    checkpoint.created_at,
                    task_id,
                ),
            )
        return checkpoint

    def get_checkpoint(self, checkpoint_id: str) -> Checkpoint | None:
        row = self.store.conn.execute(
            "SELECT * FROM task_checkpoints WHERE checkpoint_id = ?", (checkpoint_id,)
        ).fetchone()
        return self._row_to_checkpoint(row) if row is not None else None

    def list_checkpoints(self, task_id: str) -> list[Checkpoint]:
        rows = self.store.conn.execute(
            "SELECT * FROM task_checkpoints WHERE task_id = ? ORDER BY version ASC", (task_id,)
        ).fetchall()
        return [self._row_to_checkpoint(row) for row in rows]

    def verify_checkpoint(self, checkpoint: Checkpoint) -> bool:
        expected = checkpoint_digest(
            checkpoint.task_id,
            checkpoint.run_id,
            checkpoint.attempt,
            checkpoint.version,
            checkpoint.event_seq,
            checkpoint.state,
            checkpoint.payload,
            event_hash=checkpoint.event_hash,
        )
        if not checkpoint.valid or expected != checkpoint.sha256:
            return False
        if checkpoint.event_hash:
            row = self.store.conn.execute(
                "SELECT event_id, content_hash, type, run_id, at, payload, "
                "raw_event_type, prev_hash FROM events "
                "WHERE task_id = ? AND seq = ?",
                (checkpoint.task_id, checkpoint.event_seq),
            ).fetchone()
            if row is None:
                return False
            if str(row["event_id"] or "") != checkpoint.event_id:
                return False
            if str(row["content_hash"] or "") != checkpoint.event_hash:
                return False
            if str(row["type"] or "") != "task.checkpointed":
                return False
            # The stored hash must still describe the current bytes. Otherwise a
            # database-level edit could rewrite the checkpoint event while
            # leaving the old digest in place.
            recomputed = self.store.event_content_hash(
                event_id=str(row["event_id"] or ""),
                task_id=checkpoint.task_id,
                run_id=str(row["run_id"] or ""),
                seq=int(checkpoint.event_seq),
                at=str(row["at"] or ""),
                event_type=str(row["type"] or ""),
                payload_json=self.store._canonical_payload_json(row["payload"]),
                raw_event_type=row["raw_event_type"],
                prev_hash=str(row["prev_hash"] or ""),
            )
            if recomputed != checkpoint.event_hash:
                return False
        return True

    def latest_checkpoint(self, task_id: str, *, verify: bool = True) -> Checkpoint | None:
        """Newest *valid* checkpoint. A corrupt row is quarantined, not trusted.

        R-2: the ``task_checkpoints.valid = 0`` quarantine write is deliberately
        lease-exempt (see ``_authorize_write``); it is repair, not task progress.
        """
        rows = self.store.conn.execute(
            "SELECT * FROM task_checkpoints WHERE task_id = ? AND valid = 1 ORDER BY version DESC",
            (task_id,),
        ).fetchall()
        for row in rows:
            checkpoint = self._row_to_checkpoint(row)
            if not verify or self.verify_checkpoint(checkpoint):
                return checkpoint
            try:
                with self.store.conn:
                    self.store.conn.execute(
                        "UPDATE task_checkpoints SET valid = 0 WHERE checkpoint_id = ?",
                        (checkpoint.checkpoint_id,),
                    )
                    self._repair_checkpoint_pointer_tx(self.store.conn, task_id)
                self._record(
                    task_id,
                    "runtime.log",
                    {
                        "level": "warning",
                        "message": "checkpoint failed integrity check; quarantined",
                        "checkpoint_id": checkpoint.checkpoint_id,
                    },
                )
            except Exception:  # noqa: BLE001 - quarantine is best-effort
                _log.debug("suppressed exception at %s:%d: %s", __name__, 1064, sys.exc_info()[1])
                pass
        return None

    def _repair_checkpoint_pointer_tx(self, conn: sqlite3.Connection, task_id: str) -> str | None:
        """Point ``tasks.checkpoint_id`` at the newest valid checkpoint, or NULL."""
        rows = conn.execute(
            "SELECT * FROM task_checkpoints WHERE task_id = ? AND valid = 1 "
            "ORDER BY version DESC",
            (task_id,),
        ).fetchall()
        replacement: str | None = None
        for row in rows:
            checkpoint = self._row_to_checkpoint(row)
            if self.verify_checkpoint(checkpoint):
                replacement = checkpoint.checkpoint_id
                break
        current = conn.execute(
            "SELECT checkpoint_id FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        if current is not None and str(current["checkpoint_id"] or "") != (replacement or ""):
            conn.execute(
                "UPDATE tasks SET checkpoint_id = ? WHERE task_id = ?",
                (replacement, task_id),
            )
        return replacement

    @staticmethod
    def _row_to_checkpoint(row: Any) -> Checkpoint:
        item = dict(row)
        try:
            payload = json.loads(item["payload"])
        except (TypeError, json.JSONDecodeError):
            payload = {"_unparseable": str(item.get("payload"))}
        return Checkpoint(
            checkpoint_id=str(item["checkpoint_id"]),
            task_id=str(item["task_id"]),
            run_id=str(item.get("run_id") or ""),
            attempt=int(item.get("attempt") or 0),
            version=int(item.get("version") or 0),
            event_seq=int(item.get("event_seq") or 0),
            state=DurableState(str(item["durable_state"])),
            payload=payload if isinstance(payload, dict) else {"value": payload},
            sha256=str(item.get("sha256") or ""),
            created_at=str(item.get("created_at") or ""),
            valid=bool(item.get("valid")),
            event_id=str(item.get("event_id") or ""),
            event_hash=str(item.get("event_hash") or ""),
        )

    def resume_plan(self, task_id: str, *, event_limit: int = 200) -> ResumePlan:
        task = self.store.get_task(task_id)
        pointer = str(task.get("checkpoint_id") or "")
        if pointer:
            pointed = self.get_checkpoint(pointer)
            if pointed is None or not self.verify_checkpoint(pointed):
                with self.store.conn:
                    self.store.conn.execute("BEGIN IMMEDIATE")
                    self._repair_checkpoint_pointer_tx(self.store.conn, task_id)
        checkpoint = self.latest_checkpoint(task_id)
        state = self.state(task_id)
        if state is DurableState.CHECKPOINTED and checkpoint is None:
            raise DurableError(
                "CHECKPOINT_MISSING",
                f"task {task_id} is CHECKPOINTED but has no valid checkpoint",
                task_id=task_id,
            )
        task_attempt = int(self.store.get_task(task_id).get("attempt_count") or 0)
        attempt = max(task_attempt, checkpoint.attempt if checkpoint is not None else 0)
        after_seq = checkpoint.event_seq if checkpoint is not None else 0
        events = self.store.events_page(task_id, since_seq=after_seq, limit=event_limit)
        return ResumePlan(
            task_id=task_id,
            state=state,
            checkpoint=checkpoint,
            attempt=attempt,
            events_after_checkpoint=tuple(events),
            next_attempt=max(1, attempt + 1),
        )

    def resume(
        self,
        task_id: str,
        *,
        worker_id: str | None = None,
        ttl_s: float = 60.0,
        event_limit: int = 200,
    ) -> ResumePlan:
        """Acquire the worker lease and move a recoverable task back to QUEUED.

        This method does **not** execute a run and never replays a tool call.
        It only exposes the checkpoint plus the events that follow it, so the
        caller can decide which remainder to execute.
        """
        owner = worker_id or self.worker_id
        current = self.state(task_id)
        if current not in {
            DurableState.INTERRUPTED,
            DurableState.CHECKPOINTED,
            DurableState.RETRY_WAIT,
        }:
            raise DurableError(
                "RESUME_NOT_ALLOWED",
                f"task {task_id} is {current.value}; only INTERRUPTED, CHECKPOINTED "
                "or RETRY_WAIT can be resumed",
                task_id=task_id,
            )
        if not self.acquire(task_id, worker_id=worker_id, ttl_s=ttl_s):
            raise DurableError(
                "LEASE_HELD",
                f"task {task_id} is leased by another worker",
                task_id=task_id,
            )
        try:
            self.transition(
                task_id,
                DurableState.QUEUED,
                reason="resume requested from checkpoint",
                worker_id=owner,
                fencing_token=self._lease_tokens.get(task_id),
            )
        except Exception:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 1185, sys.exc_info()[1])
            self.release(task_id, worker_id=owner)
            raise
        return self.resume_plan(task_id, event_limit=event_limit)

    # --------------------------------------------------------------- leases
    def acquire(self, task_id: str, *, worker_id: str | None = None, ttl_s: float = 60.0) -> bool:
        owner = worker_id or self.worker_id
        now = self._clock()
        expires = _iso(now + timedelta(seconds=max(1.0, ttl_s)))
        conn = self.store.conn
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT state, durable_state, lease_owner, lease_expires_at "
                "FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            state = self._state_from_values(row["durable_state"], row["state"])
            if state in TERMINAL_DURABLE:
                return False
            held_until = _parse_ts(row["lease_expires_at"])
            free = row["lease_owner"] in (None, "") or (held_until is not None and held_until <= now)
            if not free and row["lease_owner"] != owner:
                return False
            # Every successful acquisition (including renewal by the same owner)
            # advances the fence. Any write carrying the previous token is stale.
            new_token = int(
                conn.execute(
                    "SELECT fencing_token FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()["fencing_token"]
                or 0
            ) + 1
            conn.execute(
                "UPDATE tasks SET lease_owner = ?, lease_expires_at = ?, fencing_token = ?, "
                "updated_at = ? WHERE task_id = ?",
                (owner, expires, new_token, _iso(now), task_id),
            )
        with self._lease_lock:
            self._lease_tokens[task_id] = new_token
            self._lease_owners[task_id] = owner
        self.store.remember_lease(task_id, owner, new_token)
        return True

    def heartbeat(
        self,
        task_id: str,
        *,
        worker_id: str | None = None,
        ttl_s: float = 60.0,
        fencing_token: int | None = None,
    ) -> bool:
        with self._lease_lock:
            owner = worker_id or self._lease_owners.get(task_id) or self.worker_id
        now = self._clock()
        expires = _iso(now + timedelta(seconds=max(1.0, ttl_s)))
        conn = self.store.conn
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT state, durable_state, fencing_token FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            if self._state_from_values(row["durable_state"], row["state"]) in TERMINAL_DURABLE:
                return False
            if fencing_token is not None and int(fencing_token) != int(row["fencing_token"] or 0):
                return False
            cursor = conn.execute(
                "UPDATE tasks SET lease_expires_at = ?, updated_at = ? "
                "WHERE task_id = ? AND lease_owner = ?",
                (expires, _iso(now), task_id, owner),
            )
        return cursor.rowcount == 1

    def release(
        self,
        task_id: str,
        *,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> bool:
        with self._lease_lock:
            owner = worker_id or self._lease_owners.get(task_id) or self.worker_id
        with self.store.conn:
            if fencing_token is None:
                cursor = self.store.conn.execute(
                    "UPDATE tasks SET lease_owner = NULL, lease_expires_at = NULL "
                    "WHERE task_id = ? AND lease_owner = ?",
                    (task_id, owner),
                )
            else:
                cursor = self.store.conn.execute(
                    "UPDATE tasks SET lease_owner = NULL, lease_expires_at = NULL "
                    "WHERE task_id = ? AND lease_owner = ? AND fencing_token = ?",
                    (task_id, owner, int(fencing_token)),
                )
        if cursor.rowcount == 1:
            with self._lease_lock:
                self._lease_tokens.pop(task_id, None)
                self._lease_owners.pop(task_id, None)
            self.store.forget_lease(task_id)
        return cursor.rowcount == 1

    def lease_owner(self, task_id: str) -> str | None:
        row = self.store.conn.execute(
            "SELECT lease_owner FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        return (row["lease_owner"] or None) if row is not None else None

    def lease_token(self, task_id: str) -> int | None:
        """The engine's current fence, or the task's stored fence if it owns none."""
        with self._lease_lock:
            own = self._lease_tokens.get(task_id)
        if own is not None:
            return own
        row = self.store.conn.execute(
            "SELECT fencing_token FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        return (int(row["fencing_token"]) if row is not None and row["fencing_token"] is not None else None)

    def lease_isolation_scope(self) -> str:
        """R-4: the isolation boundary the lease/fencing guarantee actually holds.

        Returns :attr:`LEASE_ISOLATION_SCOPE`. Consumers that need real
        cross-host mutual exclusion must supply an external lease coordinator;
        the SQLite-backed guarantee does not extend across hosts.
        """
        return self.LEASE_ISOLATION_SCOPE
        return int(row["fencing_token"] or 0) if row is not None else None

    # ---------------------------------------------------------------- retry
    def schedule_retry(
        self,
        task_id: str,
        *,
        attempt: int,
        error: str,
        retryable: bool = True,
        run_id: str = "",
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> bool:
        if int(attempt) < 1:
            raise DurableError(
                "INVALID_ATTEMPT",
                "retry attempt must be >= 1",
                task_id=task_id,
            )
        now = self._clock()
        conn = self.store.conn
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
            )
            row = conn.execute(
                "SELECT state, durable_state, attempt_count, next_retry_at "
                "FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            current = self._state_from_values(row["durable_state"], row["state"])
            current_attempt = int(row["attempt_count"] or 0)
            if int(attempt) < current_attempt:
                raise DurableError(
                    "ATTEMPT_REGRESSION",
                    f"retry attempt {attempt} is older than the recorded attempt {current_attempt}",
                    task_id=task_id,
                )
            if int(attempt) > current_attempt + 1:
                raise DurableError(
                    "ATTEMPT_GAP",
                    f"retry attempt {attempt} skips past {current_attempt + 1}",
                    task_id=task_id,
                )
            # The retry budget is evaluated only after the attempt proves to be
            # the next one. A stale caller can therefore never force FAILED by
            # presenting an old (or fabricated) attempt number.
            if not self.retry_policy.should_retry(attempt, retryable=retryable):
                if DurableState.FAILED not in DURABLE_ALLOWED[current]:
                    raise IllegalDurableTransition(
                        task_id, current, DurableState.FAILED
                    )
                conn.execute(
                    "UPDATE tasks SET state = ?, durable_state = ?, error = ?, "
                    "attempt_count = ?, updated_at = ?, next_retry_at = NULL, "
                    "lease_owner = NULL, lease_expires_at = NULL WHERE task_id = ?",
                    (
                        LEGACY_STATE[DurableState.FAILED],
                        DurableState.FAILED.value,
                        error,
                        max(current_attempt, int(attempt)),
                        _iso(now),
                        task_id,
                    ),
                )
                self._append_event_tx(
                    conn,
                    task_id,
                    "task.failed",
                    {
                        "durable_state": DurableState.FAILED.value,
                        "from": current.value,
                        "attempt": int(attempt),
                        "error": error,
                        "reason": "retry budget exhausted",
                    },
                    run_id=run_id,
                    at=_iso(now),
                )
                return False
            if (
                int(attempt) == current_attempt
                and current is DurableState.RETRY_WAIT
                and row["next_retry_at"]
            ):
                # Re-delivery of the same retry decision is a no-op, not a new
                # attempt and not a second event.
                return True
            if DurableState.RETRY_WAIT not in DURABLE_ALLOWED[current]:
                raise IllegalDurableTransition(task_id, current, DurableState.RETRY_WAIT)
            delay = self.retry_policy.delay(attempt)
            retry_at = _iso(now + timedelta(seconds=delay))
            conn.execute(
                "UPDATE tasks SET state = ?, durable_state = ?, next_retry_at = ?, "
                "attempt_count = ?, updated_at = ?, error = ?, "
                "lease_owner = NULL, lease_expires_at = NULL WHERE task_id = ?",
                (
                    LEGACY_STATE[DurableState.RETRY_WAIT],
                    DurableState.RETRY_WAIT.value,
                    retry_at,
                    max(current_attempt, int(attempt)),
                    _iso(now),
                    error,
                    task_id,
                ),
            )
            self._append_event_tx(
                conn,
                task_id,
                "task.retrying",
                {
                    "durable_state": DurableState.RETRY_WAIT.value,
                    "attempt": int(attempt),
                    "delay_s": delay,
                    "retry_at": retry_at,
                    "error": error,
                },
                run_id=run_id,
                at=_iso(now),
            )
        return True

    def due_retries(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        moment = now or self._clock()
        rows = self.store.conn.execute(
            "SELECT task_id, next_retry_at, attempt_count FROM tasks "
            "WHERE durable_state = ? AND next_retry_at IS NOT NULL",
            (DurableState.RETRY_WAIT.value,),
        ).fetchall()
        due = []
        for row in rows:
            retry_at = _parse_ts(row["next_retry_at"])
            if retry_at is not None and retry_at <= moment:
                due.append(dict(row))
        return due

    # ------------------------------------------------------------- recovery
    def stale_tasks(self, *, stale_after_s: float = 300.0, now: datetime | None = None) -> list[dict[str, Any]]:
        moment = now or self._clock()
        rows = self.store.conn.execute(
            "SELECT task_id, durable_state, lease_owner, lease_expires_at, checkpoint_id, "
            "attempt_count, updated_at, state "
            "FROM tasks WHERE durable_state IN (?, ?, ?, ?) "
            "OR (durable_state IS NULL AND state IN "
            "('created', 'queued', 'pending', 'running', 'waiting_approval', "
            "'paused', 'cancelling'))",
            (
                DurableState.QUEUED.value,
                DurableState.RUNNING.value,
                DurableState.CHECKPOINTED.value,
                DurableState.RETRY_WAIT.value,
            ),
        ).fetchall()
        stale = []
        for row in rows:
            expires = _parse_ts(row["lease_expires_at"])
            if expires is not None:
                stale_now = expires <= moment
            else:
                updated = _parse_ts(row["updated_at"])
                stale_now = (
                    updated is None
                    or updated <= moment - timedelta(seconds=max(0.0, stale_after_s))
                )
            if stale_now:
                stale.append(dict(row))
        return stale

    def recover(self, *, stale_after_s: float = 300.0, force: bool = False, now: datetime | None = None) -> list[dict[str, Any]]:
        """Mark abandoned tasks INTERRUPTED. Never re-executes anything.

        R-2: this is the lease-exempt repair path documented on
        ``_authorize_write``. It advances ``fencing_token`` and releases the
        expired lease by design, so it must not take a lease itself.
        """
        moment = now or self._clock()
        results: list[dict[str, Any]] = []
        conn = self.store.conn
        rows = conn.execute(
            "SELECT task_id, state, durable_state, lease_owner, lease_expires_at, updated_at FROM tasks "
            "WHERE durable_state IN (?, ?, ?, ?) "
            "OR (durable_state IS NULL AND state IN "
            "('created', 'queued', 'pending', 'running', 'waiting_approval', "
            "'paused', 'cancelling'))",
            (
                DurableState.QUEUED.value,
                DurableState.RUNNING.value,
                DurableState.CHECKPOINTED.value,
                DurableState.RETRY_WAIT.value,
            ),
        ).fetchall()
        for row in rows:
            task_id = str(row["task_id"])
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    fresh = conn.execute(
                        "SELECT task_id, state, durable_state, lease_owner, lease_expires_at, "
                        "updated_at FROM tasks WHERE task_id = ?",
                        (task_id,),
                    ).fetchone()
                    if fresh is None:
                        continue
                    current = self._state_from_values(
                        fresh["durable_state"], fresh["state"]
                    )
                    if current in TERMINAL_DURABLE:
                        continue
                    expires = _parse_ts(fresh["lease_expires_at"])
                    if not force and fresh["lease_owner"] and expires is not None and expires > moment:
                        continue
                    if not force and not fresh["lease_owner"]:
                        updated = _parse_ts(fresh["updated_at"])
                        if updated is not None and updated > moment - timedelta(
                            seconds=max(0.0, stale_after_s)
                        ):
                            continue
                    if DurableState.INTERRUPTED not in DURABLE_ALLOWED[current]:
                        continue
                    unresolved_tools = conn.execute(
                        "UPDATE tool_invocations SET status = 'unknown', updated_at = ? "
                        "WHERE task_id = ? AND status = 'pending'",
                        (_iso(moment), task_id),
                    ).rowcount
                    unresolved_effects = conn.execute(
                        "UPDATE external_effects SET status = 'unknown', updated_at = ? "
                        "WHERE task_id = ? AND status = 'pending'",
                        (_iso(moment), task_id),
                    ).rowcount
                    conn.execute(
                        "UPDATE runs SET state = 'interrupted', finished_at = ? "
                        "WHERE task_id = ? AND state IN "
                        "('queued', 'running', 'waiting_approval', 'cancelling')",
                        (_iso(moment), task_id),
                    )
                    conn.execute(
                        "UPDATE tasks SET state = ?, durable_state = ?, updated_at = ?, "
                        "lease_owner = NULL, lease_expires_at = NULL, next_retry_at = NULL, "
                        "fencing_token = COALESCE(fencing_token, 0) + 1 "
                        "WHERE task_id = ?",
                        (
                            LEGACY_STATE[DurableState.INTERRUPTED],
                            DurableState.INTERRUPTED.value,
                            _iso(moment),
                            task_id,
                        ),
                    )
                    self._append_event_tx(
                        conn,
                        task_id,
                        "task.interrupted",
                        {
                            "durable_state": DurableState.INTERRUPTED.value,
                            "from": current.value,
                            "reason": "recovered: no live worker lease",
                            "unresolved_tools": max(0, int(unresolved_tools or 0)),
                            "unresolved_effects": max(0, int(unresolved_effects or 0)),
                        },
                        at=_iso(moment),
                    )
                # Recovery advanced the stored fence. Any token this engine was
                # holding is now historical; reconciliation/resume must acquire
                # the new fence explicitly instead of reusing a poisoned token.
                with self._lease_lock:
                    self._lease_tokens.pop(task_id, None)
                    self._lease_owners.pop(task_id, None)
                self.store.forget_lease(task_id)
                results.append(
                    {
                        "task_id": task_id,
                        "state": DurableState.INTERRUPTED.value,
                        "ok": True,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - one bad task must not stop recovery
                _log.debug("suppressed exception at %s:%d: %s", __name__, 1598, sys.exc_info()[1])
                results.append(
                    {
                        "task_id": task_id,
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
        return results

    # ---------------------------------------------------------- idempotency
    def begin_tool(
        self,
        task_id: str,
        *,
        run_id: str = "",
        attempt: int = 0,
        tool_name: str,
        args: Any = None,
        idempotent: bool = True,
        allow_non_idempotent_retry: bool = False,
        retry_evidence: dict[str, Any] | None = None,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> dict[str, Any]:
        """Return whether the tool call may execute, plus the recorded invocation.

        The guard is **cross-attempt**. A ``pending`` or ``unknown`` invocation
        from any earlier attempt blocks every later attempt until it is
        reconciled with external evidence. Only ``failed`` (a known failure) is
        retryable; a tool declared non-idempotent additionally needs an explicit
        operator retry authorization with evidence.
        """
        tool_name = str(tool_name or "").strip()
        if not tool_name:
            raise DurableError("INVALID_TOOL", "tool_name must not be empty", task_id=task_id)
        if int(attempt) < 0:
            raise DurableError("INVALID_ATTEMPT", "tool attempt must be >= 0", task_id=task_id)
        args_hash = sha256_text(canonical_json(args))
        conn = self.store.conn
        now = _iso(self._clock())
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            task_row = conn.execute(
                "SELECT state, durable_state, attempt_count FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            task_state = self._state_from_values(task_row["durable_state"], task_row["state"])
            if task_state in TERMINAL_DURABLE:
                raise DurableError(
                    "TASK_TERMINAL",
                    f"task {task_id} is terminal; refusing a new tool invocation",
                    task_id=task_id,
                )
            if task_state is DurableState.INTERRUPTED:
                return {
                    "execute": False,
                    "blocked_reason": "TASK_INTERRUPTED",
                    "reconciliation_required": False,
                    "invocation": None,
                    "deduplicated": False,
                }
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
            )
            recorded_attempt = int(task_row["attempt_count"] or 0)
            if int(attempt) < recorded_attempt:
                raise DurableError(
                    "ATTEMPT_REGRESSION",
                    f"tool attempt {attempt} is older than the recorded attempt {recorded_attempt}",
                    task_id=task_id,
                )
            if int(attempt) > recorded_attempt + 1:
                raise DurableError(
                    "ATTEMPT_GAP",
                    f"tool attempt {attempt} skips past {recorded_attempt + 1}",
                    task_id=task_id,
                )
            row = conn.execute(
                "SELECT * FROM tool_invocations WHERE task_id = ? AND attempt = ? "
                "AND tool_name = ? AND args_hash = ?",
                (task_id, int(attempt), tool_name, args_hash),
            ).fetchone()
            if row is not None:
                invocation = dict(row)
                status = str(invocation.get("status") or "")
                reason = {
                    "unknown": "RECONCILIATION_REQUIRED",
                    "pending": "IN_FLIGHT",
                    "succeeded": "ALREADY_SUCCEEDED",
                    "failed": "KNOWN_FAILURE_RETRY",
                }.get(status, "UNKNOWN_STATUS")
                return {
                    "execute": status == "failed",
                    "invocation": invocation,
                    "blocked_reason": None if status == "failed" else reason,
                    "reconciliation_required": status == "unknown",
                    "deduplicated": True,
                }
            prior = conn.execute(
                "SELECT * FROM tool_invocations WHERE task_id = ? AND tool_name = ? "
                "AND args_hash = ? ORDER BY attempt ASC, created_at ASC",
                (task_id, tool_name, args_hash),
            ).fetchall()
            unknown = next((item for item in prior if str(item["status"]) == "unknown"), None)
            if unknown is not None:
                return {
                    "execute": False,
                    "blocked_reason": "RECONCILIATION_REQUIRED",
                    "reconciliation_required": True,
                    "invocation": dict(unknown),
                    "deduplicated": True,
                }
            pending = next((item for item in prior if str(item["status"]) == "pending"), None)
            if pending is not None:
                return {
                    "execute": False,
                    "blocked_reason": "IN_FLIGHT",
                    "reconciliation_required": False,
                    "invocation": dict(pending),
                    "deduplicated": True,
                }
            succeeded = next((item for item in prior if str(item["status"]) == "succeeded"), None)
            if succeeded is not None:
                return {
                    "execute": False,
                    "blocked_reason": "ALREADY_SUCCEEDED",
                    "reconciliation_required": False,
                    "invocation": dict(succeeded),
                    "deduplicated": True,
                }
            failed = next((item for item in reversed(prior) if str(item["status"]) == "failed"), None)
            if failed is not None and not idempotent:
                if not allow_non_idempotent_retry or not (retry_evidence or {}):
                    return {
                        "execute": False,
                        "blocked_reason": "NON_IDEMPOTENT_RETRY_REQUIRES_EVIDENCE",
                        "reconciliation_required": False,
                        "invocation": dict(failed),
                        "deduplicated": True,
                    }
                self._append_event_tx(
                    conn,
                    task_id,
                    "tool.retry_authorized",
                    {
                        "tool_name": tool_name,
                        "args_hash": args_hash,
                        "attempt": int(attempt),
                        "previous_invocation_id": str(failed["invocation_id"]),
                        "evidence": sanitize(retry_evidence),
                    },
                    run_id=run_id,
                    at=now,
                )
            invocation_id = f"inv_{uuid.uuid4().hex[:16]}"
            conn.execute(
                "INSERT INTO tool_invocations (invocation_id, task_id, run_id, attempt, tool_name, "
                "args_hash, status, created_at, updated_at, idempotent) "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
                (
                    invocation_id,
                    task_id,
                    run_id,
                    int(attempt),
                    tool_name,
                    args_hash,
                    now,
                    now,
                    1 if idempotent else 0,
                ),
            )
            if int(attempt) > recorded_attempt:
                conn.execute(
                    "UPDATE tasks SET attempt_count = ?, updated_at = ? WHERE task_id = ?",
                    (int(attempt), now, task_id),
                )
        return {
            "execute": True,
            "invocation": {
                "invocation_id": invocation_id,
                "task_id": task_id,
                "run_id": run_id,
                "attempt": int(attempt),
                "tool_name": tool_name,
                "args_hash": args_hash,
                "status": "pending",
                "created_at": now,
                "updated_at": now,
                "idempotent": 1 if idempotent else 0,
            },
            "deduplicated": False,
        }

    def finish_tool(
        self,
        task_id: str,
        invocation_id: str,
        *,
        status: str,
        result: Any = None,
        error: str | None = None,
        evidence: dict[str, Any] | None = None,
        worker_id: str | None = None,
        fencing_token: int | None = None,
        allow_interrupted: bool = False,
        allow_terminal: bool = False,
        claim_lease: bool = True,
    ) -> dict[str, Any]:
        if status not in _TOOL_STATUSES:
            raise DurableError("INVALID_TOOL_STATUS", f"unknown tool status {status!r}", task_id=task_id)
        if status == "pending":
            raise DurableError(
                "INVALID_TOOL_STATUS",
                "finish_tool cannot move an invocation back to pending",
                task_id=task_id,
            )
        result_hash = sha256_text(canonical_json(result)) if result is not None else None
        conn = self.store.conn
        now = _iso(self._clock())
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
                allow_interrupted=allow_interrupted,
                allow_terminal=allow_terminal,
                claim=claim_lease,
            )
            row = conn.execute(
                "SELECT * FROM tool_invocations WHERE invocation_id = ? AND task_id = ?",
                (invocation_id, task_id),
            ).fetchone()
            if row is None:
                raise DurableError(
                    "INVOCATION_UNKNOWN",
                    f"unknown invocation {invocation_id}",
                    task_id=task_id,
                )
            existing = dict(row)
            if existing["status"] == "succeeded":
                if status != "succeeded" or result_hash != existing.get("result_hash"):
                    raise DurableError(
                        "INVOCATION_IMMUTABLE",
                        "a succeeded tool invocation cannot be rewritten or reclassified",
                        task_id=task_id,
                    )
                return existing
            if existing["status"] == "failed" and status == "succeeded":
                raise DurableError(
                    "INVOCATION_IMMUTABLE",
                    "a failed tool invocation cannot be reclassified as succeeded; "
                    "record a new invocation or reconcile it explicitly",
                    task_id=task_id,
                )
            conn.execute(
                "UPDATE tool_invocations SET status = ?, result_hash = ?, error = ?, updated_at = ? "
                "WHERE invocation_id = ? AND task_id = ?",
                (status, result_hash, error, now, invocation_id, task_id),
            )
            self._append_event_tx(
                conn,
                task_id,
                "tool.finished",
                {
                    "invocation_id": invocation_id,
                    "tool_name": existing["tool_name"],
                    "attempt": existing["attempt"],
                    "status": status,
                    "error": error,
                    "evidence": sanitize(evidence or {}),
                },
                run_id=str(existing.get("run_id") or ""),
                at=now,
            )
            updated = conn.execute(
                "SELECT * FROM tool_invocations WHERE invocation_id = ?", (invocation_id,)
            ).fetchone()
        return dict(updated)

    def reconcile_tool(
        self,
        task_id: str,
        invocation_id: str,
        *,
        status: str,
        result: Any = None,
        error: str | None = None,
        evidence: dict[str, Any] | None = None,
        actor: str = "",
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> dict[str, Any]:
        """Resolve an UNKNOWN invocation using external evidence, without re-running it."""
        if status not in {"succeeded", "failed"}:
            raise DurableError(
                "INVALID_TOOL_STATUS",
                "reconciliation must resolve to succeeded or failed",
                task_id=task_id,
            )
        if not (evidence or {}):
            raise DurableError(
                "RECONCILIATION_EVIDENCE_REQUIRED",
                "reconciliation needs provider/operator evidence; an unsupported guess is not a resolution",
                task_id=task_id,
            )
        return self.finish_tool(
            task_id,
            invocation_id,
            status=status,
            result=result,
            error=error,
            evidence={**(evidence or {}), "actor": actor or "operator"},
            worker_id=worker_id,
            fencing_token=fencing_token,
            # Reconciliation records an observed external fact; it never
            # executes anything. Operators must be able to close an UNKNOWN row
            # even while the task is INTERRUPTED or already terminal.
            allow_interrupted=True,
            allow_terminal=True,
            claim_lease=False,
        )

    def list_tool_invocations(self, task_id: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.store.conn.execute(
                "SELECT * FROM tool_invocations WHERE task_id = ? ORDER BY created_at, rowid",
                (task_id,),
            ).fetchall()
        ]

    def tool_status(self, task_id: str, *, attempt: int, tool_name: str, args: Any = None) -> str | None:
        args_hash = sha256_text(canonical_json(args))
        row = self.store.conn.execute(
            "SELECT status FROM tool_invocations WHERE task_id = ? AND attempt = ? AND tool_name = ? AND args_hash = ?",
            (task_id, int(attempt), tool_name, args_hash),
        ).fetchone()
        return str(row["status"]) if row is not None else None

    # ----------------------------------------------------- external effects
    def record_effect(
        self,
        task_id: str,
        *,
        effect_key: str,
        provider: str = "",
        invocation_id: str | None = None,
        status: str = "pending",
        evidence: dict[str, Any] | None = None,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> dict[str, Any]:
        if status not in _EFFECT_STATUSES:
            raise DurableError("INVALID_EFFECT_STATUS", f"unknown effect status {status!r}", task_id=task_id)
        effect_key = str(effect_key or "").strip()
        if not effect_key:
            raise DurableError("INVALID_EFFECT", "effect_key must not be empty", task_id=task_id)
        effect_id = f"eff_{uuid.uuid4().hex[:16]}"
        now = _iso(self._clock())
        conn = self.store.conn
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
            )
            task_row = conn.execute(
                "SELECT state, durable_state FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task_row is None:
                raise DurableError("TASK_UNKNOWN", f"unknown task {task_id}", task_id=task_id)
            if self._state_from_values(
                task_row["durable_state"], task_row["state"]
            ) in TERMINAL_DURABLE:
                raise DurableError(
                    "TASK_TERMINAL",
                    f"task {task_id} is terminal; refusing a new external effect",
                    task_id=task_id,
                )
            existing = conn.execute(
                "SELECT * FROM external_effects WHERE task_id = ? AND effect_key = ?",
                (task_id, effect_key),
            ).fetchone()
            if existing is not None:
                return dict(existing)
            unresolved = conn.execute(
                "SELECT effect_key FROM external_effects WHERE task_id = ? AND status = 'unknown' "
                "ORDER BY created_at LIMIT 1",
                (task_id,),
            ).fetchone()
            if unresolved is not None:
                raise DurableError(
                    "RECONCILIATION_REQUIRED",
                    f"effect {unresolved['effect_key']!r} has an unknown outcome; "
                    "reconcile it before causing a new external side effect",
                    task_id=task_id,
                )
            conn.execute(
                "INSERT INTO external_effects (effect_id, task_id, invocation_id, effect_key, provider, "
                "status, evidence, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    effect_id,
                    task_id,
                    invocation_id,
                    effect_key,
                    provider,
                    status,
                    canonical_json(sanitize(evidence or {})),
                    now,
                    now,
                ),
            )
            self._append_event_tx(
                conn,
                task_id,
                "effect.recorded",
                {
                    "effect_key": effect_key,
                    "provider": provider,
                    "status": status,
                    "invocation_id": invocation_id,
                },
                at=now,
            )
            return dict(
                conn.execute(
                    "SELECT * FROM external_effects WHERE effect_id = ?", (effect_id,)
                ).fetchone()
            )

    def reconcile_effect(
        self,
        task_id: str,
        effect_key: str,
        *,
        status: str,
        evidence: dict[str, Any] | None = None,
        actor: str = "",
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> dict[str, Any]:
        if status not in {"committed", "failed"}:
            raise DurableError(
                "INVALID_EFFECT_STATUS",
                "reconciliation must converge to committed or failed; "
                "pending/unknown are not resolutions",
                task_id=task_id,
            )
        now = _iso(self._clock())
        conn = self.store.conn
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            self._authorize_write(
                conn,
                task_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
                allow_interrupted=True,
                allow_terminal=True,
                claim=False,
            )
            row = conn.execute(
                "SELECT * FROM external_effects WHERE task_id = ? AND effect_key = ?",
                (task_id, effect_key),
            ).fetchone()
            if row is None:
                raise DurableError(
                    "EFFECT_UNKNOWN", f"unknown effect {effect_key!r}", task_id=task_id
                )
            existing = dict(row)
            if existing["status"] == "committed":
                if status != "committed":
                    raise DurableError(
                        "EFFECT_IMMUTABLE",
                        "a committed external effect cannot be moved back to a non-committed status",
                        task_id=task_id,
                    )
                # Committed evidence is append-only too: a retry must be a no-op,
                # not a chance to rewrite the proof of what happened.
                return existing
            if not (evidence or {}):
                raise DurableError(
                    "RECONCILIATION_EVIDENCE_REQUIRED",
                    "reconciliation needs provider/operator evidence",
                    task_id=task_id,
                )
            conn.execute(
                "UPDATE external_effects SET status = ?, evidence = ?, updated_at = ?, "
                "reconciled_at = ? WHERE task_id = ? AND effect_key = ?",
                (
                    status,
                    canonical_json(
                        sanitize({**(evidence or {}), "actor": actor or "operator"})
                    ),
                    now,
                    now,
                    task_id,
                    effect_key,
                ),
            )
            self._append_event_tx(
                conn,
                task_id,
                "effect.reconciled",
                {
                    "effect_key": effect_key,
                    "status": status,
                    "evidence": sanitize({**(evidence or {}), "actor": actor or "operator"}),
                },
                at=now,
            )
            return dict(
                conn.execute(
                    "SELECT * FROM external_effects WHERE task_id = ? AND effect_key = ?",
                    (task_id, effect_key),
                ).fetchone()
            )

    def list_effects(self, task_id: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.store.conn.execute(
                "SELECT * FROM external_effects WHERE task_id = ? ORDER BY created_at, rowid",
                (task_id,),
            ).fetchall()
        ]

    # ------------------------------------------------------------ replay
    def replay(self, task_id: str, *, after_seq: int = 0, limit: int = 10000) -> list[dict[str, Any]]:
        return self.store.events_page(task_id, since_seq=int(after_seq), limit=int(limit))

    def verify_event_integrity(self, task_id: str) -> dict[str, Any]:
        grouped = self.store.conn.execute(
            "SELECT seq, COUNT(*) AS n FROM events WHERE task_id = ? GROUP BY seq ORDER BY seq",
            (task_id,),
        ).fetchall()
        rows = self.store.conn.execute(
            "SELECT seq, run_id, at, type, payload, raw_event_type, event_id, "
            "prev_hash, content_hash FROM events WHERE task_id = ? ORDER BY seq ASC",
            (task_id,),
        ).fetchall()
        seqs = [int(row["seq"]) for row in grouped]
        total = len(rows)
        duplicates = [int(row["seq"]) for row in grouped if int(row["n"]) > 1]
        seen = set(seqs)
        maximum = max(seqs, default=0)
        gaps = [value for value in range(1, maximum + 1) if value not in seen]
        tampered: list[int] = []
        chain_breaks: list[int] = []
        previous = ""
        for row in rows:
            seq = int(row["seq"])
            event_id = str(row["event_id"] or "")
            expected = self.store.event_content_hash(
                event_id=event_id,
                task_id=task_id,
                run_id=str(row["run_id"] or ""),
                seq=seq,
                at=str(row["at"] or ""),
                event_type=str(row["type"] or ""),
                payload_json=self.store._canonical_payload_json(row["payload"]),
                raw_event_type=row["raw_event_type"],
                prev_hash=previous,
            )
            if not event_id or str(row["content_hash"] or "") != expected:
                tampered.append(seq)
            if str(row["prev_hash"] or "") != previous:
                chain_breaks.append(seq)
            previous = str(row["content_hash"] or "")
        head = self.store.conn.execute(
            "SELECT seq, event_id, content_hash FROM event_heads WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if not rows:
            head_ok = head is None
        elif head is None:
            head_ok = False
        else:
            last = rows[-1]
            head_ok = (
                int(head["seq"]) == int(last["seq"])
                and str(head["event_id"] or "") == str(last["event_id"] or "")
                and str(head["content_hash"] or "") == str(last["content_hash"] or "")
            )
        return {
            "ok": not gaps and not duplicates and not tampered and not chain_breaks and head_ok,
            "count": total,
            "distinct_seq": len(seqs),
            "max_seq": maximum,
            "gaps": gaps,
            "duplicates": duplicates,
            "tampered": tampered,
            "chain_breaks": chain_breaks,
            "head_ok": head_ok,
        }

    @staticmethod
    def _state_from_event(event: dict[str, Any]) -> DurableState | None:
        payload = event.get("payload")
        if isinstance(payload, dict):
            raw = str(payload.get("durable_state") or "")
            if raw:
                try:
                    return DurableState(raw)
                except ValueError:
                    pass
        return _EVENT_TO_DURABLE.get(str(event.get("type") or ""))

    def _checkpoint_before(
        self, task_id: str, seq: int
    ) -> Checkpoint | None:
        rows = self.store.conn.execute(
            "SELECT * FROM task_checkpoints WHERE task_id = ? AND valid = 1 "
            "AND event_seq < ? ORDER BY version DESC",
            (task_id, int(seq)),
        ).fetchall()
        for row in rows:
            checkpoint = self._row_to_checkpoint(row)
            if self.verify_checkpoint(checkpoint):
                return checkpoint
        return None

    def rebuild_state(
        self, task_id: str, *, after_seq: int | None = None
    ) -> DurableState:
        """Rebuild state from a valid checkpoint plus the event tail.

        ``after_seq=None`` rebuilds the present state. Supplying ``after_seq``
        rebuilds the state *at* that sequence, using the newest checkpoint at or
        before it and replaying only that checkpoint's tail.
        """
        if after_seq is not None and int(after_seq) < 0:
            raise DurableError(
                "INVALID_SEQ", "after_seq must be >= 0", task_id=task_id
            )
        if after_seq is None:
            checkpoint = self.latest_checkpoint(task_id)
            state = checkpoint.state if checkpoint is not None else DurableState.PENDING
            start = checkpoint.event_seq if checkpoint is not None else 0
            events = self.replay(task_id, after_seq=start)
            if checkpoint is None and not events:
                return self.state(task_id)
        else:
            target_seq = int(after_seq)
            checkpoint = self._checkpoint_before(task_id, target_seq)
            state = checkpoint.state if checkpoint is not None else DurableState.PENDING
            start = checkpoint.event_seq if checkpoint is not None else 0
            events = [
                event
                for event in self.replay(task_id, after_seq=start)
                if int(event.get("seq") or 0) <= target_seq
            ]
            if checkpoint is None and not events:
                return self.state(task_id)
        changed = False
        for event in events:
            mapped = self._state_from_event(event)
            if mapped is not None:
                state = mapped
                changed = True
        if not changed and checkpoint is None:
            return self.state(task_id)
        return state

    def verify_state_consistency(self, task_id: str) -> dict[str, Any]:
        recorded = self.state(task_id)
        rebuilt = self.rebuild_state(task_id)
        task = self.store.get_task(task_id)
        pointer = str(task.get("checkpoint_id") or "")
        checkpoint_ok = True
        if pointer:
            checkpoint = self.get_checkpoint(pointer)
            checkpoint_ok = checkpoint is not None and self.verify_checkpoint(checkpoint)
        if recorded is DurableState.CHECKPOINTED:
            checkpoint_ok = checkpoint_ok and self.latest_checkpoint(task_id) is not None
        return {
            "ok": recorded == rebuilt and checkpoint_ok,
            "recorded": recorded.value,
            "rebuilt": rebuilt.value,
            "checkpoint_ok": checkpoint_ok,
        }

    # -------------------------------------------------------------- helpers
    def _record(self, task_id: str, ev_type: str, payload: dict[str, Any], *, run_id: str = "") -> None:
        try:
            with self._lease_lock:
                token = self._lease_tokens.get(task_id)
            self.store.append_events(
                [
                    {
                        "task_id": task_id,
                        "run_id": run_id or "",
                        "type": ev_type,
                        "payload": payload,
                        "raw_event_type": "durable.engine",
                    }
                ],
                worker_id=self.worker_id if token is not None else None,
                fencing_token=token,
            )
        except Exception as exc:  # noqa: BLE001 - audit must not break control flow
            # R-3: an audit write that fails silently is indistinguishable from a
            # successful one, which breaks recoverability and auditability. Log it
            # and expose the count so the failure is at least observable; control
            # flow still continues, because a broken audit row must not fail the
            # task it was documenting.
            with self._lease_lock:
                self._audit_write_failures += 1
            _LOG.warning(
                "durable audit event write failed for task %s (%s); "
                "control flow continues, failure counted=%d",
                task_id,
                ev_type,
                self._audit_write_failures,
                exc_info=exc,
            )

    def audit_write_failures(self) -> int:
        """Number of audit event writes that could not be persisted (R-3)."""
        with self._lease_lock:
            return self._audit_write_failures
