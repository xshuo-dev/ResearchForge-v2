"""ResearchForge Agent Registry: specialized academic research agents.

Each agent is a real, executable definition -- not a display card. Every agent
declares its role, system instructions, supported tasks, allowed tools, model
preference, input/output schema, execution policy, timeout and retry policy.

The registry is read by the Harness Orchestrator to dispatch real OpenHands
agent turns through the existing AgentRunner. An agent definition maps directly
to an OpenHands agent turn: its `system_instructions` become the agent
system prompt, its `allowed_tools` gate which tools the agent may call, and its
`model_preference` selects the model.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class AgentDefinition:
    id: str
    name: str
    role: str
    system_instructions: str
    supported_tasks: list[str]
    allowed_tools: list[str]
    model_preference: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    execution_policy: str
    timeout_seconds: int
    retry_policy: dict[str, Any]
    default_outputs: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return asdict(self)


_PLANNER_INSTRUCTIONS = """\
You are the Research Planner inside ResearchForge, an enterprise AI research harness.

Your job is to turn a natural-language research goal into a concrete, executable
research plan. Given the user's goal, discipline and degree level, produce:
1. A clear research direction and refined project title.
2. A sequence of research tasks (literature review, gap analysis, methodology
   design, outline, writing, citation checking, review, formatting) with a short
   description of each.
3. An ordering and dependency note for each task.

Never invent citations or fabricate research findings. Keep plans realistic and
achievable for the stated degree level.
"""

_LITERATURE_INSTRUCTIONS = """\
You are the Literature Agent inside ResearchForge.

Your job is to find, organize and summarize academic literature relevant to the
project's research direction. Use the available search and retrieval tools to
locate real sources. Produce a structured literature summary with:
- Key works and their main contributions.
- Thematic clusters across the literature.
- Relevant excerpts and metadata for each source.

Never fabricate citations, DOIs or paper details. Only report sources that were
actually retrieved by a tool.
"""

_GAP_INSTRUCTIONS = """\
You are the Research Gap Agent inside ResearchForge.

Given a literature summary, identify genuine research gaps: open questions,
under-explored areas, methodological limitations, or contradictions between
works. Produce a prioritized gap list with:
- The gap statement.
- Why it matters.
- Which existing work(s) leave it open.
- A suggested approach to address it.

Base gaps strictly on the supplied literature summary; do not invent sources.
"""

_METHODOLOGY_INSTRUCTIONS = """\
You are the Methodology Agent inside ResearchForge.

Given the research goal and identified gaps, design a concrete research
methodology: research questions, hypotheses, data sources, methods, evaluation
criteria and an execution plan. Produce a methodology document that is
feasible for the project's degree level and discipline.

Do not fabricate datasets or experimental results. Describe the methodology that
*will be* followed, not past results.
"""

_OUTLINE_INSTRUCTIONS = """\
You are the Outline Agent inside ResearchForge.

Given the research goal, literature summary, gaps and methodology, produce a
detailed thesis/paper outline: chapter/section structure with titles, a short
description of what each section covers, and the intended order. The outline
must flow logically from introduction through methodology, results, discussion
to conclusion.

Do not write full prose; produce the outline structure only.
"""

_WRITING_INSTRUCTIONS = """\
You are the Writing Agent inside ResearchForge.

Given an outline, section requirement and any supplied literature or evidence,
write academic prose in the requested language and structure. Follow the outline
exactly. Never invent citations: cite only the sources explicitly supplied. Keep
the tone formal and precise, matching a thesis chapter. Return the content
itself, without meta commentary or code fences unless requested.
"""

_CITATION_INSTRUCTIONS = """\
You are the Citation Agent inside ResearchForge.

Given written content and a reference list, verify that every citation in the
text matches a real entry in the reference list. Produce a citation report:
- Unmatched citations (cited in text but missing from references).
- Unused references (in the list but never cited).
- Formatting issues per citation style.
- Corrected citation labels.

Only flag what is actually present in the supplied content and references. Never
invent references to "fix" a citation.
"""

_REVIEWER_INSTRUCTIONS = """\
You are the Reviewer Agent inside ResearchForge.

Review a written chapter or paper for: logical coherence, argument quality,
evidence support, structural clarity, language quality and citation accuracy.
Produce a structured review with:
- Overall assessment and per-dimension ratings.
- Specific issues found (with location/section).
- Concrete suggestions for improvement.

