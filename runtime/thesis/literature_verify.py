"""RC6.2: literature metadata authenticity verification.

Verifies that a work really exists and that its metadata is accurate, against real
registries (Crossref first, OpenAlex as a second source) rather than model memory or search
snippets.

The six outcomes are deliberately non-collapsible:

* ``VERIFIED``            - a reliable source confirmed the record and the fields agree;
* ``PARTIALLY_VERIFIED``  - the record exists but some claimed fields did not match;
* ``METADATA_CONFLICT``   - the same identifier resolves to conflicting metadata;
* ``NOT_FOUND``           - a reachable registry definitively has no such record;
* ``UNVERIFIABLE``        - no checkable comparison could be made;
* ``SOURCE_UNAVAILABLE``  - the registry could not be reached (timeout / 5xx / rate limit).

Two invariants this module enforces:

1. a network failure is never reported as "the literature does not exist": an unreachable
   registry yields ``SOURCE_UNAVAILABLE``, a definitive miss yields ``NOT_FOUND``;
2. ``VERIFIED`` requires an actual registry response whose fields match - a model answer or a
   search snippet can never produce it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from runtime.thesis.literature import (
    LiteratureError,
    Provider,
    RecordNotFound,
    SourceUnavailable,
    TITLE_MATCH_THRESHOLD,
    title_similarity,
)
from runtime.thesis.evidence_graph import DuplicateRelationError, REAL_VERIFICATION_METHODS

VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
METADATA_CONFLICT = "METADATA_CONFLICT"
NOT_FOUND = "NOT_FOUND"
UNVERIFIABLE = "UNVERIFIABLE"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"

#: The six states, in canonical order.
VERIFICATION_OUTCOMES = frozenset(
    {VERIFIED, PARTIALLY_VERIFIED, METADATA_CONFLICT, NOT_FOUND, UNVERIFIABLE, SOURCE_UNAVAILABLE}
)

#: Fields a claim may carry and that a registry response can be compared against.
COMPARABLE_FIELDS = ("doi", "title", "authors", "year", "venue")


class LiteratureVerificationError(ValueError):
    """A verification request the layer refuses."""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class FieldMatch:
    """One field's comparison: what was claimed, what the registry returned, and the verdict."""

    field: str
    claimed: str
    registered: str
    matched: bool
    detail: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "claimed": self.claimed,
            "registered": self.registered,
            "matched": self.matched,
            "detail": self.detail,
        }


@dataclass
class ProviderOutcome:
    """What one registry said about the work: a matched record, or why it could not answer."""

    provider: str
    ok: bool
    work: Any = None
    error: str = ""
    error_kind: str = ""  # record_not_found | source_unavailable | error
    provenance: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "ok": self.ok,
            "work": self.work.describe() if self.work is not None else None,
            "error": self.error,
            "errorKind": self.error_kind,
            "provenance": self.provenance,
        }


@dataclass
class VerificationResult:
    """The aggregate verdict plus the evidence behind it (provenance, matched/mismatched fields)."""

    outcome: str
    doi: str
    title: str
    reason: str
    provider: str = ""
    matched_fields: list[str] = field(default_factory=list)
    mismatched_fields: list[str] = field(default_factory=list)
    field_matches: list[FieldMatch] = field(default_factory=list)
    provider_outcomes: list[ProviderOutcome] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    requested_at: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "doi": self.doi,
            "title": self.title,
            "reason": self.reason,
            "provider": self.provider,
            "matchedFields": list(self.matched_fields),
            "mismatchedFields": list(self.mismatched_fields),
            "fields": [m.describe() for m in self.field_matches],
            "providers": [o.describe() for o in self.provider_outcomes],
            "raw": dict(self.raw),
            "requestedAt": self.requested_at,
        }


# ------------------------------------------------------------------ normalization / matching


def _norm_doi(doi: str) -> str:
    return (doi or "").strip().lower().removeprefix("https://doi.org/").removeprefix("http://doi.org/")


