"""P3-F6: AI thesis writing backed by the shared DeepSeek provider.

The thesis studio has no model client of its own. This module is a thin,
controlled seam over the *existing* provider (:mod:`runtime.llm_provider`) - the
same one the Agent Runner consumes - so the thesis workspace can generate an
outline, draft a chapter, write with the saved literature, and rewrite/expand/
polish, without creating a second model client or touching the Agent architecture.

The API key is only ever read from the environment by ``resolve_provider``; the
result carries model/token metadata and never the key. A missing key or a failed
call raises :class:`ThesisWritingError` with the real reason; it never falls back
to a static template or a simulated response.
"""

from __future__ import annotations
import logging
import sys

import time
from dataclasses import dataclass
from typing import Any, Callable

from runtime.llm_provider import ProviderConfig, ProviderError, litellm_model, resolve_provider

WRITE_SYSTEM_PROMPT = """\
You are the writing assistant inside ResearchForge, a research-paper workspace.

You write academic prose in the language the user asks for (default: Simplified
Chinese). Follow the requested structure exactly and do not add meta commentary,
preamble or postamble - return the content itself.

Rules:
- Never invent citations. When the user supplies references, cite them by the
  exact labels given; when no references are supplied, do not fabricate any.
- Keep the tone formal and precise, matching a thesis chapter.
- Do not output markdown code fences unless the user explicitly asks for them.
"""

MAX_TOKENS_DEFAULT = 2048



_log = logging.getLogger(__name__)
class ThesisWritingError(RuntimeError):
    """A thesis writing call cannot be completed."""


@dataclass
class WritingResult:
    text: str
    model: str
    provider: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    elapsed_ms: int

    def describe(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "model": self.model,
            "provider": self.provider,
            "promptTokens": self.prompt_tokens,
            "completionTokens": self.completion_tokens,
            "totalTokens": self.total_tokens,
            "elapsedMs": self.elapsed_ms,
            "source": "deepseek",
        }


def _extract_text(response: Any) -> str:
    try:
        content = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError) as error:
        raise ThesisWritingError(f"the model returned an unusable response: {type(error).__name__}") from error
    if content is None:
        raise ThesisWritingError("the model returned an empty completion")
    return str(content).strip()


def _extract_usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {}
    return {
        "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
    }


class ThesisWriter:
    """Builds thesis prompts and runs one controlled completion per request.

    ``provider_factory`` defaults to :func:`resolve_provider`; ``complete`` is the
    low-level completion callable and defaults to litellm, so tests can stub the
    network while still exercising the real prompt-building and metadata path.
    """

    def __init__(
        self,
        provider_factory: Callable[[], ProviderConfig] = resolve_provider,
        complete: Callable[..., Any] | None = None,
    ) -> None:
        self._provider_factory = provider_factory
        self._complete = complete or self._litellm_complete

    # ------------------------------------------------------------------ transport
    def _litellm_complete(self, config: ProviderConfig, messages: list[dict[str, str]], *, max_tokens: int) -> Any:
        import litellm

        return litellm.completion(
            model=litellm_model(config),
            messages=messages,
            api_key=config.require_key(),
            api_base=config.base_url,
            max_tokens=max_tokens,
        )

    def _run(self, user_prompt: str, *, max_tokens: int = MAX_TOKENS_DEFAULT) -> WritingResult:
        try:
            config = self._provider_factory()
            config.require_key()
        except ProviderError as error:
            raise ThesisWritingError(str(error)) from error
        messages = [
            {"role": "system", "content": WRITE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
        started = time.monotonic()
        try:
            response = self._complete(config, messages, max_tokens=max_tokens)
        except ThesisWritingError:
            raise
        except Exception as error:  # noqa: BLE001 - surface the real transport/model failure
            _log.debug("suppressed exception at %s:%d: %s", __name__, 131, sys.exc_info()[1])
            raise ThesisWritingError(f"the model call failed: {type(error).__name__}: {error}") from error
        usage = _extract_usage(response)
        return WritingResult(
            text=_extract_text(response),
            model=config.model,
            provider=config.name,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            total_tokens=usage.get("total_tokens", 0),
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )

    # ------------------------------------------------------------------ capabilities
    def outline(
        self,
        *,
        title: str,
        degree_label: str,
        discipline: str,
        requirement: str,
        existing_chapters: list[str] | None = None,
    ) -> WritingResult:
        parts = [
            f"为以下论文生成一份写作大纲。",
            f"论文题目：{title}",
            f"学位层次：{degree_label}",
        ]
        if discipline:
            parts.append(f"学科方向：{discipline}")
        parts.append(f"用户要求：{requirement}")
        if existing_chapters:
            parts.append("现有章节（请在大纲中体现，可调整顺序与细分）：")
            parts.extend(f"- {name}" for name in existing_chapters)
        parts.append("请输出分章大纲，每章给出编号与标题，并用一句话说明本章要写的内容。")
        return self._run("\n".join(parts))

    def draft(
        self,
        *,
        title: str,
        chapter_title: str,
        requirement: str,
        references: list[str] | None = None,
        language: str = "zh",
    ) -> WritingResult:
        parts = [
            f"请为论文《{title}》撰写章节《{chapter_title}》的初稿。",
            f"写作要求：{requirement}",
            f"输出语言：{language}",
        ]
        if references:
            parts.append("请在正文中引用下列文献（使用给定编号，不要虚构其他文献）：")
            parts.extend(references)
        parts.append("直接输出该章节的正文，可包含小标题。")
        return self._run("\n".join(parts))

    def rewrite(
        self,
        *,
        chapter_title: str,
        body: str,
        instruction: str,
        mode: str = "rewrite",
        language: str = "zh",
    ) -> WritingResult:
        mode_label = {
            "rewrite": "改写（保持原意，优化表达）",
            "expand": "扩写（在原有内容基础上补充展开）",
            "polish": "润色（修正措辞与表达，不改变实质内容）",
        }.get(mode, "改写")
        parts = [
            f"请对论文章节《{chapter_title}》执行：{mode_label}。",
            f"具体要求：{instruction}",
            f"输出语言：{language}",
            "原文如下：",
            body,
            "直接输出处理后的完整章节正文。",
        ]
        return self._run("\n".join(parts))


__all__ = ["ThesisWritingError", "ThesisWriter", "WritingResult", "WRITE_SYSTEM_PROMPT"]
