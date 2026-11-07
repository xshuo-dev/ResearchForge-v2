"""P2-16/P2-18: market catalogue verification and the install/enable/remove flow.

The catalogue is signed, so this test can prove the parts that actually matter:

* a tampered entry (different digest) is rejected before anything is installed;
* a tampered archive is rejected even when the entry claims the original digest;
* the full lifecycle - install, enable, disable, reinstall over the installed copy, remove -
  works against a real skill archive on disk and leaves real rows in SQLite.

Nothing here reaches the network: the catalogue ships with the build.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from tests.support.sidecar import Sidecar  # noqa: E402
from runtime.market.registry import (  # noqa: E402
    MarketError,
    RegistryEntry,
    archive_path,
    load_catalog,
    sign_catalog,
    verify_catalog,
)

DIST = REPO / "runtime" / "skills" / "dist"
CATALOG = DIST / "catalog.json"


def _market_key() -> str | None:
    return KEY_FILE.read_text(encoding="utf-8").strip() if KEY_FILE.is_file() else None


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "market-state"
    projects = scratch / "market-projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    key = _market_key()
    server = Sidecar(state, projects, extra_env={"RF_MARKET_KEY": key} if key else {})
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture()
def tmp_path(scratch: Path) -> Path:
    """The suite runs with ``-p no:tmpdir``; reuse the shared scratch directory."""

    return scratch
KEY_FILE = REPO / ".tools" / "market-key.txt"


def _entry_payload(**overrides) -> dict:
    base = {
        "id": "skill.literature-review",
        "name": "Literature Review",
        "version": "1.0.0",
        "publisher": "ResearchForge",
        "licence": "Apache-2.0",
        "digest": "a" * 64,
        "archive": "literature-review.zip",
        "description": "curated",
        "category": "research",
        "permissions": ["files.read"],
    }
    base.update(overrides)
    return base


def _write_catalog(tmp: Path, entries: list[dict], key: str, signature: str | None = None) -> Path:
    payload = {
        "version": 1,
        "entries": entries,
        "signature": signature if signature is not None else sign_catalog(
            [RegistryEntry.from_dict(item) for item in entries], key
        ),
    }
    path = tmp / "catalog.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_shipped_catalog_is_signed_and_points_at_a_real_archive():
    if not KEY_FILE.is_file():
        pytest.skip("the publisher key is not present in this checkout")
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    catalog = load_catalog(CATALOG, key)
    entry = catalog.find("skill.literature-review")
    assert verify_catalog(catalog.entries, catalog.signature, key)
    archive = archive_path(catalog, entry, CATALOG)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == entry.digest


def test_a_wrong_key_cannot_load_the_catalogue():
    with pytest.raises(MarketError, match="signature"):
        load_catalog(CATALOG, "not-the-publisher-key")


def test_an_edited_entry_breaks_the_signature(tmp_path):
    key = "unit-test-key"
    original = [_entry_payload()]
    path = _write_catalog(tmp_path, original, key)
    load_catalog(path, key)  # sanity: this one verifies

    edited = [_entry_payload(digest="b" * 64)]
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["entries"] = edited
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(MarketError, match="signature"):
        load_catalog(path, key)


def test_an_archive_that_does_not_match_the_entry_is_refused(tmp_path):
    key = "unit-test-key"
    archive = tmp_path / "literature-review.zip"
    shutil.copy(DIST / "literature-review.zip", archive)
    entry = _entry_payload(digest="c" * 64)
    path = _write_catalog(tmp_path, [entry], key)
    catalog = load_catalog(path, key)
    with pytest.raises(MarketError, match="digest"):
        archive_path(catalog, catalog.entries[0], path)


def test_entry_paths_may_not_escape_the_catalogue_directory(tmp_path):
    key = "unit-test-key"
    path = _write_catalog(tmp_path, [_entry_payload()], key)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["entries"][0]["archive"] = "../escape.zip"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(MarketError, match="inside the catalogue"):
        load_catalog(path, key)


def test_lifecycle_install_enable_disable_reinstall_and_remove(sidecar, tmp_path):
    """P2-18: the whole flow, against a real archive and real SQLite rows."""

    if not KEY_FILE.is_file():
        pytest.skip("the publisher key is not present in this checkout")

    status, body = sidecar.call("GET", "/v1/market")
    assert status == 200, body
    assert body["verified"] is True and body["entries"], body
    entry = body["entries"][0]
    assert entry["publisher"] == "ResearchForge" and entry["licence"] == "Apache-2.0"
    assert entry["available"] is True and entry["installed"] is False

    status, body = sidecar.call("POST", "/v1/market/install", {"id": entry["id"]})
    assert status == 200, body
    receipt = body["receipt"]
    assert len(receipt["sha256"]) == 64 and receipt["files"] >= 1
    assert receipt["pinned"] == entry["version"]

    status, body = sidecar.call("GET", "/v1/market")
    installed = body["entries"][0]
    assert installed["installed"] is True and installed["installedVersion"] == entry["version"]
    status, rows = sidecar.call("GET", "/v1/extensions")
    record = next(item for item in rows["registry"]["skills"] if item["id"] == entry["id"])
    assert record["version"] == entry["version"] and record["state"] in {"installed", "enabled"}

    status, body = sidecar.call("POST", "/v1/market/install", {"id": entry["id"]})
    assert status == 409, body  # already installed, force is required
    status, body = sidecar.call("POST", "/v1/market/install", {"id": entry["id"], "force": True})
    assert status == 200, body

    status, body = sidecar.call("POST", f"/v1/extensions/{entry['id']}/state", {"state": "enabled"})
    assert status == 200, body
    assert body["extension"]["state"] == "enabled"

    status, body = sidecar.call("GET", "/v1/skills")
    assert status == 200
    assert [item["id"] for item in body["skills"]] == [entry["id"]]

    status, body = sidecar.call("POST", f"/v1/extensions/{entry['id']}/state", {"state": "disabled"})
    assert status == 200, body
    status, body = sidecar.call("GET", f"/v1/skills/{entry['id']}/instructions")
    assert status == 409, body  # a disabled skill has no instructions

    status, body = sidecar.call("DELETE", f"/v1/market/{entry['id']}")
    assert status == 200, body
    assert body["removed"] is True

    status, body = sidecar.call("GET", "/v1/market")
    assert body["entries"][0]["installed"] is False
    status, body = sidecar.call("GET", "/v1/skills")
    assert body["skills"] == []


def test_market_endpoints_are_read_only_without_a_key(scratch: Path, monkeypatch):
    state = scratch / "nokey-state"
    projects = scratch / "nokey-projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    server = Sidecar(state, projects, extra_env={"RF_MARKET_KEY": ""})
    try:
        status, body = server.call("GET", "/v1/market")
        assert status == 200, body
        assert body["verified"] is False
        status, body = server.call("POST", "/v1/market/install", {"id": "skill.literature-review"})
        assert status == 409, body
        assert "publisher key" in body["error"]
    finally:
        server.stop()
