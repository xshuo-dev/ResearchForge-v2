"""Publisher registry (P6-10).

A publisher is an identity with a signing key. Registration is not verification: a new
publisher is `pending`, can submit nothing yet, and becomes `verified` only through an
operator decision (P6-14). Every package version carries a signature over its digest,
checked with the publisher's own public key.
"""

from __future__ import annotations

import re

from ..cloud.security import fingerprint, sign, verify
from ..cloud.store import Database, execute, fetch_all, fetch_one, new_id

SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+){0,2}$")


class PublisherError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class PublisherNotFound(PublisherError):
    def __init__(self, publisher_id: str):
        super().__init__(f"publisher {publisher_id!r} does not exist", status=404)


class PublisherRegistry:
    def __init__(self, db: Database):
        self.db = db

    def register(self, *, slug: str, name: str, contact: str, public_key: str | None = None) -> dict:
        slug = slug.strip().lower()
        if not SLUG_PATTERN.match(slug):
            raise PublisherError("a publisher slug is 1-3 lowercase words, e.g. 'acme-labs'")
        if "@" not in contact:
            raise PublisherError("a publisher needs a contact address an operator can reach")
        if not name.strip():
            raise PublisherError("a publisher needs a display name")
        print_ = None
        if public_key:
            print_ = _validated_fingerprint(public_key)
        with self.db.begin() as conn:
            existing = fetch_one(conn, "SELECT * FROM publisher WHERE slug = :s", {"s": slug})
            if existing is not None:
                return {**_describe(existing), "duplicate": True}
            identifier = new_id()
            execute(
                conn,
                "INSERT INTO publisher (id, slug, name, contact, state, public_key, fingerprint) "
                "VALUES (:i, :s, :n, :c, 'pending', :k, :f)",
                {
                    "i": identifier,
                    "s": slug,
                    "n": name.strip()[:120],
                    "c": contact.strip()[:200],
                    "k": public_key,
                    "f": print_,
                },
            )
            row = fetch_one(conn, "SELECT * FROM publisher WHERE id = :i", {"i": identifier})
        return {**_describe(row), "duplicate": False}

    def get(self, publisher_id: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(conn, "SELECT * FROM publisher WHERE id = :i", {"i": publisher_id})
        if row is None:
            raise PublisherNotFound(publisher_id)
        return _describe(row)

    def by_slug(self, slug: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(conn, "SELECT * FROM publisher WHERE slug = :s", {"s": slug})
        if row is None:
            raise PublisherNotFound(slug)
        return _describe(row)

    def list(self, *, state: str | None = None, limit: int = 100) -> list[dict]:
        with self.db.read() as conn:
            if state:
                rows = fetch_all(
                    conn,
                    "SELECT * FROM publisher WHERE state = :s ORDER BY created_at DESC LIMIT :l",
                    {"s": state, "l": max(1, min(200, limit))},
                )
            else:
                rows = fetch_all(
                    conn,
                    "SELECT * FROM publisher ORDER BY created_at DESC LIMIT :l",
                    {"l": max(1, min(200, limit))},
                )
        return [_describe(row) for row in rows]

    def set_state(self, *, publisher_id: str, state: str, note: str | None = None) -> dict:
        if state not in {"pending", "verified", "suspended"}:
            raise PublisherError(f"unknown publisher state {state!r}")
        with self.db.begin() as conn:
            row = fetch_one(conn, "SELECT * FROM publisher WHERE id = :i", {"i": publisher_id})
            if row is None:
                raise PublisherNotFound(publisher_id)
            current = str(row["state"])
            if current == "suspended" and state == "verified":
                # Reinstating a suspended publisher is a deliberate operator act; make
                # the caller say so rather than letting a retry flip it back.
                if not note:
                    raise PublisherError("reinstating a suspended publisher needs a written reason", status=409)
            execute(
                conn,
                "UPDATE publisher SET state = :s, verified_at = CASE WHEN :s = 'verified' THEN now() "
                "ELSE verified_at END WHERE id = :i",
                {"i": publisher_id, "s": state},
            )
            fresh = fetch_one(conn, "SELECT * FROM publisher WHERE id = :i", {"i": publisher_id})
        return _describe(fresh)

    def require_can_publish(self, *, publisher_id: str) -> dict:
        record = self.get(publisher_id)
        if record["state"] == "pending":
            raise PublisherError("this publisher has not been verified yet", status=403)
        if record["state"] == "suspended":
            raise PublisherError("this publisher is suspended", status=403)
        if not record["hasKey"]:
            raise PublisherError("a verified publisher must register a signing key", status=409)
        return record

    # -- signatures ------------------------------------------------------
    @staticmethod
    def signature_for(*, private_key: str, digest_sha256: str) -> str:
        return sign(private_key, digest_sha256.encode("ascii"))

    @staticmethod
    def verify_signature(*, public_key: str, digest_sha256: str, signature: str) -> bool:
        return verify(public_key, digest_sha256.encode("ascii"), signature)


def _validated_fingerprint(public_key: str) -> str:
    """Reject a key that is not the base64 of a 32-byte Ed25519 public key.

    Fingerprinting arbitrary text raises binascii.Error deep inside the crypto
    helpers, which surfaces as a 500 from the publish endpoint. Validate at the
    boundary so the caller gets a 400 that says what is wrong.
    """

    import base64
    import binascii

    try:
        raw = base64.b64decode(public_key, validate=True)
    except (binascii.Error, ValueError):
        raise PublisherError("the signing key must be base64 of a 32-byte Ed25519 key") from None
    if len(raw) != 32:
        raise PublisherError("the signing key must be base64 of a 32-byte Ed25519 key")
    return fingerprint(public_key)


def _describe(row) -> dict:
    return {
        "publisherId": str(row["id"]),
        "slug": str(row["slug"]),
        "name": str(row["name"]),
        "contact": str(row["contact"]),
        "state": str(row["state"]),
        "fingerprint": None if row["fingerprint"] is None else str(row["fingerprint"]),
        "hasKey": row["public_key"] is not None,
        "createdAt": row["created_at"].isoformat(),
        "verifiedAt": None if row["verified_at"] is None else row["verified_at"].isoformat(),
    }
