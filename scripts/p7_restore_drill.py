"""P7-20: restore a backup into a *separate* PostgreSQL instance and compare it.

P7-11 proved a backup can be read back into a fresh database on the same server. That is
weaker than a disaster recovery drill: the same server shares a data directory, and the
whole point of a backup is that it survives losing that directory. This script runs two
independent PostgreSQL instances with separate data directories, writes data into the
first, backs it up, restores into the second, and compares table counts and a content
checksum.
"""

from __future__ import annotations

import base64
import json
import shutil
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runtime.cloud import backup, db, pg, security  # noqa: E402
from runtime.cloud.auth import AuthService  # noqa: E402
from runtime.cloud.settings import Settings, generate_master_key  # noqa: E402
from runtime.cloud.store import Database  # noqa: E402
from sqlalchemy import text  # noqa: E402

MASTER = base64.b64decode(generate_master_key())
# Bookkeeping, not user data: each instance writes its own applied_at stamps when the
# migrations run, so a restore can never reproduce them and excluding it is not leniency.
BOOKKEEPING = ("schema_migrations",)
WORK = ROOT / "evidence" / "p7_restore_drill"


def table_counts(url: str) -> dict[str, int]:
    database = Database(url, pool_size=1, max_overflow=1)
    try:
        with database.read() as connection:
            counts = {}
            for table in backup.TABLES:
                counts[table] = int(connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())
            return counts
    finally:
        database.close()


def table_digest(url: str) -> dict[str, str]:
    import hashlib

    database = Database(url, pool_size=1, max_overflow=1)
    try:
        digests = {}
        with database.read() as connection:
            for table in backup.TABLES:
                if table in BOOKKEEPING:
                    continue
                digest = hashlib.sha256()
                rows = connection.execute(text(f"SELECT * FROM {table} ORDER BY 1")).fetchall()
                for row in rows:
                    digest.update(repr(tuple(str(value) for value in row)).encode("utf-8"))
                digests[table] = digest.hexdigest()
        return digests
    finally:
        database.close()


def content_digest(url: str) -> str:
    """A checksum over the exported rows, independent of physical page layout."""

    database = Database(url, pool_size=1, max_overflow=1)
    try:
        import hashlib

        digest = hashlib.sha256()
        with database.read() as connection:
            for table in backup.TABLES:
                if table in BOOKKEEPING:
                    continue
                rows = connection.execute(text(f"SELECT * FROM {table} ORDER BY 1")).fetchall()
                digest.update(table.encode("utf-8"))
                for row in rows:
                    digest.update(repr(tuple(str(value) for value in row)).encode("utf-8"))
        return digest.hexdigest()
    finally:
        database.close()


def prepare(root: Path) -> str:
    pg.ensure_postgres(root)
    url = pg.sqlalchemy_url(root)
    db.migrate(url)
    return url


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "source").mkdir(parents=True)
    (WORK / "target").mkdir(parents=True)
    report: dict = {"ok": True, "numbers": {}, "notes": []}
    notes = report["notes"]
    try:
        source_url = prepare(WORK / "source")
        target_url = prepare(WORK / "target")
        notes.append("two independent PostgreSQL instances with separate data directories")

        # put real content in the source: an account, a workspace, a credit grant and usage
        database = Database(source_url, pool_size=1, max_overflow=1)
        try:
            auth = AuthService(database, Settings(database_url=source_url, master_key=MASTER))
            auth.register("drill@example.com", "correct horse battery")
            with database.read() as connection:
                account = {
                    "userId": str(connection.execute(text("SELECT id FROM app_user WHERE email = :e"), {"e": "drill@example.com"}).scalar_one()),
                    "workspaceId": str(
                        connection.execute(
                            text(
                                "SELECT workspace_id FROM membership WHERE user_id = "
                                "(SELECT id FROM app_user WHERE email = :e)"
                            ),
                            {"e": "drill@example.com"},
                        ).scalar_one()
                    ),
                }
            from runtime.billing.ledger import CreditLedger
            from runtime.billing.pricing import PricingRegistry
            from runtime.billing.usage import UsageAccounting

            ledger = CreditLedger(database)
            ledger.grant(
                workspace_id=account["workspaceId"],
                credits=5000,
                reason="restore drill",
                idempotency_key="drill:grant",
            )
            usage = UsageAccounting(database, pricing=PricingRegistry(database), ledger=ledger)
            usage.reserve(workspace_id=account["workspaceId"], request_id="req-drill", model="deepseek-flash")
            usage.settle(request_id="req-drill", prompt_tokens=1200, completion_tokens=300)
        finally:
            database.close()

        before = table_counts(source_url)
        source_digest = content_digest(source_url)
        receipt = backup.dump(source_url, WORK / "backup.rfbak", master_key=MASTER)
        report["numbers"]["sourceRows"] = sum(before.values())
        report["numbers"]["backupBytes"] = receipt["bytes"]

        restored = backup.restore(target_url, WORK / "backup.rfbak", master_key=MASTER)
        after = table_counts(target_url)
        target_digest = content_digest(target_url)
        report["numbers"]["targetRows"] = sum(after.values())
        report["numbers"]["tables"] = len(after)
        report["numbers"]["restoredTables"] = len(restored["tables"])
        report["counts"] = after
        report["bookkeepingExcludedFromChecksum"] = list(BOOKKEEPING)
        report["checksum"] = {"source": source_digest[:16], "target": target_digest[:16]}

        if before != after:
            report["ok"] = False
            report["mismatch"] = {name: [before.get(name), after.get(name)] for name in before if before[name] != after.get(name)}
        if source_digest != target_digest:
            source_tables = table_digest(source_url)
            target_tables = table_digest(target_url)
            differing = [
                name for name in source_tables if name not in BOOKKEEPING and source_tables[name] != target_tables.get(name)
            ]
            report["differingTables"] = differing
            if differing:
                report["ok"] = False
                report["notes"].append("content checksums differ in: " + ", ".join(differing))
        report["numbers"]["sourceDigest"] = source_digest
        report["numbers"]["targetDigest"] = target_digest

        # prove the restored instance is usable, not just populated
        database = Database(target_url, pool_size=1, max_overflow=1)
        try:
            auth = AuthService(database, Settings(database_url=target_url, master_key=MASTER))
            session, _payload = auth.login("drill@example.com", "correct horse battery")
            report["numbers"]["loginOnTarget"] = bool(getattr(session, "token", ""))
        finally:
            database.close()
    except Exception as error:  # noqa: BLE001 - a drill that fails must say why
        report["ok"] = False
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        pg.cleanup()

    target = ROOT / "evidence" / "p7_restore_drill.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "numbers": report["numbers"], "error": report.get("error")}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
