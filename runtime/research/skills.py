"""CPU research skills for P4-09: small, real analysis templates.

These are plain functions that take a dataset and return numbers plus artifacts.
They exist so a stage can produce a *measured* result without a model in the loop,
and so the verifier has real metrics to compare prose against.

Every function is deterministic given its seed: same inputs and seed produce the
same bytes, which is what makes the manifest in ``manifest.py`` meaningful.
"""

from __future__ import annotations
import logging
import sys

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

DEFAULT_SEED = 20261107
MIN_ROWS = 8
TOLERANCE = 1e-9



_log = logging.getLogger(__name__)
class SkillError(ValueError):
    """Raised when a template cannot run on the given data."""


@dataclass(frozen=True)
class SkillResult:
    name: str
    metrics: Mapping[str, float]
    notes: tuple[str, ...] = ()
    artifacts: tuple[str, ...] = ()

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "metrics": {key: round(float(value), 6) for key, value in sorted(self.metrics.items())},
            "notes": list(self.notes),
            "artifacts": list(self.artifacts),
        }


def _rows(values: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = [dict(row) for row in values]
    if len(rows) < MIN_ROWS:
        raise SkillError(f"at least {MIN_ROWS} rows are required, got {len(rows)}")
    return rows


def _column(rows: list[dict[str, Any]], name: str) -> list[float]:
    try:
        return [float(row[name]) for row in rows]
    except KeyError as exc:
        raise SkillError(f"missing column: {name}") from exc
    except (TypeError, ValueError) as exc:
        raise SkillError(f"column {name} is not numeric: {exc}") from exc


def group_statistics(rows: Iterable[Mapping[str, Any]], *, group: str, value: str) -> SkillResult:
    """Mean / std / n per group, computed with the sample standard deviation."""
    data = _rows(rows)
    groups: dict[str, list[float]] = {}
    for row in data:
        label = str(row.get(group, ""))
        if not label:
            raise SkillError(f"row without a {group} value")
        groups.setdefault(label, []).append(float(row[value]))
    metrics: dict[str, float] = {}
    for label, values in sorted(groups.items()):
        count = len(values)
        mean = sum(values) / count
        if count > 1:
            var = sum((item - mean) ** 2 for item in values) / (count - 1)
            std = math.sqrt(var)
        else:
            std = 0.0
        metrics[f"n_{label}"] = float(count)
        metrics[f"mean_{label}"] = mean
        metrics[f"std_{label}"] = std
    return SkillResult(name="group_statistics", metrics=metrics, notes=(f"groups: {len(groups)}",))


def welch_test(rows: Iterable[Mapping[str, Any]], *, group: str, value: str, a: str, b: str) -> SkillResult:
    """Welch's t-test and a normal-approximation p value (no SciPy dependency)."""
    data = _rows(rows)
    first = [float(row[value]) for row in data if str(row.get(group)) == a]
    second = [float(row[value]) for row in data if str(row.get(group)) == b]
    if len(first) < 2 or len(second) < 2:
        raise SkillError(f"both groups need at least two rows ({a}={len(first)}, {b}={len(second)})")
    mean_a = sum(first) / len(first)
    mean_b = sum(second) / len(second)
    var_a = sum((item - mean_a) ** 2 for item in first) / (len(first) - 1)
    var_b = sum((item - mean_b) ** 2 for item in second) / (len(second) - 1)
    se = math.sqrt(var_a / len(first) + var_b / len(second))
    if se == 0:
        raise SkillError("both groups have zero variance; the test is undefined")
    t_value = (mean_a - mean_b) / se
    # two-sided p from the normal approximation; documented as an approximation
    p_value = math.erfc(abs(t_value) / math.sqrt(2.0))
    return SkillResult(
        name="welch_test",
        metrics={
            "mean_a": mean_a,
            "mean_b": mean_b,
            "difference": mean_a - mean_b,
            "t": t_value,
            "p": p_value,
            "n_a": float(len(first)),
            "n_b": float(len(second)),
        },
        notes=("p value uses the normal approximation, not Student's t",),
    )


def correlation(rows: Iterable[Mapping[str, Any]], *, x: str, y: str) -> SkillResult:
    """Pearson's r and the least-squares slope."""
    data = _rows(rows)
    xs = _column(data, x)
    ys = _column(data, y)
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((item - mx) ** 2 for item in xs)
    syy = sum((item - my) ** 2 for item in ys)
    sxy = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    if sxx == 0 or syy == 0:
        raise SkillError("a column has zero variance; correlation is undefined")
    r = sxy / math.sqrt(sxx * syy)
    return SkillResult(name="correlation", metrics={"r": r, "slope": sxy / sxx, "n": float(n)})


def histogram(values: Iterable[float], *, bins: int = 10) -> dict[str, Any]:
    items = [float(item) for item in values]
    if not items:
        raise SkillError("no values to bin")
    low, high = min(items), max(items)
    if low == high:
        return {"bins": [(low, len(items))], "low": low, "high": high}
    width = (high - low) / bins
    counts = [0] * bins
    for item in items:
        index = min(int((item - low) / width), bins - 1)
        counts[index] += 1
    return {
        "bins": [(low + index * width, counts[index]) for index in range(bins)],
        "low": low,
        "high": high,
    }


def write_metrics(path: Path, result: SkillResult) -> dict[str, Any]:
    payload = json.dumps(result.describe(), indent=2, sort_keys=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload + "\n", encoding="utf-8")
    return {"path": str(path), "bytes": len(payload)}


def plot_groups(
    rows: Iterable[Mapping[str, Any]],
    *,
    group: str,
    x: str,
    y: str,
    out: Path,
) -> dict[str, Any]:
    """Scatter by group plus a bar chart of the per-group mean (Agg backend)."""
    data = _rows(rows)
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 174, sys.exc_info()[1])
        raise SkillError(f"matplotlib is unavailable: {type(exc).__name__}: {exc}") from exc
    groups: dict[str, dict[str, list[float]]] = {}
    for row in data:
        label = str(row.get(group, ""))
        bucket = groups.setdefault(label, {"x": [], "y": []})
        bucket["x"].append(float(row[x]))
        bucket["y"].append(float(row[y]))
    figure, axes = plt.subplots(1, 2, figsize=(10, 4), dpi=150)
    for label, bucket in sorted(groups.items()):
        axes[0].scatter(bucket["x"], bucket["y"], s=12, label=label)
    axes[0].set_title(f"{x} vs {y} by {group}")
    axes[0].set_xlabel(x)
    axes[0].set_ylabel(y)
    axes[0].legend()
    labels = sorted(groups)
    means = [sum(groups[label]["y"]) / len(groups[label]["y"]) for label in labels]
    axes[1].bar(labels, means)
    axes[1].set_title(f"mean {y} per {group}")
    axes[1].set_ylabel(f"mean({y})")
    figure.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(out, format="png")
    plt.close(figure)
    return {"path": str(out), "bytes": out.stat().st_size}


SKILLS: dict[str, Callable[..., SkillResult]] = {
    "group_statistics": group_statistics,
    "welch_test": welch_test,
    "correlation": correlation,
}


__all__ = [
    "DEFAULT_SEED",
    "MIN_ROWS",
    "SKILLS",
    "SkillError",
    "SkillResult",
    "correlation",
    "group_statistics",
    "histogram",
    "plot_groups",
    "welch_test",
    "write_metrics",
]
