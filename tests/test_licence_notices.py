"""Every component that declares a licence must ship that licence's text.

Nine components publish no licence file inside their own distribution, so the text is kept
in ``third_party/licences`` next to a provenance record and bundled by the installer. These
tests are the cheap part of that gate: they never touch the network and never rebuild the
setup program, they only prove the texts are present, unedited, and reach the payload.
"""

from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CURATED = ROOT / "third_party" / "licences"

COMPONENTS = {
    "browser-use-sdk": ("3.12.1", "MIT"),
    "fastmcp-slim": ("3.4.11", "Apache-2.0"),
    "func_timeout": ("4.3.5", "LGPL-2.0-only"),
    "openhands-sdk": ("1.60.1", "MIT"),
    "openhands-tools": ("1.60.1", "MIT"),
    "opentelemetry-semantic-conventions-ai": ("0.4.13", "Apache-2.0"),
    "sqlite-vec": ("0.1.9", "MIT OR Apache-2.0"),
    "tokenizers": ("0.23.3", "Apache-2.0"),
    "tom-swe": ("1.0.3", "MIT"),
}


def _record(name: str) -> dict:
    return json.loads((CURATED / name / "PROVENANCE.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(COMPONENTS))
def test_a_curated_component_has_a_provenance_record(name: str) -> None:
    record = _record(name)
    version, licence = COMPONENTS[name]
    assert record["component"] == name
    assert record["version"] == version
    assert record["licence"] == licence
    assert record["method"] in {"pypi-archive", "upstream-repository", "spdx-canonical"}
    assert record["sources"], "a text without a source cannot be audited"
    assert record["files"], "the record must list the files it vouches for"


@pytest.mark.parametrize("name", sorted(COMPONENTS))
def test_a_curated_text_is_byte_identical_to_what_was_recorded(name: str) -> None:
    record = _record(name)
    recorded = {item["file"]: item["sha256"] for item in record["files"]}
    on_disk = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (CURATED / name).iterdir()
        if path.is_file() and path.name != "PROVENANCE.json"
    }
    assert on_disk == recorded, "a licence file changed after it was collected"
    assert all(pathlib.Path(CURATED / name / item).stat().st_size > 500 for item in on_disk)


def test_the_licence_texts_look_like_the_licence_they_claim_to_be() -> None:
    """A cheap sanity check: the text has to say what the metadata says."""

    def text(name: str) -> str:
        folder = CURATED / name
        return "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in sorted(folder.iterdir())
            if path.is_file() and path.name != "PROVENANCE.json"
        )

    assert "Apache License" in text("fastmcp-slim")
    assert "Apache License" in text("tokenizers")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in text("func_timeout")
    assert "Permission is hereby granted" in text("openhands-sdk")
    assert "Permission is hereby granted" in text("tom-swe")
    assert "Apache License" in text("sqlite-vec")


def test_the_upstream_discrepancies_are_recorded_not_hidden() -> None:
    """Two facts a distributor must see, so the records keep saying them out loud."""

    func_timeout = (CURATED / "func_timeout" / "LICENSE").read_text(encoding="utf-8", errors="replace")
    assert "Version 3" in func_timeout, (
        "func_timeout 4.3.5 declares LGPLv2 in metadata but ships the LGPL v3 text; the shipped "
        "file must stay verbatim"
    )
    for name in ("browser-use-sdk", "tom-swe"):
        record = _record(name)
        assert record["method"] == "spdx-canonical"
        assert "publishes no licence file" in record["note"]
        assert "must confirm" in record["note"]


def test_the_sbom_reports_no_component_without_a_licence_text() -> None:
    bom = json.loads((ROOT / "evidence" / "p7_sbom.json").read_text(encoding="utf-8"))
    redistribution = bom["redistribution"]
    assert redistribution["missingLicenceText"] == []
    assert set(redistribution["curatedLicenceText"]) == set(COMPONENTS)
    for component in bom["components"]:
        if component["ecosystem"] != "pypi":
            continue
        assert component["hasLicenceText"] is True, component["name"]
        assert component["licenceTextSource"] in {"distribution", "curated"}


def test_the_installer_payload_carries_every_text(scratch) -> None:
    from apps.desktop.scripts import p7_installer as installer  # noqa: PLC0415 - repo script

    source = ROOT / "apps" / "desktop" / "src-tauri" / "target" / "release" / installer.EXE_NAME
    if not source.is_file():
        pytest.skip("the release executable has not been built on this machine")

    payload = installer.stage(source, pathlib.Path(scratch) / "payload")
    licences = payload / "licences"
    notices = licences / "THIRD-PARTY-NOTICES.txt"
    assert notices.is_file()
    body = notices.read_text(encoding="utf-8")
    for name, (version, licence) in COMPONENTS.items():
        folder = licences / "third-party" / name
        assert folder.is_dir(), f"{name} has no folder in the payload"
        texts = [path for path in folder.iterdir() if path.name != "PROVENANCE.json"]
        assert texts, f"{name} has no licence text in the payload"
        assert (folder / "PROVENANCE.json").is_file()
        assert name in body and version in body
        for text in texts:
            assert hashlib.sha256(text.read_bytes()).hexdigest() == hashlib.sha256(
                (CURATED / name / text.name).read_bytes()
            ).hexdigest(), "the payload must carry the same bytes as the curated copy"
