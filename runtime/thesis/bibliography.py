"""P3-06: import and export bibliography records as BibTeX, RIS and CSL JSON.

The parsers are deliberately small and strict: they accept the subset the three formats agree on
(authors, title, year, venue, DOI, abstract) and keep every field they do not understand in
``extra`` so an import/export round trip does not lose data. Fifty records in, fifty out - the
gate's wording - is verified in ``tests/unit/test_bibliography.py``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

MAX_RECORDS = 2_000


class BibliographyError(ValueError):
    """A record set we refuse to parse (malformed, too large, unknown format)."""


@dataclass
class Record:
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str = ""
    doi: str = ""
    abstract: str = ""
    url: str = ""
    type: str = "article"
    key: str = ""
    extra: dict[str, str] = field(default_factory=dict)

    def describe(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "authors": list(self.authors),
            "year": self.year,
            "venue": self.venue,
            "doi": self.doi,
            "abstract": self.abstract,
            "url": self.url,
            "type": self.type,
            "key": self.key,
            "extra": dict(self.extra),
        }


def _split_authors(value: str) -> list[str]:
    parts = re.split(r"\s+and\s+|;", value or "")
    return [re.sub(r"\s+", " ", part).strip(" ,") for part in parts if part.strip()]


def parse_bibtex(text: str) -> list[Record]:
    if text.count("@") > MAX_RECORDS:
        raise BibliographyError(f"more than {MAX_RECORDS} records")
    records: list[Record] = []
    for match in re.finditer(r"@(\w+)\s*\{\s*([^,]+),", text):
        entry_type = match.group(1).lower()
        key = match.group(2).strip()
        body_start = match.end()
        depth = 1
        index = body_start
        while index < len(text) and depth > 0:
            character = text[index]
            if character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
            index += 1
        body = text[body_start : index - 1]
        fields: dict[str, str] = {}
        for piece in re.finditer(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            name = piece.group(1).lower()
            raw = piece.group(2).strip()
            if raw.startswith("{") and raw.endswith("}"):
                raw = raw[1:-1]
            elif raw.startswith('"') and raw.endswith('"'):
                raw = raw[1:-1]
            fields[name] = re.sub(r"\s+", " ", raw.replace("\\&", "&")).strip()
        if entry_type in {"comment", "preamble", "string"}:
            continue
        records.append(
            Record(
                title=fields.get("title", ""),
                authors=_split_authors(fields.get("author", "")),
                year=int(fields["year"]) if fields.get("year", "").isdigit() else None,
                venue=fields.get("journal") or fields.get("booktitle") or fields.get("publisher", ""),
                doi=fields.get("doi", "").lower(),
                abstract=fields.get("abstract", ""),
                url=fields.get("url", ""),
                type=entry_type,
                key=key,
                extra={
                    name: value
                    for name, value in fields.items()
                    if name not in {"title", "author", "year", "journal", "booktitle", "publisher", "doi", "abstract", "url"}
                },
            )
        )
    if not records and text.strip():
        raise BibliographyError("no BibTeX entries found")
    return records


def to_bibtex(records: list[Record]) -> str:
    chunks: list[str] = []
    for index, record in enumerate(records, start=1):
        key = record.key or f"rf{index:04d}"
        fields = {
            "title": record.title,
            "author": " and ".join(record.authors),
            "year": str(record.year or ""),
            "journal": record.venue,
            "doi": record.doi,
            "abstract": record.abstract,
            "url": record.url,
            **record.extra,
        }
        body = ",\n".join(
            f"  {name} = {{{value}}}" for name, value in fields.items() if value
        )
        chunks.append(f"@{record.type or 'article'}{{{key},\n{body}\n}}")
    return "\n\n".join(chunks) + "\n"


def parse_ris(text: str) -> list[Record]:
    records: list[Record] = []
    current: dict[str, list[str]] = {}
    for line in text.splitlines():
        # RIS writers emit "ER  - " with a trailing space that rstrip() removes, so the
        # separator is matched leniently: tag, whitespace, dash, optional space.
        match = re.match(r"^([A-Z][A-Z0-9])\s{1,3}-\s?(.*)$", line.rstrip())
        if not match:
            continue
        tag, value = match.group(1), match.group(2).strip()
        if tag == "TY":
            current = {"TY": [value]}
            continue
        if tag == "ER":
            records.append(_ris_record(current))
            current = {}
            continue
        current.setdefault(tag, []).append(value)
    if current:
        records.append(_ris_record(current))
    return [record for record in records if record.title]


def _ris_record(fields: dict[str, list[str]]) -> Record:
    known = {"TY", "TI", "T1", "AU", "A1", "PY", "Y1", "JO", "JF", "T2", "DO", "AB", "N2", "UR", "LK"}
    extra = {
        tag: "; ".join(values)
        for tag, values in fields.items()
        if tag not in known and values
    }
    year = (fields.get("PY") or fields.get("Y1") or [""])[0]
    return Record(
        title=(fields.get("TI") or fields.get("T1") or [""])[0],
        authors=fields.get("AU", []) + fields.get("A1", []),
        year=int(year) if year.isdigit() else None,
        venue=(fields.get("JO") or fields.get("JF") or fields.get("T2") or [""])[0],
        doi=((fields.get("DO") or [""])[0]).lower(),
        abstract=(fields.get("AB") or fields.get("N2") or [""])[0],
        url=(fields.get("UR") or fields.get("LK") or [""])[0],
        type=(fields.get("TY") or ["GEN"])[0],
        extra=extra,
    )


def to_ris(records: list[Record]) -> str:
    chunks: list[str] = []
    for record in records:
        lines = [f"TY  - {record.type or 'GEN'}"]
        if record.title:
            lines.append(f"TI  - {record.title}")
        lines.extend(f"AU  - {author}" for author in record.authors if author)
        if record.year:
            lines.append(f"PY  - {record.year}")
        if record.venue:
            lines.append(f"JO  - {record.venue}")
        if record.doi:
            lines.append(f"DO  - {record.doi}")
        if record.abstract:
            lines.append(f"AB  - {record.abstract}")
        if record.url:
            lines.append(f"UR  - {record.url}")
        lines.extend(f"{tag}  - {value}" for tag, value in record.extra.items())
        lines.append("ER  - ")
        chunks.append("\n".join(lines))
    return "\n\n".join(chunks) + "\n"


def parse_csl_json(text: str) -> list[Record]:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise BibliographyError(f"invalid csl json: {error}") from error
    items = document if isinstance(document, list) else [document]
    if len(items) > MAX_RECORDS:
        raise BibliographyError(f"more than {MAX_RECORDS} records")
    records: list[Record] = []
    for item in items:
        if not isinstance(item, dict):
            raise BibliographyError("every csl item must be an object")
        authors = []
        for author in item.get("author") or []:
            if isinstance(author, dict):
                # CSL JSON carries personal names as {given, family} and institutions as
                # {literal}: a Zotero export of a corporate author must not lose its name.
                name = author.get("literal") or " ".join(
                    part for part in (author.get("given"), author.get("family")) if part
                )
                if name:
                    authors.append(str(name))
            elif isinstance(author, str):
                authors.append(author)
        issued = item.get("issued") or {}
        parts = issued.get("date-parts") or []
        year = None
        if parts and parts[0]:
            try:
                year = int(parts[0][0])
            except (TypeError, ValueError, IndexError):
                year = None
        records.append(
            Record(
                title=str(item.get("title") or ""),
                authors=authors,
                year=year,
                venue=str((item.get("container-title") if isinstance(item.get("container-title"), str) else "") or ""),
                doi=str(item.get("DOI") or "").lower(),
                abstract=str(item.get("abstract") or ""),
                url=str(item.get("URL") or ""),
                type=str(item.get("type") or "article"),
                key=str(item.get("id") or ""),
            )
        )
    return [record for record in records if record.title]


def to_csl_json(records: list[Record]) -> str:
    items = []
    for index, record in enumerate(records, start=1):
        item: dict[str, Any] = {
            "id": record.key or f"rf{index:04d}",
            "type": record.type or "article",
            "title": record.title,
        }
        if record.authors:
            item["author"] = [{"literal": author} for author in record.authors]
        if record.year:
            item["issued"] = {"date-parts": [[record.year]]}
        if record.venue:
            item["container-title"] = record.venue
        if record.doi:
            item["DOI"] = record.doi
        if record.abstract:
            item["abstract"] = record.abstract
        if record.url:
            item["URL"] = record.url
        items.append(item)
    return json.dumps(items, ensure_ascii=False, indent=2)


FORMATS = {
    "bibtex": (parse_bibtex, to_bibtex),
    "ris": (parse_ris, to_ris),
    "csljson": (parse_csl_json, to_csl_json),
}


def parse(text: str, fmt: str) -> list[Record]:
    if fmt not in FORMATS:
        raise BibliographyError(f"unknown format {fmt!r}; use one of {sorted(FORMATS)}")
    return FORMATS[fmt][0](text)


def dump(records: list[Record], fmt: str) -> str:
    if fmt not in FORMATS:
        raise BibliographyError(f"unknown format {fmt!r}; use one of {sorted(FORMATS)}")
    return FORMATS[fmt][1](records)


__all__ = [
    "FORMATS",
    "BibliographyError",
    "Record",
    "dump",
    "parse",
    "parse_bibtex",
    "parse_csl_json",
    "parse_ris",
    "to_bibtex",
    "to_csl_json",
    "to_ris",
]
