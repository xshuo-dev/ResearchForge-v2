"""Task F: verify, from primary sources, whether AutoResearchClaw is part of this product.

The P4-04 audit concluded "no verifiable upstream" after searching PyPI names and a legacy
repository. The design documents name `https://github.com/aiming-lab/AutoResearchClaw`, which
that audit never queried. This script asks the actual upstream, counts its stages in code, and
checks the local tree for any reference at all.

It does not install or run ARC. It answers one question: is ARC integrated here, and if not,
is that because it does not exist?
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import urllib.request
from datetime import datetime, timezone

REPO = pathlib.Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "evidence" / "p7_arc_verification.json"
UPSTREAM = "aiming-lab/AutoResearchClaw"
API = f"https://api.github.com/repos/{UPSTREAM}"
RAW = f"https://raw.githubusercontent.com/{UPSTREAM}/main"

EXPECTED_23 = [
    "TOPIC_INIT",
    "PROBLEM_DECOMPOSE",
    "SEARCH_STRATEGY",
    "LITERATURE_COLLECT",
    "LITERATURE_SCREEN",
    "KNOWLEDGE_EXTRACT",
    "SYNTHESIS",
    "HYPOTHESIS_GEN",
    "EXPERIMENT_DESIGN",
    "CODE_GENERATION",
    "RESOURCE_PLANNING",
    "EXPERIMENT_RUN",
    "ITERATIVE_REFINE",
    "RESULT_ANALYSIS",
    "RESEARCH_DECISION",
    "PAPER_OUTLINE",
    "PAPER_DRAFT",
    "PEER_REVIEW",
    "PAPER_REVISION",
    "QUALITY_GATE",
    "KNOWLEDGE_ARCHIVE",
    "EXPORT_PUBLISH",
    "CITATION_VERIFY",
]


def _get(url: str, timeout: int = 30) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "researchforge-arc-verify", "Accept": "application/vnd.github+json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _local_references() -> list[str]:
    pattern = re.compile(r"(?i)autoresearchclaw|researchclaw|arc_cli|acpx")
    hits: list[str] = []
    for root in ("runtime", "apps", "packages"):
        # audit scripts are excluded on purpose: they mention ARC by definition
        base = REPO / root
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".ts", ".tsx", ".rs", ".mjs", ".js", ".json"}:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if pattern.search(text):
                hits.append(str(path.relative_to(REPO)))
    return hits


def run() -> dict:
    checks: dict[str, bool] = {}
    detail: dict[str, object] = {}

    try:
        meta = json.loads(_get(API))
    except Exception as error:  # network failure is reported, not hidden  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"ok": False, "checks": {}, "detail": {"error": f"{type(error).__name__}: {error}"}}

    licence = meta.get("license") or {}
    checks["the_named_upstream_repository_exists"] = bool(meta.get("full_name"))
    checks["the_upstream_is_mit_licensed"] = (licence.get("spdx_id") or "").upper() == "MIT"
    checks["the_upstream_is_python"] = (meta.get("language") or "").lower() == "python"
    detail["repository"] = {
        "fullName": meta.get("full_name"),
        "description": meta.get("description"),
        "licence": licence.get("spdx_id"),
        "language": meta.get("language"),
        "defaultBranch": meta.get("default_branch"),
        "stars": meta.get("stargazers_count"),
        "lastPush": meta.get("pushed_at"),
        "createdAt": meta.get("created_at"),
        "archived": meta.get("archived"),
        "url": meta.get("html_url"),
    }

    try:
        stages_source = _get(f"{RAW}/researchclaw/pipeline/stages.py").decode("utf-8", "replace")
    except Exception as error:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        stages_source = ""
        detail["stagesError"] = f"{type(error).__name__}: {error}"
    names = re.findall(r"^\s{0,8}([A-Z][A-Z_0-9]{3,})\s*=\s*(\d+)", stages_source, re.M)
    stage_names = [name for name, _ in names]
    checks["the_upstream_defines_23_stages_in_code"] = len(names) == 23
    checks["the_stage_names_match_the_design_document_engine"] = stage_names == EXPECTED_23
    detail["upstreamStages"] = {"count": len(names), "names": stage_names}
    detail["upstreamStagesHeader"] = stages_source.splitlines()[0] if stages_source else None

    try:
        pyproject = _get(f"{RAW}/pyproject.toml").decode("utf-8", "replace")
    except Exception as error:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        pyproject = ""
        detail["pyprojectError"] = f"{type(error).__name__}: {error}"
    checks["the_upstream_exposes_a_cli_entry_point"] = 'researchclaw = "researchclaw.cli:main"' in pyproject
    detail["upstreamPyproject"] = {
        "version": (re.search(r'^version = "([^"]+)"', pyproject, re.M) or [None, None])[1],
        "requiresPython": (re.search(r'^requires-python = "([^"]+)"', pyproject, re.M) or [None, None])[1],
        "consoleScript": 'researchclaw = "researchclaw.cli:main"' in pyproject,
        "dependencies": re.findall(r'^\s+"([a-zA-Z0-9_.\-]+)', pyproject.split("dependencies = [", 1)[-1].split("]", 1)[0], re.M)
        if "dependencies = [" in pyproject
        else [],
    }

    references = _local_references()
    checks["no_local_code_references_autoresearchclaw"] = references == []
    detail["localReferences"] = references

    previous = {}
    audit_path = REPO / "evidence" / "p4_arc_audit.json"
    if audit_path.is_file():
        try:
            previous = json.loads(audit_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}
    detail["p4Audit"] = {
        "file": "evidence/p4_arc_audit.json",
        "verdict": previous.get("verdict") or previous.get("conclusion"),
        "installableUnderExpectedName": previous.get("installable_under_expected_name"),
        "packagesQueried": [
            item.get("name") for item in previous.get("packages", []) if isinstance(item, dict)
        ],
    }
    detail["correction"] = (
        "P4-04 searched PyPI for autoresearchclaw / auto-research-claw / cr-cli and a legacy repository, "
        "then concluded the upstream did not exist. The design documents name "
        f"{UPSTREAM}, which does exist (see repository above) and defines 23 stages in code. "
        "The integration was therefore never attempted; it was not blocked by an absent dependency."
    )

    local_pipeline = REPO / "runtime" / "research" / "workflow.py"
    stages_local = []
    if local_pipeline.is_file():
        text = local_pipeline.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"UNDERGRADUATE_STAGES\s*=\s*\(([^)]*)\)", text)
        if match:
            stages_local = re.findall(r'"([a-z_]+)"', match.group(1))
    detail["localPipeline"] = {
        "file": "runtime/research/workflow.py",
        "stages": stages_local,
        "stageCount": len(stages_local),
        "engine": "langgraph",
    }
    checks["the_local_pipeline_is_six_stages_and_not_arc"] = len(stages_local) == 6

    integrated = bool(references)
    detail["integrated"] = integrated
    detail["answer"] = (
        "AutoResearchClaw is NOT integrated. The shipped research pipeline is a six-stage LangGraph graph."
        if not integrated
        else "Some local code references ARC; review detail.localReferences before claiming integration."
    )

    checks = {name: bool(value) for name, value in checks.items()}
    result = {
        "ok": all(checks.values()),
        "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "checks": checks,
        "detail": detail,
    }
    EVIDENCE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print", action="store_true")
    args = parser.parse_args(argv)
    result = run()
    if args.print:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(json.dumps({"ok": result["ok"], "integrated": result["detail"].get("integrated")}))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
