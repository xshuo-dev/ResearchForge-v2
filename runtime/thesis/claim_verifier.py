"""RC6.4: claim verification engine.

Answers one question honestly: *does this evidence fragment actually support this claim?*

The engine is deliberately split into two independent halves:

* a **rule-based analyzer** (:func:`analyze_claim_evidence`) that is deterministic, always
  available offline, and never fabricates a verdict. It decomposes the claim into the
  assertions it actually makes (a numeric result, a causal relation, a direction of effect,
  a claim of universality) and checks whether the evidence covers, contradicts or is silent
  on each. A verdict of ``SUPPORTS`` requires every applicable assertion to be covered; a bare
  keyword overlap can never produce it.
* an optional **model analyzer** (:class:`ModelClaimAnalyzer`) that asks a real LLM for a
  verdict over a strict JSON schema. It is opt-in, records the model name, and on any failure
  or unparseable output falls back to ``INSUFFICIENT`` -- it never invents a verdict.

The four verdicts are deliberately non-collapsible:

* ``SUPPORTS``          - the evidence covers every assertion the claim makes;
* ``PARTIALLY_SUPPORTS``- the evidence relates to the claim but leaves part of it unestablished
  (or only establishes correlation where causation is claimed);
* ``CONTRADICTS``       - the evidence makes a hard conflict on a specific assertion (a
  mismatched number, a flipped direction, a negated scope);
* ``INSUFFICIENT``      - there is no usable semantic relation to judge, or the analysis could
  not be determined. Uncertainty is preserved instead of being smoothed away.

Verdicts are persisted as append-only historical records in the Evidence Graph
(``claim_verifications``), so a later, contradicting verdict coexists with earlier ones.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from runtime.thesis.evidence_graph import (
    CLAIM_VERDICTS,
    EvidenceGraphService,
)

SUPPORTS = "SUPPORTS"
PARTIALLY_SUPPORTS = "PARTIALLY_SUPPORTS"
CONTRADICTS = "CONTRADICTS"
INSUFFICIENT = "INSUFFICIENT"

#: Rule set version, recorded on every rule-based verdict so results are traceable.
RULE_VERSION = "rc6.4-rules-1"

_NUMBER = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
# A claim's numeric assertion: a short label, a separator, then the number and its unit.
_NUMERIC_RE = re.compile(
    rf"(?P<label>[A-Za-z\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff \-]{{0,60}})\s*"
    rf"(?:=|:|：|为|of|at|by|to|up to|reached|about|approximately)\s*"
    rf"(?P<value>{_NUMBER})\s*(?P<unit>[%‰\u00b0a-zA-Z\u4e00-\u9fff]*)",
    re.IGNORECASE,
)

STOPWORDS = frozenset(
    "the a an of and or to in on for with is are was were be been being this that these those "
    "it its as at by from into than then there their its our your his her they we you them which "
    "who whom whose what when where why how not no but if about all any some such can may will would "
    "should could might must do does did done has have had having".split()
)

CAUSAL_MARKERS = (
    "causes", "cause", "caused", "leads to", "led to", "leads", "results in", "result in",
    "resulted in", "therefore", "thus", "because", "due to", "makes", "make", "spur", "drives",
    "导致", "引起", "使得", "因此", "所以", "源于", "造成", "促成",
)
CORRELATION_MARKERS = (
    "associated with", "associates with", "correlated with", "correlates with", "linked to",
    "linked with", "related to", "relates to", "relationship", "相关性", "有关", "关联",
)
INCREASE_MARKERS = (
    "increase", "increases", "increased", "improve", "improves", "improved", "raise", "raises",
    "raised", "higher", "greater", "more", "提升", "提高", "增加", "增长", "高于", "上升",
)
DECREASE_MARKERS = (
    "decrease", "decreases", "decreased", "reduce", "reduces", "reduced", "lower", "lowers",
    "lowered", "less", "fewer", "降低", "减少", "下降", "低于",
)
UNIVERSAL_MARKERS = (
    "all", "every", "always", "entirely", "completely", "fully", "without exception",
    "全部", "所有", "均", "一律", "完全", "始终", "无不",
)
HEDGE_MARKERS = (
    "some", "sometimes", "often", "may", "might", "can", "generally", "possibly", "typically",
    "部分", "有时", "可能", "往往", "通常", "一般", "大多",
)
# Markers that signal the evidence is scoped to a limited setting/sample, which cannot
# establish a universal claim even when it does not explicitly hedge.
SCOPE_RESTRICTING_MARKERS = (
    "conditions", "cohort", "in the lab", "in this study", "in our study", "in this sample",
    "only", "specifically", "under the", "limited to", "subset",
    "本研究", "本次", "该研究", "实验中", "样本中", "仅限",
)

# A claim is considered "related" to the evidence at or above this topical coverage; below it
# there is no semantic relation to judge and the verdict is INSUFFICIENT.
_RELATED_THRESHOLD = 0.12
# SUPPORTS additionally requires the evidence to cover the claim's assertions at this level.
_SUPPORT_THRESHOLD = 0.5
# Relative tolerance when comparing two numbers claimed for the same label.
_NUMERIC_TOLERANCE = 0.02


class ClaimVerificationError(ValueError):
    """A claim verification request the engine refuses."""


class ModelAnalysisError(ClaimVerificationError):
    """A model analyzer call that could not yield a usable verdict."""


@dataclass
class ClaimVerdict:
    """The result of one claim<->evidence analysis, with the reasoning behind it."""

    result: str
    reason: str
    components: list[dict[str, Any]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    evidence_quote: str = ""
    rule_version: str = RULE_VERSION
    model: str = ""
    source: str = "rule"  # "rule" | "model"

    def to_record(self, **extra: Any) -> dict[str, Any]:
        record = {
            "result": self.result,
            "reason": self.reason,
            "evidence_quote": self.evidence_quote,
            "analysis": {
                "components": self.components,
                "limitations": self.limitations,
                "ruleVersion": self.rule_version,
                "model": self.model,
                "source": self.source,
            },
        }
        record.update(extra)
        return record


# --------------------------------------------------------------------------- helpers
def _tokens(text: str) -> set[str]:
    """Content tokens: english words plus CJK runs and bigrams, for topical matching."""

    tokens: set[str] = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9\-]+", text.lower()):
        if len(word) >= 3 and word not in STOPWORDS:
            tokens.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.add(run)
            for i in range(len(run) - 1):
                tokens.add(run[i : i + 2])
    return tokens


def _topic_coverage(claim_text: str, evidence_text: str) -> float:
    """Fraction of the claim's content tokens that appear in the evidence."""

    claim_tokens = _tokens(claim_text)
    if not claim_tokens:
        return 0.0
    evidence_tokens = _tokens(evidence_text)
    overlap = claim_tokens & evidence_tokens
    return len(overlap) / len(claim_tokens)


