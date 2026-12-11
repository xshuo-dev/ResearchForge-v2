"""P2 gate: prove the extension system end to end against a real sidecar.

Run with the venv python from the repository root::

    .venv\\Scripts\\python.exe scripts/p2_gate.py

Everything here goes through the sidecar's HTTP API, i.e. the same surface the desktop app
uses. No mocks: the skill archive is the real built artifact, the MCP server is a real child
process, and the marketplace catalogue is the signed file that ships in the repository.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.support.sidecar import Sidecar  # noqa: E402

EVIDENCE = REPO / "evidence" / "p2_gate.json"
STATE = REPO / ".tools" / "p2-gate-state"


def sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def project(sidecar: Sidecar) -> tuple[str, Path]:
    status, body = sidecar.call("POST", "/v1/projects", {"name": "P2 gate project"})
    assert status == 200, (status, body)
    project_id = body["project"]["project_id"]
    root = Path(body["project"]["root"])
    root.mkdir(parents=True, exist_ok=True)
    return project_id, root


def main() -> int:
    if STATE.exists():
        import shutil

        shutil.rmtree(STATE, ignore_errors=True)
    STATE.mkdir(parents=True, exist_ok=True)
    key = (REPO / ".tools" / "market-key.txt").read_text(encoding="utf-8").strip()
    report: dict[str, object] = {}
    projects = STATE / "projects"
    projects.mkdir(parents=True, exist_ok=True)
    (STATE / "workspaces").mkdir(parents=True, exist_ok=True)
    sidecar = Sidecar(STATE, projects, extra_env={"RF_MARKET_KEY": key})
    try:
        sidecar.start()
        report["product"] = sidecar.call("GET", "/v1/health")[1]

        # ---------------------------------------------------------------- skills
        project_id, root = project(sidecar)
        (root / "notes.md").write_text("# notes\n", encoding="utf-8")

        listing = sidecar.call("GET", "/v1/extensions")[1]
        report["builtins"] = [item["name"] for item in listing["builtins"]]
        assert "literature-review" in report["builtins"], listing

        install = sidecar.call("POST", "/v1/extensions/install", {"name": "literature-review"})
        assert install[0] == 200, install
        enable = sidecar.call(
            "POST", "/v1/extensions/skill.literature-review/state", {"state": "enabled"}
        )
        assert enable[0] == 200, enable
        skills = sidecar.call("GET", "/v1/skills")[1]["skills"]
        skill = next(item for item in skills if item["id"] == "skill.literature-review")
        assert skill["enabled"] is True, skill
        summary = sidecar.call("GET", "/v1/skills/skill.literature-review/instructions")[1]
        report["skill"] = {
            "id": skill["id"],
            "version": skill["version"],
            "enabled": skill["enabled"],
            "summaryChars": len(json.dumps(summary.get("summary") or {}, ensure_ascii=False)),
            "instructionsChars": len(str(summary.get("instructions") or "")),
        }

        pending = sidecar.call(
            "POST",
            "/v1/skills/skill.literature-review/script",
            {"rel": "scripts/collect_sources.py"},
        )
        assert pending[0] == 202, pending
        approval_id = pending[1]["approval"]["approval_id"]
        refused = sidecar.call(
            "POST",
            "/v1/skills/skill.literature-review/script/run",
            {"rel": "scripts/collect_sources.py", "approvalId": approval_id, "projectId": project_id},
        )
        assert refused[0] == 400, refused
        assert "has not been approved" in refused[1]["error"], refused
        grant = sidecar.call("POST", f"/v1/approvals/{approval_id}", {"decision": "approve", "note": "gate"})
        assert grant[0] == 200, grant
        ran = sidecar.call(
            "POST",
            "/v1/skills/skill.literature-review/script/run",
            {"rel": "scripts/collect_sources.py", "approvalId": approval_id, "projectId": project_id},
        )
        assert ran[0] == 200, ran
        sources = root / "sources.csv"
        assert sources.exists(), "the approved script did not write sources.csv"
        report["skill_script"] = {
            "refusedBeforeApproval": refused[1].get("error", ""),
            "exitCode": ran[1]["exitCode"],
            "sourcesCsv": {"bytes": sources.stat().st_size, "sha16": sha16(sources)},
        }

        # ---------------------------------------------------------------- market
        catalog = sidecar.call("GET", "/v1/market")[1]
        assert catalog["verified"] is True, catalog
        entry = catalog["entries"][0]
        market = sidecar.call("POST", "/v1/market/install", {"id": entry["id"], "force": True})
        assert market[0] == 200, market
        report["market"] = {
            "signed": catalog["signed"],
            "entries": [item["id"] for item in catalog["entries"]],
            "installed": sorted(market[1].keys()),
            "result": market[1].get("extension") or market[1],
        }

        # ---------------------------------------------------------------- mcp stdio
        spec = {
            "id": "mcp.files",
            "name": "Files report",
            "transport": "stdio",
            "command": [
                sys.executable,
                "-m",
                "runtime.mcp.servers.files_report",
                "--root",
                str(root),
            ],
        }
        assert sidecar.call("POST", "/v1/mcp/servers", spec)[0] == 200
        started = sidecar.call("POST", "/v1/mcp/mcp.files/start")[1]
        assert started["running"] is True, started
        tools = [tool["name"] for tool in started["tools"]]
        unapproved = sidecar.call("POST", "/v1/mcp/mcp.files/call", {"tool": "list_files", "arguments": {}})
        assert unapproved[0] == 403, unapproved
        assert sidecar.call("POST", "/v1/mcp/mcp.files/approve", {})[0] == 200
        called = sidecar.call("POST", "/v1/mcp/mcp.files/call", {"tool": "list_files", "arguments": {}})
        assert called[0] == 200, called
        report["mcp_stdio"] = {
            "serverInfo": started["handshake"]["serverInfo"],
            "protocolVersion": started["handshake"]["protocolVersion"],
            "tools": tools,
            "refusedBeforeApproval": unapproved[1].get("error", ""),
            "sample": called[1]["text"][:120],
            "trusted": called[1]["trusted"],
        }

        # ---------------------------------------------------------------- audit
        audit = sidecar.call("GET", "/v1/audit?limit=60")[1]["entries"]
        actions = sorted({row["action"] for row in audit})
        report["audit"] = {"rows": len(audit), "actions": actions}
        for required in ("mcp_started", "mcp_tools_approved", "mcp_call"):
            assert required in actions, (required, actions)

        # the shipped state must reflect all of it, from a fresh read
        extensions = sidecar.call("GET", "/v1/extensions")[1]["registry"]
        report["registry"] = extensions
        report["ok"] = True
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        report.setdefault("failures", []).append(f"{type(error).__name__}: {error}")
        report["ok"] = False
        raise
    finally:
        try:
            sidecar.stop()
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            pass
        EVIDENCE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"ok": report.get("ok"), "evidence": str(EVIDENCE), "sha16": sha16(EVIDENCE)}))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
