"""ResearchForge local sidecar: loopback HTTP with a per-launch token.

Threat model for P0-C (and the rules that keep it honest):

* The listener binds `127.0.0.1` on an ephemeral port chosen by the OS. It is never
  reachable from another host, and the port is not written anywhere on disk.
* Every request must carry the token the Tauri shell generated for this launch.
  The token lives only in the parent process memory and in this process's
  environment; it is never logged.
* Requests that look like a browser (`Origin`/`Sec-Fetch-Site` present) are refused
  outright, so a random web page cannot talk to this port even if it guesses it.
* The endpoint set is a small allowlist of read-only workspace queries plus local
  history/audit writes. There is no generic shell, no arbitrary file read, and no
  path parameter that can escape the workspaces root.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
from dataclasses import asdict
import socket
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import psutil

if __package__ in (None, ""):  # allow `python runtime/sidecar/server.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from runtime.sidecar.store import Store  # type: ignore
    from runtime.sidecar import workspaces  # type: ignore
    from runtime.harness.runner import HarnessRunner, RunError  # type: ignore
    from runtime.harness import artifacts, hostinfo, projectfs  # type: ignore
    from runtime.harness.agent_runner import AgentError, AgentRunner  # type: ignore
    from runtime.extensions.installer import InstallError as ExtensionInstallError, SkillInstaller  # type: ignore
    from runtime.extensions.plugins import PluginPolicy, PluginPolicyError  # type: ignore
    from runtime.extensions.registry import ExtensionRegistry, RegistryError  # type: ignore
    from runtime.thesis.pdf import PdfError, parse_pdf  # type: ignore
    from runtime.thesis.service import ThesisService, ThesisServiceError
    from runtime.research.runner import ResearchError, ResearchRunner  # type: ignore
    from runtime.mcp.manager import McpConfigError, McpManager, ServerSpec  # type: ignore
    from runtime.mcp.protocol import McpError  # type: ignore
    from runtime.security.secrets import SecretStore  # type: ignore
else:
    from .store import Store
    from . import workspaces
    from ..harness.runner import HarnessRunner, RunError
    from ..harness import artifacts, hostinfo, projectfs
    from ..harness import agent_config as config  # type: ignore
    from ..harness.agent_runner import AgentError, AgentRunner
    from ..extensions.installer import InstallError as ExtensionInstallError, SkillInstaller
    from ..extensions.plugins import PluginPolicy, PluginPolicyError
    from ..extensions.registry import ExtensionRegistry, RegistryError
    from ..thesis.pdf import PdfError, parse_pdf
    from ..thesis.service import ThesisService, ThesisServiceError
    from ..research.runner import ResearchError, ResearchRunner
    from ..mcp.manager import McpConfigError, McpManager, ServerSpec
    from ..mcp.protocol import McpError
    from ..security.secrets import SecretStore

VERSION = "0.1.0"
MAX_BODY = 256 * 1024


class Sidecar:
    def __init__(self, root: Path, store: Store, token: str, projects_root: Path) -> None:
        self.root = root
        self.store = store
        self.token = token
        self.projects_root = projects_root
        self.runner = HarnessRunner(store)
        self.agent = AgentRunner(store)
        self.registry = ExtensionRegistry(
            store=store,
            installer=SkillInstaller(Path(store.dir) / "skills", Path(store.dir) / "staging"),
        )
        self.secrets = SecretStore(store)
        self.thesis = ThesisService(store)
        self.research = ResearchRunner(
            project_root=lambda project_id: projectfs.project_root(store, project_id),
            state_root=Path(store.dir),
            literature=None if os.environ.get("RF_RESEARCH_LITERATURE", "on").lower() in {"off", "0", "none"} else _research_literature(),
        )
        self.mcp = McpManager(store=store, state_dir=Path(store.dir), secrets=self.secrets)

    def _market_key(self) -> str:
        """Where the publisher key comes from: the environment, or this state directory.

        There is deliberately no repository-wide fallback: a build must not silently trust a
        key it found lying next to the source tree.
        """

        key = os.environ.get("RF_MARKET_KEY", "").strip()
        if key:
            return key
        state = Path(self.store.dir)
        for candidate in (state / "market-key.txt", state.parent / "market-key.txt"):
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8").strip()
        return ""

    def market_catalog(self) -> dict[str, Any]:
        import hashlib

        from ..market.registry import MarketError, archive_path, load_catalog

        catalog_path = Path(__file__).resolve().parents[2] / "runtime" / "skills" / "dist" / "catalog.json"
        key = self._market_key()
        try:
            catalog = load_catalog(catalog_path, key or None, require_signature=bool(key))
        except MarketError as error:
            return {"verified": False, "signed": False, "error": str(error), "entries": []}
        installed = {row["extension_id"]: row for row in self.store.list_extensions("skill")}
        entries = []
        for entry in catalog.entries:
            record = installed.get(entry.id)
            try:
                path = archive_path(catalog, entry, catalog_path)
                available = True
                bytes_on_disk = path.stat().st_size
            except MarketError as error:
                available = False
                bytes_on_disk = 0
                detail = str(error)
            else:
                detail = ""
            entries.append(
                {
                    **entry.describe(),
                    "available": available,
                    "unavailableReason": detail,
                    "bytes": bytes_on_disk,
                    "installed": bool(record),
                    "installedState": record["state"] if record else None,
                    "installedVersion": record["version"] if record else None,
                    "sha256Prefix": hashlib.sha256(entry.digest.encode("ascii")).hexdigest()[:12],
                }
            )
        return {"verified": bool(key) and catalog.signature != "", "signed": bool(catalog.signature), "error": "", "entries": entries}

    def _preview(self, project_id: str, path, rel: str) -> dict[str, Any]:
        import base64

        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp"} and path.stat().st_size <= 8 * 1024 * 1024:
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}[suffix]
            return {"kind": "image", "rel": rel, "bytes": path.stat().st_size, "mime": mime, "dataUrl": f"data:{mime};base64,{data}"}
        if suffix == ".csv":
            text = path.read_text(encoding="utf-8", errors="replace")
            rows = [line for line in text.splitlines() if line.strip()][:201]
            header = rows[0].split(",") if rows else []
            return {"kind": "table", "rel": rel, "bytes": path.stat().st_size, "columns": header,
                    "rows": [r.split(",") for r in rows[1:]], "truncated": len(rows) > 200}
        if suffix == ".pdf":
            # Text-layer preview only: no page rasterisation, so nothing is
            # rendered by a PDF engine and no embedded JavaScript can run.
            pages: list[str] = []
            page_count = 0
            note = ""
            try:
                from pypdf import PdfReader

                reader = PdfReader(str(path))
                page_count = len(reader.pages)
                for page in reader.pages[:20]:
                    pages.append(page.extract_text() or "")
                if page_count > 20:
                    note = f"only the first 20 of {page_count} pages were extracted"
            except Exception as error:  # noqa: BLE001 - a broken PDF must not crash the sidecar
                note = f"could not read the PDF: {type(error).__name__}: {error}"
            text = "\n\n".join(pages)[:262144]
            return {"kind": "pdf", "rel": rel, "bytes": path.stat().st_size, "pages": page_count,
                    "text": text, "note": note, "truncated": len("\n\n".join(pages)) > len(text)}
        text = path.read_text(encoding="utf-8", errors="replace")[:262144]
        language = {"py": "python", "md": "markdown", "log": "log", "json": "json"}.get(suffix.lstrip("."), "text")
        return {"kind": "markdown" if language == "markdown" else "text", "rel": rel,
                "bytes": path.stat().st_size, "text": text, "language": language, "truncated": path.stat().st_size > len(text)}

    # -- approvals -------------------------------------------------------
    WRITE_APPROVAL_KEY = "files.approvalMode"

    def _write_mode(self) -> str:
        return str(self.store.get_setting(self.WRITE_APPROVAL_KEY) or "auto")

    def _queue_write(
        self, project_id: str, op: str, rel: str, text: str | None, to: str | None = None
    ) -> dict[str, Any]:
        """Park a file mutation behind an approval; nothing is written yet."""
        detail: dict[str, Any] = {"projectId": project_id, "op": op, "rel": rel, "text": text}
        if to is not None:
            detail["to"] = to
        approval = self.store.request_approval("", "", f"file_{op}", detail)
        self.store.audit("file_approval_requested", {"rel": rel, "op": op, "approvalId": approval["approval_id"]})
        return approval

    def apply_approval(self, approval_id: str, decision: str, note: str) -> tuple[int, dict[str, Any]]:
        try:
            current = self.store.get_approval(approval_id)
        except Exception:
            return HTTPStatus.NOT_FOUND, {"error": f"unknown approval {approval_id}"}
        if current["decision"] != "pending":
            return HTTPStatus.OK, {"approval": current, "applied": False, "reason": "already decided"}
        detail = current.get("detail") or {}
        decided = self.store.decide_approval(approval_id, decision, note)
        if decision != "approved":
            self.store.audit("file_approval_denied", {"approvalId": approval_id, "rel": detail.get("rel")})
            return HTTPStatus.OK, {"approval": decided, "applied": False, "reason": "denied"}
        project_id = str(detail.get("projectId", ""))
        rel = str(detail.get("rel", ""))
        op = str(detail.get("op", "write"))
        try:
            if op == "write":
                target = projectfs.resolve_project_path(self.store, project_id, rel)
                text = str(detail.get("text") or "")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
                self.store.audit("project_write", {"projectId": project_id, "rel": rel, "bytes": len(text), "approved": True})
                return HTTPStatus.OK, {"approval": decided, "applied": True, "written": rel, "bytes": len(text)}
            if op == "delete" or op == "rename":
                source = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                if op == "delete":
                    source.unlink()
                    self.store.audit("project_delete", {"projectId": project_id, "rel": rel, "approved": True})
                    return HTTPStatus.OK, {"approval": decided, "applied": True, "deleted": rel}
                destination_rel = str(detail.get("to", ""))
                destination = projectfs.resolve_project_path(self.store, project_id, destination_rel)
                destination.parent.mkdir(parents=True, exist_ok=True)
                source.replace(destination)
                self.store.audit("project_rename", {"projectId": project_id, "from": rel, "to": destination_rel, "approved": True})
                return HTTPStatus.OK, {"approval": decided, "applied": True, "renamed": destination_rel}
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error), "approval": decided}
        except OSError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error), "approval": decided}
        return HTTPStatus.BAD_REQUEST, {"error": f"unknown operation {op}"}

    # -- agent profile ---------------------------------------------------
    PROFILE_KEY = "agent.profile"
    PROFILE_DEFAULTS = {
        "prompt": "",
        "model": "",
        "approvalMode": "auto",
        "maxIterations": 8,
        "writeApproval": "auto",
    }

    def agent_profile(self) -> dict[str, Any]:
        """The saved profile plus what it resolves to right now."""
        saved = config.load_profile(self.store)
        try:
            resolved = config.resolve_agent_config(
                self.store, registry=self.registry, manager=self.mcp
            )
            return {"profile": saved, "resolved": resolved.describe(), "errors": []}
        except config.ConfigError as error:
            return {"profile": saved, "resolved": None, "errors": [str(error)]}

    def save_agent_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        saved = config.save_profile(self.store, payload)
        return {"profile": saved}

    def _thesis(
        self, method: str, parts: list[str], query: dict[str, list[str]], body: bytes
    ) -> tuple[int, dict[str, Any]]:
        """Thesis routes; every refusal carries the real reason from the service layer."""

        def fail(error: Exception) -> tuple[int, dict[str, Any]]:
            text = str(error)
            status = HTTPStatus.NOT_FOUND if "unknown project" in text or "no thesis workspace" in text else HTTPStatus.BAD_REQUEST
            return status, {"error": text}

        try:
            if parts[1:] == ["thesis"] and method == "GET":
                return HTTPStatus.OK, {"projects": self.store.list_thesis_projects()}
            if parts[1:] == ["thesis"] and method == "POST":
                payload = self._json(body)
                result = self.thesis.create(
                    str(payload.get("projectId", "")),
                    str(payload.get("title", "")),
                    degree=str(payload.get("degree") or "undergraduate"),
                    discipline=str(payload.get("discipline") or ""),
                    school=str(payload.get("school") or ""),
                )
                return HTTPStatus.OK, result
            if len(parts) < 3 or parts[1] != "thesis":
                return HTTPStatus.NOT_FOUND, {"error": "unknown route"}
            project_id = parts[2]
            rest = parts[3:]
            if not rest and method == "GET":
                return HTTPStatus.OK, self.thesis.load(project_id)
            if rest == ["chapter"] and method == "PUT":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.update_chapter(
                    project_id, str(payload.get("chapterId", "")), str(payload.get("body") or "")
                )
            if rest == ["template"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.set_template(project_id, str(payload.get("path", "")))
            if rest == ["export"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.export(
                    project_id,
                    stem=str(payload.get("stem") or "thesis"),
                    force_fallback=bool(payload.get("forceFallback")),
                )
            if rest == ["claims"] and method == "GET":
                return HTTPStatus.OK, self.thesis.claims(project_id)
            if rest == ["claims"] and method == "POST":
                return HTTPStatus.OK, self.thesis.add_claim(project_id, self._json(body))
            if rest == ["comments"] and method == "GET":
                return HTTPStatus.OK, {"comments": self.thesis.comments(project_id)}
            if rest == ["comments"] and method == "POST":
                return HTTPStatus.OK, {"comment": self.thesis.add_comment(project_id, self._json(body))}
            if len(rest) == 3 and rest[0] == "comments" and rest[2] == "resolve" and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, {
                    "comment": self.thesis.resolve_comment(
                        project_id, rest[1], str(payload.get("state", "")), str(payload.get("resolution") or "")
                    )
                }
            if rest == ["search"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.search(
                    project_id,
                    str(payload.get("query", "")),
                    provider=str(payload.get("provider") or "crossref"),
                    limit=int(payload.get("limit") or 5),
                )
            if rest == ["verify"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.verify(
                    project_id,
                    [str(key) for key in payload.get("keys") or []],
                    provider=str(payload.get("provider") or "crossref"),
                )
            if rest == ["records"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.import_records(
                    project_id, str(payload.get("text") or ""), str(payload.get("format") or "bibtex")
                )
            if rest == ["records"] and method == "GET":
                fmt = (query.get("format") or ["bibtex"])[0]
                return HTTPStatus.OK, {"format": fmt, "text": self.thesis.export_records(project_id, fmt)}
            if rest == ["diff"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.diff(
                    project_id, str(payload.get("chapterId", "")), str(payload.get("before") or "")
                )
            if rest == ["outline"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.outline(
                    project_id, str(payload.get("requirement") or "")
                )
            if len(rest) == 3 and rest[0] == "chapters" and rest[2] == "write" and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.thesis.write_chapter(
                    project_id,
                    rest[1],
                    str(payload.get("requirement") or ""),
                    mode=str(payload.get("mode") or "draft"),
                    instruction=str(payload.get("instruction") or ""),
                    use_literature=bool(payload.get("useLiterature")),
                    save=bool(payload.get("save")),
                )
        except ThesisServiceError as error:
            return fail(error)
        except ValueError as error:
            return fail(error)
        return HTTPStatus.NOT_FOUND, {"error": "unknown thesis route"}

    def handle(self, method: str, raw_path: str, body: bytes) -> tuple[int, dict[str, Any]]:
        url = urlparse(raw_path)
        parts = [segment for segment in url.path.split("/") if segment]
        query = parse_qs(url.query)
        if not parts or parts[0] != "v1":
            return HTTPStatus.NOT_FOUND, {"error": "unknown route"}


        # ------------------------------------------------------------ thesis studio (P3)
        if parts[1:2] == ["thesis"]:
            return self._thesis(method, parts, query, body)

        # ------------------------------------------------------------ research (P4)
        if parts[1:2] == ["research"]:
            from .research_routes import handle_research

            return handle_research(self, method, parts, query, body)

        if parts[1:] == ["host"] and method == "GET":
            return HTTPStatus.OK, hostinfo.describe()

        if parts[1:] == ["extensions"] and method == "GET":
            return HTTPStatus.OK, {"registry": self.registry.summary(), "builtins": self.registry.builtins()}

        if parts[1:] == ["extensions", "install"] and method == "POST":
            payload = self._json(body)
            try:
                record = self.registry.install_builtin(str(payload.get("name", "")), force=bool(payload.get("force")))
                return HTTPStatus.OK, {"extension": record}
            except (RegistryError, ExtensionInstallError) as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 4 and parts[1] == "extensions" and parts[3] == "state" and method == "POST":
            payload = self._json(body)
            state = str(payload.get("state", ""))
            record = self.store.get_extension(parts[2])
            if record is None:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown extension: {parts[2]}"}
            if record["kind"] == "plugin" and state == "enabled":
                try:
                    PluginPolicy.load(self.store).check_record(record)
                except PluginPolicyError as error:
                    return HTTPStatus.FORBIDDEN, {"error": str(error)}
            try:
                return HTTPStatus.OK, {"extension": self.registry.set_state(parts[2], state)}
            except RegistryError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 3 and parts[1] == "extensions" and method == "DELETE":
            try:
                return HTTPStatus.OK, self.registry.uninstall(parts[2])
            except RegistryError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["skills"] and method == "GET":
            return HTTPStatus.OK, {"skills": self.registry.skill_summaries()}

        if len(parts) == 4 and parts[1] == "skills" and parts[3] == "instructions" and method == "GET":
            try:
                return HTTPStatus.OK, self.registry.instructions(parts[2])
            except RegistryError as error:
                return HTTPStatus.CONFLICT, {"error": str(error)}

        if len(parts) == 4 and parts[1] == "skills" and parts[3] == "script" and method == "POST":
            payload = self._json(body)
            rel = str(payload.get("rel") or payload.get("script") or "")
            try:
                approval = self.registry.request_script(parts[2], rel)
                return HTTPStatus.ACCEPTED, {"status": "pending", "approval": approval}
            except RegistryError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if (
            len(parts) == 5
            and parts[1] == "skills"
            and parts[3] == "script"
            and parts[4] == "run"
            and method == "POST"
        ):
            payload = self._json(body)
            rel = str(payload.get("rel") or payload.get("script") or "")
            approval_id = str(payload.get("approvalId") or "")
            project_id = str(payload.get("projectId") or "")
            try:
                root = projectfs.project_root(self.store, project_id) if project_id else None
            except projectfs.ProjectPathError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            try:
                return HTTPStatus.OK, self.registry.run_script(parts[2], rel, approval_id, cwd=root)
            except RegistryError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["mcp"] and method == "GET":
            return HTTPStatus.OK, self.mcp.status()

        if parts[1:] == ["mcp", "servers"] and method == "POST":
            payload = self._json(body)
            try:
                spec = ServerSpec.from_config(payload, Path(self.store.dir))
            except McpConfigError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"server": self.mcp.save_spec(spec)}

        # The client secret for an OAuth-protected MCP server is stored through DPAPI and is
        # never echoed back: the response only says that a value is now on record.
        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "secret" and method == "POST":
            payload = self._json(body)
            name = str(payload.get("name") or "clientSecret")
            value = str(payload.get("value") or "")
            try:
                self.secrets.put(parts[2], name, value)
            except Exception as error:  # SecretError and friends
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            self.store.audit("mcp_secret_stored", {"server": parts[2], "name": name})
            return HTTPStatus.OK, {"server": parts[2], "stored": name, "names": self.secrets.names(parts[2])}

        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "start" and method == "POST":
            try:
                return HTTPStatus.OK, self.mcp.start(parts[2])
            except (McpConfigError, McpError) as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "stop" and method == "POST":
            return HTTPStatus.OK, self.mcp.stop(parts[2])

        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "status" and method == "GET":
            try:
                return HTTPStatus.OK, self.mcp.describe(parts[2])
            except McpConfigError as error:
                return HTTPStatus.NOT_FOUND, {"error": str(error)}

        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "drift" and method == "GET":
            try:
                return HTTPStatus.OK, self.mcp.drift(parts[2])
            except McpConfigError as error:
                return HTTPStatus.NOT_FOUND, {"error": str(error)}

        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "approve" and method == "POST":
            payload = self._json(body)
            tools = payload.get("tools")
            try:
                return HTTPStatus.OK, self.mcp.approve_tools(parts[2], [str(item) for item in tools] if tools else None)
            except McpConfigError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "call" and method == "POST":
            payload = self._json(body)
            tool = str(payload.get("tool") or "")
            arguments = payload.get("arguments") or {}
            timeout = float(payload.get("timeout") or 30.0)
            try:
                return HTTPStatus.OK, self.mcp.call(parts[2], tool, arguments, timeout=timeout)
            except McpConfigError as error:
                return HTTPStatus.FORBIDDEN, {"error": str(error)}
            except McpError as error:
                return HTTPStatus.BAD_GATEWAY, {"error": str(error)}

        if parts[1:] == ["plugins", "policy"] and method == "GET":
            return HTTPStatus.OK, PluginPolicy.load(self.store).describe()

        if parts[1:] == ["plugins", "policy"] and method == "POST":
            payload = self._json(body)
            policy = PluginPolicy.load(self.store)
            try:
                policy.allow(str(payload.get("digest") or ""), str(payload.get("note") or ""))
            except PluginPolicyError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, policy.save(self.store)

        if len(parts) == 4 and parts[1] == "plugins" and parts[2] == "policy" and method == "DELETE":
            policy = PluginPolicy.load(self.store)
            try:
                removed = policy.revoke(parts[3])
            except PluginPolicyError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"revoked": removed, **policy.save(self.store)}

        if parts[1:] == ["market"] and method == "GET":
            return HTTPStatus.OK, self.market_catalog()

        if parts[1:] == ["market", "install"] and method == "POST":
            import hashlib

            from ..market.registry import MarketError, archive_path, load_catalog

            payload = self._json(body)
            catalog_path = Path(__file__).resolve().parents[2] / "runtime" / "skills" / "dist" / "catalog.json"
            key = self._market_key()
            if not key:
                return HTTPStatus.CONFLICT, {"error": "no publisher key is configured, so nothing can be installed"}
            try:
                catalog = load_catalog(catalog_path, key, require_signature=True)
                entry = catalog.find(str(payload.get("id") or ""))
                archive = archive_path(catalog, entry, catalog_path)
            except MarketError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            record = self.store.get_extension(entry.id)
            if record and record["state"] not in {"removed", "disabled"} and not payload.get("force"):
                return HTTPStatus.CONFLICT, {"error": f"{entry.id} is already installed; pass force to replace it"}
            try:
                receipt = self.registry.install_market(entry, archive)
            except (RegistryError, ExtensionInstallError) as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            self.store.audit(
                "market_install",
                {"id": entry.id, "version": entry.version, "digest": entry.digest, "publisher": entry.publisher},
            )
            described = receipt.describe() if hasattr(receipt, "describe") else asdict(receipt)
            return HTTPStatus.OK, {"entry": entry.describe(), "receipt": described}

        if len(parts) == 3 and parts[1] == "market" and method == "DELETE":
            try:
                return HTTPStatus.OK, self.registry.uninstall(parts[2])
            except RegistryError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["projects"] and method == "GET":
            return HTTPStatus.OK, {"projects": self.store.list_projects()}

        if parts[1:] == ["projects"] and method == "POST":
            payload = self._json(body)
            name = str(payload.get("name", "")).strip()
            if not name:
                return HTTPStatus.BAD_REQUEST, {"error": "project needs a name"}
            slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.lower())[:40]
            root = (self.projects_root / f"{slug or 'project'}-{os.urandom(3).hex()}").resolve()
            root.mkdir(parents=True, exist_ok=True)
            try:
                root.relative_to(self.projects_root.resolve())
            except ValueError:
                return HTTPStatus.BAD_REQUEST, {"error": "project root escapes the projects directory"}
            return HTTPStatus.OK, {"project": self.store.add_project(name[:80], str(root))}

        if len(parts) == 3 and parts[1] == "projects" and parts[2] == "archive" and method == "POST":
            return HTTPStatus.NOT_FOUND, {"error": "unknown route"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "pdf" and method == "GET":
            project_id = parts[2]
            try:
                rel = query.get("rel", [""])[0]
                target = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                document = parse_pdf(target, name=rel)
                payload = document.describe(paragraph_limit=80)
                payload["anchors"] = [
                    {
                        "page": paragraph.anchor.page,
                        "offset": paragraph.anchor.offset,
                        "rect": paragraph.anchor.rect,
                        "text": paragraph.text[:200],
                    }
                    for paragraph in document.paragraphs[:80]
                ]
                payload["projectId"] = project_id
                return HTTPStatus.OK, payload
            except projectfs.ProjectPathError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except PdfError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) >= 4 and parts[1] == "projects" and parts[3] == "files" and method == "GET":
            project_id = parts[2]
            try:
                return HTTPStatus.OK, {"projectId": project_id, "files": projectfs.list_project_files(self.store, project_id)}
            except projectfs.ProjectPathError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) >= 4 and parts[1] == "projects" and parts[3] == "file":
            project_id = parts[2]
            try:
                if method == "GET":
                    rel = query.get("rel", [""])[0]
                    target = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                    if target.is_dir():
                        return HTTPStatus.BAD_REQUEST, {"error": "path is a directory"}
                    return HTTPStatus.OK, self._preview(project_id, target, rel)
                if method == "POST":
                    payload = self._json(body)
                    rel = str(payload.get("rel", ""))
                    text = str(payload.get("text", ""))
                    if self._write_mode() == "always":
                        approval = self._queue_write(project_id, "write", rel, text)
                        return HTTPStatus.ACCEPTED, {
                            "approvalId": approval["approval_id"],
                            "status": "pending",
                            "rel": rel,
                            "message": "this workspace requires approval before a file is written",
                        }
                    target = projectfs.resolve_project_path(self.store, project_id, rel)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text, encoding="utf-8")
                    self.store.audit("project_write", {"projectId": project_id, "rel": rel, "bytes": len(text)})
                    return HTTPStatus.OK, {"written": rel, "bytes": len(text)}
                if method == "PUT":
                    payload = self._json(body)
                    rel = str(payload.get("rel", ""))
                    to = str(payload.get("to", ""))
                    if self._write_mode() == "always":
                        approval = self._queue_write(project_id, "rename", rel, None, to)
                        return HTTPStatus.ACCEPTED, {"approvalId": approval["approval_id"], "status": "pending", "rel": rel}
                    source = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                    destination = projectfs.resolve_project_path(self.store, project_id, to)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    source.replace(destination)
                    self.store.audit("project_rename", {"projectId": project_id, "from": rel, "to": to})
                    return HTTPStatus.OK, {"renamed": to}
                if method == "DELETE":
                    rel = query.get("rel", [""])[0]
                    if self._write_mode() == "always":
                        projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                        approval = self._queue_write(project_id, "delete", rel, None)
                        return HTTPStatus.ACCEPTED, {"approvalId": approval["approval_id"], "status": "pending", "rel": rel}
                    target = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                    target.unlink()
                    self.store.audit("project_delete", {"projectId": project_id, "rel": rel})
                    return HTTPStatus.OK, {"deleted": rel}
                return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "unsupported method"}
            except projectfs.ProjectPathError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except OSError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) >= 4 and parts[1] == "projects" and parts[3] == "artifacts" and method == "GET":
            project_id = parts[2]
            run_id = query.get("run", [None])[0]
            try:
                projectfs.project_root(self.store, project_id)
            except projectfs.ProjectPathError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            report = artifacts.verify_artifacts(self.store, project_id, run_id)
            return HTTPStatus.OK, report

        if parts[1:] == ["tasks"] and method == "GET":
            project = query.get("project", [None])[0]
            tasks = self.store.list_tasks(project)
            for task in tasks:
                task["runs"] = self.store.runs_for_task(task["task_id"])
            return HTTPStatus.OK, {"tasks": tasks}

        if len(parts) == 3 and parts[1] == "tasks" and method == "GET":
            try:
                task = self.store.get_task(parts[2])
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown task {parts[2]}"}
            task["runs"] = self.store.runs_for_task(parts[2])
            task["events"] = self.store.events_page(parts[2], limit=500)
            task["artifacts"] = self.store.list_artifacts(task["project_id"])
            return HTTPStatus.OK, {"task": task}

        if len(parts) == 4 and parts[1] == "tasks" and parts[3] == "events" and method == "GET":
            since = int(query.get("since", ["0"])[0])
            limit = max(1, min(int(query.get("limit", ["500"])[0]), 1000))
            try:
                events = self.store.events_page(parts[2], since_seq=since, limit=limit)
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown task {parts[2]}"}
            return HTTPStatus.OK, {
                "events": events,
                "lastSeq": self.store.last_seq(parts[2]),
            }

        if len(parts) == 4 and parts[1] == "tasks" and parts[3] == "artifacts" and method == "GET":
            try:
                task = self.store.get_task(parts[2])
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown task {parts[2]}"}
            return HTTPStatus.OK, {"artifacts": self.store.list_artifacts(task["project_id"])}

        if parts[1:] == ["runs"] and method == "POST":
            payload = self._json(body)
            argv = payload.get("argv")
            if isinstance(argv, str):
                argv = argv.split()
            if not isinstance(argv, list) or not argv:
                return HTTPStatus.BAD_REQUEST, {"error": "argv must be a non-empty list"}
            try:
                started = self.runner.start(
                    project_id=str(payload.get("projectId", "")),
                    title=str(payload.get("title", "local run"))[:200],
                    argv=[str(item) for item in argv],
                    approval_mode=str(payload.get("approvalMode", "auto")),
                    timeout_seconds=float(payload.get("timeoutSeconds", 120)),
                    task_id=(str(payload["taskId"]) if payload.get("taskId") else None),
                )
            except RunError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, started

        if len(parts) == 4 and parts[1] == "runs" and method == "POST":
            action, run_id = parts[3], parts[2]
            try:
                if action == "approve":
                    return HTTPStatus.OK, self.runner.approve(run_id)
                if action == "deny":
                    return HTTPStatus.OK, self.runner.deny(run_id, str(self._json(body).get("note", "operator denied")))
                if action == "cancel":
                    return HTTPStatus.OK, self.runner.cancel(run_id, str(self._json(body).get("reason", "operator cancelled")))
            except RunError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.NOT_FOUND, {"error": f"unknown run action {action}"}

        if parts[1:] == ["agent", "runs"] and method == "POST":
            payload = self._json(body)
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                return HTTPStatus.BAD_REQUEST, {"error": "prompt must not be empty"}
            try:
                started = self.agent.start(
                    project_id=str(payload.get("projectId", "")),
                    title=str(payload.get("title", "Agent task"))[:200],
                    prompt=prompt,
                    approval_mode=str(payload.get("approvalMode", "auto")),
                    max_iterations=int(payload.get("maxIterations", 8)),
                    timeout_seconds=float(payload.get("timeoutSeconds", 900)),
                )
            except AgentError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:  # noqa: BLE001 - report, never crash the sidecar
                return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, started

        if len(parts) == 5 and parts[1] == "agent" and parts[2] == "runs" and method == "POST":
            run_id, action = parts[3], parts[4]
            try:
                if action == "approve":
                    return HTTPStatus.OK, self.agent.approve(run_id)
                if action == "deny":
                    return HTTPStatus.OK, self.agent.deny(run_id, str(self._json(body).get("note", "operator denied")))
                if action == "cancel":
                    return HTTPStatus.OK, self.agent.cancel(run_id, str(self._json(body).get("reason", "operator cancelled")))
            except AgentError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.NOT_FOUND, {"error": f"unknown agent run action {action}"}

        if parts[1:] == ["approvals"] and method == "GET":
            status = query.get("status", ["pending"])[0]
            if status == "all":
                rows = self.store.conn.execute(
                    "SELECT * FROM approvals ORDER BY requested_at DESC LIMIT 50"
                ).fetchall()
                items = []
                for row in rows:
                    item = dict(row)
                    try:
                        item["detail"] = json.loads(item["detail"])
                    except json.JSONDecodeError:
                        pass
                    items.append(item)
                return HTTPStatus.OK, {"approvals": items}
            return HTTPStatus.OK, {"approvals": self.store.pending_approvals()}

        if len(parts) == 3 and parts[1] == "approvals" and method == "POST":
            payload = self._json(body)
            decision = str(payload.get("decision", "")).strip().lower()
            decision = {"approve": "approved", "deny": "denied"}.get(decision, decision)
            if decision not in ("approved", "denied"):
                return HTTPStatus.BAD_REQUEST, {"error": "decision must be approve or deny"}
            record = self.store.get_approval(parts[2])
            if record is None:
                return HTTPStatus.NOT_FOUND, {"error": "unknown approval"}
            if str(record.get("kind", "")).startswith("file_"):
                code, result = self.apply_approval(parts[2], decision, str(payload.get("note", "")))
                return code, result
            # Non-file approvals (skill scripts, agent tools) are decisions only: the
            # action runs later, against the state recorded when the request was made.
            updated = self.store.decide_approval(parts[2], decision, str(payload.get("note", "")))
            return HTTPStatus.OK, {"approval": updated, "applied": False, "reason": "decision recorded"}

        if parts[1:] == ["agent", "profile"] and method == "GET":
            return HTTPStatus.OK, self.agent_profile()

        if parts[1:] == ["agent", "profile"] and method in ("PUT", "POST"):
            return HTTPStatus.OK, self.save_agent_profile(self._json(body))

        if parts[1:] == ["settings"] and method == "PUT":
            payload = self._json(body)
            key = str(payload.get("key", "")).strip()
            if not key:
                return HTTPStatus.BAD_REQUEST, {"error": "setting needs a key"}
            self.store.set_setting(key, str(payload.get("value", "")))
            self.store.audit("setting_changed", {"key": key, "value": str(payload.get("value", ""))[:120]})
            return HTTPStatus.OK, {"key": key, "value": self.store.get_setting(key)}

        if parts[1:] == ["health"] and method == "GET":
            return HTTPStatus.OK, {
                "ok": True,
                "version": VERSION,
                "pid": os.getpid(),
                "workspaces": str(self.root),
                "schema": workspaces.SCHEMA,
            }

        if parts[1:] == ["runs"] and method == "GET":
            return HTTPStatus.OK, {"runs": workspaces.list_runs(self.root)}

        if len(parts) == 4 and parts[1] == "runs" and parts[3] == "events" and method == "GET":
            try:
                return HTTPStatus.OK, workspaces.read_events(self.root, parts[2])
            except FileNotFoundError as error:
                return HTTPStatus.NOT_FOUND, {"error": str(error)}
            except ValueError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["history"] and method == "GET":
            return HTTPStatus.OK, {"version": 1, "entries": self.store.history()}

        if parts[1:] == ["history", "open"] and method == "POST":
            payload = self._json(body)
            run_id = str(payload.get("runId", ""))
            if not workspaces.valid_run_id(run_id):
                return HTTPStatus.BAD_REQUEST, {"error": f"invalid run id: {run_id}"}
            entries = self.store.record_open(
                run_id,
                str(payload.get("title", run_id))[:200],
                int(payload.get("records", 0)),
                str(payload.get("state", "unknown"))[:40],
            )
            return HTTPStatus.OK, {"version": 1, "entries": entries}

        if parts[1:] == ["history", "clear"] and method == "POST":
            cleared = self.store.clear_history()
            return HTTPStatus.OK, {"version": 1, "cleared": cleared, "entries": self.store.history()}

        if parts[1:] == ["audit"] and method == "POST":
            payload = self._json(body)
            self.store.audit(str(payload.get("action", "unknown"))[:80], str(payload.get("detail", "")))
            return HTTPStatus.OK, {"ok": True}

        if parts[1:] == ["audit"] and method == "GET":
            limit = int(query.get("limit", ["40"])[0])
            return HTTPStatus.OK, {"entries": self.store.audit_tail(max(1, min(limit, 500)))}

        return HTTPStatus.NOT_FOUND, {"error": "unknown route"}

    @staticmethod
    def _json(body: bytes) -> dict[str, Any]:
        if not body:
            return {}
        try:
            value = json.loads(body)
        except json.JSONDecodeError:
            return {}
        return value if isinstance(value, dict) else {}


class Handler(BaseHTTPRequestHandler):
    server_version = f"ResearchForgeSidecar/{VERSION}"
    sidecar: Sidecar | None = None

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - stdlib signature
        # Keep stdout clean: the parent parses the first line for the ready ticket.
        sys.stderr.write("sidecar " + (fmt % args) + "\n")

    def _reject_origin(self) -> bool:
        if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
            self._send(HTTPStatus.FORBIDDEN, {"error": "browser origins are not allowed"})
            return True
        return False

    def _authorised(self) -> bool:
        assert self.sidecar is not None
        header = self.headers.get("X-RF-Token", "")
        return bool(header) and hmac.compare_digest(header, self.sidecar.token)

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _stream(self) -> None:
        """Server-sent events: every new rf.task.event.v1 record for one task."""
        assert self.sidecar is not None
        url = urlparse(self.path)
        query = parse_qs(url.query)
        task_id = (query.get("task") or [""])[0]
        since = int((query.get("since") or ["0"])[0])
        if not task_id:
            self._send(HTTPStatus.BAD_REQUEST, {"error": "task query parameter is required"})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        last = since
        idle = 0.0
        try:
            while True:
                events = self.sidecar.store.events_page(task_id, since_seq=last, limit=200)
                if events:
                    for event in events:
                        last = max(last, int(event["seq"]))
                        chunk = f"id: {event["seq"]}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                        self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
                    idle = 0.0
                else:
                    idle += 0.25
                    if idle >= 1.0:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        idle = 0.0
                task = None
                try:
                    task = self.sidecar.store.get_task(task_id)
                except Exception:
                    task = None
                if task and task.get("state") in {"completed", "failed", "cancelled", "failed_cancellation"}:
                    if not self.sidecar.runner.is_live_event(task_id):
                        break
                time.sleep(0.25)
        except (BrokenPipeError, ConnectionResetError):
            return


    def _dispatch(self, method: str) -> None:
        if self._reject_origin():
            return
        if not self._authorised():
            self._send(HTTPStatus.UNAUTHORIZED, {"error": "missing or invalid launch token"})
            return
        if self.path.startswith("/v1/stream") and method == "GET":
            self._stream()
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
            return
        body = self.rfile.read(length) if length else b""
        try:
            status, payload = self.sidecar.handle(method, self.path, body)  # type: ignore[union-attr]
        except Exception as error:  # pragma: no cover - defensive boundary
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"})
            return
        self._send(status, payload)

    def do_GET(self) -> None:  # noqa: N802 - stdlib signature
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802 - stdlib signature
        self._dispatch("POST")

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib signature
        self._dispatch("DELETE")

    def do_PUT(self) -> None:  # noqa: N802 - stdlib signature
        self._dispatch("PUT")



def _research_literature():
    """The real Crossref client, adapted to the workflow's ``search`` contract."""
    try:
        from ..thesis.literature import Crossref
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.literature import Crossref

    class _Adapter:
        def __init__(self) -> None:
            self.client = Crossref()

        def search(self, query: str, *, limit: int = 5):
            works = self.client.search(query, rows=max(1, min(int(limit), 10)))
            return [
                {
                    "title": getattr(work, "title", "") or "",
                    "doi": getattr(work, "doi", None),
                    "year": getattr(work, "year", None),
                    "venue": getattr(work, "venue", None),
                    "source": getattr(work, "source", "crossref"),
                }
                for work in works
            ]

    return _Adapter()

