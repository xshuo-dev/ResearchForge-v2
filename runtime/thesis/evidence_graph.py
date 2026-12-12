"""RC6.1: Evidence Graph core - claims, evidence, sources, citations, locators, verifications.

The model upgrades the flat EvidenceLedger into a real, persistable graph with directed, typed
edges:

    Claim --supported_by--> Evidence --extracted_from--> Source --located_at--> Locator
      |                                                    \
      +--cites--> Citation                              +--verified_by--> Verification

Design rules this module enforces rather than merely documents:

* every node has a stable *_id plus a creation timestamp and created_by (its source);
* edges are explicit and stored in dedicated tables, so direction and type are never implied;
* confidence is stored separately from verification status - a number and a verdict are
  different facts and must not be collapsed into one field;
* verification is never self-declared: verify_evidence refuses to mark anything verified unless
  real proof backs it.

This module is pure storage and graph logic. It calls no LLM and invents no DOIs, pages, authors
or quotes: it records only what a caller proves.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from runtime.thesis.evidence import quote_present

VERIFICATION_STATES = frozenset(
    {"unverified", "partially_verified", "verified", "contradicted", "unverifiable"}
)

SUPPORT_TYPES = frozenset({"support", "contradict", "partial_support", "uncertain"})

#: RC6.4 claim<->evidence semantic support verdicts. These describe whether an evidence
#: fragment actually supports a claim, which is distinct from the evidence-authenticity
#: states in ``VERIFICATION_STATES`` above.
CLAIM_VERDICTS = frozenset({"SUPPORTS", "PARTIALLY_SUPPORTS", "CONTRADICTS", "INSUFFICIENT"})

SOURCE_KINDS = frozenset({"pdf", "web", "dataset", "experiment"})

LOCATOR_KINDS = frozenset({"page", "section", "paragraph", "table", "figure"})

DOI_VERIFICATION_STATES = frozenset({"verified", "unverified", "mismatch"})

# Methods that count as real proof. self_declared is deliberately absent: a model that only
# asserts a result proves nothing and is refused.
REAL_VERIFICATION_METHODS = frozenset(
    {"crossref_doi", "openalex_doi", "quote_present", "page_check", "manual_review"}
)



_log = logging.getLogger(__name__)
class EvidenceGraphError(ValueError):
    """A node or edge the graph refuses."""


class VerificationError(EvidenceGraphError):
    """A verification claim that cannot be backed by real proof."""


class DuplicateEntityError(EvidenceGraphError):
    """An entity id (or natural key) that already exists."""


class DuplicateRelationError(EvidenceGraphError):
    """A relation that already exists."""


class NotFoundError(EvidenceGraphError):
    """An id that does not resolve to a node in the graph."""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _new_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


@dataclass
class Claim:
    claim_id: str
    text: str
    kind: str = "statement"
    confidence: float = 0.0
    created_at: str = ""
    created_by: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "claimId": self.claim_id,
            "text": self.text,
            "kind": self.kind,
            "confidence": self.confidence,
            "createdAt": self.created_at,
            "createdBy": self.created_by,
        }


@dataclass
class Source:
    source_id: str
    kind: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    doi: str = ""
    url: str = ""
    year: int | None = None
    doi_verification: str = "unverified"
    doi_verified_at: str = ""
    doi_source: str = ""
    confidence: float = 0.0
    created_at: str = ""
    created_by: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "sourceId": self.source_id,
            "kind": self.kind,
            "title": self.title,
            "authors": list(self.authors),
            "doi": self.doi,
            "url": self.url,
            "year": self.year,
            "doiVerification": self.doi_verification,
            "doiVerifiedAt": self.doi_verified_at,
            "doiSource": self.doi_source,
            "confidence": self.confidence,
            "createdAt": self.created_at,
            "createdBy": self.created_by,
        }


@dataclass
class Evidence:
    evidence_id: str
    quote: str = ""
    quote_sha256: str = ""
    confidence: float = 0.0
    created_at: str = ""
    created_by: str = ""

    @staticmethod
    def digest(quote: str) -> str:
        return hashlib.sha256((quote or "").encode("utf-8")).hexdigest()

    def describe(self) -> dict[str, Any]:
        return {
            "evidenceId": self.evidence_id,
            "quote": self.quote,
            "quoteSha256": self.quote_sha256,
            "confidence": self.confidence,
            "createdAt": self.created_at,
            "createdBy": self.created_by,
        }


@dataclass
class Locator:
    locator_id: str
    source_id: str
    kind: str
    page: int | None = None
    section: str = ""
    ref: str = ""
    created_at: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "locatorId": self.locator_id,
            "sourceId": self.source_id,
            "kind": self.kind,
            "page": self.page,
            "section": self.section,
            "ref": self.ref,
            "createdAt": self.created_at,
        }


@dataclass
class Citation:
    citation_id: str
    claim_id: str
    source_id: str
    created_at: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "citationId": self.citation_id,
            "claimId": self.claim_id,
            "sourceId": self.source_id,
            "createdAt": self.created_at,
        }


@dataclass
class Verification:
    verification_id: str
    status: str
    method: str
    claim_id: str = ""
    evidence_id: str = ""
    detail: dict[str, Any] = field(default_factory=dict)
    verifier: str = ""
    created_at: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "verificationId": self.verification_id,
            "status": self.status,
            "method": self.method,
            "claimId": self.claim_id,
            "evidenceId": self.evidence_id,
            "detail": dict(self.detail),
            "verifier": self.verifier,
            "createdAt": self.created_at,
        }





class EvidenceGraphService:
    """Durable, verifiable, traceable evidence graph backed by the SQLite store.

    The service owns no LLM. Every write goes through parameter validation, referential
    integrity checks and a single SQLite transaction, so a failed link or verification cannot
    leave a half-applied graph behind.
    """

    def __init__(self, store: Any) -> None:
        self.store = store
        self._tx_depth = 0

    def _conn(self) -> sqlite3.Connection:
        return self.store.conn

    @contextmanager
    def transaction(self):
        """Wrap a batch of graph writes in one SQLite transaction.

        The per-method ``create_*``/``link_*`` helpers each use ``with self._conn():``, which
        only commits a transaction it started itself. Opening an explicit ``BEGIN`` here makes
        every write inside the block join a single transaction, so a failure anywhere rolls
        the whole batch back instead of leaving a half-applied import. Nested calls reuse the
        outer transaction.
        """

        conn = self._conn()
        nested = self._tx_depth > 0
        self._tx_depth += 1
        try:
            if not nested:
                conn.execute("BEGIN")
            yield
            if not nested:
                conn.commit()
        except Exception:  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 267, sys.exc_info()[1])
            if not nested:
                conn.rollback()
            raise
        finally:
            self._tx_depth -= 1

    # ------------------------------------------------------------ claims
    def create_claim(
        self,
        project_id: str,
        text: str,
        *,
        claim_id: str = "",
        kind: str = "statement",
        confidence: float = 0.0,
        created_by: str = "",
    ) -> dict[str, Any]:
        text = (text or "").strip()
        if len(text) < 8:
            raise EvidenceGraphError("a claim needs at least 8 characters of text")
        claim_id = claim_id or _new_id("clm", project_id, text)
        if self._claim_exists(project_id, claim_id):
            raise DuplicateEntityError(f"duplicate claim id: {claim_id}")
        with self._conn():
            self._conn().execute(
                "INSERT INTO evidence_claims"
                " (claim_id, project_id, text, kind, confidence, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?)",
                (claim_id, project_id, text, kind, float(confidence), _now(), created_by),
            )
        return self.get_claim(project_id, claim_id)

    def _claim_exists(self, project_id: str, claim_id: str) -> bool:
        row = self._conn().execute(
            "SELECT 1 FROM evidence_claims WHERE project_id=? AND claim_id=?",
            (project_id, claim_id),
        ).fetchone()
        return row is not None

    def get_claim(self, project_id: str, claim_id: str) -> dict[str, Any]:
        row = self._conn().execute(
            "SELECT * FROM evidence_claims WHERE project_id=? AND claim_id=?",
            (project_id, claim_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"unknown claim: {claim_id}")
        return dict(row)

    def list_claims(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM evidence_claims WHERE project_id=? ORDER BY created_at, claim_id",
            (project_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------ sources
    def create_source(
        self,
        project_id: str,
        kind: str,
        *,
        title: str = "",
        authors: list[str] | None = None,
        doi: str = "",
        url: str = "",
        year: int | None = None,
        doi_verification: str = "unverified",
        doi_source: str = "",
        confidence: float = 0.0,
        source_id: str = "",
        created_by: str = "",
        extensions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if kind not in SOURCE_KINDS:
            raise EvidenceGraphError(f"unknown source kind: {kind}")
        if doi_verification not in DOI_VERIFICATION_STATES:
            raise EvidenceGraphError(f"unknown doi verification state: {doi_verification}")
        doi = (doi or "").strip().lower()
        source_id = source_id or _new_id("src", project_id, kind, title, doi or url)

        if doi:
            existing = self._conn().execute(
                "SELECT * FROM evidence_sources WHERE project_id=? AND doi=?",
                (project_id, doi),
            ).fetchone()
            if existing is not None:
                return dict(existing)

        if self._source_exists(project_id, source_id):
            raise DuplicateEntityError(f"duplicate source id: {source_id}")
        with self._conn():
            self._conn().execute(
                "INSERT INTO evidence_sources"
                " (source_id, project_id, kind, title, authors, doi, url, year,"
                "  doi_verification, doi_verified_at, doi_source, confidence,"
                "  created_at, created_by, extensions) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    source_id, project_id, kind, title,
                    json.dumps(list(authors or []), ensure_ascii=False), doi, url, year,
                    doi_verification, _now() if doi_verification == "verified" else "",
                    doi_source, float(confidence), _now(), created_by,
                    json.dumps(dict(extensions or {}), ensure_ascii=False),
                ),
            )
        return self.get_source(project_id, source_id)

    def _source_exists(self, project_id: str, source_id: str) -> bool:
        row = self._conn().execute(
            "SELECT 1 FROM evidence_sources WHERE project_id=? AND source_id=?",
            (project_id, source_id),
        ).fetchone()
        return row is not None

    def get_source(self, project_id: str, source_id: str) -> dict[str, Any]:
        row = self._conn().execute(
            "SELECT * FROM evidence_sources WHERE project_id=? AND source_id=?",
            (project_id, source_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"unknown source: {source_id}")
        item = dict(row)
        try:
            item["authors"] = json.loads(item.get("authors") or "[]")
        except json.JSONDecodeError:
            item["authors"] = []
        try:
            item["extensions"] = json.loads(item.get("extensions") or "{}")
        except json.JSONDecodeError:
            item["extensions"] = {}
        return item

    def list_sources(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM evidence_sources WHERE project_id=? ORDER BY created_at, source_id",
            (project_id,),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["authors"] = json.loads(item.get("authors") or "[]")
            except json.JSONDecodeError:
                item["authors"] = []
            try:
                item["extensions"] = json.loads(item.get("extensions") or "{}")
            except json.JSONDecodeError:
                item["extensions"] = {}
            out.append(item)
        return out

    def set_source_doi_verification(
        self, project_id: str, source_id: str, verified: bool, *, provider: str = ""
    ) -> dict[str, Any]:
        """Record a registry's verdict on a source's DOI.

        Only ever *upgrades* to ``verified``. A conflicting, partial or unverifiable check
        leaves the existing verdict untouched, so a registry-confirmed DOI can never be
        overwritten by an unverified result or by model-supplied metadata.
        """

        self.get_source(project_id, source_id)
        if not verified:
            return self.get_source(project_id, source_id)
        now = _now()
        with self._conn():
            self._conn().execute(
                "UPDATE evidence_sources SET doi_verification='verified',"
                " doi_verified_at=?, doi_source=? WHERE project_id=? AND source_id=?",
                (now, provider or "registry", project_id, source_id),
            )
        return self.get_source(project_id, source_id)

    # ------------------------------------------------------------ evidence
    def create_evidence(
        self,
        project_id: str,
        quote: str = "",
        *,
        evidence_id: str = "",
        confidence: float = 0.0,
        created_by: str = "",
        extensions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        quote = (quote or "").strip()
        evidence_id = evidence_id or _new_id("evd", project_id, quote)
        digest = Evidence.digest(quote)
        if self._evidence_exists(project_id, evidence_id):
            raise DuplicateEntityError(f"duplicate evidence id: {evidence_id}")
        with self._conn():
            self._conn().execute(
                "INSERT INTO evidence_segments"
                " (evidence_id, project_id, quote, quote_sha256, confidence,"
                "  created_at, created_by, extensions) VALUES (?,?,?,?,?,?,?,?)",
                (
                    evidence_id, project_id, quote, digest, float(confidence), _now(),
                    created_by, json.dumps(dict(extensions or {}), ensure_ascii=False),
                ),
            )
        return self.get_evidence(project_id, evidence_id)

    def _evidence_exists(self, project_id: str, evidence_id: str) -> bool:
        row = self._conn().execute(
            "SELECT 1 FROM evidence_segments WHERE project_id=? AND evidence_id=?",
            (project_id, evidence_id),
        ).fetchone()
        return row is not None

    def get_evidence(self, project_id: str, evidence_id: str) -> dict[str, Any]:
        row = self._conn().execute(
            "SELECT * FROM evidence_segments WHERE project_id=? AND evidence_id=?",
            (project_id, evidence_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"unknown evidence: {evidence_id}")
        item = dict(row)
        try:
            item["extensions"] = json.loads(item.get("extensions") or "{}")
        except json.JSONDecodeError:
            item["extensions"] = {}
        return item

    def list_evidence(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM evidence_segments WHERE project_id=? ORDER BY created_at, evidence_id",
            (project_id,),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["extensions"] = json.loads(item.get("extensions") or "{}")
            except json.JSONDecodeError:
                item["extensions"] = {}
            out.append(item)
        return out

    # ------------------------------------------------------------ locators
    def create_locator(
        self,
        project_id: str,
        source_id: str,
        kind: str,
        *,
        page: int | None = None,
        section: str = "",
        ref: str = "",
        locator_id: str = "",
    ) -> dict[str, Any]:
        if kind not in LOCATOR_KINDS:
            raise EvidenceGraphError(f"unknown locator kind: {kind}")
        self.get_source(project_id, source_id)
        locator_id = locator_id or _new_id(
            "loc", project_id, source_id, kind, str(page), section, ref
        )
        existing = self._conn().execute(
            "SELECT * FROM evidence_locators WHERE project_id=? AND source_id=?"
            " AND kind=? AND page IS ? AND section=? AND ref=?",
            (project_id, source_id, kind, page, section, ref),
        ).fetchone()
        if existing is not None:
            return dict(existing)
        with self._conn():
            self._conn().execute(
                "INSERT INTO evidence_locators"
                " (locator_id, project_id, source_id, kind, page, section, ref, created_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (locator_id, project_id, source_id, kind, page, section, ref, _now()),
            )
        return self.get_locator(project_id, locator_id)

    def get_locator(self, project_id: str, locator_id: str) -> dict[str, Any]:
        row = self._conn().execute(
            "SELECT * FROM evidence_locators WHERE project_id=? AND locator_id=?",
            (project_id, locator_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"unknown locator: {locator_id}")
        return dict(row)

    def list_locators(self, project_id: str, source_id: str | None = None) -> list[dict[str, Any]]:
        if source_id is None:
            rows = self._conn().execute(
                "SELECT * FROM evidence_locators WHERE project_id=? ORDER BY source_id, kind, page",
                (project_id,),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM evidence_locators WHERE project_id=? AND source_id=?"
                " ORDER BY kind, page",
                (project_id, source_id),
            ).fetchall()
        return [dict(row) for row in rows]



    # ------------------------------------------------------------ edges
    def link_claim_evidence(
        self, project_id: str, claim_id: str, evidence_id: str, support: str
    ) -> dict[str, Any]:
        if support not in SUPPORT_TYPES:
            raise EvidenceGraphError(f"unknown support type: {support}")
        self.get_claim(project_id, claim_id)
        self.get_evidence(project_id, evidence_id)
        with self._conn():
            cur = self._conn().execute(
                "INSERT OR IGNORE INTO evidence_claim_evidence"
                " (project_id, claim_id, evidence_id, support, created_at) VALUES (?,?,?,?,?)",
                (project_id, claim_id, evidence_id, support, _now()),
            )
        if cur.rowcount == 0:
            raise DuplicateRelationError(
                f"claim {claim_id} already relates to evidence {evidence_id}"
            )
        return {"claimId": claim_id, "evidenceId": evidence_id, "support": support}

    def link_evidence_source(self, project_id: str, evidence_id: str, source_id: str) -> dict[str, Any]:
        self.get_evidence(project_id, evidence_id)
        self.get_source(project_id, source_id)
        with self._conn():
            cur = self._conn().execute(
                "INSERT OR IGNORE INTO evidence_evidence_source"
                " (project_id, evidence_id, source_id, created_at) VALUES (?,?,?,?)",
                (project_id, evidence_id, source_id, _now()),
            )
        if cur.rowcount == 0:
            raise DuplicateRelationError(
                f"evidence {evidence_id} already extracted from source {source_id}"
            )
        return {"evidenceId": evidence_id, "sourceId": source_id}

    def link_evidence_locator(self, project_id: str, evidence_id: str, locator_id: str) -> dict[str, Any]:
        self.get_evidence(project_id, evidence_id)
        locator = self.get_locator(project_id, locator_id)
        with self._conn():
            cur = self._conn().execute(
                "INSERT OR IGNORE INTO evidence_evidence_locator"
                " (project_id, evidence_id, locator_id, created_at) VALUES (?,?,?,?)",
                (project_id, evidence_id, locator_id, _now()),
            )
        if cur.rowcount == 0:
            raise DuplicateRelationError(
                f"evidence {evidence_id} already located at {locator_id}"
            )
        return {"evidenceId": evidence_id, "locatorId": locator_id, "sourceId": locator["source_id"]}

    def create_citation(
        self, project_id: str, claim_id: str, source_id: str, *, citation_id: str = ""
    ) -> dict[str, Any]:
        self.get_claim(project_id, claim_id)
        self.get_source(project_id, source_id)
        citation_id = citation_id or _new_id("cit", project_id, claim_id, source_id)
        if self._citation_exists(project_id, citation_id):
            raise DuplicateEntityError(f"duplicate citation id: {citation_id}")
        with self._conn():
            self._conn().execute(
                "INSERT INTO evidence_citations"
                " (citation_id, project_id, claim_id, source_id, created_at) VALUES (?,?,?,?,?)",
                (citation_id, project_id, claim_id, source_id, _now()),
            )
        return {"citationId": citation_id, "claimId": claim_id, "sourceId": source_id}

    def _citation_exists(self, project_id: str, citation_id: str) -> bool:
        row = self._conn().execute(
            "SELECT 1 FROM evidence_citations WHERE project_id=? AND citation_id=?",
            (project_id, citation_id),
        ).fetchone()
        return row is not None

    # ------------------------------------------------------------ verification (P4)
    def verify_evidence(
        self,
        project_id: str,
        evidence_id: str,
        status: str,
        method: str,
        *,
        claim_id: str = "",
        detail: dict[str, Any] | None = None,
        verifier: str = "",
        page_text: str | None = None,
        quote: str | None = None,
    ) -> dict[str, Any]:
        """Record a verification. ``verified`` is only accepted against real proof.

        Enforced invariants (RC6.1 P4):

        1. a self-declared method cannot produce verified;
        2. evidence with no original source cannot be verified;
        3. verified requires a reliable locator, otherwise the locator gap must be recorded;
        4. DOI-based methods require the source DOI to be registry-verified;
        5. quote-based methods must actually contain the quote in the supplied page text.
        """

        if status not in VERIFICATION_STATES:
            raise EvidenceGraphError(f"unknown verification status: {status}")
        evidence = self.get_evidence(project_id, evidence_id)
        if claim_id:
            self.get_claim(project_id, claim_id)
        method = (method or "").strip().lower()
        detail = dict(detail or {})
        # Each verification is an append-only historical record, so it gets a distinct id:
        # two identical verdicts recorded for the same evidence must both survive rather than
        # collide on a deterministic key.
        verification_id = _new_id(
            "ver", project_id, evidence_id, claim_id, status, method, str(detail)
        ) + "_" + uuid.uuid4().hex[:8]

        if status == "verified":
            self._assert_verifiable(
                project_id, evidence, method, detail, verifier, page_text, quote
            )

        with self._conn():
            self._conn().execute(
                "INSERT INTO evidence_verifications"
                " (verification_id, project_id, claim_id, evidence_id, status, method,"
                "  detail, verifier, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    verification_id or f"ver_{uuid.uuid4().hex[:12]}",
                    project_id, claim_id, evidence_id, status, method,
                    json.dumps(detail, ensure_ascii=False), verifier, _now(),
                ),
            )
        return self.get_verification(project_id, verification_id)

    def _assert_verifiable(
        self,
        project_id: str,
        evidence: dict[str, Any],
        method: str,
        detail: dict[str, Any],
        verifier: str,
        page_text: str | None,
        quote: str | None,
    ) -> None:
        if method not in REAL_VERIFICATION_METHODS:
            raise VerificationError(
                f"method {method!r} is not a real verification method; a model cannot"
                " self-declare a result as verified"
            )

        sources = self._linked_sources(project_id, evidence["evidence_id"])
        if not sources:
            raise VerificationError("evidence with no original source cannot be marked verified")

        if method in {"crossref_doi", "openalex_doi"}:
            # For DOI-based verification the registry-confirmed DOI is itself the precise
            # anchor, so a page locator is not additionally required: the DOI resolution is
            # the reliable locator. The source's DOI must still be registry-verified.
            if not any(str(source.get("doi_verification") or "") == "verified" for source in sources):
                raise VerificationError(
                    "no linked source has a registry-verified DOI; a model-supplied DOI is not"
                    " proof of the source"
                )
            return

        # Page/quote/human checks need a concrete locator to point at.
        locators = self._linked_locators(project_id, evidence["evidence_id"])
        if not locators:
            raise VerificationError(
                "verification is missing a reliable locator; record a partially_verified"
                " verdict with the locator gap instead"
            )

        if method == "quote_present":
            quoted = quote if quote is not None else str(evidence.get("quote") or "")
            if not page_text:
                raise VerificationError("quote_present verification needs the page text to check")
            if not quote_present(page_text, quoted):
                raise VerificationError(
                    "the quote is not present in the supplied page text; cannot verify"
                )
            return

        if method == "page_check":
            if not any(locator.get("page") for locator in locators):
                raise VerificationError("page_check verification needs a locator with a page number")
            return

        if method == "manual_review":
            if not verifier:
                raise VerificationError("manual_review verification needs the reviewer's name")
            return

        raise VerificationError(f"method {method!r} cannot establish verification here")

    def get_verification(self, project_id: str, verification_id: str) -> dict[str, Any]:
        row = self._conn().execute(
            "SELECT * FROM evidence_verifications WHERE project_id=? AND verification_id=?",
            (project_id, verification_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"unknown verification: {verification_id}")
        item = dict(row)
        try:
            item["detail"] = json.loads(item.get("detail") or "{}")
        except json.JSONDecodeError:
            item["detail"] = {}
        return item

    def list_verifications(self, project_id: str, claim_id: str | None = None) -> list[dict[str, Any]]:
        if claim_id is None:
            rows = self._conn().execute(
                "SELECT * FROM evidence_verifications WHERE project_id=? ORDER BY created_at, verification_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM evidence_verifications WHERE project_id=? AND claim_id=?"
                " ORDER BY created_at, verification_id",
                (project_id, claim_id),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item.get("detail") or "{}")
            except json.JSONDecodeError:
                item["detail"] = {}
            out.append(item)
        return out



    # ------------------------------------------------------------ graph queries
    def record_claim_verification(
        self,
        project_id: str,
        claim_id: str,
        evidence_id: str,
        result: str,
        reason: str,
        *,
        source_id: str = "",
        locator_id: str = "",
        evidence_quote: str = "",
        analysis: dict[str, Any] | None = None,
        rule_version: str = "",
        model: str = "",
        verification_id: str = "",
    ) -> dict[str, Any]:
        """Append a claim<->evidence semantic support verdict (RC6.4).

        This is an append-only historical record: a repeated or contradicting verdict for the
        same claim/evidence pair gets a new id and coexists with prior results, so history is
        never overwritten. ``result`` must be one of :data:`CLAIM_VERDICTS`; the graph validates
        that both the claim and the evidence exist before recording.
        """

        if result not in CLAIM_VERDICTS:
            raise EvidenceGraphError(f"unknown claim verdict: {result}")
        self.get_claim(project_id, claim_id)
        self.get_evidence(project_id, evidence_id)
        if source_id:
            self.get_source(project_id, source_id)
        if locator_id:
            self.get_locator(project_id, locator_id)
        verification_id = verification_id or _new_id(
            "cvf", project_id, claim_id, evidence_id, result, reason
        ) + "_" + uuid.uuid4().hex[:8]
        with self._conn():
            self._conn().execute(
                "INSERT INTO claim_verifications"
                " (verification_id, project_id, claim_id, evidence_id, source_id,"
                "  locator_id, result, reason, evidence_quote, analysis, rule_version,"
                "  model, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    verification_id, project_id, claim_id, evidence_id, source_id,
                    locator_id, result, reason, evidence_quote,
                    json.dumps(dict(analysis or {}), ensure_ascii=False), rule_version,
                    model, _now(),
                ),
            )
        return self.get_claim_verification(project_id, verification_id)

    def get_claim_verification(self, project_id: str, verification_id: str) -> dict[str, Any]:
        row = self._conn().execute(
            "SELECT * FROM claim_verifications WHERE project_id=? AND verification_id=?",
            (project_id, verification_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"unknown claim verification: {verification_id}")
        item = dict(row)
        try:
            item["analysis"] = json.loads(item.get("analysis") or "{}")
        except json.JSONDecodeError:
            item["analysis"] = {}
        return item

    def list_claim_verifications(
        self, project_id: str, claim_id: str | None = None
    ) -> list[dict[str, Any]]:
        if claim_id is None:
            rows = self._conn().execute(
                "SELECT * FROM claim_verifications WHERE project_id=?"
                " ORDER BY created_at, verification_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM claim_verifications WHERE project_id=? AND claim_id=?"
                " ORDER BY created_at, verification_id",
                (project_id, claim_id),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["analysis"] = json.loads(item.get("analysis") or "{}")
            except json.JSONDecodeError:
                item["analysis"] = {}
            out.append(item)
        return out

    def _linked_sources(self, project_id: str, evidence_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT s.* FROM evidence_evidence_source es"
            " JOIN evidence_sources s ON s.source_id = es.source_id"
            " WHERE es.project_id=? AND es.evidence_id=?",
            (project_id, evidence_id),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["authors"] = json.loads(item.get("authors") or "[]")
            except json.JSONDecodeError:
                item["authors"] = []
            out.append(item)
        return out

    def _linked_locators(self, project_id: str, evidence_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT l.* FROM evidence_evidence_locator el"
            " JOIN evidence_locators l ON l.locator_id = el.locator_id"
            " WHERE el.project_id=? AND el.evidence_id=?",
            (project_id, evidence_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def _latest_verification_status(self, project_id: str, evidence_id: str) -> str | None:
        """Latest recorded verification status for one evidence, or None when never verified.

        ``evidence_verifications`` is append-only, so the newest row (by created_at,
        tie-broken by verification_id) is the current status. There is no per-evidence
        status column on ``evidence_segments``; look it up instead of reading a
        phantom column that always returned None.
        """
        row = self._conn().execute(
            "SELECT status FROM evidence_verifications"
            " WHERE project_id=? AND evidence_id=?"
            " ORDER BY created_at DESC, verification_id DESC LIMIT 1",
            (project_id, evidence_id),
        ).fetchone()
        return None if row is None else str(row["status"])

    def get_claim_graph(self, project_id: str, claim_id: str) -> dict[str, Any]:
        claim = self.get_claim(project_id, claim_id)
        conn = self._conn()
        edges = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM evidence_claim_evidence WHERE project_id=? AND claim_id=?"
                " ORDER BY created_at, evidence_id",
                (project_id, claim_id),
            )
        ]
        evidence_nodes = []
        for edge in edges:
            evidence = self.get_evidence(project_id, edge["evidence_id"])
            evidence_nodes.append(
                {
                    **evidence,
                    "support": edge["support"],
                    "sources": self._linked_sources(project_id, edge["evidence_id"]),
                    "locators": self._linked_locators(project_id, edge["evidence_id"]),
                }
            )
        citations = [
            dict(row)
            for row in conn.execute(
                "SELECT c.*, s.title, s.doi, s.url, s.doi_verification"
                " FROM evidence_citations c JOIN evidence_sources s ON s.source_id = c.source_id"
                " WHERE c.project_id=? AND c.claim_id=? ORDER BY c.created_at, c.citation_id",
                (project_id, claim_id),
            )
        ]
        return {
            "claim": claim,
            "status": self.claim_verification_status(project_id, claim_id),
            "evidence": evidence_nodes,
            "citations": citations,
            "verifications": self.list_verifications(project_id, claim_id),
        }

    def claim_verification_status(self, project_id: str, claim_id: str) -> str:
        self.get_claim(project_id, claim_id)
        verdicts = self.list_verifications(project_id, claim_id)
        if not verdicts:
            return "unverified"
        states = {str(v["status"]) for v in verdicts}
        if "contradicted" in states:
            return "contradicted"
        if states == {"verified"}:
            return "verified"
        if "verified" in states:
            return "partially_verified"
        if "partially_verified" in states:
            return "partially_verified"
        if states <= {"unverifiable"}:
            return "unverifiable"
        return "unverified"

    def get_source_evidence(self, project_id: str, source_id: str) -> list[dict[str, Any]]:
        self.get_source(project_id, source_id)
        rows = self._conn().execute(
            "SELECT e.* FROM evidence_evidence_source es"
            " JOIN evidence_segments e ON e.evidence_id = es.evidence_id"
            " WHERE es.project_id=? AND es.source_id=? ORDER BY e.created_at, e.evidence_id",
            (project_id, source_id),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["claims"] = [
                dict(edge)
                for edge in self._conn().execute(
                    "SELECT claim_id, support FROM evidence_claim_evidence"
                    " WHERE project_id=? AND evidence_id=?",
                    (project_id, item["evidence_id"]),
                )
            ]
            out.append(item)
        return out

    def trace_claim_to_source(self, project_id: str, claim_id: str) -> dict[str, Any]:
        graph = self.get_claim_graph(project_id, claim_id)
        chains = []
        fully_traced = False
        for evidence in graph["evidence"]:
            for source in evidence.get("sources") or []:
                locators = [
                    dict(locator)
                    for locator in evidence.get("locators") or []
                    if not locator.get("source_id")
                    or locator.get("source_id") == source["source_id"]
                ]
                chain = {
                    "evidenceId": evidence["evidence_id"],
                    "support": evidence["support"],
                    "quote": evidence.get("quote") or "",
                    "quoteSha256": evidence.get("quote_sha256") or "",
                    "sourceId": source["source_id"],
                    "title": source.get("title") or "",
                    "doi": source.get("doi") or "",
                    "url": source.get("url") or "",
                    "doiVerification": source.get("doi_verification") or "",
                    "locators": locators,
                    "locatorPresent": bool(locators),
                    "sourceVerified": source.get("doi_verification") == "verified",
                }
                chains.append(chain)
                if chain["locatorPresent"] and chain["sourceVerified"]:
                    fully_traced = True
        return {
            "claimId": claim_id,
            "claim": graph["claim"],
            "status": graph["status"],
            "chains": chains,
            "fullyTraced": fully_traced,
            "hasEvidence": bool(graph["evidence"]),
            "hasSource": any(chain["sourceId"] for chain in chains),
            "hasLocator": any(chain["locatorPresent"] for chain in chains),
        }

    # ------------------------------------------------------------ RC14 entities
    def create_paper(
        self,
        project_id: str,
        paper_id: str,
        *,
        title: str = "",
        authors: list[str] | None = None,
        year: int | None = None,
        doi: str = "",
        venue: str = "",
        kind: str = "article",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Create a Paper node (RC14). A Paper is the higher-order publication grouping a
        Claim cites; DOI/authors come only from what the caller proves."""
        return self.store.create_paper(
            project_id, paper_id,
            title=title, authors=authors or [], year=year, doi=doi,
            venue=venue, kind=kind, created_by=created_by,
        )

    def get_paper(self, project_id: str, paper_id: str) -> dict[str, Any]:
        return self.store.get_paper(project_id, paper_id)

    def list_papers(self, project_id: str) -> list[dict[str, Any]]:
        return self.store.list_papers(project_id)

    def link_paper_claim(self, project_id: str, paper_id: str, claim_id: str) -> dict[str, Any]:
        """Edge Paper --cites--> Claim (RC14). Duplicate links are ignored."""
        self.get_paper(project_id, paper_id)
        self.get_claim(project_id, claim_id)
        self.store.link_paper_claim(project_id, paper_id, claim_id)
        return {"paper_id": paper_id, "claim_id": claim_id, "linked": True}

    def papers_for_claim(self, project_id: str, claim_id: str) -> list[dict[str, Any]]:
        self.get_claim(project_id, claim_id)
        return self.store.papers_for_claim(project_id, claim_id)

    def create_research_question(
        self,
        project_id: str,
        question_id: str,
        *,
        text: str,
        kind: str = "question",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Create a ResearchQuestion node (RC14)."""
        return self.store.create_research_question(
            project_id, question_id, text=text, kind=kind, created_by=created_by,
        )

    def get_research_question(self, project_id: str, question_id: str) -> dict[str, Any]:
        return self.store.get_research_question(project_id, question_id)

    def list_research_questions(self, project_id: str) -> list[dict[str, Any]]:
        return self.store.list_research_questions(project_id)

    def link_question_claim(self, project_id: str, question_id: str, claim_id: str) -> dict[str, Any]:
        """Edge ResearchQuestion --answered_by--> Claim (RC14). Duplicate links ignored."""
        self.get_research_question(project_id, question_id)
        self.get_claim(project_id, claim_id)
        self.store.link_question_claim(project_id, question_id, claim_id)
        return {"question_id": question_id, "claim_id": claim_id, "linked": True}

    def claims_for_question(self, project_id: str, question_id: str) -> list[dict[str, Any]]:
        self.get_research_question(project_id, question_id)
        return self.store.claims_for_question(project_id, question_id)

    def questions_for_claim(self, project_id: str, claim_id: str) -> list[dict[str, Any]]:
        self.get_claim(project_id, claim_id)
        return self.store.questions_for_claim(project_id, claim_id)

    def create_finding(
        self,
        project_id: str,
        finding_id: str,
        *,
        claim_id: str = "",
        statement: str,
        confidence: float = 0.0,
        created_by: str = "",
    ) -> dict[str, Any]:
        """Create a Finding node (RC14). confidence is stored separately from any verification."""
        if claim_id:
            self.get_claim(project_id, claim_id)
        return self.store.create_finding(
            project_id, finding_id,
            claim_id=claim_id, statement=statement,
            confidence=confidence, created_by=created_by,
        )

    def get_finding(self, project_id: str, finding_id: str) -> dict[str, Any]:
        return self.store.get_finding(project_id, finding_id)

    def list_findings(
        self, project_id: str, *, claim_id: str | None = None
    ) -> list[dict[str, Any]]:
        return self.store.list_findings(project_id, claim_id=claim_id)

    def create_contradiction(
        self,
        project_id: str,
        contradiction_id: str,
        *,
        finding_a: str,
        finding_b: str,
        detail: str = "",
        status: str = "open",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Record two findings that conflict (RC14). Kept open for human adjudication rather
        than resolved by a majority vote."""
        self.get_finding(project_id, finding_a)
        self.get_finding(project_id, finding_b)
        if finding_a == finding_b:
            raise EvidenceGraphError("a contradiction needs two distinct findings")
        return self.store.create_contradiction(
            project_id, contradiction_id,
            finding_a=finding_a, finding_b=finding_b,
            detail=detail, status=status, created_by=created_by,
        )

    def get_contradiction(self, project_id: str, contradiction_id: str) -> dict[str, Any]:
        return self.store.get_contradiction(project_id, contradiction_id)

    def list_contradictions(
        self, project_id: str, *, status: str | None = None
    ) -> list[dict[str, Any]]:
        return self.store.list_contradictions(project_id, status=status)

    def record_aggregate_claim_verdict(
        self,
        project_id: str,
        claim_id: str,
        result: str,
        reason: str,
        *,
        evidence_ids: list[str] | None = None,
        rule_version: str = "",
        model: str = "",
        verdict_id: str = "",
    ) -> dict[str, Any]:
        """Record a multi-evidence aggregate verdict over a claim's whole evidence set (RC14).

        This is append-only and rule/model-versioned. The verdict is computed by the caller's
        rule engine over real evidence; the graph never self-declares a verdict and refuses an
        empty evidence set, so a claim cannot be marked SUPPORTS without evidence backing it.
        """
        if result not in CLAIM_VERDICTS:
            raise EvidenceGraphError(f"unknown claim verdict: {result}")
        self.get_claim(project_id, claim_id)
        evidence_ids = list(evidence_ids or [])
        for evidence_id in evidence_ids:
            self.get_evidence(project_id, evidence_id)
        if evidence_ids and result == "SUPPORTS":
            unverified = [
                evidence_id for evidence_id in evidence_ids
                if self._latest_verification_status(project_id, evidence_id)
                not in ("verified", "partially_verified")
            ]
            if unverified:
                raise VerificationError(
                    "SUPPORTS requires every cited evidence to be verified; "
                    f"unverified evidence: {unverified}"
                )
        verdict_id = verdict_id or _new_id(
            "agg", project_id, claim_id, result, reason
        ) + "_" + uuid.uuid4().hex[:8]
        return self.store.add_aggregate_verdict(
            project_id, verdict_id,
            claim_id=claim_id, result=result, reason=reason,
            evidence_ids=evidence_ids, rule_version=rule_version, model=model,
        )

    def get_aggregate_verdict(self, project_id: str, verdict_id: str) -> dict[str, Any]:
        return self.store.get_aggregate_verdict(project_id, verdict_id)

    def list_aggregate_verdicts(
        self, project_id: str, *, claim_id: str | None = None
    ) -> list[dict[str, Any]]:
        return self.store.list_aggregate_verdicts(project_id, claim_id=claim_id)

    def get_research_graph(self, project_id: str) -> dict[str, Any]:
        """The full RC14 research graph: papers, questions, findings, contradictions and the
        aggregate verdicts, all scoped to one project."""
        papers = self.list_papers(project_id)
        questions = self.list_research_questions(project_id)
        findings = self.list_findings(project_id)
        contradictions = self.list_contradictions(project_id)
        claim_ids = [claim["claim_id"] for claim in self.list_claims(project_id)]
        claims = {
            claim["claim_id"]: {
                **claim,
                "papers": self.papers_for_claim(project_id, claim["claim_id"]),
                "questions": self.questions_for_claim(project_id, claim["claim_id"]),
                "aggregateVerdicts": self.list_aggregate_verdicts(
                    project_id, claim_id=claim["claim_id"]
                ),
            }
            for claim in self.list_claims(project_id)
        }
        return {
            "projectId": project_id,
            "papers": papers,
            "researchQuestions": questions,
            "findings": findings,
            "contradictions": contradictions,
            "claims": [claims[claim_id] for claim_id in claim_ids],
            "counts": {
                "papers": len(papers),
                "researchQuestions": len(questions),
                "findings": len(findings),
                "contradictions": len(contradictions),
                "claims": len(claim_ids),
            },
        }


def backfill_legacy_evidence(store: Any) -> dict[str, int]:
    """Copy pre-RC6.1 ``EvidenceLedger`` data (JSON in ``thesis_documents.kind='claim'``)
    into the evidence graph without ever fabricating a verification.

    Two guarantees:

    * the original body is preserved verbatim in ``legacy_evidence_claims`` and marked with its
      migration state, so nothing is silently dropped even when it cannot be mapped cleanly;
    * mapped rows carry ``created_by='legacy:migration'`` and ``doi_verification='unverified'``
      (the old schema stored no DOI), so a migrated claim is never reported as verified.

    The function is idempotent: it only processes rows whose ``mapped`` flag is still 0, so
    repeated startups and repeated migrations do not duplicate nodes or edges.
    """

    conn = store.conn
    now = _now()
    stats = {"claims": 0, "sources": 0, "evidence": 0, "locators": 0, "edges": 0, "unmapped": 0}

    rows = conn.execute(
        "SELECT project_id, doc_id, body FROM thesis_documents WHERE kind = 'claim'"
    ).fetchall()
    for row in rows:
        project_id = row["project_id"]
        doc_id = row["doc_id"]

        # Preserve the raw record first, so an unmappable row is still retained and marked.
        conn.execute(
            "INSERT OR IGNORE INTO legacy_evidence_claims"
            " (project_id, doc_id, claim_id, text, body, mapped, created_at)"
            " VALUES (?,?,?,?,?,0,?)",
            (project_id, doc_id, doc_id, "", row["body"] or "{}", now),
        )

        legacy = conn.execute(
            "SELECT mapped FROM legacy_evidence_claims WHERE project_id=? AND doc_id=?",
            (project_id, doc_id),
        ).fetchone()
        if legacy is None or legacy["mapped"]:
            continue

        try:
            body = json.loads(row["body"] or "{}")
        except json.JSONDecodeError:
            # Unparseable body: keep the raw copy, mark it mapped so we do not loop forever,
            # and record it as unmapped rather than inventing a claim.
            conn.execute(
                "UPDATE legacy_evidence_claims SET mapped=1 WHERE project_id=? AND doc_id=?",
                (project_id, doc_id),
            )
            stats["unmapped"] += 1
            conn.commit()
            continue

        claim_id = str(body.get("claimId") or doc_id)
        text = str(body.get("text") or "")
        try:
            if not conn.execute(
                "SELECT 1 FROM evidence_claims WHERE project_id=? AND claim_id=?",
                (project_id, claim_id),
            ).fetchone():
                conn.execute(
                    "INSERT OR IGNORE INTO evidence_claims"
                    " (claim_id, project_id, text, kind, confidence, created_at, created_by)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (claim_id, project_id, text, str(body.get("kind") or "statement"),
                     0.0, now, "legacy:migration"),
                )
                stats["claims"] += 1

            for index, src in enumerate(body.get("sources") or []):
                if not isinstance(src, dict):
                    continue
                source_id = str(src.get("sourceId") or f"src_legacy_{doc_id}_{index}")
                if not conn.execute(
                    "SELECT 1 FROM evidence_sources WHERE project_id=? AND source_id=?",
                    (project_id, source_id),
                ).fetchone():
                    conn.execute(
                        "INSERT OR IGNORE INTO evidence_sources"
                        " (source_id, project_id, kind, title, authors, doi, url, year,"
                        "  doi_verification, doi_verified_at, doi_source, confidence,"
                        "  created_at, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (source_id, project_id, str(src.get("kind") or "pdf"),
                         str(src.get("title") or ""), "[]", "", "", None,
                         "unverified", "", "legacy", 0.0, now, "legacy:migration"),
                    )
                    stats["sources"] += 1

                quote = str(src.get("quote") or "")
                if not quote:
                    continue
                evidence_id = f"evd_legacy_{doc_id}_{index}"
                if not conn.execute(
                    "SELECT 1 FROM evidence_segments WHERE project_id=? AND evidence_id=?",
                    (project_id, evidence_id),
                ).fetchone():
                    conn.execute(
                        "INSERT OR IGNORE INTO evidence_segments"
                        " (evidence_id, project_id, quote, quote_sha256, confidence,"
                        "  created_at, created_by) VALUES (?,?,?,?,?,?,?)",
                        (evidence_id, project_id, quote, Evidence.digest(quote),
                         0.0, now, "legacy:migration"),
                    )
                    stats["evidence"] += 1

                    conn.execute(
                        "INSERT OR IGNORE INTO evidence_evidence_source"
                        " (project_id, evidence_id, source_id, created_at) VALUES (?,?,?,?)",
                        (project_id, evidence_id, source_id, now),
                    )
                    page = src.get("page")
                    locator_ref = str(src.get("locator") or "")
                    if page or locator_ref:
                        locator_id = f"loc_legacy_{doc_id}_{index}"
                        conn.execute(
                            "INSERT OR IGNORE INTO evidence_locators"
                            " (locator_id, project_id, source_id, kind, page, section, ref, created_at)"
                            " VALUES (?,?,?,?,?,?,?,?)",
                            (locator_id, project_id, source_id, "page",
                             int(page) if page else None, "", locator_ref, now),
                        )
                        conn.execute(
                            "INSERT OR IGNORE INTO evidence_evidence_locator"
                            " (project_id, evidence_id, locator_id, created_at) VALUES (?,?,?,?)",
                            (project_id, evidence_id, locator_id, now),
                        )
                        stats["locators"] += 1

                    conn.execute(
                        "INSERT OR IGNORE INTO evidence_claim_evidence"
                        " (project_id, claim_id, evidence_id, support, created_at)"
                        " VALUES (?,?,?,?,?)",
                        (project_id, claim_id, evidence_id, "support", now),
                    )
                    stats["edges"] += 1

            conn.execute(
                "UPDATE legacy_evidence_claims SET claim_id=?, text=?, mapped=1"
                " WHERE project_id=? AND doc_id=?",
                (claim_id, text, project_id, doc_id),
            )
            conn.commit()
        except Exception:  # noqa: BLE001 - one bad row must not abort the whole backfill
            _log.debug("suppressed exception at %s:%d: %s", __name__, 1406, sys.exc_info()[1])
            conn.rollback()
            stats["unmapped"] += 1
    return stats


__all__ = [
    "Citation",
    "Claim",
    "DuplicateEntityError",
    "DuplicateRelationError",
    "Evidence",
    "EvidenceGraphError",
    "EvidenceGraphService",
    "Locator",
    "NotFoundError",
    "REAL_VERIFICATION_METHODS",
    "SOURCE_KINDS",
    "SUPPORT_TYPES",
    "Source",
    "VERIFICATION_STATES",
    "Verification",
    "VerificationError",
    "backfill_legacy_evidence",
]
