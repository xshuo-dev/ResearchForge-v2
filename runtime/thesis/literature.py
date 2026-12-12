"""P3-04/P3-05: literature metadata from Crossref, OpenAlex and arXiv, with verification.

Two constraints from the phase gates:

* every record carries its **provenance** - which provider, which query, when the request was
  made, and how long it took - so a bibliography entry can always be traced back to a request;
* **rate limited**: one request per provider per configured interval, enforced in-process, and a
  ``Retry-After`` header pushes the next slot further out. Tests that need to prove "50 entries in
  and 50 out" use a fake transport; one real network test proves the adapters actually speak the
  providers' wire format.

Verification is deliberately conservative. A DOI is only ``verified`` after Crossref confirms it
and the title matches loosely; a title search that returns nothing is ``unverified``, never
"probably fine". No entry is silently repaired.
"""

from __future__ import annotations
import logging
import sys

import difflib
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

CROSSREF_API = "https://api.crossref.org"
OPENALEX_API = "https://api.openalex.org"
ARXIV_API = "https://export.arxiv.org/api/query"
SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1"

DEFAULT_TIMEOUT = 20.0
DEFAULT_INTERVAL = 1.0  # seconds between requests to the same provider
MAILTO = "researchforge@example.invalid"  # Crossref asks for a contact; this is a placeholder
TITLE_MATCH_THRESHOLD = 0.72

Transport = Callable[[str, float], tuple[int, dict[str, str], bytes]]



_log = logging.getLogger(__name__)
class LiteratureError(RuntimeError):
    """A provider refused, timed out, or returned something we cannot interpret."""


class RecordNotFound(LiteratureError):
    """The provider answered, and it has no record for the identifier queried.

    A 404 (or an empty result) is a statement about *that provider's catalogue*, not proof
    the work does not exist. It is never equivalent to "not found" in the verification sense
    unless the provider actually holds the record and could not locate it.
    """


class SourceUnavailable(LiteratureError):
    """The provider could not answer at all: timeout, transport error, 5xx or rate limit.

    Distinct from :class:`RecordNotFound` on purpose: an unreachable registry must never be
    recorded as "the literature does not exist".
    """


@dataclass
class Provenance:
    provider: str
    query: str
    url: str
    requested_at: str
    elapsed_ms: int
    status: int

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "query": self.query,
            "url": self.url,
            "requestedAt": self.requested_at,
            "elapsedMs": self.elapsed_ms,
            "status": self.status,
        }


@dataclass
class Work:
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str = ""
    venue: str = ""
    abstract: str = ""
    url: str = ""
    source: str = ""
    provenance: Provenance | None = None
    verification: str = "unverified"  # verified | unverified | mismatch
    verification_note: str = ""
    # RC13.2: full metadata surface carried through the pipeline. These are descriptive
    # fields sourced from the provider; they never influence ``verification``, which is a
    # separate fact established only by a provider confirming the record.
    keywords: list[str] = field(default_factory=list)
    citation_count: int = 0
    literature_type: str = ""
    data_source: str = ""
    source_trust: str = "unknown"
    quality_score: float = 0.0

    @property
    def key(self) -> str:
        """A stable id for storage: the DOI when there is one, else a title hash."""

        if self.doi:
            return "work:" + self.doi.lower()
        digest = hashlib.sha256(f"{self.title}|{self.year}".encode()).hexdigest()[:12]
        return "work:" + digest

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Work":
        provenance = payload.get("provenance")
        return cls(
            title=str(payload.get("title") or ""),
            authors=[str(item) for item in (payload.get("authors") or [])],
            year=payload.get("year"),
            doi=str(payload.get("doi") or ""),
            venue=str(payload.get("venue") or ""),
            abstract=str(payload.get("abstract") or ""),
            url=str(payload.get("url") or ""),
            source=str(payload.get("source") or ""),
            provenance=Provenance(**provenance) if isinstance(provenance, dict) else None,
            verification=str(payload.get("verification") or "unverified"),
            verification_note=str(payload.get("verificationNote") or ""),
            keywords=[str(item) for item in (payload.get("keywords") or [])],
            citation_count=int(payload.get("citation_count") or 0),
            literature_type=str(payload.get("literature_type") or ""),
            data_source=str(payload.get("data_source") or payload.get("source") or ""),
            source_trust=str(payload.get("source_trust") or "unknown"),
        )

    def describe(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "authors": list(self.authors),
            "year": self.year,
            "doi": self.doi,
            "venue": self.venue,
            "abstract": self.abstract[:600],
            "url": self.url,
            "source": self.source,
            "verification": self.verification,
            "verificationNote": self.verification_note,
            "provenance": self.provenance.describe() if self.provenance else None,
            "keywords": list(self.keywords),
            "citationCount": self.citation_count,
            "literatureType": self.literature_type,
            "dataSource": self.data_source or self.source,
            "sourceTrust": self.source_trust,
            "qualityScore": self.quality_score,
        }


