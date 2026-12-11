"""RC6.1 Evidence Graph integration: migration, legacy compat, verification rules, concurrency."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.evidence_graph import (
    EvidenceGraphService,
    VerificationError,
    backfill_legacy_evidence,
)


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def graph(store: Store) -> EvidenceGraphService:
    return EvidenceGraphService(store)


def _seed_legacy_claim(store: Store, project_id="proj1"):
    store.save_thesis_document(
        project_id, "claim", "clm_legacy_1",
        {
            "claimId": "clm_legacy_1",
            "text": "迁移前的旧版论点文本",
            "kind": "statement",
            "simulated": False,
            "sources": [
                {"sourceId": "src_leg_1", "kind": "pdf", "locator": "p.3",
                 "title": "Legacy Paper", "page": 3, "quote": "legacy quote text"}
            ],
        },
    )


# ------------------------------------------------------------------ migration
def test_schema_12_applied_with_evidence_tables(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    assert SCHEMA_VERSION >= 12
    tables = {
        row[0]
        for row in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    for expected in (
        "evidence_claims", "evidence_sources", "evidence_segments",
        "evidence_locators", "evidence_citations", "evidence_verifications",
        "evidence_claim_evidence", "evidence_evidence_source",
        "evidence_evidence_locator", "legacy_evidence_claims",
    ):
        assert expected in tables, expected
    assert store.integrity() == ["ok"]


def test_existing_rc51_cost_guard_tables_preserved(store: Store):
    tables = {
        row[0]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    for expected in ("llm_call_log", "budget_ledger", "budget_state"):
        assert expected in tables, expected


def test_migration_is_idempotent_and_repeatable(store: Store, graph):
    before = store.schema_version
    graph.create_claim("p1", "重复迁移不应产生副作用的论点")
    for _ in range(3):
        assert store.migrate() == before
    claims = graph.list_claims("p1")
    assert len(claims) == 1


def test_migration_rollback_then_forward(store: Store):
    assert store.migrate(to=11) == 11
    tables = {
        row[0]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "evidence_claims" not in tables
    assert store.migrate() == SCHEMA_VERSION
    tables = {
        row[0]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "evidence_claims" in tables


def test_migration_failure_rolls_back(scratch: Path):
    """A failing v12 statement must leave the database at v11, not half-migrated."""
    import runtime.sidecar.store as store_mod

    broken = dict(store_mod.MIGRATIONS)
    broken[12] = {"up": ["CREATE TABLE evidence_claims_broken (id INTEGER)", "NOT VALID SQL"],
                  "down": broken[12]["down"]}
    original = store_mod.MIGRATIONS
    store_mod.MIGRATIONS = broken
    db_path = scratch / "db_fail.db"
    try:
        # The Store constructor runs migrate(); the broken v12 must raise, and its
        # transaction must roll back, leaving the schema records at v11.
        with pytest.raises(Exception):
            Store(db_path)
    finally:
        store_mod.MIGRATIONS = original
    # Read the raw file (not via Store, which would auto-migrate): the failed step must
    # not have advanced schema_migrations past v11.
    raw = sqlite3.connect(str(db_path))
    try:
        max_version = raw.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        assert max_version == 11
        has_broken = raw.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='evidence_claims_broken'"
        ).fetchone()
        assert has_broken is None
    finally:
        raw.close()
    # Re-open with the real migrations: the DB recovers and reaches the latest schema.
    store = Store(db_path)
    try:
        assert store.migrate() == SCHEMA_VERSION
        assert store.schema_version == SCHEMA_VERSION
    finally:
        store.close()


# ------------------------------------------------------------------ legacy compatibility
def test_legacy_ledger_backfilled_not_dropped(store: Store, graph):
    _seed_legacy_claim(store)
    store.close()
    reopened = Store(store.path.parent)
    try:
        # Opening the store runs the (idempotent) v12 backfill, so the legacy row is folded
        # into the graph and the original is retained and marked.
        claims = EvidenceGraphService(reopened).list_claims("proj1")
        assert any(c["claim_id"] == "clm_legacy_1" for c in claims)
        assert any(
            r["evidence_id"].startswith("evd_legacy_")
            for r in EvidenceGraphService(reopened).list_evidence("proj1")
        )
        legacy = reopened.conn.execute("SELECT doc_id, mapped FROM legacy_evidence_claims").fetchall()
        assert any(r["doc_id"] == "clm_legacy_1" and r["mapped"] for r in legacy)
    finally:
        reopened.close()


def test_legacy_backfill_is_idempotent(store: Store):
    _seed_legacy_claim(store)
    first = backfill_legacy_evidence(store)
    second = backfill_legacy_evidence(store)
    assert first["claims"] >= 1
    assert second["claims"] == 0
    assert len(store.conn.execute("SELECT 1 FROM evidence_claims").fetchall()) == 1


def test_legacy_claim_stays_unverified(store: Store):
    _seed_legacy_claim(store)
    backfill_legacy_evidence(store)
    graph = EvidenceGraphService(store)
    claim = graph.get_claim("proj1", "clm_legacy_1")
    assert claim["created_by"] == "legacy:migration"
    assert graph.claim_verification_status("proj1", "clm_legacy_1") == "unverified"


def test_old_evidence_ledger_callers_still_work(store: Store):
    """The pre-RC6.1 EvidenceLedger path (JSON documents) keeps working untouched."""
    from runtime.thesis.evidence import Claim, EvidenceLedger, Source

    ledger = EvidenceLedger()
    ledger.add(
        Claim(
            claim_id="clm_old", text="旧调用方仍然兼容可用",
            sources=[Source(source_id="s1", kind="pdf", locator="p.1", page=1)],
        )
    )
    for claim in ledger.to_record():
        store.save_thesis_document("proj1", "claim", claim["claimId"], claim)
    rows = store.list_thesis_documents("proj1", "claim")
    assert len(rows) == 1
    assert rows[0]["body"]["claimId"] == "clm_old"
    # The same caller still round-trips through the old ledger reader.
    reloaded = EvidenceLedger.from_record([rows[0]["body"]])
    assert list(reloaded.claims) == ["clm_old"]


# ------------------------------------------------------------------ verification rules
def _graph_with_chain(graph, quote="the verifiable quote text"):
    claim = graph.create_claim("p1", "需要验证规则约束的论点")
    source = graph.create_source("p1", "pdf", title="Paper", doi="10.1/x")
    evidence = graph.create_evidence("p1", quote)
    locator = graph.create_locator("p1", source["source_id"], "page", page=20)
    graph.link_evidence_source("p1", evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator("p1", evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "support")
    return claim, source, evidence


def test_self_declared_cannot_be_verified(graph):
    claim, source, evidence = _graph_with_chain(graph)
    with pytest.raises(VerificationError):
        graph.verify_evidence("p1", evidence["evidence_id"], "verified", "self_declared",
                              claim_id=claim["claim_id"], verifier="model")


def test_unverified_state_is_allowed(graph):
    claim, source, evidence = _graph_with_chain(graph)
    result = graph.verify_evidence("p1", evidence["evidence_id"], "unverified", "self_declared",
                                   claim_id=claim["claim_id"])
    assert result["status"] == "unverified"
    assert graph.claim_verification_status("p1", claim["claim_id"]) == "unverified"


def test_no_source_cannot_be_verified(graph):
    claim = graph.create_claim("p1", "没有来源的证据论点")
    evidence = graph.create_evidence("p1", "quote with no source")
    graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "support")
    with pytest.raises(VerificationError):
        graph.verify_evidence("p1", evidence["evidence_id"], "verified", "manual_review",
                              claim_id=claim["claim_id"], verifier="Dr. X")


def test_missing_locator_cannot_be_verified(graph):
    claim = graph.create_claim("p1", "缺少定位信息的证据论点")
    source = graph.create_source("p1", "pdf", title="Paper")
    evidence = graph.create_evidence("p1", "quote but no locator")
    graph.link_evidence_source("p1", evidence["evidence_id"], source["source_id"])
    graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "support")
    with pytest.raises(VerificationError):
        graph.verify_evidence("p1", evidence["evidence_id"], "verified", "manual_review",
                              claim_id=claim["claim_id"], verifier="Dr. X")


def test_unverified_doi_cannot_verify_source(graph):
    claim, source, evidence = _graph_with_chain(graph)
    # doi_verification defaults to unverified
    with pytest.raises(VerificationError):
        graph.verify_evidence("p1", evidence["evidence_id"], "verified", "crossref_doi",
                              claim_id=claim["claim_id"])


def test_verified_doi_enables_source_verification(graph):
    claim = graph.create_claim("p1", "DOI 已核验的论点")
    source = graph.create_source("p1", "pdf", title="Paper", doi="10.1/y",
                                 doi_verification="verified", doi_source="crossref")
    evidence = graph.create_evidence("p1", "verifiable quote text")
    locator = graph.create_locator("p1", source["source_id"], "page", page=5)
    graph.link_evidence_source("p1", evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator("p1", evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "support")
    result = graph.verify_evidence("p1", evidence["evidence_id"], "verified", "crossref_doi",
                                   claim_id=claim["claim_id"])
    assert result["status"] == "verified"
    assert graph.claim_verification_status("p1", claim["claim_id"]) == "verified"


def test_quote_present_requires_actual_match(graph):
    claim, source, evidence = _graph_with_chain(graph, quote="the real quote text")
    with pytest.raises(VerificationError):
        graph.verify_evidence("p1", evidence["evidence_id"], "verified", "quote_present",
                              claim_id=claim["claim_id"], page_text="some unrelated page content")
    result = graph.verify_evidence("p1", evidence["evidence_id"], "verified", "quote_present",
                                   claim_id=claim["claim_id"], page_text="contains the real quote text")
    assert result["status"] == "verified"


def test_manual_review_requires_named_reviewer(graph):
    claim, source, evidence = _graph_with_chain(graph)
    with pytest.raises(VerificationError):
        graph.verify_evidence("p1", evidence["evidence_id"], "verified", "manual_review",
                              claim_id=claim["claim_id"])
    result = graph.verify_evidence("p1", evidence["evidence_id"], "verified", "manual_review",
                                   claim_id=claim["claim_id"], verifier="Dr. Reviewer")
    assert result["status"] == "verified"


def test_contradicted_and_unverifiable_states(graph):
    claim, source, evidence = _graph_with_chain(graph)
    graph.verify_evidence("p1", evidence["evidence_id"], "contradicted", "manual_review",
                          claim_id=claim["claim_id"], verifier="Dr. A")
    assert graph.claim_verification_status("p1", claim["claim_id"]) == "contradicted"
    claim2 = graph.create_claim("p1", "无法验证的论点内容")
    ev2 = graph.create_evidence("p1", "another quote")
    graph.link_claim_evidence("p1", claim2["claim_id"], ev2["evidence_id"], "uncertain")
    graph.verify_evidence("p1", ev2["evidence_id"], "unverifiable", "self_declared",
                          claim_id=claim2["claim_id"])
    assert graph.claim_verification_status("p1", claim2["claim_id"]) == "unverifiable"


def test_unknown_verification_status_refused(graph):
    claim, source, evidence = _graph_with_chain(graph)
    from runtime.thesis.evidence_graph import EvidenceGraphError
    with pytest.raises(EvidenceGraphError):
        graph.verify_evidence("p1", evidence["evidence_id"], "notastate", "manual_review",
                              claim_id=claim["claim_id"])


# ------------------------------------------------------------------ full traceability
def test_full_claim_to_source_trace(graph):
    claim = graph.create_claim("p1", "完整溯源到原始文献的论点")
    source = graph.create_source("p1", "pdf", title="Original Paper", doi="10.1/z",
                                 doi_verification="verified", doi_source="crossref")
    evidence = graph.create_evidence("p1", "traceable quote")
    locator = graph.create_locator("p1", source["source_id"], "page", page=9)
    graph.link_evidence_source("p1", evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator("p1", evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence("p1", claim["claim_id"], evidence["evidence_id"], "support")
    graph.create_citation("p1", claim["claim_id"], source["source_id"])
    graph.verify_evidence("p1", evidence["evidence_id"], "verified", "crossref_doi",
                          claim_id=claim["claim_id"])
    trace = graph.trace_claim_to_source("p1", claim["claim_id"])
    assert trace["hasEvidence"] and trace["hasSource"] and trace["hasLocator"]
    assert trace["fullyTraced"] is True
    assert trace["chains"][0]["doi"] == "10.1/z"
    assert trace["chains"][0]["locators"][0]["page"] == 9


def test_untraced_claim_reports_incomplete(graph):
    claim = graph.create_claim("p1", "无法完整溯源的论点内容")
    trace = graph.trace_claim_to_source("p1", claim["claim_id"])
    assert trace["fullyTraced"] is False
    assert trace["hasEvidence"] is False
    assert trace["status"] == "unverified"


def test_get_source_evidence(graph):
    claim, source, evidence = _graph_with_chain(graph)
    rows = graph.get_source_evidence("p1", source["source_id"])
    assert len(rows) == 1
    assert rows[0]["evidence_id"] == evidence["evidence_id"]


# ------------------------------------------------------------------ concurrency
def test_concurrent_writes_keep_graph_consistent(store: Store):
    graph = EvidenceGraphService(store)
    errors = []

    def worker(index):
        try:
            claim = graph.create_claim(f"p{index}", "并发写入一致性测试论点内容")
            for _ in range(10):
                ev = graph.create_evidence(f"p{index}", f"quote number {index} at {_}")
                src = graph.create_source(f"p{index}", "pdf", title=f"P{index}-{_}")
                loc = graph.create_locator(f"p{index}", src["source_id"], "page", page=index + 1)
                graph.link_evidence_source(f"p{index}", ev["evidence_id"], src["source_id"])
                graph.link_evidence_locator(f"p{index}", ev["evidence_id"], loc["locator_id"])
                graph.link_claim_evidence(f"p{index}", claim["claim_id"], ev["evidence_id"], "support")
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    for index in range(6):
        rows = graph.list_evidence(f"p{index}")
        assert len(rows) == 10
        claim_id = graph.list_claims(f"p{index}")[0]["claim_id"]
        edges = graph.get_claim_graph(f"p{index}", claim_id)["evidence"]
        assert len(edges) == 10
    assert store.integrity() == ["ok"]
