"""Market catalogue and update checks (P6-12, P6-13).

The catalogue only ever shows *approved* versions. That single rule is what makes the
rest of the market surface safe to expose: nothing unreviewed is discoverable, so an
operator's queue is the only path to publication.

Updates are computed here rather than in the desktop client so the policy (a major
version needs a human) cannot be bypassed by an older client.
"""

from __future__ import annotations

import json

from ..cloud.store import Database, fetch_all, fetch_one

MAX_PUBLIC_VERSIONS = 20


class MarketError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class MarketService:
    def __init__(self, db: Database):
        self.db = db

    def catalogue(self, *, kind: str | None = None, limit: int = 100) -> list[dict]:
        clause = "AND p.kind = :k" if kind else ""
        params = {"l": max(1, min(200, limit))}
        if kind:
            params["k"] = kind
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT p.*, pub.slug, pub.name AS publisher_name, PAD.v AS latest_version, PAD.d AS digest "
                "FROM market_package p "
                "JOIN publisher pub ON pub.id = p.publisher_id "
                "LEFT JOIN LATERAL (SELECT v.version AS v, v.digest_sha256 AS d FROM package_version v "
                "WHERE v.package_id = p.id AND v.state IN ('approved', 'superseded') "
                "ORDER BY v.decided_at DESC NULLS LAST, v.submitted_at DESC LIMIT 1) AS PAD ON true "
                f"WHERE p.state = 'approved' {clause} "
                "ORDER BY p.updated_at DESC LIMIT :l",
                params,
            )
        return [_describe_package(row) for row in rows]

    def package(self, *, extension_id: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(
                conn,
                "SELECT p.*, pub.slug, pub.name AS publisher_name, pub.fingerprint, pub.public_key "
                "FROM market_package p JOIN publisher pub ON pub.id = p.publisher_id "
                "WHERE p.extension_id = :e AND p.state = 'approved'",
                {"e": extension_id},
            )
            if row is None:
                raise MarketError(f"package {extension_id!r} is not published", status=404)
            versions = fetch_all(
                conn,
                "SELECT version, digest_sha256, size_bytes, permissions, manifest, state, decided_at "
                "FROM package_version WHERE package_id = :p AND state = 'approved' "
                "ORDER BY decided_at DESC LIMIT :l",
                {"p": row["id"], "l": MAX_PUBLIC_VERSIONS},
            )
        payload = _describe_package(row)
        payload["versions"] = [
            {
                "version": str(item["version"]),
                "digestSha256": str(item["digest_sha256"]),
                "sizeBytes": int(item["size_bytes"]),
                "permissions": item["permissions"],
                "manifest": item["manifest"],
                "decidedAt": None if item["decided_at"] is None else item["decided_at"].isoformat(),
            }
            for item in versions
        ]
        payload["publisherFingerprint"] = None if row["fingerprint"] is None else str(row["fingerprint"])
        return payload

    def _rollback_target(self, *, extension_id: str, current: str) -> dict | None:
        """Newest approved-or-superseded version strictly older than what is installed.

        A rollback needs the digest too: the desktop installer re-verifies the
        archive against the digest it pins, so an offer without one is unusable.
        """

        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT v.version, v.digest_sha256 FROM market_package p "
                "JOIN package_version v ON v.package_id = p.id "
                "WHERE p.extension_id = :e AND p.state = 'approved' "
                # A superseded version was approved once, so it is a legitimate rollback
                # target; rejected and in-review versions never are.
                "AND v.state IN ('approved', 'superseded') "
                "ORDER BY v.version::text DESC",
                {"e": extension_id},
            )
        candidates = [
            {"version": str(row["version"]), "digest": str(row["digest_sha256"])}
            for row in rows
            if compare_versions(str(row["version"]), current) < 0
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda item: compare_versions(item["version"], candidates[0]["version"]))

    def check_updates(self, *, installed: list[dict]) -> dict:
        """`installed` is `[{extensionId, version}]`; only newer approved versions are offered."""

        offered: list[dict] = []
        rollback: list[dict] = []
        for item in installed:
            extension_id = str(item.get("extensionId", "")).strip()
            current = str(item.get("version", "")).strip()
            if not extension_id:
                continue
            with self.db.read() as conn:
                row = fetch_one(
                    conn,
                    "SELECT v.version, v.digest_sha256, v.size_bytes, p.kind, pub.public_key, pub.fingerprint "
                    "FROM market_package p JOIN package_version v ON v.package_id = p.id "
                    "JOIN publisher pub ON pub.id = p.publisher_id "
                    "WHERE p.extension_id = :e AND p.state = 'approved' AND v.state = 'approved' "
                    "ORDER BY v.decided_at DESC LIMIT 1",
                    {"e": extension_id},
                )
            if row is None:
                continue
            latest = str(row["version"])
            comparison = compare_versions(latest, current)
            entry = {
                "extensionId": extension_id,
                "kind": str(row["kind"]),
                "installedVersion": current,
                "availableVersion": latest,
                "digestSha256": str(row["digest_sha256"]),
                "sizeBytes": int(row["size_bytes"]),
                "requiresConfirmation": comparison_kind(latest, current) == "major",
                "publisherFingerprint": None if row["fingerprint"] is None else str(row["fingerprint"]),
            }
            target = self._rollback_target(extension_id=extension_id, current=current)
            if target is not None:
                entry["rollbackTo"] = target["version"]
                entry["rollbackDigestSha256"] = target["digest"]
            if comparison > 0:
                offered.append(entry)
            elif target is not None:
                # Already on the newest version, but an older approved build still exists:
                # offer it as an explicit rollback rather than an upgrade.
                rollback.append(
                    {
                        "extensionId": extension_id,
                        "kind": str(row["kind"]),
                        "installedVersion": current,
                        "rollbackTo": target["version"],
                        "rollbackDigestSha256": target["digest"],
                        "publisherFingerprint": (
                            None if row["fingerprint"] is None else str(row["fingerprint"])
                        ),
                    }
                )
        return {
            "updates": offered,
            "rollback": rollback,
            "policy": "a major version is offered but must be confirmed by an operator on the device",
            "checkedAt": _now(),
        }