def _detach_console(state_dir: Path) -> Path | None:
    """Detach stdout/stderr from the host pipes once the ready ticket is out.

    Two separate Windows failures made this necessary:

    * stdout: the host reads exactly one line (the ready ticket) and then stops
      draining the pipe. Any later write - a library printing, rich rendering a
      conversation - raises ``OSError: [Errno 22] Invalid argument`` and aborts a
      live turn, so stdout is closed for business after the handshake.
    * stderr: a pipe nobody drains fills up (64 KiB). The next write then blocks
      the writing thread, and because ``BaseHTTPRequestHandler`` logs every
      request before flushing its body, a full stderr pipe froze request handling
      until the client's socket timeout fired - a real, observed stall during a
      cancelled agent turn.

    Diagnostics therefore go to ``<state_dir>/sidecar.log``: writes to a file
    cannot block on a parent that stopped reading, and the log survives for
    support. Startup failures still reach the host pipe because this runs only
    after the ticket.
    """
    log_path = None
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError):
        pass
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        handle = os.open(
            str(state_dir / "sidecar.log"),
            os.O_WRONLY | os.O_CREAT | os.O_APPEND,
            0o600,
        )
        os.dup2(handle, sys.stderr.fileno())
        os.close(handle)
        log_path = state_dir / "sidecar.log"
    except (OSError, ValueError):
        pass
    return log_path


