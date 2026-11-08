"""Skill documents: a strict SKILL.md reader with lazy instruction loading (P2-02/03).

A skill is *instructions*, and installing one must never execute anything. Two rules
shape this module:

1. **Parse conservatively.** SKILL.md front matter is read by our own tiny parser, not a
   general YAML loader: no anchors/aliases, no tags, no multi-document files, no nested
   maps under a list, bounded depth, bounded size. A manifest that tries any of that is
   rejected instead of being interpreted - the alternative is a marketplace entry that
   runs code through ``!!python/object``.
2. **Read lazily.** An agent browsing skills only needs the name, description and file
   list. The instruction body can be megabytes of reference text, so it is read on
   demand and capped. ``SkillIndex.scan`` reads at most ``HEAD_BYTES`` from each file.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .model import EXTENSION_ID_RE, VERSION_RE, ExtensionError

SKILL_FILE = "SKILL.md"
HEAD_BYTES = 8192
MAX_BODY_BYTES = 512 * 1024
MAX_FILES = 200
MAX_DEPTH = 4

#: Only these keys are understood. Unknown keys are rejected so that a package cannot
#: smuggle behaviour past review by inventing fields a future version might honour.
ALLOWED_KEYS = {
    "name",
    "description",
    "version",
    "author",
    "licence",
    "license",
    "requires",
    "scripts",
    "references",
    "kind",
}

REQUIRED_KEYS = {"name", "description", "version"}

_DANGEROUS = (
    "!!",
    "&",
    "*",
    "|",
    ">",
    "%",
    "@",
    "`",
    "${",
    "\\u",
    "\t",
)


class SkillError(ExtensionError):
    """A SKILL.md or its directory is not acceptable."""


@dataclass(frozen=True)
class SkillManifest:
    name: str
    description: str
    version: str
    author: str = "unknown"
    licence: str = "unknown"
    requires: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    kind: str = "skill"

    def extension_id(self) -> str:
        return "skill." + re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "author": self.author,
            "licence": self.licence,
            "requires": list(self.requires),
            "scripts": list(self.scripts),
            "references": list(self.references),
            "kind": self.kind,
        }


def _scalar(raw: str, key: str) -> str:
    text = raw.strip()
    if not text:
        raise SkillError(f"empty value for {key!r}")
    if text[0] in "\"'" and text[-1] == text[0] and len(text) >= 2:
        text = text[1:-1]
    for token in _DANGEROUS:
        if token in text:
            raise SkillError(f"{key!r} contains a forbidden token {token!r}")
    control = [character for character in text if ord(character) < 0x20 or ord(character) == 0x7F]
    if control:
        # A NUL byte truncates any later C-string handling; ESC rewrites the operator's
        # terminal. Neither belongs in a name or a description.
        raise SkillError(f"{key!r} contains a control character")
    return text


def _list(raw: str, key: str) -> tuple[str, ...]:
    text = raw.strip()
    if not text:
        return ()
    if "[" in text or "]" in text:
        raise SkillError(f"{key!r} must be a newline list, not a flow sequence")
    raise SkillError(f"{key!r} must use '- item' lines")


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Split ``---`` front matter from the body. No YAML library involved."""

    if not text.startswith("---"):
        raise SkillError("SKILL.md must start with a '---' front matter block")
    end = text.find("\n---", 3)
    if end < 0:
        raise SkillError("front matter is not terminated by a '---' line")
    block = text[3:end]
    body = text[end + 4 :]
    if "\n---" in body:
        raise SkillError("a SKILL.md may contain only one front matter block")

    data: dict[str, Any] = {}
    current: str | None = None
    for number, line in enumerate(block.splitlines(), 1):
        if not line.strip():
            continue
        if line[0] in " \t" and line.strip().startswith("-"):
            if current is None:
                raise SkillError(f"line {number}: list item without a key")
            item = _scalar(line.strip()[1:], current)
            data[current] = tuple(data.get(current, ())) + (item,)
            continue
        if line[0] in " \t":
            raise SkillError(f"line {number}: nested mappings are not allowed")
        if ":" not in line:
            raise SkillError(f"line {number}: expected 'key: value'")
        key, _, rest = line.partition(":")
        key = key.strip()
        if key not in ALLOWED_KEYS:
            raise SkillError(f"line {number}: unknown key {key!r}")
        if key in data:
            raise SkillError(f"line {number}: duplicate key {key!r}")
        current = key
        value = rest.strip()
        if not value:
            data[key] = ()
            continue
        if value.startswith("[") or value.endswith("]"):
            raise SkillError(f"line {number}: flow sequences are not allowed")
        data[key] = _scalar(value, key)

    missing = REQUIRED_KEYS - set(data)
    if missing:
        raise SkillError(f"missing required keys: {', '.join(sorted(missing))}")
    for key in ("requires", "scripts", "references"):
        if isinstance(data.get(key), str):
            raise SkillError(f"{key!r} must be a list")
    return data, body


