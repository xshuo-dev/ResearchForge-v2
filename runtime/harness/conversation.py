"""ResearchForge Conversation Layer.

The conversation layer is the user-facing entry point of the Research Harness.
It persists user and assistant messages, calls the real model through the
Harness Orchestrator to parse natural-language goals into structured plans,
and -- only after the user confirms -- creates real projects and research
tasks in the store. Nothing here is mocked: every plan comes from a live model
call and every project/task is a real database row with a real workspace
directory.

The flow is intentionally two-step:
1. ``send_message`` parses the goal, calls the model, and stores the assistant
   message with the structured plan so the user can review it.
2. ``confirm_plan`` (called when the user confirms) creates the real project,
   links the conversation to it, and creates the research tasks.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any, Callable

from runtime.harness.orchestrator import HarnessOrchestrator, OrchestratorError, ProjectPlan


class ConversationError(RuntimeError):
    """The conversation layer refuses a request."""


def _slug(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.lower())[:40]


def _plan_summary_text(plan: ProjectPlan) -> str:
    lines = [
        "已根据你的请求生成研究项目创建计划：",
        f"项目名称：{plan.projectTitle}",
        f"研究方向：{plan.researchDirection or '（未指定）'}",
    ]
    if plan.discipline:
        lines.append(f"学科领域：{plan.discipline}")
    if plan.degree:
        lines.append(f"学位层次：{plan.degree}")
    if plan.goals:
        lines.append("研究目标：" + "；".join(plan.goals))
    if plan.researchQuestions:
        lines.append("研究问题：" + "；".join(plan.researchQuestions))
    if plan.scope:
        lines.append(f"研究范围：{plan.scope}")
    if plan.method:
        lines.append(f"研究方法：{plan.method}")
    lines.append(f"研究任务（{len(plan.tasks)} 项）：")
    for index, task in enumerate(plan.tasks, start=1):
        deps = f"（依赖：{', '.join(task.dependsOn)}）" if task.dependsOn else ""
        lines.append(f"{index}. {task.title} — {task.description or '见任务说明'} [{task.agent}]{deps}")
    lines.append("")
    lines.append("确认后将创建真实项目与研究任务。")
    return "\n".join(lines)


class ConversationService:
    """Persists conversation messages and turns goals into real projects."""

    def __init__(
        self,
        store: Any,
        orchestrator: HarnessOrchestrator | None = None,
        projects_root: Path | None = None,
    ) -> None:
        self.store = store
        self._orchestrator = orchestrator or HarnessOrchestrator()
        self._projects_root = projects_root

    def create_conversation(self, title: str = "新对话", project_id: str = "", kind: str = "general") -> dict[str, Any]:
        return self.store.add_conversation(title=title, project_id=project_id, kind=kind)

    def send_message(self, conversation_id: str, content: str) -> dict[str, Any]:
        """Store the user message, call the real model, and store the plan.

        Returns the user message, the assistant message (which carries the
        structured plan in its ``meta``), and the parsed plan so the UI can
        show it before the project is created.
        """
        conversation = self.store.get_conversation(conversation_id)
        content = str(content or "").strip()
        if not content:
            raise ConversationError("message content must not be empty")

        user_message = self.store.add_conversation_message(conversation_id, "user", content)

        try:
            plan = self._orchestrator.plan(content)
        except OrchestratorError as error:
            # Surface model failures honestly: store the error as the assistant
            # reply so the UI can show the real failure, and re-raise so the
            # client sees a proper error status.
            error_message = self.store.add_conversation_message(
                conversation_id,
                "assistant",
                f"计划生成失败：{error}",
                meta={"error": str(error), "status": "error"},
            )
            raise ConversationError(str(error)) from error

        assistant_message = self.store.add_conversation_message(
            conversation_id,
            "assistant",
            _plan_summary_text(plan),
            meta={"plan": plan.describe(), "status": "plan_ready"},
        )
        return {
            "conversation": conversation,
            "userMessage": user_message,
            "assistantMessage": assistant_message,
            "plan": plan.describe(),
            "status": "plan_ready",
        }

    def confirm_plan(self, conversation_id: str, plan: dict[str, Any] | None = None) -> dict[str, Any]:
        """Create the real project, link the conversation, and create tasks.

        The plan may be supplied explicitly (from the UI's last plan) or
        recovered from the most recent assistant message in the conversation.
        """
        conversation = self.store.get_conversation(conversation_id)
        if plan is None:
            plan = self._latest_plan(conversation_id)
        if not isinstance(plan, dict) or not plan:
            raise ConversationError("no pending plan to confirm; send a goal first")

        title = str(plan.get("projectTitle") or "Research Project").strip()[:80]
        if not title:
            raise ConversationError("the plan does not include a project title")

        if self._projects_root is None:
            raise ConversationError("projects root is not configured for this conversation service")
        slug = _slug(title)
        root = (self._projects_root / f"{slug or 'project'}-{os.urandom(3).hex()}").resolve()
        root.mkdir(parents=True, exist_ok=True)
        try:
            root.relative_to(self._projects_root.resolve())
        except ValueError as error:
            raise ConversationError("project root escapes the projects directory") from error

        research_direction = str(plan.get("researchDirection") or "").strip()
        topic = research_direction or title
        description = research_direction or str(plan.get("scope") or "").strip()
        discipline = str(plan.get("discipline") or "").strip()
        goals = [str(g).strip() for g in (plan.get("goals") or []) if str(g).strip()]
        research_questions = [
            str(q).strip() for q in (plan.get("researchQuestions") or []) if str(q).strip()
        ]
        scope = str(plan.get("scope") or "").strip()
        method = str(plan.get("method") or "").strip()

        project = self.store.add_project(
            title, str(root),
            topic=topic,
            description=description,
            discipline=discipline,
            research_questions=research_questions,
            scope=scope,
            method=method,
            goals=goals,
        )

        # Record the project's durable context before any task exists, so a project
        # created from a conversation always carries its goal/question/scope memory.
        if goals:
            for goal in goals:
                self.store.add_memory(project["project_id"], "goal", goal)
        if research_questions:
            for question in research_questions:
                self.store.add_memory(project["project_id"], "open_question", question)
        if scope:
            self.store.add_memory(project["project_id"], "limitation", scope)
        self.store.update_conversation(conversation_id, project_id=project["project_id"])

        created_tasks: list[dict[str, Any]] = []
        for index, item in enumerate(plan.get("tasks") or [], start=1):
            if not isinstance(item, dict):
                continue
            task = self.store.add_task(project["project_id"], str(item.get("title") or f"任务 {index}")[:200], kind="research")
            created_tasks.append(
                {
                    "taskId": task["task_id"],
                    "title": task["title"],
                    "agent": str(item.get("agent") or "research-planner"),
                    "dependsOn": [str(dep) for dep in (item.get("dependsOn") or [])],
                }
            )

        confirmation = self.store.add_conversation_message(
            conversation_id,
            "assistant",
            f"已创建项目「{project['name']}」，并生成 {len(created_tasks)} 项研究任务与任务依赖关系。现在可以在项目工作区中继续。",
            meta={"status": "created", "projectId": project["project_id"], "tasks": created_tasks},
        )
        return {
            "conversation": self.store.get_conversation(conversation_id),
            "project": project,
            "tasks": created_tasks,
            "message": confirmation,
            "status": "created",
        }

    def _latest_plan(self, conversation_id: str) -> dict[str, Any] | None:
        messages = self.store.list_conversation_messages(conversation_id)
        for message in reversed(messages):
            if message.get("role") == "assistant" and message.get("meta", {}).get("plan"):
                return message["meta"]["plan"]
        return None