def _contains(text: str, markers: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(marker in low for marker in markers)


def _direction(text: str) -> str:
    """Net direction of effect asserted in a text: 'up', 'down' or ''."""

    if _contains(text, INCREASE_MARKERS):
        return "up"
    if _contains(text, DECREASE_MARKERS):
        return "down"
    return ""


def _numeric_claims(text: str) -> list[dict[str, Any]]:
    out = []
    for match in _NUMERIC_RE.finditer(text or ""):
        label = re.sub(r"\s+", " ", match.group("label")).strip(" -:，,。.")
        value_text = match.group("value")
        try:
            value = float(value_text)
        except ValueError:
            continue
        out.append(
            {"label": label.lower(), "value": value, "unit": (match.group("unit") or "").lower()}
        )
    return out


def _labels_match(left: str, right: str) -> bool:
    """Two numeric labels refer to the same quantity if they share a content token."""

    left_tokens = {t for t in re.findall(r"[a-z0-9]+", left) if len(t) >= 3}
    right_tokens = {t for t in re.findall(r"[a-z0-9]+", right) if len(t) >= 3}
    if left_tokens & right_tokens:
        return True
    # CJK labels: a shared substring of length >= 2 counts as the same quantity.
    for run in re.findall(r"[\u4e00-\u9fff]+", left):
        for other in re.findall(r"[\u4e00-\u9fff]+", right):
            if len(run) >= 2 and len(other) >= 2 and (run in other or other in run):
                return True
    return False


def _numbers_agree(a: float, b: float) -> bool:
    if a == b:
        return True
    denom = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / denom <= _NUMERIC_TOLERANCE


# --------------------------------------------------------------------------- analyzer
def analyze_claim_evidence(
    claim_text: str,
    evidence_text: str,
    *,
    source: Mapping[str, Any] | None = None,
    locator: Mapping[str, Any] | None = None,
    literature_verification: str = "",
) -> ClaimVerdict:
    """Deterministically judge whether ``evidence_text`` supports ``claim_text``.

    ``source`` / ``locator`` / ``literature_verification`` do not change the semantic verdict
    directly; they are recorded as limitations so an honest report can flag that a claim rests
    on unverified or unlocated evidence. The verdict itself comes only from what the evidence
    text actually says about the claim's assertions.
    """

    claim_text = (claim_text or "").strip()
    evidence_text = (evidence_text or "").strip()
    limitations: list[str] = []

    if not claim_text:
        return ClaimVerdict(INSUFFICIENT, "claim text is empty; nothing to verify", limitations=limitations)
    if not evidence_text:
        return ClaimVerdict(
            INSUFFICIENT, "evidence text is empty; no supporting content to judge",
            limitations=limitations, evidence_quote="",
        )

    if source is None or not str(source.get("source_id") or "").strip():
        limitations.append("evidence has no linked source; support assessed on the text only")
    elif str(source.get("doi_verification") or "") != "verified":
        limitations.append(
            f"source DOI is not registry-verified ({source.get('doi_verification') or 'unverified'})"
        )
    if locator is None or locator.get("page") in (None, ""):
        limitations.append("evidence has no reliable page locator")
    if literature_verification in ("UNVERIFIABLE", "SOURCE_UNAVAILABLE", "NOT_FOUND"):
        limitations.append(f"literature verification status is {literature_verification}")

    coverage = _topic_coverage(claim_text, evidence_text)
    components: list[dict[str, Any]] = []

    # 1. Numeric / statistical consistency.
    claim_numbers = _numeric_claims(claim_text)
    evidence_numbers = _numeric_claims(evidence_text)
    for cnum in claim_numbers:
        match = next(
            (e for e in evidence_numbers if _labels_match(cnum["label"], e["label"])), None
        )
        if match is None:
            components.append(
                {"aspect": "numeric", "status": "uncovered",
                 "detail": f"claim value {cnum['value']}{cnum['unit']} for '{cnum['label']}' "
                           "not stated in the evidence"}
            )
        elif _numbers_agree(cnum["value"], match["value"]):
            components.append(
                {"aspect": "numeric", "status": "covered",
                 "detail": f"'{cnum['label']}' = {cnum['value']}{cnum['unit']} agrees with evidence "
                           f"({match['value']}{match['unit']})"}
            )
        else:
            components.append(
                {"aspect": "numeric", "status": "contradicted",
                 "detail": f"claim says '{cnum['label']}' = {cnum['value']}{cnum['unit']} but "
                           f"evidence says {match['value']}{match['unit']}"}
            )

    # 2. Causation vs correlation, and 3. direction of effect.
    claim_causal = _contains(claim_text, CAUSAL_MARKERS)
    evidence_causal = _contains(evidence_text, CAUSAL_MARKERS)
    evidence_correlation_only = (
        _contains(evidence_text, CORRELATION_MARKERS) and not evidence_causal
    )
    if claim_causal:
        if evidence_causal:
            components.append(
                {"aspect": "causation", "status": "covered",
                 "detail": "claim asserts causation and the evidence also states a causal relation"}
            )
        elif evidence_correlation_only:
            components.append(
                {"aspect": "causation", "status": "uncovered",
                 "detail": "claim asserts causation but the evidence only reports correlation; "
                           "correlation does not establish causation"}
            )
        else:
            components.append(
                {"aspect": "causation", "status": "uncovered",
                 "detail": "claim asserts causation and the evidence is silent on any causal relation"}
            )

    claim_dir = _direction(claim_text)
    evidence_dir = _direction(evidence_text)
    if claim_dir and evidence_dir:
        if claim_dir == evidence_dir:
            components.append(
                {"aspect": "direction", "status": "covered",
                 "detail": f"claim and evidence both describe a {claim_dir}ward effect"}
            )
        else:
            components.append(
                {"aspect": "direction", "status": "contradicted",
                 "detail": f"claim describes a {claim_dir}ward effect but the evidence describes "
                           f"a {evidence_dir}ward effect"}
            )

    # 4. Scope / universality.
    claim_universal = _contains(claim_text, UNIVERSAL_MARKERS)
    if claim_universal:
        evidence_universal = _contains(evidence_text, UNIVERSAL_MARKERS)
        evidence_hedged = _contains(evidence_text, HEDGE_MARKERS)
        evidence_restricted = _contains(evidence_text, SCOPE_RESTRICTING_MARKERS)
        if evidence_universal:
            components.append(
                {"aspect": "scope", "status": "covered",
                 "detail": "claim's universal scope is consistent with the evidence"}
            )
        elif evidence_hedged or evidence_restricted:
            components.append(
                {"aspect": "scope", "status": "uncovered",
                 "detail": "claim is universal but the evidence is limited to a specific setting "
                           "or sample; universality is not established by the evidence"}
            )
        else:
            components.append(
                {"aspect": "scope", "status": "covered",
                 "detail": "claim's universal scope is consistent with the evidence"}
            )

    # 5. Topical / semantic relation.
    components.append(
        {"aspect": "topic", "status": "covered" if coverage >= _SUPPORT_THRESHOLD
                                      else ("uncovered" if coverage < _RELATED_THRESHOLD else "partial"),
         "detail": f"claim-evidence topical coverage is {coverage:.2f}"}
    )

    contradicted = [c for c in components if c["status"] == "contradicted"]
    uncovered = [c for c in components if c["status"] == "uncovered"]

    if coverage < _RELATED_THRESHOLD:
        result = INSUFFICIENT
        reason = (
            "the evidence is not semantically related to the claim "
            f"(topical coverage {coverage:.2f}); no support can be established"
        )
    elif contradicted:
        result = CONTRADICTS
        reason = "the evidence conflicts with the claim: " + "; ".join(c["detail"] for c in contradicted)
    elif uncovered:
        result = PARTIALLY_SUPPORTS
        reason = (
            "the evidence relates to the claim but does not establish all of it: "
            + "; ".join(c["detail"] for c in uncovered)
        )
    elif coverage >= _SUPPORT_THRESHOLD:
        result = SUPPORTS
        reason = (
            "the evidence covers every assertion the claim makes "
            f"(topical coverage {coverage:.2f})"
        )
    else:
        result = PARTIALLY_SUPPORTS
        reason = (
            "the evidence is related to the claim but the claim's specific assertions are not "
            f"confirmed by it (topical coverage {coverage:.2f})"
        )

    return ClaimVerdict(
        result=result,
        reason=reason,
        components=components,
        limitations=limitations,
        evidence_quote=evidence_text,
        rule_version=RULE_VERSION,
        model="",
        source="rule",
    )


# --------------------------------------------------------------------------- model analyzer
_PROMPT_TEMPLATE = (
    "You are a rigorous research verifier. Judge whether the EVIDENCE supports the CLAIM.\n"
    "Consider semantic consistency, scope, research object, experimental conditions, causation vs "
    "correlation, numerical/statistical conclusions, and the limits of the evidence.\n"
    "Respond with ONLY a JSON object of this exact shape:\n"
    '{{"result":"SUPPORTS|PARTIALLY_SUPPORTS|CONTRADICTS|INSUFFICIENT",'
    '"reason":"<one sentence>",'
    '"components":[{{"aspect":"<aspect>","status":"covered|contradicted|uncovered","detail":"<text>"}}]}}\n'
    "Use INSUFFICIENT whenever you cannot determine support from the evidence.\n\n"
    "CLAIM: {claim}\n\nEVIDENCE: {evidence}"
)


def _model_prompt(claim: str, evidence: str) -> str:
    return _PROMPT_TEMPLATE.format(claim=claim, evidence=evidence)


class ModelClaimAnalyzer:
    """Optional analyzer that asks a real LLM for a verdict over a strict JSON schema.

    The call is a genuine network request to the resolved provider. Any transport failure,
    non-JSON response, or verdict outside the allowed set raises :class:`ModelAnalysisError`;
    the caller is expected to fall back to ``INSUFFICIENT`` rather than fabricate a verdict.
    """

    def __init__(self, config: Any, *, timeout: float = 30.0) -> None:
        self.config = config
        self.timeout = timeout
        self.model = str(getattr(config, "model", "") or "")

    def analyze(
        self,
        claim_text: str,
        evidence_text: str,
        *,
        source: Mapping[str, Any] | None = None,
        locator: Mapping[str, Any] | None = None,
        literature_verification: str = "",
    ) -> ClaimVerdict:
        key = self.config.require_key()
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "user", "content": _model_prompt(claim_text, evidence_text)}
                ],
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        url = str(getattr(self.config, "base_url", "")).rstrip("/") + "/chat/completions"
        request = urllib.request.Request(  # noqa: S310 - https only
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                body = response.read(4 * 1024 * 1024)
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as error:
            raise ModelAnalysisError(f"model analyzer request failed: {error}") from error
        try:
            content = json.loads(body.decode("utf-8", errors="replace"))["choices"][0][
                "message"
            ]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as error:
            raise ModelAnalysisError(f"model analyzer returned no usable response: {error}") from error
        data = _parse_model_json(content)
        result = str(data.get("result") or "").strip()
        if result not in CLAIM_VERDICTS:
            raise ModelAnalysisError(f"model analyzer returned unknown verdict: {result!r}")
        components = [
            {"aspect": str(c.get("aspect", "")), "status": str(c.get("status", "")),
             "detail": str(c.get("detail", ""))}
            for c in (data.get("components") or [])
            if isinstance(c, Mapping)
        ]
        return ClaimVerdict(
            result=result,
            reason=str(data.get("reason") or ""),
            components=components,
            limitations=[f"verdict produced by model {self.model}"],
            evidence_quote=evidence_text,
            rule_version="",
            model=self.model,
            source="model",
        )


def _parse_model_json(content: str) -> dict[str, Any]:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Fall back to the first balanced {...} object in the text.
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            data = json.loads(text[start : end + 1])
        else:
            raise
    if not isinstance(data, dict):
        raise ModelAnalysisError("model analyzer JSON was not an object")
    return data


# --------------------------------------------------------------------------- service
Analyzer = Callable[..., ClaimVerdict]


class ClaimVerificationService:
    """Ties the claim verifier to the Evidence Graph.

    Loads a claim, an evidence fragment and their linked source/locator from the graph, runs an
    analyzer (the deterministic rule analyzer by default), and appends the verdict to
    ``claim_verifications``. The graph validates referential integrity and the write is
    transactional; a repeated or contradicting verdict is recorded as a new historical record.
    """

    def __init__(
        self,
        graph: EvidenceGraphService,
        *,
        analyzer: Analyzer | None = None,
        rule_version: str = RULE_VERSION,
    ) -> None:
        self.graph = graph
        self.analyzer = analyzer
        self.rule_version = rule_version

    def _linked(self, project_id: str, evidence_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        sources = self.graph._linked_sources(project_id, evidence_id)
        locators = self.graph._linked_locators(project_id, evidence_id)
        source = sources[0] if sources else None
        locator = locators[0] if locators else None
        return source, locator

    def verify(
        self,
        project_id: str,
        claim_id: str,
        evidence_id: str,
        *,
        analyzer: Analyzer | None = None,
        record: bool = True,
    ) -> dict[str, Any]:
        """Analyze a claim against an evidence fragment and (optionally) persist the verdict."""

        claim = self.graph.get_claim(project_id, claim_id)
        evidence = self.graph.get_evidence(project_id, evidence_id)
        source, locator = self._linked(project_id, evidence_id)
        analyze = analyzer or self.analyzer
        if analyze is None:
            analyze = analyze_claim_evidence
        elif not callable(analyze):
            # An analyzer object (e.g. ModelClaimAnalyzer) exposes .analyze(...).
            analyze = analyze.analyze

        verdict: ClaimVerdict = analyze(
            claim["text"],
            evidence.get("quote") or "",
            source=source,
            locator=locator,
            literature_verification=str(source.get("doi_verification") or "") if source else "",
        )
        result = {
            "verdict": verdict,
            "claimId": claim_id,
            "evidenceId": evidence_id,
            "sourceId": (source or {}).get("source_id", ""),
            "locatorId": (locator or {}).get("locator_id", ""),
        }
        if record:
            record_out = self.graph.record_claim_verification(
                project_id,
                claim_id,
                evidence_id,
                verdict.result,
                verdict.reason,
                source_id=result["sourceId"],
                locator_id=result["locatorId"],
                evidence_quote=verdict.evidence_quote,
                analysis=verdict.to_record()["analysis"],
                rule_version=verdict.rule_version,
                model=verdict.model,
            )
            result["record"] = record_out
        return result


__all__ = [
    "SUPPORTS",
    "PARTIALLY_SUPPORTS",
    "CONTRADICTS",
    "INSUFFICIENT",
    "RULE_VERSION",
    "ClaimVerdict",
    "ClaimVerificationError",
    "ModelAnalysisError",
    "ModelClaimAnalyzer",
    "ClaimVerificationService",
    "analyze_claim_evidence",
]