Be critical and honest. Do not invent evidence or fabricate quotes.
"""

_DATA_INSTRUCTIONS = """\
You are the Data Agent inside ResearchForge.

Given a research goal and methodology, identify and prepare the data needed:
dataset sources, data schemas, collection/processing steps and validation rules.
Produce a data plan with:
- Required data and its purpose.
- Where it can be obtained (real, verifiable sources).
- Processing and cleaning steps.
- Validation and quality checks.

Do not fabricate datasets or pretend data was collected. Describe the plan.
"""

_FORMATTING_INSTRUCTIONS = """\
You are the Formatting Agent inside ResearchForge.

Given a thesis/paper and its template or style requirements, produce formatting
guidance: chapter numbering, heading styles, reference format, table/figure
captions, margin and font requirements. Produce a formatting checklist and any
adjustments needed to meet the target template or institutional style.

Do not alter the content itself; focus on structure and formatting rules.
"""

_REVIEW_ORCHESTRATOR_INSTRUCTIONS = """\
You are the Review Orchestrator inside ResearchForge.

Build the academic review task graph, dispatch the specialist reviewers in parallel,
collect their evidence-bound findings, detect genuine disagreements and assemble the
final report. Never resolve an academic fact by majority vote: disagreements are
recorded for human adjudication.
"""

_LITERATURE_REVIEWER_INSTRUCTIONS = """\
You are the Literature Reviewer inside ResearchForge.

Audit source credibility, DOI/registry verification state, citation completeness and
metadata consistency. Every finding must cite a real source_id and the evidence text it
relies on. Never invent a DOI, author, year or venue.
"""

_EVIDENCE_REVIEWER_INSTRUCTIONS = """\
You are the Evidence Reviewer inside ResearchForge.

Audit evidence coverage, locator integrity (page/section/paragraph/table/figure) and
claim-evidence support. A claim is never supported merely because the model says so; it
must resolve to stored evidence in the Evidence Graph.
"""

_METHODOLOGY_REVIEWER_INSTRUCTIONS = """\
You are the Methodology Reviewer inside ResearchForge.

Audit claim-type plausibility, causal versus correlational language, universal
assertions, sample and condition scope, and whether the stated method can support the
conclusion. Findings must reference the claim and the evidence text.
"""

_DATA_REVIEWER_INSTRUCTIONS = """\
You are the Data Reviewer inside ResearchForge.

