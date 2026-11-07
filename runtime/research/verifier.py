"""Number verification for P4-11.

A research report claims numbers ("mean difference 2.22", "p = 0.031"). Those
numbers must come from a machine-readable result, not from the prose. This module
extracts every numeric claim from a report, compares it with the metrics that the
experiment actually produced, and flags anything it cannot tie to a measured value.

The verifier never "fixes" a number and never declares a claim true: it returns
`verified`, `mismatch` (a value close to a metric but outside tolerance) or
`unverified` (no matching metric at all). Callers decide what to show a human.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

NUMBER = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
CLAIM_PATTERN = re.compile(rf"(?P<label>[A-Za-z\u4e00-\u9fff][\w\u4e00-\u9fff \-]{{0,40}}?)\s*(?:=|:|：|为)\s*(?P<value>{NUMBER})\s*(?P<unit>[%\u00b0a-zA-Z]*)")
BARE_CITATION = re.compile(r"\[(\d+)\]")

STOPWORDS = {"the", "a", "an", "of", "for", "and", "value", "measured", "result"}

DEFAULT_RELATIVE_TOLERANCE = 0.02
DEFAULT_ABSOLUTE_TOLERANCE = 0.005


@dataclass(frozen=True)
class NumericClaim:
    label: str
    value: float
    unit: str
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class ClaimCheck:
    claim: NumericClaim
    status: str  # verified | mismatch | unverified
    metric: str | None = None
    measured: float | None = None
    delta: float | None = None
    note: str = ""


def _norm(text: str) -> str:
    return re.sub(r"[\s_\-]+", "", text).lower()


def extract_claims(report: str) -> list[NumericClaim]:
    """Every ``label = number`` style claim in the report."""
    claims: list[NumericClaim] = []
    seen: set[tuple[int, int]] = set()
    for match in CLAIM_PATTERN.finditer(report):
        span = (match.start("value"), match.end("value"))
        if span in seen:
            continue
        seen.add(span)
        try:
            value = float(match.group("value"))
        except ValueError:
            continue
        if math.isnan(value) or math.isinf(value):
            continue
        claims.append(
            NumericClaim(
                label=match.group("label").strip(),
                value=value,
                unit=match.group("unit") or "",
                text=match.group(0),
                start=match.start(),
                end=match.end(),
            )
        )
    return claims


def _match_metric(label: str, metrics: Mapping[str, float]) -> str | None:
    """Find the metric a label names, without matching on single letters.

    Exact matches win. Otherwise every token of the label must appear inside the
    metric's own tokens, and a one-letter label (``n``) never matches anything: it
    is the classic false positive that made ``n = 30`` look like a mean.
    """
    target = _norm(label)
    if not target:
        return None
    for name in metrics:
        if _norm(name) == target:
            return name
    tokens = [token for token in re.split(r"[\s_\-]+", label.lower()) if token and token not in STOPWORDS]
    if not tokens:
        return None
    longest = max(len(token) for token in tokens)
    if longest < 3 and len(tokens) < 2:
        return None
    for name in sorted(metrics, key=len, reverse=True):
        metric_tokens = [token for token in re.split(r"[\s_\-]+", name.lower()) if token and token not in STOPWORDS]
        if not metric_tokens:
            continue
        # Token equality only: substring matching made ``sd_control`` match ``n_control``
        # because a single letter happens to appear inside another word.
        if set(metric_tokens) <= set(tokens) or set(tokens) <= set(metric_tokens):
            return name
    return None


def verify_report(
    report: str,
    metrics: Mapping[str, float],
    *,
    relative_tolerance: float = DEFAULT_RELATIVE_TOLERANCE,
    absolute_tolerance: float = DEFAULT_ABSOLUTE_TOLERANCE,
    skip_labels: Iterable[str] = (),
) -> dict[str, Any]:
    """Compare the report's numbers against the measured metrics."""
    skip = {_norm(item) for item in skip_labels}
    checks: list[ClaimCheck] = []
    for claim in extract_claims(report):
        if _norm(claim.label) in skip:
            continue
        name = _match_metric(claim.label, metrics)
        if name is None:
            checks.append(ClaimCheck(claim=claim, status="unverified", note="no measured metric carries this label"))
            continue
        measured = float(metrics[name])
        delta = abs(claim.value - measured)
        allowed = max(absolute_tolerance, abs(measured) * relative_tolerance)
        if delta <= allowed:
            checks.append(ClaimCheck(claim=claim, status="verified", metric=name, measured=measured, delta=delta))
        else:
            checks.append(
                ClaimCheck(
                    claim=claim,
                    status="mismatch",
                    metric=name,
                    measured=measured,
                    delta=delta,
                    note=f"report says {claim.value}, measurement says {measured} (allowed {allowed:.4g})",
                )
            )

    counts = {"verified": 0, "mismatch": 0, "unverified": 0}
    for check in checks:
        counts[check.status] += 1
    return {
        "ok": counts["mismatch"] == 0,
        "counts": counts,
        "claims": [
            {
                "label": check.claim.label,
                "text": check.claim.text,
                "value": check.claim.value,
                "status": check.status,
                "metric": check.metric,
                "measured": None if check.measured is None else round(check.measured, 6),
                "delta": None if check.delta is None else round(check.delta, 6),
                "note": check.note,
            }
            for check in checks
        ],
        "needs_review": [check.claim.text for check in checks if check.status != "verified"],
    }


def citations_are_resolvable(report: str, record_ids: Iterable[str]) -> dict[str, Any]:
    """Do the ``[n]`` markers in the report point at records that exist?"""
    available = {str(item) for item in record_ids}
    used = sorted({match.group(1) for match in BARE_CITATION.finditer(report)}, key=int)
    missing = [item for item in used if item not in available]
    return {"used": used, "missing": missing, "ok": not missing}


__all__ = [
    "ClaimCheck",
    "NumericClaim",
    "citations_are_resolvable",
    "extract_claims",
    "verify_report",
]
