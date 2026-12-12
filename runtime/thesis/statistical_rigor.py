"""Rigorous statistical reporting helpers for ResearchForge data analysis.

Produces effect sizes, confidence intervals, assumption checks and honest
limitations as plain JSON-serialisable dicts so agents can embed them in
report.md, paper sections or evidence records without inventing numbers.
"""
from __future__ import annotations

import math
from typing import Any, Sequence


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _var(values: Sequence[float], *, ddof: int = 1) -> float:
    m = _mean(values)
    return sum((v - m) ** 2 for v in values) / (len(values) - ddof)


def _sd(values: Sequence[float], *, ddof: int = 1) -> float:
    return math.sqrt(_var(values, ddof=ddof))


def cohens_d(a: Sequence[float], b: Sequence[float]) -> float:
    """Pooled-SD Cohen's d for two independent groups."""
    if len(a) < 2 or len(b) < 2:
        raise ValueError("Cohen's d needs at least two observations per group")
    pooled = math.sqrt(((len(a) - 1) * _var(a) + (len(b) - 1) * _var(b)) / (len(a) + len(b) - 2))
    if pooled == 0:
        return 0.0
    return (_mean(a) - _mean(b)) / pooled


def hedges_g(a: Sequence[float], b: Sequence[float]) -> float:
    """Hedges' g — small-sample corrected Cohen's d."""
    d = cohens_d(a, b)
    df = len(a) + len(b) - 2
    if df <= 0:
        return d
    correction = 1 - 3 / (4 * df - 1)
    return d * correction


def mean_ci(values: Sequence[float], *, confidence: float = 0.95) -> dict[str, float]:
    """Normal-approximation CI for a mean. Honest about the approximation."""
    if not values:
        raise ValueError("mean_ci needs at least one observation")
    n = len(values)
    m = _mean(values)
    se = _sd(values) / math.sqrt(n) if n > 1 else 0.0
    # z for 95% is 1.96; the helper accepts only 0.95 to avoid fake precision.
    if confidence != 0.95:
        raise ValueError("only 0.95 confidence is supported by this stdlib-only helper")
    margin = 1.96 * se
    return {"mean": m, "se": se, "ci_low": m - margin, "ci_high": m + margin, "n": n}


def welch_t(a: Sequence[float], b: Sequence[float]) -> dict[str, float]:
    """Welch t statistic, df and two-sided p approximated via Student-t CDF."""
    if len(a) < 2 or len(b) < 2:
        raise ValueError("Welch t-test needs at least two observations per group")
    ma, mb = _mean(a), _mean(b)
    va, vb = _var(a), _var(b)
    na, nb = len(a), len(b)
    se2 = va / na + vb / nb
    if se2 == 0:
        return {"t": 0.0, "df": float(na + nb - 2), "p": 1.0}
    t = (ma - mb) / math.sqrt(se2)
    df = se2 ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    return {"t": t, "df": df, "p": _two_sided_t_p(abs(t), df)}


def _two_sided_t_p(t: float, df: float) -> float:
    """Regularized incomplete beta via continued fraction (Numerical Recipes)."""
    if t <= 0:
        return 1.0
    x = df / (df + t * t)
    return _betainc(df / 2, 0.5, x)


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lbeta) * _betacf(a, b, x) / a
    return 1 - math.exp(lbeta) * _betacf(b, a, 1 - x) / b


def _betacf(a: float, b: float, x: float) -> float:
    MAXIT, EPS, FPMIN = 200, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < EPS:
            break
    return h


def normality_shapiro_like(values: Sequence[float]) -> dict[str, Any]:
    """Honest heuristic: skewness/kurtosis z-scores, NOT a formal Shapiro test."""
    n = len(values)
    if n < 8:
        return {"assumption": "normality", "status": "insufficient_data", "note": "n<8; no assumption check performed"}
    m, sd = _mean(values), _sd(values)
    if sd == 0:
        return {"assumption": "normality", "status": "degenerate", "note": "zero variance"}
    skew = sum(((v - m) / sd) ** 3 for v in values) / n
    kurt = sum(((v - m) / sd) ** 4 for v in values) / n - 3
    se_skew = math.sqrt(6 / n)
    se_kurt = math.sqrt(24 / n)
    ok = abs(skew / se_skew) < 2 and abs(kurt / se_kurt) < 2
    return {
        "assumption": "normality",
        "status": "plausible" if ok else "questionable",
        "skewness": skew, "kurtosis": kurt,
        "note": "moment-based heuristic only; not a formal hypothesis test",
    }


def variance_homogeneity(a: Sequence[float], b: Sequence[float]) -> dict[str, Any]:
    """Variance ratio heuristic; Welch t-test is used regardless of result."""
    va, vb = _var(a), _var(b)
    ratio = max(va, vb) / min(va, vb) if min(va, vb) > 0 else float("inf")
    return {
        "assumption": "equal_variance",
        "status": "plausible" if ratio < 4 else "questionable",
        "variance_ratio": ratio,
        "note": "rule-of-thumb only; Welch t-test is robust to unequal variance",
    }


def rigorous_group_report(a: Sequence[float], b: Sequence[float], *, label_a: str = "a", label_b: str = "b") -> dict[str, Any]:
    """Complete, honest two-group report with all quantities computed from data."""
    wt = welch_t(a, b)
    return {
        "groups": {
            label_a: {"n": len(a), **mean_ci(a)},
            label_b: {"n": len(b), **mean_ci(b)},
        },
        "effect_size": {"cohens_d": cohens_d(a, b), "hedges_g": hedges_g(a, b)},
        "inference": {"welch_t": wt, "significant_at_0.05": wt["p"] < 0.05},
        "assumptions": [normality_shapiro_like(a), normality_shapiro_like(b), variance_homogeneity(a, b)],
        "limitations": [
            "95% confidence intervals use a normal approximation; small samples should use bootstrap or t-quantiles.",
            "Normality and equal-variance checks are heuristics, not formal tests.",
            "Observational differences do not establish causation without a randomised design.",
        ],
    }