def _default_transport(url: str, timeout: float) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"ResearchForge/0.1 (mailto:{MAILTO})",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - https only
            return response.status, dict(response.headers), response.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers or {}), error.read(256 * 1024)
    except urllib.error.URLError as error:
        raise LiteratureError(f"cannot reach {url}: {error.reason}") from error


class Provider:
    """Base class holding the rate limiter and the provenance bookkeeping."""

    name = "provider"
    interval = DEFAULT_INTERVAL

    def __init__(self, transport: Transport | None = None, *, timeout: float = DEFAULT_TIMEOUT, clock: Callable[[], float] = time.monotonic) -> None:
        self.transport = transport or _default_transport
        self.timeout = timeout
        self._clock = clock
        self._next_slot = 0.0
        self.requests = 0

    def _wait(self) -> None:
        now = self._clock()
        if now < self._next_slot:
            time.sleep(max(0.0, self._next_slot - now))
        self._next_slot = max(now, self._next_slot) + self.interval

    def _get_json(self, url: str, *, query: str, not_found_raises: bool = False) -> tuple[Any, Provenance]:
        self._wait()
        started = time.monotonic()
        try:
            status, headers, body = self.transport(url, self.timeout)
        except LiteratureError:
            raise
        except Exception as error:  # noqa: BLE001 - network stack raises many shapes
            # A transport failure is a source-availability problem, never a "not found".
            _log.debug("suppressed exception at %s:%d: %s", __name__, 203, sys.exc_info()[1])
            raise SourceUnavailable(
                f"{self.name} request failed: {type(error).__name__}: {error}"
            ) from error
        elapsed = int((time.monotonic() - started) * 1000)
        self.requests += 1
        retry_after = headers.get("Retry-After") or headers.get("retry-after")
        if retry_after:
            try:
                self._next_slot = self._clock() + float(retry_after)
            except ValueError:
                pass
        provenance = Provenance(
            provider=self.name,
            query=query,
            url=url,
            requested_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            elapsed_ms=elapsed,
            status=status,
        )
        if status == 429:
            raise SourceUnavailable(f"{self.name} rate limited the request (429)")
        if status == 404 and not_found_raises:
            raise RecordNotFound(f"{self.name} has no record for this identifier (404)")
        if status >= 400:
            raise SourceUnavailable(f"{self.name} answered {status}")
        try:
            return json.loads(body.decode("utf-8", errors="replace")), provenance
        except json.JSONDecodeError as error:
            raise SourceUnavailable(f"{self.name} did not return json") from error

    def search(self, query: str, *, limit: int = 10) -> list[Work]:  # pragma: no cover - abstract
        raise NotImplementedError

    def verify(self, work: Work) -> Work:  # pragma: no cover - abstract
        raise NotImplementedError