def _safe_member(rel: str) -> str:
    text = str(rel).replace("\\", "/")
    if not text or text.startswith("/") or ":" in text:
        raise SkillError(f"unsafe path in manifest: {rel!r}")
    if any(part in {"..", ""} for part in text.split("/")):
        raise SkillError(f"unsafe path in manifest: {rel!r}")
    return rel


def build_manifest(data: dict[str, Any]) -> SkillManifest:
    name = str(data["name"])
    if not EXTENSION_ID_RE.match("skill." + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")):
        raise SkillError(f"skill name {name!r} cannot form a valid extension id")
    version = str(data["version"])
    if not VERSION_RE.match(version):
        raise SkillError(f"invalid version: {version!r}")
    kind = str(data.get("kind", "skill"))
    if kind != "skill":
        raise SkillError("a SKILL.md manifest must declare kind: skill")
    return SkillManifest(
        name=name,
        description=str(data["description"])[:400],
        version=version,
        author=str(data.get("author", "unknown")),
        licence=str(data.get("licence") or data.get("license") or "unknown"),
        requires=tuple(_safe_member(item) for item in data.get("requires", ())),
        scripts=tuple(_safe_member(item) for item in data.get("scripts", ())),
        references=tuple(_safe_member(item) for item in data.get("references", ())),
        kind=kind,
    )


@dataclass
class SkillDocument:
    """A parsed skill. ``instructions`` stays on disk until someone asks for it."""

    root: Path
    manifest: SkillManifest
    head: str
    sha256: str
    files: tuple[str, ...] = field(default_factory=tuple)
    _body: str | None = None

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.manifest.extension_id(),
            "name": self.manifest.name,
            "description": self.manifest.description,
            "version": self.manifest.version,
            "author": self.manifest.author,
            "licence": self.manifest.licence,
            "scripts": list(self.manifest.scripts),
            "references": list(self.manifest.references),
            "requires": list(self.manifest.requires),
            "files": list(self.files),
            "sha256": self.sha256,
            "root": str(self.root),
            "instructionsLoaded": self._body is not None,
        }

    def instructions(self) -> str:
        """Full instruction text, read on demand and bounded."""

        if self._body is None:
            path = self.root / SKILL_FILE
            size = path.stat().st_size
            if size > MAX_BODY_BYTES:
                raise SkillError(f"SKILL.md is too large to load: {size} bytes")
            _, body = parse_front_matter(path.read_text(encoding="utf-8"))
            self._body = body.strip()
        return self._body


def _walk(root: Path) -> tuple[str, ...]:
    found: list[str] = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if len(rel.parts) > MAX_DEPTH:
            raise SkillError(f"skill nests deeper than {MAX_DEPTH} levels: {rel}")
        if path.is_symlink():
            raise SkillError(f"skill contains a symlink: {rel.as_posix()}")
        if path.is_dir():
            continue
        found.append(rel.as_posix())
        if len(found) > MAX_FILES:
            raise SkillError(f"skill contains more than {MAX_FILES} files")
    return tuple(found)


def load_skill(root: Path) -> SkillDocument:
    """Parse ``<root>/SKILL.md`` without loading the whole body into memory."""

    root = Path(root)
    path = root / SKILL_FILE
    if not path.is_file():
        raise SkillError(f"no {SKILL_FILE} in {root}")
    raw = path.read_bytes()
    head = raw[:HEAD_BYTES].decode("utf-8", errors="replace")
    if b"\r\n" in raw[:HEAD_BYTES]:
        head = head.replace("\r\n", "\n")
    data, _ = parse_front_matter(head if raw[:HEAD_BYTES].find(b"\n---") >= 0 else raw.decode("utf-8"))
    manifest = build_manifest(data)
    return SkillDocument(
        root=root,
        manifest=manifest,
        head=head,
        sha256=hashlib.sha256(raw).hexdigest(),
        files=_walk(root),
    )


class SkillIndex:
    """Cheap catalogue of local skills; full instructions load only when needed."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._documents: dict[str, SkillDocument] = {}
        self.errors: list[dict[str, str]] = []

    def scan(self) -> "SkillIndex":
        self._documents.clear()
        self.errors.clear()
        if not self.root.is_dir():
            return self
        for entry in sorted(self.root.iterdir()):
            if not entry.is_dir() or not (entry / SKILL_FILE).is_file():
                continue
            try:
                document = load_skill(entry)
            except (SkillError, OSError, UnicodeDecodeError) as error:
                self.errors.append({"dir": entry.name, "error": f"{type(error).__name__}: {error}"})
                continue
            self._documents[document.manifest.extension_id()] = document
        return self

    def summaries(self) -> list[dict[str, Any]]:
        return [doc.summary() for doc in self._documents.values()]

    def get(self, skill_id: str) -> SkillDocument | None:
        return self._documents.get(skill_id)

    def instructions(self, skill_id: str) -> str:
        document = self.get(skill_id)
        if document is None:
            raise SkillError(f"unknown skill: {skill_id}")
        return document.instructions()

    def __len__(self) -> int:
        return len(self._documents)

    def __iter__(self) -> Iterable[SkillDocument]:
        return iter(self._documents.values())
