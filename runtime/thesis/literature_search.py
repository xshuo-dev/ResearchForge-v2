"""RC13: Literature search engine - multi-provider retrieval, dedup, quality scoring.

This sits above the provider adapters in :mod:`runtime.thesis.literature`. A search runs
the same query against one or more providers, merges the results with :func:`dedup`, scores
each work on metadata completeness and source trust, and - when a store is attached -
records the search in the project's search history so a retrieval is reproducible rather
than a throwaway request.

Two rules from the phase gate:

* **relevance is not authenticity.** A hit from a search is a candidate record; it is
  never reported as a verified source. Verification is a separate fact established by
  :class:`runtime.thesis.literature_verify.LiteratureVerifier`.
* **no fabricated metadata.** Quality scores are computed from the fields the provider
  actually returned; missing fields lower the score, they are never invented.
"""

from __future__ import annotations
import logging
import sys

import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Callable

from runtime.thesis.literature import (
    LiteratureError,
    Provider,
    Work,
    dedup,
)



_log = logging.getLogger(__name__)
class LiteratureSearchError(RuntimeError):
    """A search could not complete because no provider could answer."""


#: source-trust levels, best to least trustworthy. A peer-reviewed venue ranks above a
#: preprint server; "unknown" means the provider did not tell us and the work is not
#: privileged on trust.
SOURCE_TRUST_ORDER = {"peer_reviewed": 3.0, "repository": 2.0, "preprint": 1.0, "unknown": 0.0}

#: literature type affects the completeness weight slightly: a full journal article carries
#: more expected metadata than a short note or a preprint.
LITERATURE_TYPE_WEIGHT = {
    "journal": 1.0,
    "review": 1.0,
    "conference": 0.9,
    "preprint": 0.8,
    "book": 0.9,
    "thesis": 0.8,
}


@dataclass
class SearchResult:
    """The outcome of one search run."""

    query: str
    strategy: str
    works: list[Work]
    per_provider: dict[str, int]
    merged: int
    elapsed_ms: int
    status: str = "ok"
    errors: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.works)

    def describe(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "strategy": self.strategy,
            "count": len(self.works),
            "perProvider": self.per_provider,
            "merged": self.merged,
            "elapsedMs": self.elapsed_ms,
            "status": self.status,
            "errors": list(self.errors),
            "works": [work.describe() for work in self.works],
        }


def score_work(work: Work) -> float:
    """Compute a 0.0-1.0 quality score from the fields the provider actually returned.

    The score is a **descriptive** measure of metadata completeness and source trust. It is
    not a verification verdict and never upgrades ``work.verification``.
    """

    score = 0.0
    if work.title:
        score += 0.25
    if work.authors:
        score += 0.2
    if work.year:
        score += 0.1
    if work.doi:
        score += 0.2
    if work.venue:
        score += 0.05
    if work.abstract:
        score += 0.1
    # source trust scales the remainder; an unknown source is not penalized for fields it
    # did not return beyond the missing-field cost already counted above.
    trust = SOURCE_TRUST_ORDER.get(work.source_trust, 0.0)
    type_weight = LITERATURE_TYPE_WEIGHT.get((work.literature_type or "").split(";")[0].strip(), 0.8)
    return round(min(1.0, score * (0.7 + 0.3 * (trust / 3.0)) * type_weight), 3)


def _classify_trust(source: str, literature_type: str, venue: str) -> str:
    """Infer a source-trust level from the provider name and the record's own signals."""

    if source == "semantic_scholar":
        return "peer_reviewed" if literature_type else "unknown"
    if source == "crossref":
        return "peer_reviewed"
    if source == "openalex":
        return "repository"
    if source == "arxiv":
        return "preprint"
    return "unknown"


def enrich(work: Work) -> Work:
    """Fill descriptive metadata and derive a trust level from what the provider returned.

    ``source_trust`` and ``literature_type`` are inferred only from real provider signals;
    nothing is invented. ``verification`` is left exactly as the provider set it.
    """

    if not work.source_trust or work.source_trust == "unknown":
        work.source_trust = _classify_trust(work.source, work.literature_type, work.venue)
    if not work.data_source:
        work.data_source = work.source
    work.quality_score = score_work(work)
    return work


