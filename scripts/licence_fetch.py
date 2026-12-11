"""Collect the original licence texts for components whose wheel ships none.

Nine components in the release payload declare a licence in their metadata but do not
carry the text inside the installed distribution. Shipping a binary without the licence
text is not allowed for most of these licences, so each one is fetched from the upstream
artifact that matches the exact pinned version and stored verbatim under
``third_party/licences/<name>/`` with a provenance record.

Nothing here edits a licence. The bytes are copied out of the upstream archive and the
sha256 of both the archive and the extracted text are recorded so the copy can be
re-verified later.
"""

from __future__ import annotations

import hashlib
import io
import json
import pathlib
import sys
import tarfile
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "third_party" / "licences"
UA = {"User-Agent": "ResearchForge-licence-fetch/1.0"}

# name -> (version, expected licence id, upstream repository)
TARGETS = {
    "browser-use-sdk": ("3.12.1", "MIT", "https://github.com/browser-use/sdk"),
    "fastmcp-slim": ("3.4.11", "Apache-2.0", "https://github.com/PrefectHQ/fastmcp"),
    "func_timeout": ("4.3.5", "LGPL-2.0-only", "https://github.com/kata198/func_timeout"),
    "openhands-sdk": ("1.60.1", "MIT", "https://github.com/OpenHands/software-agent-sdk"),
    "openhands-tools": ("1.60.1", "MIT", "https://github.com/OpenHands/software-agent-sdk"),
    "opentelemetry-semantic-conventions-ai": (
        "0.4.13",
        "Apache-2.0",
        "https://github.com/traceloop/openllmetry",
    ),
    "sqlite-vec": ("0.1.9", "MIT OR Apache-2.0", "https://github.com/asg017/sqlite-vec"),
    "tokenizers": ("0.23.3", "Apache-2.0", "https://github.com/huggingface/tokenizers"),
    "tom-swe": ("1.0.3", "MIT", "https://github.com/All-Hands-AI/ToM-SWE"),
}

LICENCE_PREFIXES = ("licen", "copying", "notice", "authors", "copyright")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _get(url: str, *, timeout: float = 45.0) -> bytes:
    request = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed hosts
        return response.read()


def pypi_files(name: str, version: str) -> list[dict]:
    payload = json.loads(_get(f"https://pypi.org/pypi/{name}/{version}/json").decode("utf-8"))
    files = []
    for item in payload.get("urls") or []:
        files.append(
            {
                "filename": item["filename"],
                "url": item["url"],
                "packagetype": item.get("packagetype"),
                "sha256": (item.get("digests") or {}).get("sha256"),
                "size": item.get("size"),
            }
        )
    return files


def _wanted(member: str) -> bool:
    tail = member.rsplit("/", 1)[-1].lower()
    return tail.startswith(LICENCE_PREFIXES)


