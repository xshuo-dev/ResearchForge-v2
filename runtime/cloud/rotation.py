"""Master-key rotation for data already in the database (P7-10).

Rotation is only honest if it can be finished: a new key on the ring lets the service
start, but the rows written under the old key are still sealed with it. This module
scans the sealed columns, reports what still needs re-encryption, and performs that
re-encryption inside one transaction per table.

Only columns that actually hold sealed bytes are listed here; a scan that silently
skipped a column would report "rotation complete" over unreadable data.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text as sql_text

from .keys import KeyRing
from .security import SecurityError
from .store import Database

#: Sealed columns, in the order they are re-encrypted (parent data first).
SEALED_COLUMNS = (
    ("byok_key", "user_id", "ciphertext"),
)


@dataclass(frozen=True)
class ScanRow:
    table: str
    key_column: str
    value: str
    key_id: str
    needs_reencryption: bool

    def describe(self) -> dict:
        return {
            "table": self.table,
            "keyColumn": self.key_column,
            "keyId": self.key_id,
            "needsReencryption": self.needs_reencryption,
        }


class RotationService:
    """Report and finish a master-key rotation."""

    def __init__(self, db: Database, keys: KeyRing) -> None:
        self.db = db
        self.keys = keys

    # -- reading ---------------------------------------------------------------
    def _key_id(self, value: str) -> str:
        parts = str(value).split(".")
        if len(parts) >= 4 and parts[0] == "v1":
            return parts[1]
        return "legacy"

    def scan(self) -> list[ScanRow]:
        rows: list[ScanRow] = []
        with self.db.read() as conn:
            for table, key_column, column in SEALED_COLUMNS:
                statement = sql_text(f"SELECT {key_column} AS id, {column} AS sealed FROM {table}")  # noqa: S608 - fixed identifiers
                for record in conn.execute(statement).mappings():
                    sealed = record["sealed"]
                    if not sealed:
                        continue
                    rows.append(
                        ScanRow(
                            table=table,
                            key_column=f"{key_column}:{record['id']}",
                            value=str(sealed),
                            key_id=self._key_id(str(sealed)),
                            needs_reencryption=self.keys.needs_reencryption(str(sealed)),
                        )
                    )
        return rows

    def report(self) -> dict:
        rows = self.scan()
        pending = [row for row in rows if row.needs_reencryption]
        return {
            "ring": self.keys.describe(),
            "sealedRows": len(rows),
            "pendingReencryption": len(pending),
            "byKeyId": {
                key_id: sum(1 for row in rows if row.key_id == key_id)
                for key_id in sorted({row.key_id for row in rows})
            },
            "pending": [row.describe() for row in pending],
            "complete": not pending,
        }

    # -- writing ---------------------------------------------------------------
    def reencrypt(self) -> dict:
        """Decrypt every sealed value with the key that wrote it, re-seal with the current one.

        The ring is snapshotted at entry: a concurrent ``rotate()`` mid-pass must not
        mix sealers from two different keys inside one transaction (that would write
        ciphertext sealed by a key the scan does not know about).
        """

        rewritten = 0
        skipped = 0
        # Snapshot the ring's crypto methods; `rotate()` swaps `self.keys` on
        # another thread/process and a live lookup mid-pass would mix keys.
        ring = self.keys
        with self.db.begin() as conn:
            for table, key_column, column in SEALED_COLUMNS:
                select = sql_text(f"SELECT {key_column} AS id, {column} AS sealed FROM {table} FOR UPDATE")  # noqa: S608 - fixed identifiers
                update = sql_text(f"UPDATE {table} SET {column} = :sealed WHERE {key_column} = :id")  # noqa: S608 - fixed identifiers
                for record in conn.execute(select).mappings():
                    sealed = record["sealed"]
                    if not sealed or not ring.needs_reencryption(str(sealed)):
                        skipped += 1
                        continue
                    try:
                        plaintext = ring.open(str(sealed))
                    except SecurityError:
                        # A row sealed by a key that is no longer retained stays untouched
                        # instead of being replaced by something we could not read.
                        skipped += 1
                        continue
                    conn.execute(update, {"sealed": ring.seal(plaintext), "id": record["id"]})
                    rewritten += 1
        return {"rewritten": rewritten, "untouched": skipped, "report": self.report()}
