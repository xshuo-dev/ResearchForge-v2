"""Zotero library import/export (RC22, closes the audit's LIT-05 gap).

Two directions, both real:

* **import** — read a Zotero export. The CSL-JSON format ("File → Export
  Library → CSL JSON") is the supported interchange: it needs no API key and
  carries DOIs, titles, creators and venues. Zotero Web API import is also
  supported with a user id + key (`https://api.zotero.org/users/<id>/items`).
* **export** — write the project's collected literature as CSL-JSON so it can
  be dragged back into Zotero.

Nothing is fabricated: an item without a usable title is skipped and reported;
a failed network fetch raises instead of returning an empty library.
"""

from __future__ import annotations
import logging
import sys

import json
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

ZOTERO_API = "https://api.zotero.org"

# CSL type -> our kind
_TYPE_MAP = {
    "journal-article": "journal",
    "article-journal": "journal",
    "book": "book",
    "book-section": "chapter",
    "chapter": "chapter",
    "thesis": "thesis",
    "report": "report",
    "conference-paper": "conference",
    "paper-conference": "conference",
    "dataset": "dataset",
    "webpage": "web",
}



_log = logging.getLogger(__name__)
class ZoteroError(RuntimeError):
    pass


@dataclass(frozen=True)
class ZoteroItem:
    title: str
    doi: str
    year: int | None
    venue: str
    kind: str
    creators: list[str]
    abstract: str
    url: str

    def describe(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "doi": self.doi,
            "year": self.year,
            "venue": self.venue,
            "kind": self.kind,
            "creators": self.creators,
            "abstract": self.abstract[:300],
            "url": self.url,
        }


def _year_of(item: dict[str, Any]) -> int | None:
    issued = item.get("issued") or {}
    parts = issued.get("date-parts") or []
    if parts and isinstance(parts[0], list) and parts[0]:
        try:
            return int(parts[0][0])
        except (TypeError, ValueError):
            return None
    raw = str(item.get("issued", "") or "")
    digits = "".join(ch for ch in raw[:4] if ch.isdigit())
    return int(digits) if len(digits) == 4 else None


def _creators_of(item: dict[str, Any]) -> list[str]:
    names: list[str] = []
    creators = item.get("creator") or item.get("author") or item.get("authors") or []
    if isinstance(creators, dict):
        creators = [creators]
    for creator in creators:
        if isinstance(creator, dict):
            name = creator.get("family") or creator.get("name") or ""
            given = creator.get("given") or ""
            names.append(f"{given} {name}".strip() if given else str(name))
        elif isinstance(creator, str):
            names.append(creator)
    return names


def parse_csl_json(raw: str | bytes) -> tuple[list[ZoteroItem], list[str]]:
    """Parse one CSL-JSON export. Returns (items, skipped_reasons)."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ZoteroError(f"the file is not valid CSL-JSON: {error}") from error
    if isinstance(payload, dict):
        payload = payload.get("items") or []
    if not isinstance(payload, list):
        raise ZoteroError("CSL-JSON must be an array of items")

    items: list[ZoteroItem] = []
    skipped: list[str] = []
    for index, entry in enumerate(payload):
        if not isinstance(entry, dict):
            skipped.append(f"item {index}: not an object")
            continue
        title = str(entry.get("title") or "").strip()
        if not title:
            skipped.append(f"item {index}: no title")
            continue
        doi = str(entry.get("DOI") or entry.get("doi") or "").strip().lower()
        if doi.startswith("https://doi.org/"):
            doi = doi[len("https://doi.org/"):]
        items.append(
            ZoteroItem(
                title=title,
                doi=doi,
                year=_year_of(entry),
                venue=str(entry.get("container-title") or "")[:200],
                kind=_TYPE_MAP.get(str(entry.get("type") or ""), "journal"),
                creators=_creators_of(entry)[:20],
                abstract=str(entry.get("abstract") or "")[:2000],
                url=str(entry.get("URL") or entry.get("url") or ""),
            )
        )
    return items, skipped


def fetch_library_items(
    user_id: str,
    api_key: str,
    *,
    limit: int = 100,
    tag: str | None = None,
    urlopen: Callable[..., Any] | None = None,
) -> tuple[list[ZoteroItem], list[str]]:
    """Pull items from the Zotero Web API (top-level items, newest first)."""
    if not user_id or not api_key:
        raise ZoteroError("a Zotero user id and API key are both required")
    limit = max(1, min(int(limit), 100))
    query = f"limit={limit}&format=csljson&itemType=-attachment"
    if tag:
        query += f"&tag={urllib.request.quote(tag)}"
    url = f"{ZOTERO_API}/users/{user_id}/items?{query}"
    request = urllib.request.Request(
        url,
        headers={"Zotero-API-Key": api_key, "Accept": "application/json"},
        method="GET",
    )
    opener = urlopen or urllib.request.urlopen
    try:
        with opener(request, timeout=30) as response:  # noqa: S310 - fixed https host
            raw = response.read(8 * 1024 * 1024)
    except Exception as error:  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 163, sys.exc_info()[1])
        raise ZoteroError(f"the Zotero API request failed: {error}") from error
    return parse_csl_json(raw)


def to_csl_json(items: Sequence[dict[str, Any]]) -> str:
    """Export project literature rows as a CSL-JSON array Zotero can import.

    Accepts the shape the literature collector stores: title/doi/year/venue/kind
    (missing fields stay missing — nothing is invented).
    """
    csl: list[dict[str, Any]] = []
    for item in items:
        title = str(item.get("title") or item.get("name") or "").strip()
        if not title:
            continue
        authors = item.get("creators") or item.get("authors") or []
        entry: dict[str, Any] = {
            "type": _TYPE_MAP.get(str(item.get("kind") or "journal"), "article-journal"),
            "title": title,
        }
        if authors:
            entry["author"] = [
                {"literal": str(name)} if " " not in str(name) else {"family": str(name).split()[-1],
                                                                    "given": " ".join(str(name).split()[:-1])}
                for name in authors
            ]
        doi = str(item.get("doi") or "").strip()
        if doi:
            entry["DOI"] = doi.removeprefix("https://doi.org/")
        year = item.get("year")
        if year:
            entry["issued"] = {"date-parts": [[int(year)]]}
        venue = str(item.get("venue") or item.get("container_title") or "")
        if venue:
            entry["container-title"] = venue
        url = str(item.get("url") or "")
        if url:
            entry["URL"] = url
        csl.append(entry)
    return json.dumps(csl, ensure_ascii=False, indent=2)


from typing import Sequence  # noqa: E402  (used in annotations above)

__all__ = [
    "ZOTERO_API",
    "ZoteroError",
    "ZoteroItem",
    "fetch_library_items",
    "parse_csl_json",
    "to_csl_json",
]