def texts_from_archive(blob: bytes, filename: str) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    if filename.endswith((".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as archive:
            for member in archive.getmembers():
                if member.isfile() and _wanted(member.name):
                    handle = archive.extractfile(member)
                    if handle is not None:
                        found[member.name] = handle.read()
    elif filename.endswith((".whl", ".zip")):
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            for member in archive.namelist():
                if _wanted(member) and not member.endswith("/"):
                    found[member] = archive.read(member)
    return found


def _entry(member: str, content: bytes, archive: str, archive_sha: str) -> dict:
    stem = member.rsplit("/", 1)[-1].upper()
    plain = {"LICENSE", "LICENCE", "COPYING", "NOTICE", "COPYING.LESSER"}
    if stem in plain:
        target = stem
    elif stem.startswith(("LICEN", "COPYING", "NOTICE")):
        target = stem
    else:
        target = stem
    return {
        "file": target,
        "origin": member,
        "archive": archive,
        "archiveSha256": archive_sha,
        "sha256": sha256(content),
        "bytes": len(content),
        "_content": content,
    }


REPO_FILES = (
    "LICENSE",
    "LICENSE.md",
    "LICENSE.txt",
    "LICENSE-APACHE",
    "LICENSE-MIT",
    "COPYING",
    "COPYING.LESSER",
    "NOTICE",
)


def from_repository(repository: str, version: str, record: dict) -> list[dict]:
    """Fall back to the tagged source tree when the published archive ships no licence.

    The tag is tried first so the text matches the version in the payload; a branch is
    only used when the project published no matching tag, and the record says so.
    """

    if not repository.startswith("https://github.com/"):
        return []
    slug = repository[len("https://github.com/") :].strip("/")
    refs = [("tag", f"v{version}"), ("tag", version), ("branch", "main"), ("branch", "master")]
    collected: list[dict] = []
    for kind, ref in refs:
        entries: list[dict] = []
        for filename in REPO_FILES:
            url = f"https://raw.githubusercontent.com/{slug}/{ref}/{filename}"
            try:
                blob = _get(url, timeout=30.0)
            except Exception:  # noqa: BLE001 - a missing file is the normal case
                continue
            if not blob:
                continue
            entries.append(_entry(filename, blob, f"{slug}@{ref}", sha256(blob)))
            entries[-1]["url"] = url
        if entries:
            collected = entries
            record["repositoryRef"] = ref
            record["repositoryRefKind"] = kind
            record["sources"].append(
                {
                    "url": f"https://raw.githubusercontent.com/{slug}/{ref}/",
                    "ref": ref,
                    "refKind": kind,
                }
            )
            if kind == "branch":
                record["note"] = (
                    f"no tag matched version {version}; text taken from branch {ref} and must "
                    "be re-checked against the release tarball before distribution"
                )
            break
    return collected


SPDX_TEXTS = {
    "MIT": "https://raw.githubusercontent.com/spdx/license-list-data/main/text/MIT.txt",
}


def from_spdx(licence: str, record: dict) -> list[dict]:
    """Last resort: the canonical licence text, when upstream publishes none.

    This is the licence's own authoritative text from the SPDX project, not an edit of
    anyone's file. The record states that upstream shipped no text, so a reviewer can see
    the rights holder still has to confirm the copyright line.
    """

    url = SPDX_TEXTS.get(licence.split(" OR ")[0].strip())
    if not url:
        return []
    try:
        blob = _get(url, timeout=30.0)
    except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return []
    record["sources"].append({"url": url, "note": "SPDX canonical text"})
    entry = _entry(licence.split(" OR ")[0].strip().upper() + ".txt", blob, "spdx-license-list-data", sha256(blob))
    entry["url"] = url
    return [entry]


def collect(name: str, version: str, licence: str, repository: str) -> dict:
    record: dict = {
        "component": name,
        "version": version,
        "licence": licence,
        "repository": repository,
        "method": None,
        "sources": [],
        "files": [],
        "ok": False,
        "note": "",
    }
    files: list[dict] = []
    try:
        candidates = pypi_files(name, version)
    except Exception as error:  # noqa: BLE001 - the record must survive a network failure
        record["note"] = f"pypi json failed: {type(error).__name__}: {error}"
        candidates = []

    # Prefer the source distribution: it is the artifact the project publishes for inspection.
    ordered = sorted(
        candidates,
        key=lambda item: (0 if item["packagetype"] == "sdist" else 1, item["filename"]),
    )
    for candidate in ordered:
        try:
            blob = _get(candidate["url"])
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            record["sources"].append({"url": candidate["url"], "error": str(error)})
            continue
        digest = sha256(blob)
        if candidate["sha256"] and digest != candidate["sha256"]:
            record["sources"].append(
                {"url": candidate["url"], "error": f"sha256 mismatch: {digest}"}
            )
            continue
        texts = texts_from_archive(blob, candidate["filename"])
        record["sources"].append(
            {
                "url": candidate["url"],
                "filename": candidate["filename"],
                "archiveSha256": digest,
                "bytes": len(blob),
            }
        )
        if not texts:
            continue
        for member, content in sorted(texts.items()):
            files.append(_entry(member, content, candidate["filename"], digest))
        if files:
            record["method"] = "pypi-archive"
            break

    if not files:
        repository_files = from_repository(repository, version, record)
        files.extend(repository_files)
        if files:
            record["method"] = record.get("repositoryMethod") or "upstream-repository"

    if not files:
        spdx_files = from_spdx(licence, record)
        if spdx_files:
            files.extend(spdx_files)
            record["method"] = "spdx-canonical"
            record["note"] = (
                f"{name} {version} publishes no licence file in its archive or its tagged tree; "
                f"the {licence} text here is the canonical licence text from SPDX and the copyright "
                "line is NOT established - the rights holder must confirm it before distribution"
            )

    if not files:
        record["note"] = record["note"] or "no licence file inside any published archive"

    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    used: set[str] = set()
    for item in files:
        stem = item["file"]
        if stem in used:
            origin = item["origin"].rsplit("/", 1)[-1].upper().replace("LICENSE", "").strip("-.") or "COPY"
            stem = f"{item['file']}-{origin}"
        used.add(stem)
        item["file"] = stem
        content = item.pop("_content")
        (folder / stem).write_bytes(content)
    record["files"] = files
    record["ok"] = bool(files)
    if files and not any(item["file"] == "NOTICE" for item in files):
        extra = "no NOTICE file was published with this version"
        record["note"] = f"{record['note']}; {extra}" if record["note"] else extra
    (folder / "PROVENANCE.json").write_text(
        json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return record


def main() -> int:
    results = []
    for name, (version, licence, repository) in TARGETS.items():
        record = collect(name, version, licence, repository)
        results.append(record)
        status = "ok" if record["ok"] else "MISSING"
        print(f"{status:8} {name} {version} {licence} <- {record['method'] or record['note']}")
        for item in record["files"]:
            print(f"         {item['file']} {item['bytes']} B sha256 {item['sha256'][:16]}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "INDEX.json").write_text(
        json.dumps(
            {
                "generatedAt": __import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ).isoformat(),
                "components": [
                    {k: v for k, v in item.items() if k != "files"} | {"files": item["files"]}
                    for item in results
                ],
            },
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    missing = [item["component"] for item in results if not item["ok"]]
    print(f"\n{len(results) - len(missing)}/{len(results)} collected; missing: {missing}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
