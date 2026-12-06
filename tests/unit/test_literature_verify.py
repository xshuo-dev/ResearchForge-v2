"""RC6.2 literature verification: classification rules and field matching (deterministic).

These tests use fake providers so the six outcomes and every field rule are tested exactly and
reproducibly. Real-network behaviour is covered separately in the integration suite.
"""

from __future__ import annotations

from runtime.thesis.literature import Provenance, RecordNotFound, SourceUnavailable, Work
from runtime.thesis.literature_verify import (
    METADATA_CONFLICT,
    NOT_FOUND,
    PARTIALLY_VERIFIED,
    SOURCE_UNAVAILABLE,
    UNVERIFIABLE,
    VERIFIED,
    LiteratureVerifier,
    compare_fields,
    outcome_to_verification_status,
)

ALPHAFOLD = "Highly accurate protein structure prediction with AlphaFold"
DOI = "10.1038/s41586-021-03819-2"


def _work(title=ALPHAFOLD, authors=None, year=2021, doi=DOI, venue="Nature") -> Work:
    return Work(
        title=title, authors=authors or ["J. Author"], year=year, doi=doi, venue=venue
    )


def _provenance(name="crossref") -> Provenance:
    return Provenance(provider=name, query=DOI, url="https://example.invalid", requested_at="now", elapsed_ms=5, status=200)


class FakeProvider:
    def __init__(self, name, work=None, exc=None) -> None:
        self.name = name
        self.work = work
        self.exc = exc

    def fetch_by_doi(self, doi):
        if self.exc is not None:
            raise self.exc
        return self.work, _provenance(self.name)


def _verifier(providers):
    return LiteratureVerifier(providers)


# ------------------------------------------------------------------ outcomes
def test_verified_when_registry_confirms_and_fields_match():
    result = _verifier([FakeProvider("crossref", _work())]).verify(
        doi=DOI, title=ALPHAFOLD, authors=["J. Author"], year=2021, venue="Nature"
    )
    assert result.outcome == VERIFIED
    assert result.matched_fields == ["doi", "title", "authors", "year", "venue"]
    assert result.mismatched_fields == []
    assert outcome_to_verification_status(result.outcome) == "verified"


def test_partially_verified_on_title_mismatch():
    result = _verifier([FakeProvider("crossref", _work())]).verify(
        doi=DOI, title="A completely different unrelated paper title", year=2021
    )
    assert result.outcome == PARTIALLY_VERIFIED
    assert "title" in result.mismatched_fields
    assert outcome_to_verification_status(result.outcome) == "partially_verified"


def test_partially_verified_on_year_mismatch():
    result = _verifier([FakeProvider("crossref", _work())]).verify(
        doi=DOI, title=ALPHAFOLD, year=1999
    )
    assert result.outcome == PARTIALLY_VERIFIED
    assert result.mismatched_fields == ["year"]


def test_partially_verified_on_author_mismatch():
    result = _verifier([FakeProvider("crossref", _work(authors=["J. Author"]))]).verify(
        doi=DOI, title=ALPHAFOLD, authors=["Not The Author"], year=2021
    )
    assert result.outcome == PARTIALLY_VERIFIED
    assert result.mismatched_fields == ["authors"]


def test_not_found_when_registry_has_no_record():
    result = _verifier([FakeProvider("crossref", exc=RecordNotFound("no record"))]).verify(
        doi=DOI, title=ALPHAFOLD
    )
    assert result.outcome == NOT_FOUND
    assert outcome_to_verification_status(result.outcome) == "unverifiable"


def test_source_unavailable_when_registry_cannot_be_reached():
    result = _verifier([FakeProvider("crossref", exc=SourceUnavailable("timeout"))]).verify(
        doi=DOI, title=ALPHAFOLD
    )
    assert result.outcome == SOURCE_UNAVAILABLE


def test_network_failure_is_not_reported_as_not_found():
    """An unreachable registry must never be reported as 'the literature does not exist'."""

    result = _verifier([FakeProvider("crossref", exc=SourceUnavailable("503"))]).verify(
        doi=DOI, title=ALPHAFOLD
    )
    assert result.outcome == SOURCE_UNAVAILABLE
    assert result.outcome != NOT_FOUND


def test_unverifiable_when_no_doi_supplied():
    result = _verifier([FakeProvider("crossref", _work())]).verify(title=ALPHAFOLD)
    assert result.outcome == UNVERIFIABLE
    assert result.provider == ""


def test_doi_only_confirmation_is_verified():
    """Confirming the DOI alone against a registry is a valid VERIFIED: the identifier
    resolves to a real record, which is exactly what 'does this literature exist' asks."""

    result = _verifier([FakeProvider("crossref", _work())]).verify(doi=DOI)
    assert result.outcome == VERIFIED
    assert result.matched_fields == ["doi"]


def test_metadata_conflict_when_registries_resolve_to_different_titles():
    left = _work(title=ALPHAFOLD)
    right = _work(title="An entirely different work under the same DOI")
    result = _verifier([FakeProvider("crossref", left), FakeProvider("openalex", right)]).verify(
        doi=DOI, title=ALPHAFOLD
    )
    assert result.outcome == METADATA_CONFLICT
    assert outcome_to_verification_status(result.outcome) == "contradicted"


def test_author_list_difference_between_registries_is_not_a_conflict():
    """Registries may list different author sets without the work being conflicting."""

    left = _work(authors=["J. Author"])
    right = _work(authors=["J. Author", "K. Second"])
    result = _verifier([FakeProvider("crossref", left), FakeProvider("openalex", right)]).verify(
        doi=DOI, title=ALPHAFOLD
    )
    assert result.outcome != METADATA_CONFLICT


def test_mixed_not_found_and_unavailable_is_unavailable():
    result = _verifier(
        [
            FakeProvider("crossref", exc=RecordNotFound("no record")),
            FakeProvider("openalex", exc=SourceUnavailable("timeout")),
        ]
    ).verify(doi=DOI, title=ALPHAFOLD)
    assert result.outcome == SOURCE_UNAVAILABLE


# ------------------------------------------------------------------ field matching
def test_compare_fields_marks_match_and_mismatch():
    claimed = {"doi": DOI, "title": ALPHAFOLD, "year": 2021}
    registered = {"doi": DOI, "title": ALPHAFOLD, "year": 2020}
    matches, matched, mismatched = compare_fields(claimed, registered)
    assert "title" in matched
    assert "year" in mismatched
    assert all(isinstance(m, dict) or hasattr(m, "describe") for m in matches)


def test_compare_fields_ignores_absent_sides():
    """A field absent on one side is not fabricated into a conflict."""

    claimed = {"title": ALPHAFOLD}
    registered = {"title": ALPHAFOLD, "year": 2021}
    _, matched, mismatched = compare_fields(claimed, registered)
    assert "year" not in matched
    assert "year" not in mismatched


def test_doi_case_and_prefix_normalized():
    claimed = {"doi": "https://doi.org/10.1038/ABC"}
    registered = {"doi": "10.1038/abc"}
    _, matched, mismatched = compare_fields(claimed, registered)
    assert "doi" in matched and "doi" not in mismatched


def test_outcome_mapping_rejects_unknown():
    import pytest
    from runtime.thesis.literature_verify import LiteratureVerificationError

    with pytest.raises(LiteratureVerificationError):
        outcome_to_verification_status("made_up")
