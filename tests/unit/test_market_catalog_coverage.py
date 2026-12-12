"""Coverage tests for pure helpers in runtime.market.catalog.

Targets the previously 0%-covered market module's pure functions: version
comparison, change classification, package description and error type.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from runtime.market.catalog import (
    MarketError,
    _describe_package,
    _now,
    compare_versions,
    comparison_kind,
)


class TestCompareVersions:
    @pytest.mark.parametrize("left,right,expected", [
        ("1.0.0", "1.0.0", 0),
        ("1.0.1", "1.0.0", 1),
        ("1.0.0", "1.0.1", -1),
        ("2.0.0", "1.9.9", 1),
        ("1.10.0", "1.9.0", 1),
        ("1.2.0", "1.2", 0),        # missing patch → 0
        ("1.0.0-rc1", "1.0.0", -1), # prerelease is older
        ("1.0.0", "1.0.0-rc1", 1),
        ("1.0.0-beta", "1.0.0-alpha", 1),
        ("abc", "1.0.0", -1),       # non-numeric → 0 segments
    ])
    def test_compare(self, left: str, right: str, expected: int) -> None:
        assert compare_versions(left, right) == expected


class TestComparisonKind:
    @pytest.mark.parametrize("left,right,expected", [
        ("2.0.0", "1.9.9", "major"),
        ("1.2.0", "1.1.9", "minor"),
        ("1.2.3", "1.2.2", "patch"),
        ("1.2", "1.2.0", "patch"),
        ("1", "1.0.0", "patch"),
    ])
    def test_kind(self, left: str, right: str, expected: str) -> None:
        assert comparison_kind(left, right) == expected


class TestDescribePackage:
    def _row(self, **overrides):
        row = {
            "extension_id": "rf.example",
            "kind": "skill",
            "name": "Example",
            "summary": "An example skill",
            "licence": "MIT",
            "slug": "publisher-slug",
            "publisher_name": "Publisher",
            "latest_version": "1.2.3",
            "digest": "abc123",
            "permissions": ["fs.read"],
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        row.update(overrides)
        return row

    def test_full_row(self) -> None:
        result = _describe_package(self._row())
        assert result["extensionId"] == "rf.example"
        assert result["latestVersion"] == "1.2.3"
        assert result["digestSha256"] == "abc123"
        assert result["permissions"] == ["fs.read"]
        assert result["updatedAt"] == "2026-01-01T00:00:00+00:00"

    def test_nullable_fields(self) -> None:
        result = _describe_package(self._row(latest_version=None, digest=None, permissions=None))
        assert result["latestVersion"] is None
        assert result["digestSha256"] is None
        assert result["permissions"] == []

    def test_non_list_permissions(self) -> None:
        result = _describe_package(self._row(permissions="not-a-list"))
        assert result["permissions"] == []

    def test_missing_optional_fields(self) -> None:
        row = self._row()
        row.pop("slug")
        row.pop("publisher_name")
        result = _describe_package(row)
        assert result["publisher"] == "" and result["publisherName"] == ""


class TestMarketErrorAndNow:
    def test_market_error_status(self) -> None:
        err = MarketError("gone", status=404)
        assert err.status == 404 and str(err) == "gone"

    def test_market_error_default_status(self) -> None:
        assert MarketError("bad").status == 400

    def test_now_is_iso_utc(self) -> None:
        value = _now()
        assert "T" in value and value.endswith("+00:00")