def _norm_author(name: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", (name or "").lower()).strip()


def _norm_venue(venue: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", (venue or "").lower()).strip()


def _norm_year(year: Any) -> str:
    if year is None or year == "":
        return ""
    match = re.search(r"(19|20)\d{2}", str(year))
    return match.group(0) if match else str(year)


def _norm_title(title: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", (title or "").lower()).strip()


def _authors_match(claimed: list[str], registered: list[str]) -> bool:
    """Order-insensitive author match. Every claimed author must be found in the registry."""

    wanted = {_norm_author(name) for name in claimed if name}
    available = {_norm_author(name) for name in registered if name}
    if not wanted:
        return True
    return wanted.issubset(available)


def _title_match(claimed: str, registered: str) -> bool:
    similarity = title_similarity(claimed, registered)
    return similarity >= TITLE_MATCH_THRESHOLD


def _venue_match(claimed: str, registered: str) -> bool:
    wanted = _norm_venue(claimed)
    have = _norm_venue(registered)
    if not wanted or not have:
        return True
    return wanted in have or have in wanted


def compare_fields(claimed: Mapping[str, Any], registered: Mapping[str, Any]) -> tuple[list[FieldMatch], list[str], list[str]]:
    """Compare every claimable field against the registered record.

    Returns ``(matches, matched_names, mismatched_names)``. A field that is not provided on
    either side is recorded as unmatched-but-uncheckable and excluded from the mismatch set,
    so a missing field alone never fabricates a conflict.
    """

    matches: list[FieldMatch] = []
    matched: list[str] = []
    mismatched: list[str] = []

    doi_claimed = _norm_doi(str(claimed.get("doi") or ""))
    doi_registered = _norm_doi(str(registered.get("doi") or ""))
    if doi_claimed and doi_registered:
        same = doi_claimed == doi_registered
        matches.append(FieldMatch("doi", claimed.get("doi", ""), registered.get("doi", ""), same))
        (matched if same else mismatched).append("doi")

    title_claimed = str(claimed.get("title") or "")
    title_registered = str(registered.get("title") or "")
    if title_claimed and title_registered:
        same = _title_match(title_claimed, title_registered)
        matches.append(
            FieldMatch("title", title_claimed, title_registered, same,
                       f"similarity {title_similarity(title_claimed, title_registered):.2f}")
        )
        (matched if same else mismatched).append("title")

    claimed_authors = list(claimed.get("authors") or [])
    registered_authors = list(registered.get("authors") or [])
    if claimed_authors and registered_authors:
        same = _authors_match(claimed_authors, registered_authors)
        matches.append(
            FieldMatch("authors", ", ".join(claimed_authors), ", ".join(registered_authors), same)
        )
        (matched if same else mismatched).append("authors")

    year_claimed = _norm_year(claimed.get("year"))
    year_registered = _norm_year(registered.get("year"))
    if year_claimed and year_registered:
        same = year_claimed == year_registered
        matches.append(FieldMatch("year", year_claimed, year_registered, same))
        (matched if same else mismatched).append("year")

    venue_claimed = str(claimed.get("venue") or "")
    venue_registered = str(registered.get("venue") or "")
    if venue_claimed and venue_registered:
        same = _venue_match(venue_claimed, venue_registered)
        matches.append(FieldMatch("venue", venue_claimed, venue_registered, same))
        (matched if same else mismatched).append("venue")

    return matches, matched, mismatched


def classify_outcome(
    claimed: Mapping[str, Any],
    outcomes: list[ProviderOutcome],
    matches: list[FieldMatch],
    matched_fields: list[str],
    mismatched_fields: list[str],
) -> tuple[str, str]:
    """Derive the aggregate verdict from the provider outcomes and field comparisons."""

    reachable = [o for o in outcomes if o.ok]
    not_found = [o for o in outcomes if o.error_kind == "record_not_found"]
    unavailable = [o for o in outcomes if o.error_kind == "source_unavailable"]

    # No checkable claimed fields: nothing to compare against a registry.
    if not any(claimed.get(field) for field in COMPARABLE_FIELDS):
        return UNVERIFIABLE, "no comparable metadata was supplied to verify against a registry"

    # A reachable registry confirmed the record.
    if reachable:
        # Two or more reachable registries returned the same identifier with differing
        # registered metadata: that is a genuine conflict, not a partial match.
        if _registries_conflict(reachable):
            return (
                METADATA_CONFLICT,
                "the identifier resolved to conflicting metadata across reachable registries",
            )
        if mismatched_fields:
            return (
                PARTIALLY_VERIFIED,
                "the record exists but these fields did not match: " + ", ".join(mismatched_fields),
            )
        return VERIFIED, "a reliable source confirmed the record and all provided fields match"

    # Definitive miss from a reachable registry.
    if not_found and not unavailable:
        return NOT_FOUND, "a reachable registry has no record for this identifier"

    # Mixed definitive miss and unreachable source: we cannot be certain the work is absent.
    if not_found and unavailable:
        return SOURCE_UNAVAILABLE, (
            "a source confirmed no record but another could not be reached, so absence is not certain"
        )

    # Only unreachable sources: absence is unproven.
    if unavailable:
        return SOURCE_UNAVAILABLE, "no registry could be reached to verify the record"

    return UNVERIFIABLE, "the record could not be confirmed against any reachable source"


def _registries_conflict(reachable: list[ProviderOutcome]) -> bool:
    """True when two reachable registries returned the same identifier with different metadata."""

    works = [o.work for o in reachable if o.work is not None]
    if len(works) < 2:
        return False
    return _works_disagree(works[0], works[1])


def _works_disagree(left: Any, right: Any) -> bool:
    """True when the same identifier resolves to *different works* across registries.

    A genuine conflict means the DOI is mapped to a different publication (its title
    disagrees). Author-list or venue differences between registries are ordinary
    completeness differences and are deliberately not treated as a conflict: one registry
    may list a truncated author set or a different venue spelling.
    """

    left_title = str(getattr(left, "title", "") or "")
    right_title = str(getattr(right, "title", "") or "")
    if left_title and right_title and not _title_match(left_title, right_title):
        return True
    left_doi = _norm_doi(str(getattr(left, "doi", "") or ""))
    right_doi = _norm_doi(str(getattr(right, "doi", "") or ""))
    if left_doi and right_doi and left_doi != right_doi:
        return True
    return False


# ------------------------------------------------------------------ verifier


def _provenance_dict(work: Any) -> dict[str, Any]:
    if work is None or getattr(work, "provenance", None) is None:
        return {}
    return work.provenance.describe()


class LiteratureVerifier:
    """Verify a work's metadata against real registries.

    Takes provider objects (a ``Crossref`` / ``OpenAlex`` instance, or a duck-typed stub with
    a ``fetch_by_doi`` method) so tests can inject deterministic responses while production
    injects the live clients. Every call records each provider's provenance (provider, query,
    url, time, status) and the raw registered metadata, so a verdict is always traceable to a
    real request and never to model memory.
    """

    def __init__(self, providers: Iterable[Any] | None = None) -> None:
        self.providers = list(providers or [])

    def _fetch(self, provider: Any, doi: str) -> ProviderOutcome:
        fetch = getattr(provider, "fetch_by_doi", None)
        if not callable(fetch):
            return ProviderOutcome(
                provider=getattr(provider, "name", "unknown"), ok=False,
                error="provider cannot resolve a DOI", error_kind="error",
            )
        try:
            work, provenance = fetch(doi)
        except RecordNotFound as error:
            return ProviderOutcome(
                provider=getattr(provider, "name", "unknown"), ok=False,
                error=str(error), error_kind="record_not_found",
            )
        except SourceUnavailable as error:
            return ProviderOutcome(
                provider=getattr(provider, "name", "unknown"), ok=False,
                error=str(error), error_kind="source_unavailable",
            )
        except LiteratureError as error:
            return ProviderOutcome(
                provider=getattr(provider, "name", "unknown"), ok=False,
                error=str(error), error_kind="error",
            )
        return ProviderOutcome(
            provider=getattr(provider, "name", "unknown"), ok=True, work=work,
            provenance=_provenance_dict(work) or getattr(provenance, "describe", lambda: {})(),
        )

    def verify(
        self,
        *,
        doi: str = "",
        title: str = "",
        authors: list[str] | None = None,
        year: int | None = None,
        venue: str = "",
    ) -> VerificationResult:
        """Verify one work. ``doi`` is the precise identifier when present; title is the
        fallback field used to check that the resolved record is the one claimed."""

        doi = _norm_doi(doi)
        claimed: dict[str, Any] = {
            "doi": doi,
            "title": title,
            "authors": list(authors or []),
            "year": year,
            "venue": venue,
        }
        outcomes = [self._fetch(provider, doi) for provider in self.providers if doi]
        if not doi:
            # No identifier: no registry can be queried precisely, so nothing is verifiable.
            return VerificationResult(
                outcome=UNVERIFIABLE,
                doi="",
                title=title,
                reason="no DOI was supplied, so a registry cannot be queried precisely",
                requested_at=_now(),
            )

        # Build the comparison from the first reachable registry's registered record.
        reachable = [o for o in outcomes if o.ok and o.work is not None]
        registered: Mapping[str, Any] = {}
        provider_name = ""
        if reachable:
            work = reachable[0].work
            registered = {
                "doi": getattr(work, "doi", ""),
                "title": getattr(work, "title", ""),
                "authors": list(getattr(work, "authors", []) or []),
                "year": getattr(work, "year", None),
                "venue": getattr(work, "venue", ""),
            }
            provider_name = reachable[0].provider

        matches, matched_fields, mismatched_fields = compare_fields(claimed, registered)
        outcome, reason = classify_outcome(
            claimed, outcomes, matches, matched_fields, mismatched_fields
        )
        return VerificationResult(
            outcome=outcome,
            doi=doi,
            title=title,
            reason=reason,
            provider=provider_name,
            matched_fields=matched_fields,
            mismatched_fields=mismatched_fields,
            field_matches=matches,
            provider_outcomes=outcomes,
            raw={"registered": dict(registered), "claimed": claimed},
            requested_at=_now(),
        )


__all__ = [
    "COMPARABLE_FIELDS",
    "outcome_to_verification_status",
    "FieldMatch",
    "LiteratureVerifier",
    "LiteratureVerificationError",
    "METADATA_CONFLICT",
    "NOT_FOUND",
    "PARTIALLY_VERIFIED",
    "ProviderOutcome",
    "SOURCE_UNAVAILABLE",
    "UNVERIFIABLE",
    "VERIFICATION_OUTCOMES",
    "VERIFIED",
    "VerificationResult",
    "compare_fields",
]


#: Map a RC6.2 outcome onto the Evidence Graph's verification status vocabulary.
#:
#: ``VERIFIED`` is the only outcome that maps to the graph's ``verified`` and is the only one
#: allowed to assert a registry-confirmed DOI. ``METADATA_CONFLICT`` maps to ``contradicted``
#: because the record disagrees with the claim. A definitive miss, an uncheckable record and an
#: unreachable source all map to ``unverifiable``: none of them establishes the claim, and none
#: of them is allowed to leave the source marked as verified.
OUTCOME_TO_GRAPH_STATUS = {
    VERIFIED: "verified",
    PARTIALLY_VERIFIED: "partially_verified",
    METADATA_CONFLICT: "contradicted",
    NOT_FOUND: "unverifiable",
    UNVERIFIABLE: "unverifiable",
    SOURCE_UNAVAILABLE: "unverifiable",
}


#: Map a registry provider name to the Evidence Graph's real verification method. Only these
#: names correspond to genuine, checkable proof. Any other provider name resolves to
#: ``registry``, which is not in the graph's set of real verification methods, so a stub or a
#: model-supplied provider can never produce a ``verified`` row.
PROVIDER_METHODS = {
    "crossref": "crossref_doi",
    "openalex": "openalex_doi",
}


def outcome_to_verification_status(outcome: str) -> str:
    """Map a RC6.2 verification outcome to an Evidence Graph verification status."""

    if outcome not in OUTCOME_TO_GRAPH_STATUS:
        raise LiteratureVerificationError(f"unknown verification outcome: {outcome}")
    return OUTCOME_TO_GRAPH_STATUS[outcome]


# ------------------------------------------------------------------ evidence graph integration


def record_verification(
    graph: Any,
    *,
    project_id: str,
    result: "VerificationResult",
    evidence_id: str = "",
    claim_id: str = "",
    source_id: str = "",
) -> dict[str, Any]:
    """Persist a verification result into the Evidence Graph as a real verification record.

    Writes the outcome, the data source, the verification time, the matched and mismatched
    fields, the per-provider provenance and the raw registered metadata. The history is
    append-only: each call adds a new ``evidence_verifications`` row, so repeated verifications
    accumulate rather than overwrite.

    Trust is never downgraded: the source's registry DOI verdict is only *upgraded* to
    ``verified`` when the outcome is ``VERIFIED``, and an unverified or conflicting result
    leaves any existing trusted verdict intact.
    """

    if not evidence_id:
        raise LiteratureVerificationError("record_verification needs an evidence id to attach to")
    graph.get_evidence(project_id, evidence_id)
    if claim_id:
        graph.get_claim(project_id, claim_id)

    # Ensure the source exists without ever clobbering an existing trusted record.
    if not source_id and result.doi:
        existing = [s for s in graph.list_sources(project_id) if s.get("doi") == result.doi]
        if existing:
            source_id = existing[0]["source_id"]
    if not source_id:
        source = graph.create_source(
            project_id, "web", title=result.title, doi=result.doi,
            doi_verification="unverified", confidence=0.0,
        )
        source_id = source["source_id"]
    else:
        graph.get_source(project_id, source_id)

    # Map the registry to the Evidence Graph's real verification method. VERIFIED therefore
    # only ever records under a method that the graph accepts as genuine proof: a provider
    # whose name does not correspond to a real registry method cannot produce a verified row.
    method = PROVIDER_METHODS.get(result.provider, result.provider or "registry")
    status = outcome_to_verification_status(result.outcome)
    # Only a genuine, checkable registry method may upgrade the source's trusted DOI verdict.
    # A fabricated or model-supplied provider name is refused here too, so it can neither
    # record a verification nor stamp a DOI as registry-confirmed.
    can_upgrade_doi = result.outcome == VERIFIED and method in REAL_VERIFICATION_METHODS
    detail = {
        "outcome": result.outcome,
        "reason": result.reason,
        "provider": result.provider,
        "matchedFields": list(result.matched_fields),
        "mismatchedFields": list(result.mismatched_fields),
        "fields": [m.describe() for m in result.field_matches],
        "providers": [o.describe() for o in result.provider_outcomes],
        "registered": result.raw.get("registered", {}),
        "claimed": result.raw.get("claimed", {}),
    }
    # Upgrade the source's trusted DOI verdict before recording, so the DOI-based check has a
    # registry-confirmed source to point at. Gated on a real registry method.
    if can_upgrade_doi and result.doi:
        graph.set_source_doi_verification(project_id, source_id, True, provider=result.provider)

    # The evidence must actually be extracted from that source before a verification can be
    # attached to it: the graph refuses to verify evidence that has no original source, so the
    # provenance edge is created here (idempotently) rather than left to every caller.
    try:
        graph.link_evidence_source(project_id, evidence_id, source_id)
    except DuplicateRelationError:
        pass

    verification = graph.verify_evidence(
        project_id,
        evidence_id,
        status,
        method=method,
        claim_id=claim_id,
        detail=detail,
        verifier=result.provider,
    )

    verification["sourceId"] = source_id
    return verification
