"""ResearchForge Harness Orchestrator.

The orchestrator is the conversation brain of the Research Harness. It takes a
natural-language user message, calls the real model provider to parse the goal,
and produces a structured plan (project name, research direction, research
tasks). It does NOT create a project directly -- it returns the plan so the
user can confirm before a real project is created.

This module reuses the existing provider chain (``resolve_provider`` +
litellm) exactly as the thesis writing module does. No new model client is
introduced, and no call is ever mocked.
"""

from __future__ import annotations
import logging
import sys

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from runtime.llm_provider import ProviderConfig, ProviderError, litellm_model, resolve_provider

ORCHESTRATOR_SYSTEM_PROMPT = """\
You are the Harness Orchestrator inside ResearchForge, an enterprise AI research harness.

Your job is to parse a user's natural-language research request and produce a
structured project creation plan. Given the user's message, return a JSON object
with exactly these fields:

{
  "projectTitle": "a short, precise project title",
  "researchDirection": "one or two sentences describing the research direction",
  "discipline": "the academic discipline (e.g. computer science)",
  "degree": "the degree level if stated (e.g. bachelor, master, PhD), otherwise empty string",
  "goals": ["the concrete research goals the user stated, as short strings"],
  "researchQuestions": ["the specific research questions to answer, as short strings"],
  "scope": "one or two sentences on the research scope/boundaries",
  "method": "the research method/approach, or empty string if not specified",
  "tasks": [
    {
      "id": "a short task id",
      "title": "task title",
      "description": "what this task does",
      "agent": "the agent id that should handle this task (one of: research-planner, literature-agent, research-gap-agent, methodology-agent, outline-agent, writing-agent, citation-agent, reviewer-agent, data-agent, formatting-agent)",
      "outputs": ["the exact file name(s) this task must produce, e.g. literature_review.md"],
      "dependsOn": ["ids of tasks this depends on, or empty array"]
    }
  ]
}

Rules:
- Only return the JSON object. No prose, no markdown fences.
- Base the plan strictly on what the user asked. Do not invent requirements,
  goals, questions, scope or method the user did not state; leave the matching
  fields empty when the request does not provide them.
- The tasks list should cover the full research lifecycle: planning, literature,
  gap analysis, methodology, outline, writing, citation, review, formatting.
- Every task must declare at least one concrete output file name.
- If the user did not specify a degree, set "degree" to "".
- If the user did not state any goal/question/scope/method, set the matching
  field to an empty array or empty string.
"""



_log = logging.getLogger(__name__)
class OrchestratorError(RuntimeError):
    """The orchestrator cannot complete a request."""


@dataclass
class TaskPlanItem:
    id: str
    title: str
    description: str
    agent: str
    #: ids of the plan tasks this one depends on. These are the orchestrator's
    #: own task node ids (model-generated, verbatim from the plan JSON) - NOT
    #: agent ids, tool names or file names. Consumers that render or resolve
    #: edges must treat them as opaque node ids within the same plan.
    dependsOn: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)


@dataclass
class ProjectPlan:
    projectTitle: str
    researchDirection: str
    discipline: str
    degree: str
    tasks: list[TaskPlanItem]
    goals: list[str] = field(default_factory=list)
    researchQuestions: list[str] = field(default_factory=list)
    scope: str = ""
    method: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "projectTitle": self.projectTitle,
            "researchDirection": self.researchDirection,
            "discipline": self.discipline,
            "degree": self.degree,
            "goals": list(self.goals),
            "researchQuestions": list(self.researchQuestions),
            "scope": self.scope,
            "method": self.method,
            "tasks": [
                {
                    "id": t.id,
                    "title": t.title,
                    "description": t.description,
                    "agent": t.agent,
                    "dependsOn": t.dependsOn,
                    "outputs": t.outputs,
                }
                for t in self.tasks
            ],
        }


def _extract_text(response: Any) -> str:
    try:
        content = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError) as error:
        raise OrchestratorError(f"the model returned an unusable response: {type(error).__name__}") from error
    if content is None:
        raise OrchestratorError("the model returned an empty completion")
    return str(content).strip()


