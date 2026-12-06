"""P4.2: the Semantic Scholar adapter speaks the provider's real wire format.

Every case injects a canned transport so the parsing, the rate limit and the error classes are
proven deterministically. A separate real-network test proves the adapter reaches the live API and
is marked honestly when a rate-limited run cannot reach it, instead of pretending success.
"""

from __future__ import annotations

import json

import pytest

from runtime.thesis.literature import (
    RecordNotFound,
    SourceUnavailable,
    SemanticScholar,
    Work,
)

SEARCH_DOC = {
    "data": [
        {
            "title": "Attention Is All You Need",
            "authors": [{"name": "Ashish Vaswani"}],
            "year": 2017,
            "externalIds": {"DOI": "10.48550/arXiv.1706.03762"},
            "venue": "arXiv",
            "abstract": "We propose the Transformer.",
            "url": "https://arxiv.org/abs/1706.03762",
            "citationCount": 100000,
            "publicationTypes": ["JournalArticle"],
            "s2FieldsOfStudy": [{"value": "Computer Science"}],
        }
    ]
}

DOI_DOC = {
    "title": "Attention is All you Need",
    "authors": [{"name": "Ashish Vaswani"}],
    "year": 2017,
    "externalIds": {"DOI": "10.48550/arXiv.1706.03762"},
    "venue": "arXiv",
    "citationCount": 100000,
}


def _provider(payload, *, status: int = 200):
    calls: list[str] = []

    def transport(url: str, timeout: float):
        calls.append(url)
        return status, {}, json.dumps(payload).encode()

    provider = SemanticScholar(transport=transport, clock=lambda: 0.0)
    provider.calls = calls
    return provider


def test_search_parses_the_graph_response():
    provider = _provider(SEARCH_DOC)
    works = provider.search("attention", limit=5)
    assert len(works) == 1
    work = works[0]
    assert work.title == "Attention Is All You Need"
    assert work.authors == ["Ashish Vaswani"]
    assert work.year == 2017
    assert work.doi == "10.48550/arxiv.1706.03762"
    assert work.venue == "arXiv"
    assert work.source == "semantic_scholar"
    assert work.citation_count == 100000
    assert work.literature_type == "JournalArticle"
    assert work.keywords == ["Computer Science"]
    assert work.source_trust == "peer_reviewed"
    assert work.provenance is not None and work.provenance.provider == "semantic_scholar"


def test_search_requests_the_fields_it_parses():
    provider = _provider(SEARCH_DOC)
    provider.search("attention", limit=5)
    url = provider.calls[0]
    assert url.startswith("https://api.semanticscholar.org/graph/v1/paper/search")
    assert "query=attention" in url
    for field in ("externalIds", "citationCount", "publicationTypes", "s2FieldsOfStudy"):
        assert field in url


def test_search_passes_the_limit_through():
    provider = _provider(SEARCH_DOC)
    provider.search("attention", limit=20)
    assert "limit=20" in provider.calls[0]


def test_search_clamps_the_limit_to_the_provider_maximum():
    provider = _provider(SEARCH_DOC)
    provider.search("attention", limit=5000)
    assert "limit=50" in provider.calls[0]


def test_search_drops_records_without_a_title():
    payload = {"data": [{"title": "", "year": 2020}, SEARCH_DOC["data"][0]]}
    provider = _provider(payload)
    works = provider.search("attention", limit=5)
    assert len(works) == 1 and works[0].title


def test_fetch_by_doi_resolves_a_record():
    provider = _provider(DOI_DOC)
    work, provenance = provider.fetch_by_doi("10.48550/arxiv.1706.03762")
    assert work.title == "Attention is All you Need"
    assert work.doi == "10.48550/arxiv.1706.03762"
    assert provenance.status == 200
    assert "paper/DOI:10.48550" in provider.calls[0]


def test_fetch_by_doi_reports_a_missing_record_distinctly():
    provider = _provider({}, status=404)
    with pytest.raises(RecordNotFound):
        provider.fetch_by_doi("10.1/nothing")


def test_fetch_by_doi_reports_a_rate_limit_as_source_unavailable():
    provider = _provider({}, status=429)
    with pytest.raises(SourceUnavailable):
        provider.fetch_by_doi("10.1/anything")


def test_fetch_by_doi_reports_a_missing_title_as_record_not_found():
    provider = _provider({"externalIds": {"DOI": "10.1/x"}})
    with pytest.raises(RecordNotFound):
        provider.fetch_by_doi("10.1/x")


def _work(title: str, doi: str = "10.48550/arxiv.1706.03762") -> Work:
    return Work(title=title, doi=doi, source="semantic_scholar")


def test_verify_marks_a_matching_title_verified():
    provider = _provider(DOI_DOC)
    work = provider.verify(_work("Attention Is All You Need"))
    assert work.verification == "verified"
    assert "semantic scholar" in work.verification_note


def test_verify_marks_a_different_title_as_mismatch():
    provider = _provider(DOI_DOC)
    work = provider.verify(_work("Some Entirely Different Paper About Other Things"))
    assert work.verification == "mismatch"


def test_verify_without_a_doi_is_unverified_and_makes_no_request():
    provider = _provider(DOI_DOC)
    work = provider.verify(Work(title="No identifier here"))
    assert work.verification == "unverified"
    assert not provider.calls


def test_verify_survives_a_registry_that_has_no_record():
    provider = _provider({}, status=404)
    work = provider.verify(_work("Ghost paper", doi="10.1/ghost"))
    assert work.verification == "unverified"
    assert "no record" in work.verification_note


def test_rate_limit_pushes_the_next_request_out():
    import time

    provider = SemanticScholar(
        transport=lambda url, timeout: (429, {"Retry-After": "1"}, b"{}"), clock=time.monotonic
    )
    with pytest.raises(SourceUnavailable):
        provider.search("a")
    # the Retry-After header moved the next allowed slot out; a request that would
    # otherwise run at once is now delayed by at least the advertised retry window
    wait_started = time.monotonic()
    with pytest.raises(SourceUnavailable):
        provider.search("b")
    assert time.monotonic() - wait_started >= 1.0
    assert provider._next_slot > wait_started


def test_work_carries_the_metadata_through_describe():
    provider = _provider(SEARCH_DOC)
    described = provider.search("attention", limit=5)[0].describe()
    assert described["citationCount"] == 100000
    assert described["literatureType"] == "JournalArticle"
    assert described["keywords"] == ["Computer Science"]
    assert described["sourceTrust"] == "peer_reviewed"
    assert described["dataSource"] == "semantic_scholar"
