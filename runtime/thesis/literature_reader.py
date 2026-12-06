"""RC13.5: Literature reading agent - extract structured findings from a work.

Given a collected literature item and its real text (from PDF/DOCX extraction or the
provider abstract), this agent produces structured extractions: research question, method,
experimental design, results, limitations and future directions.

Two hard rules from the phase gate:

* **every conclusion traces to the source text.** Each extraction carries the ``evidence``
  quote it was derived from. When a finding cannot be grounded in real text, it is reported
  with ``confidence=low`` and an explicit ``ungrounded`` marker rather than invented.
* **no fabricated findings.** When a real model is available the agent asks it for a strict
  JSON schema; any call failure raises :class:`ReaderError` and the caller must fall back to
  the deterministic extractor, never to a made-up summary.

The deterministic extractor never invents text: it only selects real sentences from the
provided text that match a section's lexical cues, and marks its output ``source="rule"``.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Mapping


class ReaderError(RuntimeError):
    """A model-backed reading call could not yield a usable extraction."""


#: the structured fields a reading produces, in the phase-gate order.
READING_FIELDS = (
    "research_question",
    "method",
    "experimental_design",
    "results",
    "limitations",
    "future_directions",
)

_SECTION_CUES = {
    "research_question": ("we study", "we investigate", "this paper addresses", "we ask", "research question", "we aim"),
    "method": ("we propose", "we use", "method", "we employ", "approach", "we develop", "we adopt"),
    "experimental_design": ("experiment", "we evaluate", "we test", "dataset", "we conduct", "benchmark", "we train"),
    "results": ("result", "we show", "outperform", "accuracy", "we find", "improvement", "we achieve"),
    "limitations": ("limitation", "we note", "caveat", "drawback", "we acknowledge", "restriction"),
    "future_directions": ("future work", "we plan", "next step", "we intend", "we will explore"),
}


@dataclass
class Reading:
    """One structured reading of a literature item."""

    field: str
    value: str
    evidence: str
    confidence: float
    source: str  # "rule" | "model"

    def describe(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "value": self.value,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "source": self.source,
        }


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [part for part in (part.strip() for part in parts) if len(part) > 1]


def _select_sentences(text: str, cues: tuple[str, ...]) -> list[str]:
    """Pick real sentences that mention any of the field's lexical cues."""

    lowered = text.lower()
    picked = []
    for sentence in _split_sentences(text):
        low = sentence.lower()
        if any(cue in low for cue in cues):
            picked.append(sentence)
    return picked


def deterministic_reading(text: str) -> list[Reading]:
    """Extract structured findings with real sentences only.

    Every ``value`` is a sentence that actually appears in ``text``. When a field has no
    matching sentence, it is reported as an empty value with ``confidence=0.0`` and an
    ``ungrounded`` note in the evidence, so the absence is explicit rather than hidden.
    """

    readings: list[Reading] = []
    for field_name, cues in _SECTION_CUES.items():
        matches = _select_sentences(text, cues)
        if matches:
            value = " ".join(matches[:3])
            evidence = matches[0]
            confidence = round(min(0.6, 0.2 + 0.15 * len(matches)), 2)
        else:
            value = ""
            evidence = "ungrounded: no matching sentence in the provided text"
            confidence = 0.0
        readings.append(Reading(field=field_name, value=value, evidence=evidence, confidence=confidence, source="rule"))
    return readings


_PROMPT_TEMPLATE = (
    "You are a careful academic reading assistant. From the literature text below, extract "
    "structured findings. Only report what the text actually supports. Use this exact JSON "
    'schema: {{"research_question": str, "method": str, "experimental_design": str, '
    '"results": str, "limitations": str, "future_directions": str}}. Each value must be a '
    "short phrase grounded in the text; use an empty string if the text does not support it.\n\n"
    "TEXT:\n{text}\n\nJSON:"
)


class ModelLiteratureReader:
    """Optional reader that asks a real LLM for the structured extraction.

    The call is a genuine network request to the resolved provider over the OpenAI-compatible
    chat-completions endpoint. Any failure raises :class:`ReaderError`; the caller is expected
    to fall back to :func:`deterministic_reading` rather than fabricate a summary.
    """

    def __init__(self, config: Any, *, timeout: float = 40.0) -> None:
        self.config = config
        self.timeout = timeout
        self.model = str(getattr(config, "model", "") or "")

    def read(self, text: str) -> list[Reading]:
        if not (text or "").strip():
            raise ReaderError("no text provided to read")
        key = self.config.require_key()
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [{"role": "user", "content": _PROMPT_TEMPLATE.format(text=text)}],
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        url = str(getattr(self.config, "base_url", "")).rstrip("/") + "/chat/completions"
        request = urllib.request.Request(  # noqa: S310 - https only
            url,
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                body = response.read(4 * 1024 * 1024)
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as error:
            raise ReaderError(f"model reader request failed: {error}") from error
        try:
            content = json.loads(body.decode("utf-8", errors="replace"))["choices"][0]["message"]["content"]
            data = json.loads(content)
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as error:
            raise ReaderError(f"model reader returned unusable json: {error}") from error
        readings: list[Reading] = []
        for field_name in READING_FIELDS:
            value = str(data.get(field_name) or "")
            if not value:
                readings.append(Reading(field_name, "", "ungrounded: model returned no value for this field", 0.0, "model"))
            else:
                # Ground the value in the real text: the first sentence of the value must appear
                # in the provided text (allowing minor case/whitespace differences).
                head = _split_sentences(value)[0] if _split_sentences(value) else value
                if head.lower() in text.lower():
                    readings.append(Reading(field_name, value, head, 0.85, "model"))
                else:
                    readings.append(Reading(field_name, value, f"ungrounded: model value not found verbatim in text", 0.4, "model"))
        return readings


__all__ = [
    "ModelLiteratureReader",
    "READING_FIELDS",
    "ReaderError",
    "Reading",
    "deterministic_reading",
]