class HarnessOrchestrator:
    """Parses natural-language goals into a structured project plan."""

    def __init__(
        self,
        provider_factory: Callable[[], ProviderConfig] = resolve_provider,
        complete: Callable[..., Any] | None = None,
    ) -> None:
        self._provider_factory = provider_factory
        self._complete = complete or self._litellm_complete

    def _litellm_complete(self, config: ProviderConfig, messages: list[dict[str, str]], *, max_tokens: int, stream: bool = False, **kwargs: Any) -> Any:
        import litellm

        return litellm.completion(
            model=litellm_model(config),
            messages=messages,
            api_key=config.require_key(),
            api_base=config.base_url,
            max_tokens=max_tokens,
            stream=stream,
            **kwargs,
        )

    def _build_plan_from_json(self, parsed: Any) -> ProjectPlan:
        """Build a :class:ProjectPlan from parsed model JSON (shared by plan and plan_stream)."""
        if not isinstance(parsed, dict):
            raise OrchestratorError("the model returned a plan that is not a JSON object")

        title = str(parsed.get("projectTitle") or "Research Project").strip()
        direction = str(parsed.get("researchDirection") or "").strip()
        discipline = str(parsed.get("discipline") or "").strip()
        degree = str(parsed.get("degree") or "").strip()

        def _string_list(raw: Any) -> list[str]:
            if isinstance(raw, str):
                raw = [raw]
            if not isinstance(raw, list):
                return []
            return [str(item).strip() for item in raw if str(item).strip()]

        goals = _string_list(parsed.get("goals"))
        research_questions = _string_list(parsed.get("researchQuestions"))
        scope = str(parsed.get("scope") or "").strip()
        method = str(parsed.get("method") or "").strip()

        tasks: list[TaskPlanItem] = []
        raw_tasks = parsed.get("tasks") or []
        if isinstance(raw_tasks, list):
            for index, item in enumerate(raw_tasks):
                if not isinstance(item, dict):
                    continue
                raw_outputs = (
                    item.get("outputs")
                    or item.get("outputFiles")
                    or item.get("expectedOutputFiles")
                    or []
                )
                if isinstance(raw_outputs, str):
                    raw_outputs = [raw_outputs]
                outputs = [
                    str(name).strip()
                    for name in raw_outputs
                    if str(name).strip()
                ] if isinstance(raw_outputs, list) else []
                tasks.append(
                    TaskPlanItem(
                        id=str(item.get("id") or f"task_{index + 1}"),
                        title=str(item.get("title") or f"Task {index + 1}"),
                        description=str(item.get("description") or ""),
                        agent=str(item.get("agent") or "research-planner"),
                        dependsOn=[str(dep) for dep in (item.get("dependsOn") or []) if isinstance(item.get("dependsOn"), list)],
                        outputs=outputs,
                    )
                )

        return ProjectPlan(
            projectTitle=title,
            researchDirection=direction,
            discipline=discipline,
            degree=degree,
            tasks=tasks,
            goals=goals,
            researchQuestions=research_questions,
            scope=scope,
            method=method,
        )

    def plan(self, goal: str, *, max_tokens: int = 2048) -> ProjectPlan:
        """Call the real model to parse ``goal`` into a :class:`ProjectPlan`."""
        if not str(goal or "").strip():
            raise OrchestratorError("the research goal must not be empty")
        try:
            config = self._provider_factory()
            config.require_key()
        except ProviderError as error:
            raise OrchestratorError(str(error)) from error

        messages = [
            {"role": "system", "content": ORCHESTRATOR_SYSTEM_PROMPT},
            {"role": "user", "content": goal},
        ]
        started = time.time()
        try:
            response = self._complete(config, messages, max_tokens=max_tokens)
        except Exception as error:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 234, sys.exc_info()[1])
            raise OrchestratorError(f"the model call failed: {type(error).__name__}: {error}") from error

        text = _extract_text(response)
        parsed = self._parse_json(text)
        if not isinstance(parsed, dict):
            raise OrchestratorError("the model returned a plan that is not a JSON object")

        title = str(parsed.get("projectTitle") or "Research Project").strip()
        direction = str(parsed.get("researchDirection") or "").strip()
        discipline = str(parsed.get("discipline") or "").strip()
        degree = str(parsed.get("degree") or "").strip()

        def _string_list(raw: Any) -> list[str]:
            if isinstance(raw, str):
                raw = [raw]
            if not isinstance(raw, list):
                return []
            return [str(item).strip() for item in raw if str(item).strip()]

        goals = _string_list(parsed.get("goals"))
        research_questions = _string_list(parsed.get("researchQuestions"))
        scope = str(parsed.get("scope") or "").strip()
        method = str(parsed.get("method") or "").strip()

        tasks: list[TaskPlanItem] = []
        raw_tasks = parsed.get("tasks") or []
        if isinstance(raw_tasks, list):
            for index, item in enumerate(raw_tasks):
                if not isinstance(item, dict):
                    continue
                raw_outputs = (
                    item.get("outputs")
                    or item.get("outputFiles")
                    or item.get("expectedOutputFiles")
                    or []
                )
                if isinstance(raw_outputs, str):
                    raw_outputs = [raw_outputs]
                outputs = [
                    str(name).strip()
                    for name in raw_outputs
                    if str(name).strip()
                ] if isinstance(raw_outputs, list) else []
                tasks.append(
                    TaskPlanItem(
                        id=str(item.get("id") or f"task_{index + 1}"),
                        title=str(item.get("title") or f"Task {index + 1}"),
                        description=str(item.get("description") or ""),
                        agent=str(item.get("agent") or "research-planner"),
                        dependsOn=[str(dep) for dep in (item.get("dependsOn") or []) if isinstance(item.get("dependsOn"), list)],
                        outputs=outputs,
                    )
                )

        return ProjectPlan(
            projectTitle=title,
            researchDirection=direction,
            discipline=discipline,
            degree=degree,
            tasks=tasks,
            goals=goals,
            researchQuestions=research_questions,
            scope=scope,
            method=method,
        )

    @staticmethod
    def _parse_json(text: str) -> Any:
        """Best-effort JSON extraction from a model response."""
        text = text.strip()
        # Strip markdown code fences if present.
        if text.startswith("```"):
            first_newline = text.find("\n")
            if first_newline != -1:
                text = text[first_newline + 1:]
            if text.rstrip().endswith("```"):
                text = text.rstrip()[:-3]
        # Try direct parse first.
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        # Find the first {...} block.
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass
        raise OrchestratorError("the model returned a plan that is not valid JSON")
