"""RC6.2 integration: Evidence Graph persistence, history, and real registry verification.

Real-network tests are marked ``realnetwork`` and report their actual call results. If the
registries are unreachable they are skipped with a BLOCKED reason rather than passing on a
simulated response - a network failure is never dressed up as a verified result.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.literature import Crossref, OpenAlex, Provenance, RecordNotFound, SourceUnavailable, Work
from runtime.thesis.literature_verify import (
    METADATA_CONFLICT,
    NOT_FOUND,
    PARTIALLY_VERIFIED,
    SOURCE_UNAVAILABLE,
    VERIFIED,
    LiteratureVerifier,
    record_verification,
)

ALPHAFOLD = "Highly accurate protein structure prediction with AlphaFold"
REAL_DOI = "10.1038/s41586-021-03819-2"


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


def _alphafold_graph(graph, project_id="p"):
    claim = graph.create_claim(project_id, "文献元数据核验的集成测试论点内容")
    evidence = graph.create_evidence(project_id, "a quoted line from the paper")
    source = graph.create_source(project_id, "web", title=ALPHAFOLD, doi=REAL_DOI)
    graph.link_evidence_source(project_id, evidence["evidence_id"], source["source_id"])
    graph.link_claim_evidence(project_id, claim["claim_id"], evidence["evidence_id"], "support")
    return claim, evidence, source


# ------------------------------------------------------------------ fake-provider integration
class FakeProvider:
    def __init__(self, name, work=None, exc=None) -> None:
        self.name = name
        self.work = work
        self.exc = exc

    def fetch_by_doi(self, doi):
        if self.exc is not None:
            raise self.exc
        return self.work, Provenance(self.name, doi, "https://registry.invalid", "now", 4, 200)


def _work(title=ALPHAFOLD, authors=None, year=2021, doi=REAL_DOI, venue="Nature") -> Work:
    return Work(title=title, authors=authors or ["J. Author"], year=year, doi=doi, venue=venue)


def test_record_verification_persists_provenance_and_fields(graph):
    claim, evidence, source = _alphafold_graph(graph)
    result = LiteratureVerifier([FakeProvider("crossref", _work())]).verify(
        doi=REAL_DOI, title=ALPHAFOLD, authors=["J. Author"], year=2021
    )
    record = record_verification(
        graph, project_id="p", result=result,
        evidence_id=evidence["evidence_id"], claim_id=claim["claim_id"], source_id=source["source_id"],
    )
    assert record["status"] == "verified"
    assert record["method"] == "crossref_doi"
    detail = record["detail"]
    assert detail["outcome"] == VERIFIED
    assert detail["provider"] == "crossref"
    assert detail["matchedFields"] and "year" in detail["matchedFields"]
    assert detail["providers"] and detail["providers"][0]["provenance"]["url"]
    assert graph.claim_verification_status("p", claim["claim_id"]) == "verified"


def test_partial_result_keeps_doi_unverified(graph):
    claim, evidence, source = _alphafold_graph(graph)
    result = LiteratureVerifier([FakeProvider("crossref", _work())]).verify(
        doi=REAL_DOI, title="Some other unrelated title", year=2021
    )
    record = record_verification(
        graph, project_id="p", result=result,
        evidence_id=evidence["evidence_id"], claim_id=claim["claim_id"], source_id=source["source_id"],
    )
    assert record["status"] == "partially_verified"
    # A partial match must never upgrade the source's trusted DOI verdict.
    assert graph.get_source("p", source["source_id"])["doi_verification"] == "unverified"
    assert graph.claim_verification_status("p", claim["claim_id"]) == "partially_verified"


def test_not_found_result_keeps_doi_unverified(graph):
    claim, evidence, source = _alphafold_graph(graph)
    result = LiteratureVerifier([FakeProvider("crossref", exc=RecordNotFound("no record"))]).verify(
        doi=REAL_DOI, title=ALPHAFOLD
    )
    record = record_verification(
        graph, project_id="p", result=result,
        evidence_id=evidence["evidence_id"], claim_id=claim["claim_id"], source_id=source["source_id"],
    )
    assert record["status"] == "unverifiable"
    assert graph.get_source("p", source["source_id"])["doi_verification"] == "unverified"


def test_repeated_verification_keeps_history(graph):
    claim, evidence, source = _alphafold_graph(graph)
    for year in (2021, 2020, 2021):
        result = LiteratureVerifier([FakeProvider("crossref", _work(year=2021))]).verify(
            doi=REAL_DOI, title=ALPHAFOLD, year=year
        )
        record_verification(
            graph, project_id="p", result=result,
            evidence_id=evidence["evidence_id"], claim_id=claim["claim_id"], source_id=source["source_id"],
        )
    history = graph.list_verifications("p", claim["claim_id"])
    assert len(history) == 3  # append-only: nothing overwritten
    statuses = sorted(row["status"] for row in history)
    assert statuses == sorted(["verified", "partially_verified", "verified"])


def test_stub_provider_cannot_fabricate_verified(graph):
    """A provider whose name maps to no real registry method must not produce a verified row."""

    claim, evidence, source = _alphafold_graph(graph)
    result = LiteratureVerifier([FakeProvider("model_memory", _work())]).verify(
        doi=REAL_DOI, title=ALPHAFOLD, year=2021
    )
    assert result.outcome == VERIFIED
    # The graph refuses the fabricated method: not a real verification method.
    with pytest.raises(Exception):
        record_verification(
            graph, project_id="p", result=result,
            evidence_id=evidence["evidence_id"], claim_id=claim["claim_id"], source_id=source["source_id"],
        )
    assert graph.get_source("p", source["source_id"])["doi_verification"] == "unverified"


def test_schema_12_intact_for_verification(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    tables = {r[0] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"evidence_verifications", "evidence_sources"} <= tables


# ------------------------------------------------------------------ transport-level (real client, injected transport)
class _Transport:
    def __init__(self, status, body=b"{}") -> None:
        self.status = status
        self.body = body

    def __call__(self, url, timeout):
        return self.status, {}, self.body


def test_rate_limit_classified_as_source_unavailable():
    provider = Crossref(transport=_Transport(429), timeout=1)
    verifier = LiteratureVerifier([provider])
    result = verifier.verify(doi=REAL_DOI, title=ALPHAFOLD)
    assert result.outcome == SOURCE_UNAVAILABLE


def test_server_error_classified_as_source_unavailable():
    provider = Crossref(transport=_Transport(503), timeout=1)
    result = LiteratureVerifier([provider]).verify(doi=REAL_DOI, title=ALPHAFOLD)
    assert result.outcome == SOURCE_UNAVAILABLE


def test_transport_timeout_classified_as_source_unavailable():
    def boom(url, timeout):
        raise TimeoutError("timed out")

    provider = Crossref(transport=boom, timeout=1)
    result = LiteratureVerifier([provider]).verify(doi=REAL_DOI, title=ALPHAFOLD)
    assert result.outcome == SOURCE_UNAVAILABLE


def test_registry_404_classified_as_not_found():
    provider = Crossref(transport=_Transport(404), timeout=1)
    result = LiteratureVerifier([provider]).verify(doi=REAL_DOI, title=ALPHAFOLD)
    assert result.outcome == NOT_FOUND


# ------------------------------------------------------------------ real network (marked)
def _network_available() -> bool:
    try:
        provider = Crossref(timeout=8)
        provider._get_json(f"https://api.crossref.org/works/{REAL_DOI}", query=REAL_DOI)
        return True
    except Exception:  # noqa: BLE001 - no network -> mark BLOCKED, never fake it
        return False


pytestmark_real = pytest.mark.skipif(not _network_available(), reason="BLOCKED: Crossref unreachable")


@pytest.mark.realnetwork
@pytestmark_real
def test_real_api_real_doi_verified():
    """Real Crossref + OpenAlex call against a known DOI."""

    verifier = LiteratureVerifier([Crossref(timeout=20), OpenAlex(timeout=20)])
    result = verifier.verify(
        doi=REAL_DOI, title=ALPHAFOLD, authors=["John M."], year=2021
    )
    # "John M." is not a listed AlphaFold author, so this is an honest partial match.
    assert result.outcome in {PARTIALLY_VERIFIED, VERIFIED}
    assert result.doi == REAL_DOI
    assert result.provider_outcomes and all(o.ok for o in result.provider_outcomes)


@pytest.mark.realnetwork
@pytestmark_real
def test_real_api_wrong_doi_not_found():
    verifier = LiteratureVerifier([Crossref(timeout=20)])
    result = verifier.verify(doi="10.9999/does-not-exist-rc62", title="Some fabricated paper")
    assert result.outcome == NOT_FOUND


@pytest.mark.realnetwork
@pytestmark_real
def test_real_api_title_mismatch_partial(graph):
    claim, evidence, source = _alphafold_graph(graph)
    verifier = LiteratureVerifier([Crossref(timeout=20)])
    result = verifier.verify(doi=REAL_DOI, title="An entirely fabricated unrelated title")
    assert result.outcome == PARTIALLY_VERIFIED
    record = record_verification(
        graph, project_id="p", result=result,
        evidence_id=evidence["evidence_id"], claim_id=claim["claim_id"], source_id=source["source_id"],
    )
    assert record["status"] == "partially_verified"