def _norm(text: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", (text or "").lower()).strip()


def _abstract_from_inverted_index(index: object) -> str:
    """Rebuild abstract text from OpenAlex's ``abstract_inverted_index``.

    The index maps each word to the positions it occupies; storing ``str(dict)``
    would persist Python repr garbage instead of the abstract.
    """
    if not isinstance(index, dict) or not index:
        return ""
    positions = sorted(index.items(), key=lambda item: item[1][0])
    return " ".join(word for word, _ in positions)


def title_similarity(left: str, right: str) -> float:
    return difflib.SequenceMatcher(None, _norm(left), _norm(right)).ratio()


class Crossref(Provider):
    name = "crossref"
    interval = 1.0

    def fetch_by_doi(self, doi: str) -> tuple[Work, Provenance]:
        """Fetch one work precisely by DOI, returning its normalized metadata.

        Unlike :meth:`verify` this reports a missing record distinctly from a service
        failure, so a caller can tell "Crossref does not have this DOI" from "Crossref is
        down" instead of conflating the two.
        """

        document, provenance = self._get_json(
            f"{CROSSREF_API}/works/{urllib.parse.quote(doi)}",
            query=doi,
            not_found_raises=True,
        )
        message = (document or {}).get("message") or {}
        registered_title = _first(message.get("title"))
        if not registered_title:
            raise RecordNotFound(f"crossref returned no title for {doi}")
        return (
            Work(
                title=registered_title,
                authors=[_author(author) for author in message.get("author") or []],
                year=_year(message.get("issued")),
                doi=str(message.get("DOI") or doi).lower(),
                venue=_first(message.get("container-title")),
                abstract=re.sub(r"<[^>]+>", "", str(message.get("abstract") or "")),
                url=str(message.get("URL") or ""),
                source="crossref",
                provenance=provenance,
            ),
            provenance,
        )

    def search(self, query: str, *, limit: int = 10) -> list[Work]:
        params = urllib.parse.urlencode(
            {"query.bibliographic": query, "rows": max(1, min(limit, 50)), "select": "DOI,title,author,issued,container-title,abstract,URL"}
        )
        document, provenance = self._get_json(f"{CROSSREF_API}/works?{params}", query=query)
        items = ((document or {}).get("message") or {}).get("items") or []
        works = []
        for item in items:
            works.append(
                Work(
                    title=_first(item.get("title")),
                    authors=[_author(author) for author in item.get("author") or []],
                    year=_year(item.get("issued")),
                    doi=str(item.get("DOI") or "").lower(),
                    venue=_first(item.get("container-title")),
                    abstract=re.sub(r"<[^>]+>", "", str(item.get("abstract") or "")),
                    url=str(item.get("URL") or ""),
                    source="crossref",
                    provenance=provenance,
                )
            )
        return [work for work in works if work.title]

    def verify(self, work: Work) -> Work:
        if not work.doi:
            work.verification = "unverified"
            work.verification_note = "this record has no DOI to check"
            return work
        document, provenance = self._get_json(f"{CROSSREF_API}/works/{urllib.parse.quote(work.doi)}", query=work.doi)
        message = (document or {}).get("message") or {}
        registered = _first(message.get("title"))
        if not registered:
            work.verification = "unverified"
            work.verification_note = "crossref returned no title for this DOI"
            return work
        similarity = title_similarity(work.title, registered)
        work.provenance = provenance
        if similarity >= TITLE_MATCH_THRESHOLD:
            work.verification = "verified"
            work.verification_note = f"crossref title matches ({similarity:.2f})"
        else:
            work.verification = "mismatch"
            work.verification_note = (
                f"the DOI belongs to a different title ({similarity:.2f}): {registered[:120]}"
            )
        return work


class OpenAlex(Provider):
    name = "openalex"
    interval = 1.0

    def fetch_by_doi(self, doi: str) -> tuple[Work, Provenance]:
        """Fetch one work precisely by DOI from OpenAlex.

        Distinguishes a genuine "no record" (404 / empty title) from an unreachable or
        rate-limited service, mirroring :meth:`Crossref.fetch_by_doi`.
        """

        document, provenance = self._get_json(
            f"{OPENALEX_API}/works/https://doi.org/{urllib.parse.quote(doi)}",
            query=doi,
            not_found_raises=True,
        )
        title = str((document or {}).get("title") or "")
        if not title:
            raise RecordNotFound(f"openalex returned no title for {doi}")
        authors = [
            str((entry.get("author") or {}).get("display_name") or "")
            for entry in (document.get("authorships") or [])
        ]
        return (
            Work(
                title=title,
                authors=[author for author in authors if author],
                year=document.get("publication_year"),
                doi=str(document.get("doi") or "").replace("https://doi.org/", "").lower(),
                venue=str(((document.get("primary_location") or {}).get("source") or {}).get("display_name") or ""),
                abstract=_abstract_from_inverted_index(document.get("abstract_inverted_index")),
                url=str(document.get("id") or ""),
                source="openalex",
                provenance=provenance,
            ),
            provenance,
        )

    def search(self, query: str, *, limit: int = 10) -> list[Work]:
        params = urllib.parse.urlencode({"search": query, "per-page": max(1, min(limit, 50)), "mailto": MAILTO})
        document, provenance = self._get_json(f"{OPENALEX_API}/works?{params}", query=query)
        works = []
        for item in ((document or {}).get("results") or []):
            authors = [
                str((entry.get("author") or {}).get("display_name") or "")
                for entry in (item.get("authorships") or [])
            ]
            works.append(
                Work(
                    title=str(item.get("title") or item.get("display_name") or ""),
                    authors=[author for author in authors if author],
                    year=item.get("publication_year"),
                    doi=str(item.get("doi") or "").replace("https://doi.org/", "").lower(),
                    venue=str(((item.get("primary_location") or {}).get("source") or {}).get("display_name") or ""),
                    url=str(item.get("id") or ""),
                    source="openalex",
                    provenance=provenance,
                )
            )
        return [work for work in works if work.title]

    def verify(self, work: Work) -> Work:
        if not work.doi:
            work.verification = "unverified"
            work.verification_note = "this record has no DOI to check"
            return work
        document, provenance = self._get_json(
            f"{OPENALEX_API}/works/https://doi.org/{urllib.parse.quote(work.doi)}", query=work.doi
        )
        title = str((document or {}).get("title") or "")
        if not title:
            work.verification = "unverified"
            work.verification_note = "openalex returned no title for this DOI"
            return work
        similarity = title_similarity(work.title, title)
        work.provenance = provenance
        work.verification = "verified" if similarity >= TITLE_MATCH_THRESHOLD else "mismatch"
        work.verification_note = f"openalex title similarity {similarity:.2f}"
        return work


class SemanticScholar(Provider):
    name = "semantic_scholar"
    # Semantic Scholar's unauthenticated tier is the most rate-limited of the three;
    # two seconds between requests is the conservative default and tests can lower it.
    interval = 2.0

    FIELDS = "title,abstract,year,authors,venue,externalIds,citationCount,url"
    KEYWORD_FIELDS = FIELDS + ",s2FieldsOfStudy,publicationTypes"

    def fetch_by_doi(self, doi: str) -> tuple[Work, Provenance]:
        """Fetch one work precisely by DOI from Semantic Scholar.

        Mirrors :meth:`Crossref.fetch_by_doi`: a genuine "no record" (404 or an
        absent title) is reported as :class:`RecordNotFound`, an unreachable or
        rate-limited service as :class:`SourceUnavailable`.
        """

        params = urllib.parse.urlencode({"fields": self.KEYWORD_FIELDS})
        document, provenance = self._get_json(
            f"{SEMANTIC_SCHOLAR_API}/paper/DOI:{urllib.parse.quote(doi)}?{params}",
            query=doi,
            not_found_raises=True,
        )
        title = str((document or {}).get("title") or "")
        if not title:
            raise RecordNotFound(f"semantic scholar returned no title for {doi}")
        work = self._work(document, provenance)
        return work, provenance

    def search(self, query: str, *, limit: int = 10) -> list[Work]:
        params = urllib.parse.urlencode(
            {"query": query, "limit": max(1, min(limit, 50)), "fields": self.KEYWORD_FIELDS}
        )
        document, provenance = self._get_json(f"{SEMANTIC_SCHOLAR_API}/paper/search?{params}", query=query)
        works = [self._work(item, provenance) for item in ((document or {}).get("data") or [])]
        return [work for work in works if work.title]

    def verify(self, work: Work) -> Work:
        if not work.doi:
            work.verification = "unverified"
            work.verification_note = "this record has no DOI to check"
            return work
        params = urllib.parse.urlencode({"fields": self.KEYWORD_FIELDS})
        try:
            document, provenance = self._get_json(
                f"{SEMANTIC_SCHOLAR_API}/paper/DOI:{urllib.parse.quote(work.doi)}?{params}",
                query=work.doi,
                not_found_raises=True,
            )
        except RecordNotFound:
            work.verification = "unverified"
            work.verification_note = "semantic scholar has no record for this DOI"
            return work
        title = str((document or {}).get("title") or "")
        if not title:
            work.verification = "unverified"
            work.verification_note = "semantic scholar returned no title for this DOI"
            return work
        similarity = title_similarity(work.title, title)
        work.provenance = provenance
        work.verification = "verified" if similarity >= TITLE_MATCH_THRESHOLD else "mismatch"
        work.verification_note = f"semantic scholar title similarity {similarity:.2f}"
        return work

    def _work(self, item: dict[str, Any], provenance: Provenance) -> Work:
        external = item.get("externalIds") or {}
        doi = str(external.get("DOI") or "").lower()
        citation_count = item.get("citationCount")
        publication_types = [str(entry) for entry in (item.get("publicationTypes") or [])]
        keywords = [
            str(entry.get("value") or "")
            for entry in (item.get("s2FieldsOfStudy") or [])
            if str(entry.get("value") or "")
        ]
        return Work(
            title=str(item.get("title") or ""),
            authors=[
                str((entry.get("name") or ""))
                for entry in (item.get("authors") or [])
            ],
            year=item.get("year"),
            doi=doi,
            venue=str(item.get("venue") or ""),
            abstract=str(item.get("abstract") or ""),
            url=str(item.get("url") or ""),
            source="semantic_scholar",
            provenance=provenance,
            citation_count=int(citation_count) if citation_count else 0,
            literature_type=";".join(publication_types),
            keywords=keywords,
            source_trust="peer_reviewed" if publication_types else "unknown",
        )


class Arxiv(Provider):
    name = "arxiv"
    interval = 3.0  # arXiv asks for one request every three seconds

    def search(self, query: str, *, limit: int = 10) -> list[Work]:
        params = urllib.parse.urlencode(
            {"search_query": f"all:{query}", "start": 0, "max_results": max(1, min(limit, 50))}
        )
        url = f"{ARXIV_API}?{params}"
        self._wait()
        started = time.monotonic()
        try:
            status, headers, body = self.transport(url, self.timeout)
        except LiteratureError:
            raise
        except Exception as error:  # noqa: BLE001 - network stack raises many shapes
            _log.debug("suppressed exception at %s:%d: %s", __name__, 536, sys.exc_info()[1])
            raise LiteratureError(f"{self.name} request failed: {type(error).__name__}: {error}") from error
        self.requests += 1
        elapsed = int((time.monotonic() - started) * 1000)
        provenance = Provenance(
            provider=self.name,
            query=query,
            url=url,
            requested_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            elapsed_ms=elapsed,
            status=status,
        )
        if status >= 400:
            raise LiteratureError(f"arxiv answered {status}")
        text = body.decode("utf-8", errors="replace")
        works: list[Work] = []
        for block in re.findall(r"<entry>(.*?)</entry>", text, flags=re.S):
            title = re.sub(r"\s+", " ", _xml(block, "title")).strip()
            if not title:
                continue
            works.append(
                Work(
                    title=title,
                    authors=re.findall(r"<name>([^<]+)</name>", block),
                    year=_year_from_arxiv(block),
                    doi=_xml(block, "arxiv:doi"),
                    venue="arXiv",
                    abstract=re.sub(r"\s+", " ", _xml(block, "summary")).strip(),
                    url=_xml(block, "id"),
                    source="arxiv",
                    provenance=provenance,
                )
            )
        return works

    def verify(self, work: Work) -> Work:
        # arXiv has no DOI registry of its own; a DOI that came from arXiv is verified by whoever
        # registered it, which is Crossref's job. Saying otherwise would be a guess.
        work.verification = "unverified"
        work.verification_note = "arxiv records are verified through crossref, not here"
        return work


def _xml(block: str, tag: str) -> str:
    match = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", block, flags=re.S)
    return match.group(1).strip() if match else ""


def _year_from_arxiv(block: str) -> int | None:
    published = _xml(block, "published")
    match = re.match(r"(\d{4})", published)
    return int(match.group(1)) if match else None


def _first(value: Any) -> str:
    if isinstance(value, list) and value:
        return str(value[0])
    return str(value or "")


def _author(entry: dict[str, Any]) -> str:
    given = str(entry.get("given") or "").strip()
    family = str(entry.get("family") or "").strip()
    name = " ".join(part for part in (given, family) if part)
    return name or str(entry.get("name") or "")


def _year(issued: Any) -> int | None:
    if isinstance(issued, dict):
        parts = issued.get("date-parts") or []
        if parts and parts[0]:
            try:
                return int(parts[0][0])
            except (TypeError, ValueError):
                return None
    return None


# --------------------------------------------------------------------------- dedup / verify


def dedup(works: list[Work]) -> dict[str, Any]:
    """Group duplicates by DOI first, then by near-identical title + year.

    The first record of each group survives; the others are reported as merged so the UI can show
    "3 providers, 1 entry" instead of silently dropping data.
    """

    by_doi: dict[str, list[Work]] = {}
    order: list[str] = []
    for work in works:
        key = work.doi.lower() if work.doi else ""
        if key:
            identity = f"doi:{key}"
        else:
            identity = ""
        if identity and identity in by_doi:
            by_doi[identity].append(work)
            continue
        if identity:
            by_doi[identity] = [work]
            order.append(identity)
            continue
        placed = False
        for existing in order:
            head = by_doi[existing][0]
            if title_similarity(head.title, work.title) >= 0.92 and (head.year or 0) == (work.year or 0):
                by_doi[existing].append(work)
                placed = True
                break
        if not placed:
            identity = f"title:{_norm(work.title)}"
            by_doi[identity] = [work]
            order.append(identity)
    unique: list[Work] = []
    merged = 0
    providers: dict[str, int] = {}
    for identity in order:
        group = by_doi[identity]
        head = group[0]
        for extra in group[1:]:
            if not head.doi and extra.doi:
                head.doi = extra.doi
            if not head.abstract and extra.abstract:
                head.abstract = extra.abstract
            for author in extra.authors:
                if author and author not in head.authors:
                    head.authors.append(author)
            merged += 1
        unique.append(head)
    for work in unique:
        providers[work.source] = providers.get(work.source, 0) + 1
    return {"unique": unique, "merged": merged, "in": len(works), "out": len(unique), "providers": providers}


def verify_all(works: list[Work], provider: Provider) -> dict[str, Any]:
    counts = {"verified": 0, "unverified": 0, "mismatch": 0}
    for work in works:
        try:
            provider.verify(work)
        except LiteratureError as error:
            work.verification = "unverified"
            work.verification_note = f"verification failed: {error}"
        counts[work.verification] = counts.get(work.verification, 0) + 1
    return {**counts, "total": len(works)}


__all__ = [
    "ARXIV_API",
    "CROSSREF_API",
    "OPENALEX_API",
    "SEMANTIC_SCHOLAR_API",
    "Arxiv",
    "Crossref",
    "LiteratureError",
    "OpenAlex",
    "Provenance",
    "SemanticScholar",
    "Provider",
    "Work",
    "dedup",
    "title_similarity",
    "verify_all",
]
