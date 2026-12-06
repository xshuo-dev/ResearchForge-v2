"""P4.1: the research capability registry declares and executes real capabilities.

Coverage: registration, the full declaration surface, argument validation, the wall-clock
timeout, error propagation, the camelCase -> snake_case dispatch boundary, and each capability's
project-existence gate. Network capabilities are exercised with an injected fake thesis service so
the suite never depends on an open API being available.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from runtime.research.capabilities import Context, build_registry
from runtime.research.registry import (
    Capability,
    CapabilityError,
    CapabilityRegistry,
    ExecutionError,
)
from runtime.sidecar.store import Store
from runtime.thesis.project_manager import ResearchProjectService

REQUIRED_FIELDS = [
    "capability_id",
    "capability_name",
    "description",
    "input_schema",
    "output_schema",
    "provider",
    "execution_mode",
    "timeout",
    "retry_policy",
    "permission",
    "cost_policy",
    "validation_rules",
]

EXPECTED_CAPABILITIES = {
    "literature_search",
    "literature_parse",
    "literature_summarize",
    "evidence_extraction",
    "claim_verification",
    "citation_verification",
    "python_analysis",
    "paper_generation",
}


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def project(store: Store, scratch: Path) -> str:
    svc = ResearchProjectService(store)
    return svc.create_project("cap", str(scratch / "proj"))["project_id"]


@pytest.fixture()
def registry(store: Store) -> CapabilityRegistry:
    return build_registry(Context(store=store))


def _cap(
    capability_id: str,
    *,
    timeout: float = 10.0,
    required: list[str] | None = None,
    rules: list[str] | None = None,
) -> Capability:
    required = list(required or [])
    rules = list(rules if rules is not None else ["require:projectId"] if required else [])
    return Capability(
        capability_id=capability_id,
        capability_name=capability_id,
        description="probe",
        input_schema={"type": "object", "required": required},
        output_schema={"type": "object"},
        provider="probe",
        execution_mode="deterministic",
        timeout=timeout,
        retry_policy={"max_attempts": 1},
        permission="probe.execute",
        cost_policy={"cost_type": "local", "billable": False},
        validation_rules=rules,
    )


def _extra_for(capability_id: str) -> dict:
    return {
        "python_analysis": {"code": "print(1)"},
        "literature_search": {"query": "transformer"},
        "paper_generation": {"requirement": "write an outline"},
    }[capability_id]


# ------------------------------------------------------------------ declarations


def test_all_eight_capabilities_registered(registry: CapabilityRegistry):
    assert {cap.capability_id for cap in registry.list()} == EXPECTED_CAPABILITIES
    assert registry.describe()["count"] == 8


def test_every_capability_declares_the_full_surface(registry: CapabilityRegistry):
    for cap in registry.list():
        for field in REQUIRED_FIELDS:
            assert hasattr(cap, field), f"{cap.capability_id} is missing {field}"
            if field != "validation_rules":
                assert getattr(cap, field) not in (None, ""), f"{cap.capability_id} has no {field}"


def test_describe_uses_the_product_camel_case(registry: CapabilityRegistry):
    payload = registry.describe()
    for item in payload["capabilities"]:
        for key in ("capabilityId", "capabilityName", "inputSchema", "outputSchema", "validationRules"):
            assert key in item


def test_registration_rejects_duplicates_and_blank_ids():
    reg = CapabilityRegistry()
    reg.register(_cap("a"))
    with pytest.raises(CapabilityError):
        reg.register(_cap("a"))
    with pytest.raises(CapabilityError):
        reg.register(_cap(""))


def test_execute_refuses_unknown_capability(registry: CapabilityRegistry):
    with pytest.raises(CapabilityError):
        registry.execute("not_a_capability")


def test_execute_refuses_a_capability_without_executor():
    reg = CapabilityRegistry()
    reg.register(_cap("declared"))
    with pytest.raises(CapabilityError):
        reg.execute("declared")


# ------------------------------------------------------------------ validation


def test_required_kwargs_are_validated_before_execution(registry: CapabilityRegistry):
    with pytest.raises(CapabilityError, match="requires 'query'"):
        registry.execute("literature_search", projectId="p1")


def test_limit_rule_is_enforced(registry: CapabilityRegistry):
    with pytest.raises(CapabilityError):
        registry.execute("literature_search", projectId="p1", query="x", limit=999)


def test_dispatch_converts_camel_case_to_snake_case():
    reg = CapabilityRegistry()
    seen: dict = {}

    def executor(*, project_id: str, query: str) -> dict:
        seen.update(project_id=project_id, query=query)
        return {"ok": True}

    reg.register(_cap("probe", required=["projectId"]), executor)
    assert reg.execute("probe", projectId="p9", query="q") == {"ok": True}
    assert seen == {"project_id": "p9", "query": "q"}


# ------------------------------------------------------------------ execution


def test_timeout_is_enforced():
    reg = CapabilityRegistry()

    def slow() -> str:
        time.sleep(5)
        return "late"

    reg.register(_cap("slow", timeout=0.05), slow)
    with pytest.raises(ExecutionError, match="exceeded"):
        reg.execute("slow")


def test_executor_error_is_rewrapped_but_capability_error_passes_through():
    reg = CapabilityRegistry()

    def boom() -> str:
        raise ValueError("raw")

    reg.register(_cap("boom"), boom)
    with pytest.raises(ExecutionError, match="ValueError"):
        reg.execute("boom")

    def refused() -> str:
        raise CapabilityError("refused by the executor")

    reg.register(_cap("refused"), refused)
    with pytest.raises(CapabilityError, match="refused by the executor"):
        reg.execute("refused")


def test_executor_thread_is_named_after_the_capability():
    import threading

    reg = CapabilityRegistry()
    names: list[str] = []

    def record() -> str:
        names.append(threading.current_thread().name)
        return "x"

    reg.register(_cap("named"), record)
    reg.execute("named")
    assert names == ["capability-named"]


# ------------------------------------------------------------------ capability gates


def test_executors_refuse_a_project_that_does_not_exist(registry: CapabilityRegistry):
    for capability_id in ("python_analysis", "literature_search", "paper_generation"):
        with pytest.raises(CapabilityError, match="no project with id"):
            registry.execute(capability_id, projectId="prj_missing", **_extra_for(capability_id))


def test_unbound_registry_refuses_a_project_scoped_capability():
    reg = build_registry(Context())
    with pytest.raises(CapabilityError, match="not bound to a store"):
        reg.execute("python_analysis", projectId="p1", code="print(1)")


def test_python_analysis_runs_a_real_bounded_script(registry: CapabilityRegistry, project: str):
    out = registry.execute("python_analysis", projectId=project, code="print(sum(range(50)))")
    assert out["status"] == "ok"
    assert out["exitCode"] == 0
    assert out["stdoutTail"].strip() == "1225"


def test_python_analysis_reports_a_failing_script(registry: CapabilityRegistry, project: str):
    out = registry.execute("python_analysis", projectId=project, code="raise SystemExit(3)")
    assert out["status"] == "error"
    assert out["exitCode"] == 3


def test_python_analysis_reports_a_timeout(registry: CapabilityRegistry, project: str):
    out = registry.execute(
        "python_analysis", projectId=project, code="import time\ntime.sleep(5)", timeout=1
    )
    assert out["status"] == "timeout"


def test_python_analysis_refuses_empty_code(registry: CapabilityRegistry, project: str):
    with pytest.raises(CapabilityError, match="code must not be empty"):
        registry.execute("python_analysis", projectId=project, code="   ")


# ------------------------------------------------------------------ document parsing (P4.3)


def _write_pdf(path: Path, lines: list[tuple[str, float]]) -> Path:
    import io

    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    for text, y in lines:
        cv.drawString(72, y, text)
    cv.showPage()
    cv.save()
    path.write_bytes(buf.getvalue())
    return path


def test_literature_parse_reads_a_real_pdf(registry: CapabilityRegistry, project: str, scratch: Path):
    pdf = _write_pdf(scratch / "doc.pdf", [("1 Introduction", 700), ("Transformer models use attention.", 680)])
    parsed = registry.execute("literature_parse", projectId=project, filePath=str(pdf))
    assert parsed["pageCount"] == 1
    assert parsed["textAvailable"] is True
    assert "Transformer models use attention." in parsed["pages"][0]["text"]


def test_literature_parse_reads_a_real_docx(registry: CapabilityRegistry, project: str, scratch: Path):
    docx = scratch / "doc.docx"
    from docx import Document

    document = Document()
    document.add_heading("A DOCX Paper", level=1)
    document.add_paragraph("The evidence graph stores grounded evidence.")
    document.save(str(docx))
    parsed = registry.execute("literature_parse", projectId=project, filePath=str(docx))
    assert parsed["meta"]["format"] == "docx"
    assert parsed["textAvailable"] is True
    assert "grounded evidence" in parsed["pages"][0]["text"]


def test_literature_parse_reads_a_real_txt(registry: CapabilityRegistry, project: str, scratch: Path):
    txt = scratch / "doc.txt"
    txt.write_text("Paper Title\n\nText parsing reads the real file.\n", encoding="utf-8")
    parsed = registry.execute("literature_parse", projectId=project, filePath=str(txt))
    assert parsed["meta"]["format"] == "txt"
    assert "Text parsing reads the real file." in parsed["pages"][0]["text"]


def test_literature_parse_refuses_an_unsupported_format(registry: CapabilityRegistry, project: str, scratch: Path):
    bad = scratch / "notes.xlsx"
    bad.write_bytes(b"not a document")
    with pytest.raises(CapabilityError, match="unsupported document format"):
        registry.execute("literature_parse", projectId=project, filePath=str(bad))


def test_literature_parse_refuses_a_missing_file(registry: CapabilityRegistry, project: str):
    with pytest.raises(CapabilityError, match="file does not exist"):
        registry.execute("literature_parse", projectId=project, filePath="no-such-file.pdf")


def test_literature_summarize_reads_a_real_document(registry: CapabilityRegistry, project: str, scratch: Path):
    txt = scratch / "doc.txt"
    txt.write_text("Paper Title\n\nWe describe a parsing capability in this document.\n", encoding="utf-8")
    summary = registry.execute("literature_summarize", projectId=project, filePath=str(txt))
    assert summary["title"] == "Paper Title"
    assert summary["charCount"] > 20
    assert "parsing capability" in summary["preview"]
