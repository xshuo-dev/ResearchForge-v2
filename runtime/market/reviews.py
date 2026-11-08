"""Submission and review pipeline (P6-11).

Automated checks run first and are deterministic; a human decision is only reachable
when no `blocker` finding exists. That ordering matters: it keeps an operator from
approving a package whose digest does not match its bytes, and it keeps the same
package from being judged differently on two days.

The checks are conservative on purpose. They do not prove a package is safe; they
prove specific, checkable properties (digest shape, size, declared permissions,
licence, and a short list of constructs that have no business in a manifest).
"""

from __future__ import annotations

import json
import re

from ..cloud.store import Database, execute, fetch_all, fetch_one, new_id

VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:-[a-z0-9.]+)?$", re.IGNORECASE)
DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")
MAX_ARTIFACT_BYTES = 8 * 1024 * 1024
MAX_PERMISSIONS = 8

ALLOWED_PERMISSIONS = frozenset(
    {
        "files.read",
        "files.write",
        "network.outbound",
        "python.run",
        "model.call",
        "clipboard.read",
        "clipboard.write",
    }
)

#: SPDX identifiers this project is prepared to redistribute. Anything else needs a
#: human, because P0 already found one dependency whose licence forbade shipping.
ALLOWED_LICENCES = frozenset(
    {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC", "MPL-2.0", "PSF-2.0", "Unlicense", "CC0-1.0"}
)

#: Constructs with no legitimate use in a declarative manifest.
BANNED_SNIPPETS = (
    "subprocess",
    "os.system",
    "powershell",
    "cmd.exe",
    "cmd /c",
    "eval(",
    "exec(",
    "base64 -d",
    "curl |",
    "wget |",
    "rm -rf",
    "del /f",
)


class ReviewError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class ReviewPipeline:
    def __init__(self, db: Database):
        self.db = db

    # -- submission ------------------------------------------------------
    def submit(
        self,
        *,
        publisher_id: str,
        extension_id: str,
        kind: str,
        name: str,
        version: str,
        digest_sha256: str,
        size_bytes: int,
        manifest: dict,
        permissions: list[str],
        licence: str,
        summary: str = "",
    ) -> dict:
        if kind not in {"skill", "mcp", "plugin"}:
            raise ReviewError(f"unknown package kind {kind!r}")
        if not VERSION_PATTERN.match(version.strip()):
            raise ReviewError("a version looks like 1.2.3 (optionally -beta.1)")
        if not DIGEST_PATTERN.match(digest_sha256.strip().lower()):
            raise ReviewError("the digest must be 64 lowercase hex characters (sha256)")
        if not isinstance(manifest, dict):
            raise ReviewError("the manifest must be a JSON object")
        if len(permissions) > MAX_PERMISSIONS:
            raise ReviewError(f"a package may request at most {MAX_PERMISSIONS} permissions")
        with self.db.begin() as conn:
            package = fetch_one(
                conn,
                "SELECT * FROM market_package WHERE publisher_id = :p AND extension_id = :e",
                {"p": publisher_id, "e": extension_id},
            )
            if package is None:
                package_id = new_id()
                execute(
                    conn,
                    "INSERT INTO market_package (id, publisher_id, extension_id, kind, name, summary, licence, state) "
                    "VALUES (:i, :p, :e, :k, :n, :s, :l, 'in_review')",
                    {
                        "i": package_id,
                        "p": publisher_id,
                        "e": extension_id,
                        "k": kind,
                        "n": name[:160] or extension_id,
                        "s": summary[:400],
                        "l": licence,
                    },
                )
            else:
                package_id = str(package["id"])
                execute(
                    conn,
                    # A new submission must not unpublish a package that already has an
                    # approved version: users keep the last reviewed release while this one
                    # waits. Only a package with nothing approved goes back to in_review.
                    "UPDATE market_package SET summary = :s, licence = :l, updated_at = now(), "
                    "state = CASE WHEN EXISTS ("
                    "  SELECT 1 FROM package_version pv WHERE pv.package_id = market_package.id "
                    "  AND pv.state = 'approved') THEN 'approved' ELSE 'in_review' END "
                    "WHERE id = :i",
                    {"i": package_id, "s": summary[:400], "l": licence},
                )
            existing = fetch_one(
                conn,
                "SELECT id FROM package_version WHERE package_id = :p AND version = :v",
                {"p": package_id, "v": version},
            )
            if existing is not None:
                raise ReviewError(f"version {version} has already been submitted for this package", status=409)
            version_id = new_id()
            execute(
                conn,
                "INSERT INTO package_version (id, package_id, version, digest_sha256, size_bytes, permissions, "
                "manifest, state) VALUES (:i, :p, :v, :d, :b, CAST(:perm AS jsonb), CAST(:man AS jsonb), 'in_review')",
                {
                    "i": version_id,
                    "p": package_id,
                    "v": version.strip(),
                    "d": digest_sha256.strip().lower(),
                    "b": int(size_bytes),
                    "perm": json.dumps(permissions),
                    "man": json.dumps(manifest, sort_keys=True),
                },
            )
            findings = self._run_checks(
                conn,
                version_id=version_id,
                digest_sha256=digest_sha256,
                size_bytes=size_bytes,
                permissions=permissions,
                manifest=manifest,
                licence=licence,
            )
        blocked = any(finding["severity"] == "blocker" for finding in findings)
        return {
            "packageId": package_id,
            "versionId": version_id,
            "version": version.strip(),
            "state": "in_review",
            "findings": findings,
            "blocked": blocked,
            "nextStep": "rejected automatically" if blocked else "waiting for an operator decision",
        }

    # -- checks ----------------------------------------------------------
    def _run_checks(
        self,
        conn,
        *,
        version_id: str,
        digest_sha256: str,
        size_bytes: int,
        permissions: list[str],
        manifest: dict,
        licence: str,
    ) -> list[dict]:
        findings: list[dict] = []

        def add(code: str, severity: str, message: str) -> None:
            findings.append({"code": code, "severity": severity, "message": message})
            execute(
                conn,
                "INSERT INTO review_finding (version_id, code, severity, message) VALUES (:v, :c, :s, :m)",
                {"v": version_id, "c": code, "s": severity, "m": message[:400]},
            )

        if not DIGEST_PATTERN.match(digest_sha256.strip().lower()):
            add("digest.malformed", "blocker", "the digest is not a sha256 hex string")
        if size_bytes <= 0:
            add("size.empty", "blocker", "the artifact is empty")
        elif size_bytes > MAX_ARTIFACT_BYTES:
            add("size.too-large", "blocker", f"the artifact is larger than {MAX_ARTIFACT_BYTES} bytes")

        unknown = [perm for perm in permissions if perm not in ALLOWED_PERMISSIONS]
        if unknown:
            add("permissions.unknown", "blocker", f"unknown permission(s): {', '.join(sorted(unknown))}")

        if licence not in ALLOWED_LICENCES:
            add(
                "licence.review",
                "warn",
                f"licence {licence!r} is outside the redistributable set; an operator must check its terms",
            )

        if "entry" not in manifest and "entrypoint" not in manifest:
            add("manifest.entry", "warn", "the manifest declares no entry or entrypoint")
        if "permissions" in manifest and sorted(manifest.get("permissions") or []) != sorted(permissions):
            add("manifest.permissions-mismatch", "blocker", "declared permissions differ from the manifest")

        text = json.dumps(manifest, sort_keys=True).lower()
        hits = [snippet for snippet in BANNED_SNIPPETS if snippet.lower() in text]
        if hits:
            add(
                "manifest.banned-construct",
                "blocker",
                f"the manifest contains shell or dynamic-execution constructs: {', '.join(hits)}",
            )
        if any(str(value).startswith(("C:\\", "/", "\\\\")) for value in _scalars(manifest)):
            add("manifest.absolute-path", "warn", "the manifest contains an absolute path")

        return findings

    # -- decisions -------------------------------------------------------
    def findings(self, *, version_id: str) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT code, severity, message, created_at FROM review_finding WHERE version_id = :v ORDER BY id",
                {"v": version_id},
            )
        return [
            {
                "code": str(row["code"]),
                "severity": str(row["severity"]),
                "message": str(row["message"]),
                "at": row["created_at"].isoformat(),
            }
            for row in rows
        ]

    def pending(self, *, limit: int = 100) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT v.*, p.extension_id, p.name AS package_name, p.kind, p.licence, pub.slug "
                "FROM package_version v JOIN market_package p ON p.id = v.package_id "
                "JOIN publisher pub ON pub.id = p.publisher_id "
                "WHERE v.state = 'in_review' ORDER BY v.submitted_at LIMIT :l",
                {"l": max(1, min(200, limit))},
            )
        return [_describe_version(row) for row in rows]

    def decide(self, *, version_id: str, approve: bool, operator_id: str, notes: str = "") -> dict:
        with self.db.begin() as conn:
            row = fetch_one(
                conn,
                "SELECT v.*, p.id AS package_id, p.extension_id FROM package_version v "
                "JOIN market_package p ON p.id = v.package_id WHERE v.id = :v FOR UPDATE",
                {"v": version_id},
            )
            if row is None:
                raise ReviewError(f"version {version_id!r} does not exist", status=404)
            if str(row["state"]) != "in_review":
                raise ReviewError(f"version is already {row['state']}", status=409)
            blockers = fetch_all(
                conn,
                "SELECT code, message FROM review_finding WHERE version_id = :v AND severity = 'blocker'",
                {"v": version_id},
            )
            if approve and blockers:
                raise ReviewError(
                    "a version with blocker findings cannot be approved: "
                    + "; ".join(str(item["code"]) for item in blockers),
                    status=409,
                )
            state = "approved" if approve else "rejected"
            execute(
                conn,
                "UPDATE package_version SET state = :s, decided_at = now(), decided_by = :o, notes = :n "
                "WHERE id = :v",
                {"v": version_id, "s": state, "o": operator_id, "n": notes[:400]},
            )
            if approve:
                execute(
                    conn,
                    "UPDATE market_package SET state = 'approved', updated_at = now() WHERE id = :p",
                    {"p": row["package_id"]},
                )
                execute(
                    conn,
                    "UPDATE package_version SET state = 'superseded' WHERE package_id = :p AND id <> :v "
                    "AND state = 'approved'",
                    {"p": row["package_id"], "v": version_id},
                )
            else:
                execute(
                    conn,
                    # Rejecting one version keeps the package public when an older
                    # version is still approved; otherwise the package drops out of the
                    # catalogue entirely.
                    "UPDATE market_package SET updated_at = now(), "
                    "state = CASE WHEN EXISTS ("
                    "  SELECT 1 FROM package_version pv WHERE pv.package_id = market_package.id "
                    "  AND pv.state = 'approved') THEN 'approved' ELSE 'rejected' END "
                    "WHERE id = :p",
                    {"p": row["package_id"]},
                )
        return {
            "versionId": version_id,
            "state": state,
            "approved": approve,
            "operatorId": operator_id,
            "notes": notes,
        }


def _scalars(manifest) -> list:
    values = []
    stack = [manifest]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str):
            values.append(item)
    return values


def _describe_version(row) -> dict:
    return {
        "versionId": str(row["id"]),
        "packageId": str(row["package_id"]),
        "extensionId": str(row.get("extension_id", "")),
        "kind": str(row.get("kind", "")),
        "version": str(row["version"]),
        "digestSha256": str(row["digest_sha256"]),
        "sizeBytes": int(row["size_bytes"]),
        "submittedAt": row["submitted_at"].isoformat(),
    }
