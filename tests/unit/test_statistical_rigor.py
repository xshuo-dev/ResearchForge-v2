"""Tests for rigorous statistical reporting helpers."""
from __future__ import annotations

import pytest

from runtime.thesis.statistical_rigor import (
    cohens_d, hedges_g, mean_ci, normality_shapiro_like,
    rigorous_group_report, variance_homogeneity, welch_t,
)


class TestEffectSizes:
    def test_cohens_d_known_value(self):
        # Mean difference 2, pooled sd ~1 => d ~2
        a = [0.0, 1.0, 2.0, 3.0, 4.0]
        b = [2.0, 3.0, 4.0, 5.0, 6.0]
        d = cohens_d(a, b)
        assert d < 0  # a < b
        assert -2.0 < d < -1.0

    def test_zero_variance(self):
        assert cohens_d([1, 1, 1], [2, 2, 2]) == 0.0

    def test_too_small_rejected(self):
        with pytest.raises(ValueError):
            cohens_d([1], [2, 3])

    def test_hedges_g_correction(self):
        a = [1.0, 2.0, 3.0, 4.0]
        b = [3.0, 4.0, 5.0, 6.0]
        assert abs(hedges_g(a, b) - cohens_d(a, b)) < 0.5


class TestCI:
    def test_ci_contains_mean(self):
        ci = mean_ci([1.0, 2.0, 3.0, 4.0, 5.0])
        assert ci["ci_low"] < ci["mean"] < ci["ci_high"]
        assert ci["n"] == 5

    def test_single_value(self):
        ci = mean_ci([7.0])
        assert ci["mean"] == 7.0 and ci["se"] == 0.0

    def test_empty_rejected(self):
        with pytest.raises(ValueError):
            mean_ci([])

    def test_unsupported_confidence(self):
        with pytest.raises(ValueError):
            mean_ci([1, 2, 3], confidence=0.99)


class TestInference:
    def test_welch_t_significant(self):
        a = [1 + i * 0.01 for i in range(100)]
        b = [5 + i * 0.01 for i in range(100)]
        result = welch_t(a, b)
        assert result["p"] < 0.05
        assert abs(result["t"]) > 10

    def test_welch_t_no_difference(self):
        a = [1, 2, 3, 4, 5]
        b = [1, 2, 3, 4, 5]
        result = welch_t(a, b)
        assert abs(result["t"]) < 1e-9
        assert result["p"] > 0.99

    def test_zero_variance_returns_safe(self):
        result = welch_t([1, 1, 1], [2, 2, 2])
        assert result["p"] == 1.0


class TestAssumptions:
    def test_normality_plausible(self):
        values = [-2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2, 2.5]
        result = normality_shapiro_like(values)
        assert result["status"] in ("plausible", "questionable")

    def test_normality_insufficient(self):
        assert normality_shapiro_like([1, 2, 3])["status"] == "insufficient_data"

    def test_variance_ratio(self):
        result = variance_homogeneity([1, 2, 3, 4], [10, 20, 30, 40])
        assert result["variance_ratio"] > 1
        assert result["status"] in ("plausible", "questionable")


class TestFullReport:
    def test_complete_report(self):
        a = [1 + i * 0.1 for i in range(30)]
        b = [2 + i * 0.1 for i in range(30)]
        report = rigorous_group_report(a, b, label_a="control", label_b="treat")
        assert "control" in report["groups"] and "treat" in report["groups"]
        assert "cohens_d" in report["effect_size"]
        assert "welch_t" in report["inference"]
        assert len(report["assumptions"]) == 3
        assert len(report["limitations"]) >= 2
        assert report["inference"]["significant_at_0.05"] is True