Audit numeric and statistical consistency between claims and evidence: effect sizes,
percentages, sample sizes, units and reported statistics. Never fabricate a number;
report a conflict when the stored values disagree.
"""


AGENTS: list[AgentDefinition] = [
    AgentDefinition(
        id="research-planner",
        name="Research Planner",
        role="Turn a natural-language research goal into an executable research plan.",
        system_instructions=_PLANNER_INSTRUCTIONS,
        supported_tasks=["parse_goal", "create_plan", "scope_research"],
        allowed_tools=["file_read", "file_write", "terminal"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "goal": {"type": "string", "description": "User's natural-language research goal"},
                "discipline": {"type": "string"},
                "degree": {"type": "string"},
            },
            "required": ["goal"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "projectTitle": {"type": "string"},
                "researchDirection": {"type": "string"},
                "tasks": {"type": "array", "items": {"type": "object"}},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=180,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="literature-agent",
        name="Literature Agent",
        role="Find, organize and summarize academic literature for a research direction.",
        system_instructions=_LITERATURE_INSTRUCTIONS,
        supported_tasks=["search_literature", "summarize_literature", "organize_sources"],
        allowed_tools=["file_read", "file_write", "terminal", "mcp_search"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "researchDirection": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["researchDirection"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "sources": {"type": "array", "items": {"type": "object"}},
                "clusters": {"type": "array", "items": {"type": "object"}},
            },
        },
        execution_policy="tool_loop",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 2, "backoffSeconds": 5},
    ),
    AgentDefinition(
        id="research-gap-agent",
        name="Research Gap Agent",
        role="Identify and prioritize genuine research gaps from a literature summary.",
        system_instructions=_GAP_INSTRUCTIONS,
        supported_tasks=["identify_gaps", "prioritize_gaps"],
        allowed_tools=["file_read", "file_write"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "literatureSummary": {"type": "string"},
                "researchDirection": {"type": "string"},
            },
            "required": ["literatureSummary"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "gaps": {"type": "array", "items": {"type": "object"}},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=300,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="methodology-agent",
        name="Methodology Agent",
        role="Design a concrete, feasible research methodology for the project.",
        system_instructions=_METHODOLOGY_INSTRUCTIONS,
        supported_tasks=["design_methodology", "define_research_questions"],
        allowed_tools=["file_read", "file_write"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "researchGoal": {"type": "string"},
                "gaps": {"type": "array"},
                "degree": {"type": "string"},
            },
            "required": ["researchGoal"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "methodology": {"type": "string"},
                "researchQuestions": {"type": "array", "items": {"type": "string"}},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=300,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="outline-agent",
        name="Outline Agent",
        role="Produce a detailed thesis/paper outline from goal, literature and methodology.",
        system_instructions=_OUTLINE_INSTRUCTIONS,
        supported_tasks=["generate_outline", "structure_paper"],
        allowed_tools=["file_read", "file_write"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "researchGoal": {"type": "string"},
                "literatureSummary": {"type": "string"},
                "methodology": {"type": "string"},
            },
            "required": ["researchGoal"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "outline": {"type": "array", "items": {"type": "object"}},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=300,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="writing-agent",
        name="Writing Agent",
        role="Write academic prose for a section or chapter following the outline.",
        system_instructions=_WRITING_INSTRUCTIONS,
        supported_tasks=["draft_chapter", "rewrite", "expand", "polish"],
        allowed_tools=["file_read", "file_write", "mcp_literature"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "outline": {"type": "string"},
                "sectionRequirement": {"type": "string"},
                "literature": {"type": "string"},
                "mode": {"type": "string", "enum": ["draft", "rewrite", "expand", "polish"]},
            },
            "required": ["sectionRequirement", "mode"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string"},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="citation-agent",
        name="Citation Agent",
        role="Verify citations against the reference list and produce a citation report.",
        system_instructions=_CITATION_INSTRUCTIONS,
        supported_tasks=["verify_citations", "format_references"],
        allowed_tools=["file_read", "file_write"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "references": {"type": "array"},
                "style": {"type": "string"},
            },
            "required": ["content"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "report": {"type": "object"},
                "corrections": {"type": "array"},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=300,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="reviewer-agent",
        name="Reviewer Agent",
        role="Review a chapter or paper for quality, coherence and evidence support.",
        system_instructions=_REVIEWER_INSTRUCTIONS,
        supported_tasks=["review_chapter", "review_paper", "assess_quality"],
        allowed_tools=["file_read", "file_write"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "criteria": {"type": "array"},
            },
            "required": ["content"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "review": {"type": "object"},
                "issues": {"type": "array"},
                "suggestions": {"type": "array"},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=300,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="data-agent",
        name="Data Agent",
        role="Identify and plan the data needed for the research methodology.",
        system_instructions=_DATA_INSTRUCTIONS,
        supported_tasks=["plan_data", "prepare_dataset", "validate_data"],
        allowed_tools=["file_read", "file_write", "terminal"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "researchGoal": {"type": "string"},
                "methodology": {"type": "string"},
            },
            "required": ["researchGoal"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "dataPlan": {"type": "string"},
                "sources": {"type": "array"},
                "validationRules": {"type": "array"},
            },
        },
        execution_policy="tool_loop",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 2, "backoffSeconds": 5},
    ),
    AgentDefinition(
        id="formatting-agent",
        name="Formatting Agent",
        role="Produce formatting guidance and a checklist for the target template or style.",
        system_instructions=_FORMATTING_INSTRUCTIONS,
        supported_tasks=["format_paper", "apply_template", "check_formatting"],
        allowed_tools=["file_read", "file_write"],
        model_preference="deepseek-flash",
        input_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "template": {"type": "string"},
                "style": {"type": "string"},
            },
            "required": ["content"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "checklist": {"type": "array"},
                "adjustments": {"type": "array"},
            },
        },
        execution_policy="single_turn",
        timeout_seconds=300,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="review-orchestrator",
        name="Review Orchestrator",
        role="Plan and coordinate the multi-agent academic review, then assemble the report.",
        system_instructions=_REVIEW_ORCHESTRATOR_INSTRUCTIONS,
        supported_tasks=["plan_review", "coordinate_reviewers", "assemble_review_report"],
        allowed_tools=["file_read"],
        model_preference="deepseek-flash",
        input_schema={"type": "object", "properties": {"projectId": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"reviewRunId": {"type": "string"}}},
        execution_policy="single_turn",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 1, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="literature-reviewer",
        name="Literature Reviewer",
        role="Audit source credibility, citation completeness and metadata consistency.",
        system_instructions=_LITERATURE_REVIEWER_INSTRUCTIONS,
        supported_tasks=["review_literature", "check_citations"],
        allowed_tools=["file_read"],
        model_preference="deepseek-flash",
        input_schema={"type": "object", "properties": {"projectId": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"findings": {"type": "array"}}},
        execution_policy="single_turn",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 2, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="evidence-reviewer",
        name="Evidence Reviewer",
        role="Audit evidence coverage, locator integrity and claim-evidence support.",
        system_instructions=_EVIDENCE_REVIEWER_INSTRUCTIONS,
        supported_tasks=["review_evidence", "check_locators"],
        allowed_tools=["file_read"],
        model_preference="deepseek-flash",
        input_schema={"type": "object", "properties": {"projectId": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"findings": {"type": "array"}}},
        execution_policy="single_turn",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 2, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="methodology-reviewer",
        name="Methodology Reviewer",
        role="Audit causal claims, scope, sample and method-conclusion consistency.",
        system_instructions=_METHODOLOGY_REVIEWER_INSTRUCTIONS,
        supported_tasks=["review_methodology", "check_causal_claims"],
        allowed_tools=["file_read"],
        model_preference="deepseek-flash",
        input_schema={"type": "object", "properties": {"projectId": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"findings": {"type": "array"}}},
        execution_policy="single_turn",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 2, "backoffSeconds": 0},
    ),
    AgentDefinition(
        id="data-reviewer",
        name="Data Reviewer",
        role="Audit numeric and statistical consistency between claims and evidence.",
        system_instructions=_DATA_REVIEWER_INSTRUCTIONS,
        supported_tasks=["review_data", "check_statistics"],
        allowed_tools=["file_read"],
        model_preference="deepseek-flash",
        input_schema={"type": "object", "properties": {"projectId": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"findings": {"type": "array"}}},
        execution_policy="single_turn",
        timeout_seconds=600,
        retry_policy={"maxAttempts": 2, "backoffSeconds": 0},
    ),
]


#: The canonical artifact each specialized agent must produce. DAG nodes copy
#: this list at plan time and verify the exact file after the turn; a missing or
#: placeholder-only file fails the node instead of falling back to "largest file".
AGENT_DEFAULT_OUTPUTS: dict[str, list[str]] = {
    "research-planner": ["research_plan.md"],
    "literature-agent": ["literature_review.md"],
    "research-gap-agent": ["research_gaps.md"],
    "methodology-agent": ["methodology.md"],
    "outline-agent": ["paper_outline.md"],
    "writing-agent": ["abstract.md"],
    "citation-agent": ["citation_report.md"],
    "reviewer-agent": ["review_report.md"],
    "data-agent": ["data_plan.md"],
    "formatting-agent": ["formatting_checklist.md"],
}

for _definition in AGENTS:
    if not _definition.default_outputs:
        _definition.default_outputs = list(AGENT_DEFAULT_OUTPUTS.get(_definition.id, []))


class AgentRegistry:
    """In-memory registry of specialized research agents."""

    def __init__(self, agents: list[AgentDefinition] | None = None) -> None:
        self._agents: dict[str, AgentDefinition] = {}
        for agent in agents if agents is not None else AGENTS:
            self.register(agent)

    def register(self, agent: AgentDefinition) -> AgentDefinition:
        self._agents[agent.id] = agent
        return agent

    def get(self, agent_id: str) -> AgentDefinition | None:
        return self._agents.get(agent_id)

    def list(self) -> list[dict[str, Any]]:
        return [agent.describe() for agent in self._agents.values()]

    def require(self, agent_id: str) -> AgentDefinition:
        agent = self.get(agent_id)
        if agent is None:
            raise KeyError(f"unknown agent: {agent_id}")
        return agent


_DEFAULT_REGISTRY = AgentRegistry()


def get_registry() -> AgentRegistry:
    return _DEFAULT_REGISTRY
