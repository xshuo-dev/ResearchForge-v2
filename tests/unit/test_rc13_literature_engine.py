"""RC13 literature engine: search, dedup, quality scoring, reading (unit, real store)."""

from __future__ import annotations

import json

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.literature import Work, SourceUnavailable
from runtime.thesis.literature_reader import deterministic_reading
from runtime.thesis.literature_search import LiteratureSearchEngine, enrich, score_work


def _work(title, doi="", authors=None, year=2021, source="crossref", **kw) -> Work:
    return Work(title=title, doi=doi, authors=authors or ["A. Author"], year=year, source=source, **kw)


class FakeProvider:
    """Minimal provider that returns canned works or raises."""

    name = "fake"
    interval = 0.0

    def __init__(self, name, works=None, exc=None) -> None:
        self.name = name
        self.works = works or []
        self.exc = exc

    def search(self, query, *, limit=10):
        if self.exc is not None:
            raise self.exc
        return list(self.works)[:limit]

    def fetch_by_doi(self, doi):
        if self.exc is not None:
            raise self.exc
        if self.works:
            return self.works[0], None
        raise SourceUnavailable("no record")


def test_score_work_full_metadata():
    w = _work("t", doi="10.1/x", venue="Nature", abstract="abs", source_trust="peer_reviewed", literature_type="journal")
    assert score_work(w) > 0.6


def test_score_work_missing_metadata_is_lower():
    bare = _work("t", doi="")
    full = _work("t", doi="10.1/x", venue="Nature", abstract="abs")
    assert score_work(bare) < score_work(full)


def test_enrich_derives_trust_from_source():
    for source, expected in [("crossref", "peer_reviewed"), ("arxiv", "preprint"), ("openalex", "repository")]:
        w = enrich(_work("t", source=source))
        assert w.source_trust == expected
        assert w.data_source == source
        assert w.quality_score >= 0.0


def test_search_merges_and_dedups_across_providers():
    dup = _work("Same Paper", doi="10.1/same")
    eng = LiteratureSearchEngine([
        FakeProvider("crossref", [dup]),
        FakeProvider("openalex", [_work("Same Paper", doi="10.1/same")]),
    ])
    result = eng.search("same paper")
    assert result.count == 1
    assert result.merged == 1
    assert result.status == "ok"


def test_search_handles_provider_unavailable():
    eng = LiteratureSearchEngine([
        FakeProvider("crossref", exc=SourceUnavailable("down")),
        FakeProvider("openalex", [_work("Good", doi="10.1/good")]),
    ])
    result = eng.search("good")
    assert result.count == 1
    assert any("down" in e for e in result.errors)


def test_search_sorts_by_citation_then_quality():
    weak = _work("Weak", doi="10.1/w", citation_count=1)
    strong = _work("Strong", doi="10.1/s", citation_count=999)
    eng = LiteratureSearchEngine([FakeProvider("crossref", [weak, strong])])
    result = eng.search("x")
    assert result.works[0].title == "Strong"


def test_search_records_history_in_store(scratch):
    store = Store(scratch / "db")
    store.migrate()
    eng = LiteratureSearchEngine(
        [FakeProvider("crossref", [_work("Hit", doi="10.1/hit")])],
        store=store,
        project_id="p1",
    )
    eng.search("hit")
    history = store.list_search_history("p1")
    assert len(history) == 1
    assert history[0]["query"] == "hit"
    assert history[0]["strategy"] == "keyword"
    assert history[0]["result_count"] == 1


def test_search_keywords_expand_terms():
    eng = LiteratureSearchEngine([FakeProvider("crossref", [_work("One", doi="10.1/1")])])
    result = eng.search("one", keywords=["two"])
    # two distinct terms are each searched against the provider (1 work each).
    assert result.per_provider["crossref"] == 2


def test_fetch_by_doi_dedups():
    w = _work("By DOI", doi="10.1/by")
    eng = LiteratureSearchEngine([
        FakeProvider("crossref", [w]),
        FakeProvider("openalex", [w]),
    ])
    works = eng.fetch_by_doi("10.1/by")
    assert len(works) == 1


def test_deterministic_reading_grounds_in_real_text():
    text = "We propose a new method. We evaluate it on a benchmark dataset. Limitation: small sample."
    readings = deterministic_reading(text)
    by_field = {r.field: r for r in readings}
    assert by_field["method"].source == "rule"
    assert "We propose" in by_field["method"].value
    assert by_field["limitations"].confidence > 0
    # a field with no cue match is explicitly ungrounded, confidence zero
    for name in ("research_question", "future_directions"):
        assert by_field[name].confidence == 0.0
        assert "ungrounded" in by_field[name].evidence


def test_reading_never_invents_text():
    text = "Nothing relevant here at all."
    for r in deterministic_reading(text):
        if r.value:
            assert r.value in text or r.value in text.lower()


def test_reading_fields_cover_phase_gate():
    from runtime.thesis.literature_reader import READING_FIELDS

    assert set(READING_FIELDS) == {
        "research_question", "method", "experimental_design", "results", "limitations", "future_directions",
    }