def compare_versions(left: str, right: str) -> int:
    """Return 1 when left is newer, -1 when older, 0 when equal (semver-ish)."""

    def parts(value: str) -> tuple[list[int], str]:
        head, _, tail = value.partition("-")
        numbers = []
        for chunk in head.split("."):
            try:
                numbers.append(int(chunk))
            except ValueError:
                numbers.append(0)
        while len(numbers) < 3:
            numbers.append(0)
        return numbers[:3], tail

    left_numbers, left_tail = parts(left)
    right_numbers, right_tail = parts(right)
    if left_numbers != right_numbers:
        return 1 if left_numbers > right_numbers else -1
    if left_tail == right_tail:
        return 0
    if not left_tail:
        return 1
    if not right_tail:
        return -1
    return 1 if left_tail > right_tail else -1


def comparison_kind(left: str, right: str) -> str:
    left_major = left.split(".")[0]
    right_major = right.split(".")[0]
    if left_major != right_major:
        return "major"
    left_minor = left.split(".")[1] if len(left.split(".")) > 1 else "0"
    right_minor = right.split(".")[1] if len(right.split(".")) > 1 else "0"
    return "minor" if left_minor != right_minor else "patch"


def _describe_package(row) -> dict:
    permissions = row.get("permissions")
    return {
        "extensionId": str(row["extension_id"]),
        "kind": str(row["kind"]),
        "name": str(row["name"]),
        "summary": str(row["summary"]),
        "licence": str(row["licence"]),
        "publisher": str(row.get("slug", "")),
        "publisherName": str(row.get("publisher_name", "")),
        "latestVersion": None if row.get("latest_version") is None else str(row["latest_version"]),
        "digestSha256": None if row.get("digest") is None else str(row["digest"]),
        "permissions": [] if not isinstance(permissions, list) else permissions,
        "updatedAt": row["updated_at"].isoformat(),
    }


def _now() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).isoformat()
