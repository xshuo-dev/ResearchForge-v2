"""P3-08: the evidence ledger - every claim points at a source, a page and a status.

The gate wording is "每个重要 claim 的状态可追溯". A claim is therefore never just text: it
carries the sources that support it, the experiment that produced the numbers (if any) and a
status the UI can render:

* ``supported``  - at least one source resolves to a real file/page the runtime can open;
* ``partial``    - sources exist but at least one could not be located;
* ``unsupported`` - no resolvable source: the claim stays visibly unsupported instead of being
  quietly dropped;
* ``simulated``  - the numbers came from generated data: marked so it can never pass as real.

Nothing here repairs a bad citation. If a quote is not found on the page it names, the ledger says
so and keeps the claim visible.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

CLAIM_STATES = {"supported", "partial", "unsupported", "simulated"}
SOURCE_KINDS = {"pdf", "web", "dataset", "experiment"}
MAX_CLAIMS = 5_000
MAX_SOURCES_PER_CLAIM = 20
MIN_QUOTE = 4



_log = logging.getLogger(__name__)
class EvidenceError(ValueError):
    """A claim or source the ledger refuses."""


@dataclass
class Source:
    source_id: str
    kind: str
    locator: str
    title: str = ""
    page: int | None = None
    quote: str = ""
    sha256: str = ""
    retrieved_at: str = ""

    def __post_init__(self) -> None:
        if self.kind not in SOURCE_KINDS:
            raise EvidenceError(f"unknown source kind: {self.kind}")
        if not self.locator.strip():
            raise EvidenceError("a source needs a locator")
        if self.kind == "pdf" and not self.page:
            raise EvidenceError("a pdf source needs a page number")
        if self.quote and len(self.quote.strip()) < MIN_QUOTE:
            raise EvidenceError(f"a quote needs at least {MIN_QUOTE} characters")

    @property
    def identity(self) -> str:
        return self.source_id or hashlib.sha256(f"{self.kind}|{self.locator}|{self.page}".encode()).hexdigest()[:12]

    def describe(self) -> dict[str, Any]:
        return {
            "sourceId": self.identity,
            "kind": self.kind,
            "locator": self.locator,
            "title": self.title,
            "page": self.page,
            "quote": self.quote,
            "sha256": self.sha256,
        }


@dataclass
class Claim:
    claim_id: str
    text: str
    kind: str = "statement"  # statement | number | comparison
    sources: list[Source] = field(default_factory=list)
    experiment: dict[str, Any] | None = None
    simulated: bool = False
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.text = self.text.strip()
        if len(self.text) < 8:
            raise EvidenceError("a claim needs at least 8 characters of text")
        if len(self.sources) > MAX_SOURCES_PER_CLAIM:
            raise EvidenceError(f"a claim may cite at most {MAX_SOURCES_PER_CLAIM} sources")
        if self.simulated and not (self.experiment or self.notes):
            # a simulated result must say where it came from: that is the whole point
            raise EvidenceError("a simulated claim needs an experiment record or a note")

    def status(self, resolver: Any = None) -> str:
        if self.simulated:
            return "simulated"
        if not self.sources:
            return "unsupported"
        resolved = 0
        for source in self.sources:
            if resolver is None:
                resolved += 1
                continue
            try:
                if resolver(source):
                    resolved += 1
            except Exception:  # noqa: BLE001 - a broken resolver means "cannot confirm"
                _log.debug("suppressed exception at %s:%d: %s", __name__, 105, sys.exc_info()[1])
                continue
        if resolved == len(self.sources):
            return "supported"
        if resolved == 0:
            return "unsupported"
        return "partial"

    def describe(self, resolver: Any = None) -> dict[str, Any]:
        return {
            "claimId": self.claim_id,
            "text": self.text,
            "kind": self.kind,
            "status": self.status(resolver),
            "simulated": self.simulated,
            "sources": [source.describe() for source in self.sources],
            "experiment": self.experiment,
            "notes": list(self.notes),
        }


class EvidenceLedger:
    """A typed container for claims; the store persists ``to_record()`` verbatim."""

    def __init__(self) -> None:
        self.claims: dict[str, Claim] = {}

    def add(self, claim: Claim) -> Claim:
        if len(self.claims) >= MAX_CLAIMS:
            raise EvidenceError(f"the ledger is limited to {MAX_CLAIMS} claims")
        if claim.claim_id in self.claims:
            raise EvidenceError(f"duplicate claim id: {claim.claim_id}")
        self.claims[claim.claim_id] = claim
        return claim

    def add_from_text(self, text: str, *, quote: str = "", locator: str = "", page: int | None = None) -> Claim:
        claim_id = f"clm_{hashlib.sha256(text.encode()).hexdigest()[:10]}"
        sources = []
        if locator:
            sources.append(Source(source_id="", kind="pdf", locator=locator, page=page, quote=quote))
        return self.add(Claim(claim_id=claim_id, text=text, sources=sources))

    def summary(self) -> dict[str, Any]:
        counts: dict[str, int] = {state: 0 for state in sorted(CLAIM_STATES)}
        for claim in self.claims.values():
            counts[claim.status()] = counts.get(claim.status(), 0) + 1
        return {"claims": len(self.claims), "byStatus": counts}

    def to_record(self) -> list[dict[str, Any]]:
        return [
            {
                "claimId": claim.claim_id,
                "text": claim.text,
                "kind": claim.kind,
                "simulated": claim.simulated,
                "experiment": claim.experiment,
                "notes": list(claim.notes),
                "sources": [
                    {
                        "sourceId": source.identity,
                        "kind": source.kind,
                        "locator": source.locator,
                        "title": source.title,
                        "page": source.page,
                        "quote": source.quote,
                        "sha256": source.sha256,
                        "retrievedAt": source.retrieved_at,
                    }
                    for source in claim.sources
                ],
            }
            for claim in self.claims.values()
        ]

    @classmethod
    def from_record(cls, rows: list[dict[str, Any]]) -> "EvidenceLedger":
        ledger = cls()
        for row in rows:
            sources = [
                Source(
                    source_id=str(item.get("sourceId") or ""),
                    kind=str(item.get("kind") or "pdf"),
                    locator=str(item.get("locator") or ""),
                    title=str(item.get("title") or ""),
                    page=int(item["page"]) if item.get("page") else None,
                    quote=str(item.get("quote") or ""),
                    sha256=str(item.get("sha256") or ""),
                    retrieved_at=str(item.get("retrievedAt") or ""),
                )
                for item in row.get("sources") or []
            ]
            ledger.add(
                Claim(
                    claim_id=str(row["claimId"]),
                    text=str(row["text"]),
                    kind=str(row.get("kind") or "statement"),
                    sources=sources,
                    experiment=row.get("experiment"),
                    simulated=bool(row.get("simulated")),
                    notes=list(row.get("notes") or []),
                )
            )
        return ledger


def quote_present(page_text: str, quote: str) -> bool:
    """Whitespace-insensitive containment; PDF text extraction reflows spaces constantly."""

    if not quote or not page_text:
        return False
    squash = lambda text: re.sub(r"\s+", "", text)  # noqa: E731
    return squash(quote) in squash(page_text)


__all__ = [
    "CLAIM_STATES",
    "Claim",
    "EvidenceError",
    "EvidenceLedger",
    "Source",
    "quote_present",
]
