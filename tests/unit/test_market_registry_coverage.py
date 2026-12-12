"""Coverage tests for the signed market registry (previously 0% covered).

Exercises entry validation, HMAC catalogue signing/verification, catalogue
loading and archive integrity checks with temporary files.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import pytest

from runtime.market.registry import (
    CATALOG_NAME,
    MAX_ARCHIVE_BYTES,
    Catalog,
    MarketError,
    RegistryEntry,
    archive_path,
    catalog_payload,
    load_catalog,
    sign_catalog,
    verify_catalog,
)

KEY = "test-publisher-key"
DIGEST = "a" * 64


@pytest.fixture
def tmp_path():
    """Local temp-dir fixture (the repo conftest disables pytest's tmp_path)."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


def make_entry(**overrides) -> RegistryEntry:
    data = {
        "id": "rf.skill.example",
        "name": "Example Skill",
        "version": "1.0.0",
        "publisher": "Test Publisher",
        "licence": "MIT",
        "digest": DIGEST,
        "archive": "example.zip",
    }
    data.update(overrides)
    return RegistryEntry.from_dict(data)


class TestRegistryEntry:
    def test_from_dict_valid(self) -> None:
        e = make_entry(description="desc", category="ai", homepage="https://x", permissions=["net"])
        assert e.digest == DIGEST
        assert e.description == "desc" and e.category == "ai"
        assert e.permissions == ["net"]

    @pytest.mark.parametrize("missing", ["id", "name", "version", "publisher", "licence", "digest", "archive"])
    def test_from_dict_missing_required(self, missing: str) -> None:
        data = {"id": "x", "name": "n", "version": "1", "publisher": "p",
                "licence": "MIT", "digest": DIGEST, "archive": "a.zip"}
        data[missing] = ""
        with pytest.raises(MarketError, match=f"missing {missing}"):
            RegistryEntry.from_dict(data)

    @pytest.mark.parametrize("bad_digest", ["abc", "z" * 64, "g" * 64])
    def test_bad_digest_rejected(self, bad_digest: str) -> None:
        with pytest.raises(MarketError, match="sha256 digest"):
            make_entry(digest=bad_digest)

    def test_digest_uppercase_normalized(self) -> None:
        assert make_entry(digest="A" * 64).digest == DIGEST

    @pytest.mark.parametrize("bad_archive", ["/abs/path.zip", "\\\\windows\\x.zip", "../escape.zip", "a/../../b.zip"])
    def test_archive_path_traversal_rejected(self, bad_archive: str) -> None:
        with pytest.raises(MarketError, match="inside the catalogue"):
            make_entry(archive=bad_archive)

    def test_describe_round_trip(self) -> None:
        assert make_entry().describe()["id"] == "rf.skill.example"


class TestCatalog:
    def test_find(self) -> None:
        e = make_entry()
        cat = Catalog(entries=[e], signature="sig")
        assert cat.find("rf.skill.example") is e

    def test_find_unknown(self) -> None:
        with pytest.raises(MarketError, match="unknown catalogue entry"):
            Catalog(entries=[], signature="").find("nope")

    def test_describe(self) -> None:
        cat = Catalog(entries=[make_entry()], signature="abc")
        payload = cat.describe()
        assert payload["source"] == CATALOG_NAME
        assert payload["signed"] is True
        assert len(payload["entries"]) == 1


class TestSigning:
    def test_payload_is_sorted_bytes(self) -> None:
        payload = catalog_payload([make_entry()])
        assert isinstance(payload, bytes) and b"rf.skill.example" in payload

    def test_sign_verify_round_trip(self) -> None:
        entries = [make_entry()]
        sig = sign_catalog(entries, KEY)
        assert verify_catalog(entries, sig, KEY) is True

    def test_verify_wrong_key(self) -> None:
        entries = [make_entry()]
        sig = sign_catalog(entries, KEY)
        assert verify_catalog(entries, sig, "other-key") is False

    def test_verify_tampered_entries(self) -> None:
        sig = sign_catalog([make_entry()], KEY)
        assert verify_catalog([make_entry(version="9.9.9")], sig, KEY) is False

    @pytest.mark.parametrize("sig,key", [("", KEY), ("abc", ""), ("", "")])
    def test_verify_empty_returns_false(self, sig: str, key: str) -> None:
        assert verify_catalog([make_entry()], sig, key) is False

    def test_verify_case_insensitive_signature(self) -> None:
        sig = sign_catalog([make_entry()], KEY)
        assert verify_catalog([make_entry()], sig.upper(), KEY) is True


class TestLoadCatalog:
    def _write(self, tmp_path: Path, payload: dict) -> Path:
        path = tmp_path / CATALOG_NAME
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_load_signed(self, tmp_path: Path) -> None:
        entries = [make_entry()]
        payload = {"entries": [make_entry().describe()], "signature": sign_catalog(entries, KEY)}
        cat = load_catalog(self._write(tmp_path, payload), KEY)
        assert len(cat.entries) == 1 and cat.source == CATALOG_NAME

    def test_load_unsigned_allowed(self, tmp_path: Path) -> None:
        payload = {"entries": [make_entry().describe()], "signature": ""}
        cat = load_catalog(self._write(tmp_path, payload), None, require_signature=False)
        assert len(cat.entries) == 1

    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(MarketError, match="no catalogue"):
            load_catalog(tmp_path / "none.json", KEY)

    def test_invalid_json(self, tmp_path: Path) -> None:
        path = tmp_path / CATALOG_NAME
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(MarketError, match="not valid json"):
            load_catalog(path, KEY)

    def test_not_object(self, tmp_path: Path) -> None:
        path = tmp_path / CATALOG_NAME
        path.write_text("[1,2,3]", encoding="utf-8")
        with pytest.raises(MarketError, match="must be a json object"):
            load_catalog(path, KEY)

    def test_empty_entries(self, tmp_path: Path) -> None:
        with pytest.raises(MarketError, match="empty"):
            load_catalog(self._write(tmp_path, {"entries": [], "signature": "x"}), KEY)

    def test_requires_key(self, tmp_path: Path) -> None:
        payload = {"entries": [make_entry().describe()], "signature": "x"}
        with pytest.raises(MarketError, match="requires a publisher key"):
            load_catalog(self._write(tmp_path, payload), None)

    def test_bad_signature(self, tmp_path: Path) -> None:
        payload = {"entries": [make_entry().describe()], "signature": "bad"}
        with pytest.raises(MarketError, match="signature does not match"):
            load_catalog(self._write(tmp_path, payload), KEY)


class TestArchivePath:
    def test_valid_archive(self, tmp_path: Path) -> None:
        data = b"archive contents"
        (tmp_path / "example.zip").write_bytes(data)
        entry = make_entry(digest=hashlib.sha256(data).hexdigest())
        cat = Catalog(entries=[entry], signature="sig")
        result = archive_path(cat, entry, tmp_path / CATALOG_NAME)
        assert result == (tmp_path / "example.zip").resolve()

    def test_missing_archive(self, tmp_path: Path) -> None:
        entry = make_entry()
        cat = Catalog(entries=[entry], signature="sig")
        with pytest.raises(MarketError, match="missing archive"):
            archive_path(cat, entry, tmp_path / CATALOG_NAME)

    def test_digest_mismatch(self, tmp_path: Path) -> None:
        (tmp_path / "example.zip").write_bytes(b"contents")
        entry = make_entry()  # digest is a*64, won't match
        cat = Catalog(entries=[entry], signature="sig")
        with pytest.raises(MarketError, match="digest does not match"):
            archive_path(cat, entry, tmp_path / CATALOG_NAME)

    def test_entry_validation_blocks_traversal_before_archive_path(self) -> None:
        # from_dict rejects traversal, so archive_path's defensive check is belt-and-braces
        with pytest.raises(MarketError, match="inside the catalogue"):
            make_entry(archive="../escape.zip")