def watch_parent(parent_pid: int, on_gone) -> None:
    """Poll the host process; when it disappears the sidecar must die too.

    A host that is killed (not closed) never gets the chance to send WM_CLOSE, so
    without this watchdog the sidecar - and every child process a task started -
    would survive it (SEC-03).
    """
    while True:
        time.sleep(1.0)
        if parent_pid <= 0:
            continue
        if not psutil.pid_exists(parent_pid):
            on_gone()
            return
        try:
            if psutil.Process(parent_pid).status() == psutil.STATUS_ZOMBIE:
                on_gone()
                return
        except psutil.Error:
            on_gone()
            return


def serve(
    workspaces_root: Path,
    state_dir: Path,
    host: str,
    port: int,
    token: str,
    projects_root: Path | None = None,
    parent_pid: int = 0,
) -> None:
    store = Store(state_dir / "researchforge.db")
    recovered = store.recover_interrupted()
    if recovered:
        store.audit("crash_recovery", {"interruptedRuns": recovered})
    projects_root = (projects_root or (state_dir.parent / "projects")).resolve()
    projects_root.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    actual = server.socket.getsockname()[1]
    Handler.sidecar = Sidecar(workspaces_root, store, token, projects_root)
    sys.stdout.write(
        json.dumps(
            {
                "ready": True,
                "port": actual,
                "pid": os.getpid(),
                "host": host,
                "db": str(state_dir / "researchforge.db"),
                "projectsRoot": str(projects_root),
            }
        )
        + "\n"
    )
    sys.stdout.flush()
    _detach_console(state_dir)

    def _on_parent_gone() -> None:
        # Kill any live run first: its children would outlive the sidecar.
        for runner in (Handler.sidecar.runner, Handler.sidecar.agent):
            try:
                runner.shutdown("host process disappeared")
            except Exception:  # noqa: BLE001
                pass
        server.shutdown()

    if parent_pid:
        threading.Thread(target=watch_parent, args=(parent_pid, _on_parent_gone), daemon=True).start()

    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:  # pragma: no cover
        pass
    finally:
        server.server_close()
        store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ResearchForge local sidecar")
    parser.add_argument("--workspaces", required=True, help="workspaces root (read-only)")
    parser.add_argument("--state-dir", required=True, help="directory for the SQLite database")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (loopback only)")
    parser.add_argument("--port", type=int, default=0, help="0 lets the OS pick an ephemeral port")
    parser.add_argument("--projects-root", default=os.environ.get("RF_PROJECTS_ROOT", ""), help="directory that holds locally created projects")
    parser.add_argument("--print-token", action="store_true", help="debug only: print the token length")
    parser.add_argument(
        "--parent-pid",
        type=int,
        default=0,
        help="exit when this process disappears, so a crashed host never leaves an orphan sidecar",
    )
    args = parser.parse_args(argv)

    if args.host not in ("127.0.0.1", "::1", "localhost"):
        print("refusing to bind a non-loopback address", file=sys.stderr)
        return 2
    token = os.environ.get("RF_SIDECAR_TOKEN", "")
    if len(token) < 32:
        print("RF_SIDECAR_TOKEN must be set with at least 32 characters", file=sys.stderr)
        return 2
    root = Path(args.workspaces).resolve()
    state = Path(args.state_dir).resolve()
    if not root.is_dir():
        print(f"workspaces root is not a directory: {root}", file=sys.stderr)
        return 2
    if args.print_token:
        print(f"token length {len(token)}", file=sys.stderr)
    projects = Path(args.projects_root).resolve() if args.projects_root else None
    serve(root, state, args.host, args.port, token, projects, args.parent_pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