class LiteratureSearchEngine:
    """Runs searches across a set of provider adapters and merges the results."""

    def __init__(
        self,
        providers: Iterable[Provider],
        *,
        store: Any | None = None,
        project_id: str = "",
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.providers = list(providers)
        self.store = store
        self.project_id = project_id
        self._clock = clock

    def available_providers(self) -> list[str]:
        return [provider.name for provider in self.providers]

    def search(
        self,
        query: str,
        *,
        providers: list[str] | None = None,
        limit: int = 10,
        strategy: str = "keyword",
        keywords: list[str] | None = None,
        project_id: str = "",
    ) -> SearchResult:
        """Run ``query`` against the selected providers and merge the results.

        ``providers`` selects a subset by name; an empty/None selection uses every provider.
        ``keywords`` optionally expands the query into additional per-term searches whose
        results are unioned, so a multi-term query does not collapse to one provider call.
        """

        started = self._clock()
        selected = self._select(providers)
        errors: list[str] = []
        collected: list[Work] = []
        per_provider: dict[str, int] = {}

        terms = [query]
        for extra in keywords or []:
            if extra and extra != query:
                terms.append(extra)

        for provider in selected:
            for term in terms:
                try:
                    works = provider.search(term, limit=limit)
                except LiteratureError as error:
                    errors.append(f"{provider.name}: {error}")
                    continue
                per_provider[provider.name] = per_provider.get(provider.name, 0) + len(works)
                collected.extend(works)

        deduped = dedup(collected)
        unique = [enrich(work) for work in deduped["unique"]]
        unique.sort(key=lambda work: (-work.citation_count, -work.quality_score, work.title))
        status = "ok" if per_provider else "failed"
        result = SearchResult(
            query=query,
            strategy=strategy,
            works=unique,
            per_provider=per_provider,
            merged=deduped["merged"],
            elapsed_ms=int((self._clock() - started) * 1000),
            status=status,
            errors=errors,
        )
        self._record_history(result, limit=limit, project_id=project_id or self.project_id)
        return result

    def fetch_by_doi(self, doi: str, *, providers: list[str] | None = None) -> list[Work]:
        """Fetch one work by DOI from every selected provider that can answer.

        Returns the deduped, enriched results. A provider that cannot find the DOI contributes
        an error note rather than fabricating a record.
        """

        started = self._clock()
        selected = self._select(providers)
        collected: list[Work] = []
        errors: list[str] = []
        for provider in selected:
            try:
                work, _provenance = provider.fetch_by_doi(doi)
                collected.append(work)
            except LiteratureError as error:
                errors.append(f"{provider.name}: {error}")
        deduped = dedup(collected)
        unique = [enrich(work) for work in deduped["unique"]]
        result = SearchResult(
            query=doi,
            strategy="doi",
            works=unique,
            per_provider={provider.name: 1 for provider in selected if not errors},
            merged=deduped["merged"],
            elapsed_ms=int((self._clock() - started) * 1000),
            status="ok" if unique else "failed",
            errors=errors,
        )
        self._record_history(result, limit=len(unique), project_id=self.project_id)
        return result.works

    def _select(self, providers: list[str] | None) -> list[Provider]:
        if not providers:
            return list(self.providers)
        wanted = set(providers)
        return [provider for provider in self.providers if provider.name in wanted]

    def _record_history(self, result: SearchResult, *, limit: int, project_id: str = "") -> None:
        """Persist the search in the project history when a store is attached."""

        if self.store is None or not project_id:
            return
        try:
            self.store.add_search_record(
                project_id,
                f"srch_{time.time_ns()}",
                query=result.query,
                strategy=result.strategy,
                providers=list(result.per_provider.keys()),
                filters={"limit": limit},
                result_count=len(result.works),
                elapsed_ms=result.elapsed_ms,
                status=result.status,
            )
        except Exception:  # noqa: BLE001 - history is best-effort, never blocks a search
            _log.debug("suppressed exception at %s:%d: %s", __name__, 269, sys.exc_info()[1])
            pass


__all__ = [
    "LiteratureSearchError",
    "LiteratureSearchEngine",
    "SearchResult",
    "enrich",
    "score_work",
]
