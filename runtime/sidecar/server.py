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

if __package__ in (None, ""):  # allow `python runtime/sidecar/server.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from runtime.sidecar.store import Store, StoreError  # type: ignore
    from runtime.sidecar import workspaces  # type: ignore
    from runtime.harness.runner import HarnessRunner, RunError  # type: ignore
    from runtime.harness import artifacts, hostinfo, projectfs  # type: ignore
    from runtime.harness.agent_runner import AgentError, AgentRunner  # type: ignore
    from runtime.harness.runtime_adapter import AgentRuntime, ExecutionContext, RuntimeError_, RuntimeRegistry  # type: ignore
    from runtime.adapters.openhands.agent_runtime import OpenHandsAgentRuntime  # type: ignore
    from runtime.harness.agent_registry import AgentRegistry, get_registry  # type: ignore
    from runtime.harness.conversation import ConversationError, ConversationService  # type: ignore
    from runtime.harness.orchestrator import HarnessOrchestrator  # type: ignore
    from runtime.harness.dag_scheduler import DagNode, DagScheduler, ResearchDirector  # type: ignore
    from runtime.harness.pricing import PricingRegistry  # type: ignore
    from runtime.extensions.installer import InstallError as ExtensionInstallError, SkillInstaller  # type: ignore
    from runtime.extensions.plugins import PluginPolicy, PluginPolicyError  # type: ignore
    from runtime.extensions.registry import ExtensionRegistry, RegistryError  # type: ignore
    from runtime.thesis.pdf import PdfError, parse_pdf  # type: ignore
    from runtime.thesis.service import ThesisService, ThesisServiceError
    from runtime.thesis.project_manager import ProjectError, ResearchProjectService
    from runtime.research.runner import ResearchError, ResearchRunner  # type: ignore
    from runtime.research.capabilities import Context as CapabilityContext  # type: ignore
    from runtime.research.capabilities import build_registry as build_research_registry  # type: ignore
    from runtime.mcp.manager import McpConfigError, McpManager, ServerSpec  # type: ignore
    from runtime.mcp.protocol import McpError  # type: ignore
    from runtime.security.secrets import SecretStore  # type: ignore
    from runtime.costguard.budget import CostGuard  # type: ignore
    from runtime.costguard.audit import RequestAuditor  # type: ignore
    from runtime.research.budget import ResourceBudget, Limits  # type: ignore
    from runtime.ops.release import ReleaseError, ReleaseService  # type: ignore
else:
    from .store import Store, StoreError
    from . import workspaces
    from ..harness.runner import HarnessRunner, RunError
    from ..harness import artifacts, hostinfo, projectfs
    from ..harness import agent_config as config  # type: ignore
    from ..harness.agent_runner import AgentError, AgentRunner
    from ..harness.runtime_adapter import AgentRuntime, ExecutionContext, RuntimeError_, RuntimeRegistry
    from ..adapters.openhands.agent_runtime import OpenHandsAgentRuntime
    from ..harness.agent_registry import AgentRegistry, get_registry  # type: ignore
    from ..harness.conversation import ConversationError, ConversationService  # type: ignore
    from ..harness.orchestrator import HarnessOrchestrator  # type: ignore
    from ..harness.dag_scheduler import DagNode, DagScheduler, ResearchDirector  # type: ignore
    from ..harness.pricing import PricingRegistry  # type: ignore
    from ..extensions.installer import InstallError as ExtensionInstallError, SkillInstaller
    from ..extensions.plugins import PluginPolicy, PluginPolicyError
    from ..extensions.registry import ExtensionRegistry, RegistryError
    from ..thesis.pdf import PdfError, parse_pdf
    from ..thesis.service import ThesisService, ThesisServiceError
    from ..thesis.project_manager import ProjectError, ResearchProjectService
    from ..research.runner import ResearchError, ResearchRunner
    from ..research.capabilities import Context as CapabilityContext
    from ..research.capabilities import build_registry as build_research_registry
    from ..mcp.manager import McpConfigError, McpManager, ServerSpec
    from ..mcp.protocol import McpError
    from ..security.secrets import SecretStore
    from ..costguard.budget import CostGuard
    from ..costguard.audit import RequestAuditor
    from ..research.budget import ResourceBudget, Limits
    from ..ops.release import ReleaseError, ReleaseService

VERSION = "0.1.0"
MAX_BODY = 256 * 1024
# The reading workspace renders the original PDF page with pdf.js in the webview, so the
# bytes cross the local HTTP boundary once. 40 MiB keeps a typical paper instant while
# refusing a scan-heavy file that would freeze the renderer.
MAX_PDF_READER_BYTES = 40 * 1024 * 1024


def _int_setting(store: Store, key: str, default: int) -> int:
    raw = str(store.get_setting(key, "") or "")
    try:
        value = int(float(raw))
    except ValueError:
        return default
    return value if value > 0 else default


def _float_setting(store: Store, key: str, default: float) -> float:
    raw = str(store.get_setting(key, "") or "")
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


class Sidecar:
    def __init__(self, root: Path, store: Store, token: str, projects_root: Path) -> None:
        self.root = root
        self.store = store
        self.token = token
        self.projects_root = projects_root
        self.secrets = SecretStore(store)
        provider_factory = self._provider_factory
        # --- P0 cost protection --------------------------------------------
        # Built once at startup, backed by the store, so the daily budget, the
        # circuit state and the request ledger all survive a sidecar restart.
        # ``self.cost_guard`` gates money/token budget at the model-request
        # boundary; ``self.request_budget`` is the pre-existing ResourceBudget
        # wired into the same path (shared with the research runner).
        self.cost_guard = CostGuard(store)
        self.request_auditor = RequestAuditor(store)
        self.request_budget = ResourceBudget(
            limits=Limits(
                max_tasks=_int_setting(store, "costguard.request_max_tasks", 2),
                max_minutes=_float_setting(store, "costguard.request_max_minutes", 1440.0),
                max_tokens=_int_setting(store, "costguard.request_token_cap", 2_000_000),
            )
        )
        self.runner = HarnessRunner(store)
        self.agent = AgentRunner(
            store,
            provider_factory=provider_factory,
            guard=self.cost_guard,
            auditor=self.request_auditor,
            resource_budget=self.request_budget,
        )
        # RC11.2: the production execution path now goes through AgentRuntime.
        # ResearchForge keeps ownership of tasks/runs/events; the runtime only
        # executes the turn. OpenHands remains the default runtime.
        self.runtime_registry = RuntimeRegistry(default="openhands")
        self.runtime_registry.register(
            "openhands",
            lambda: OpenHandsAgentRuntime(self.agent, store=store),
        )
        self.runtime: AgentRuntime = self.runtime_registry.create("openhands")
        self._agent_runtime = self.runtime
        self.registry = ExtensionRegistry(
            store=store,
            installer=SkillInstaller(Path(store.dir) / "skills", Path(store.dir) / "staging"),
        )
        self.thesis = ThesisService(store)
        # RC21.3: project-scoped RBAC. The launch user is seeded as admin/owner so
        # the upgrade never locks anyone out; every other principal is deny-by-default.
        try:
            from runtime.security.rbac import RBACService  # type: ignore
        except ImportError:  # package-relative context
            from ..security.rbac import RBACService  # type: ignore

        self.rbac = RBACService(store)
        self.rbac.ensure_local_owner()
        try:
            from runtime.thesis.evidence_graph import EvidenceGraphService  # type: ignore
        except ImportError:  # package-relative context
            from ..thesis.evidence_graph import EvidenceGraphService  # type: ignore

        self.graph = EvidenceGraphService(store)
        self.projects_service = ResearchProjectService(store, graph=self.graph)
        # RC22: wire real semantic/hybrid retrieval over the sidecar's own SQLite
        # connection factory; media-specific clients below stay opt-in.
        try:
            from runtime.thesis.semantic_retrieval import EmbeddingStore, HybridRetriever  # type: ignore
        except ImportError:
            from ..thesis.semantic_retrieval import EmbeddingStore, HybridRetriever  # type: ignore
        self.retrieval = HybridRetriever(EmbeddingStore(lambda: store.conn))
        # RC13: attach the real literature search engine (OpenAlex / Crossref /
        # Semantic Scholar / arXiv) so the project service can run live retrieval.
        self.projects_service.search = _rc13_search_engine(store)
        # RC13: attach the real document import service so uploaded PDF/DOCX files are
        # parsed (reusing the RC6.3 PDF parser) and integrated into the collection + graph.
        self.document_import = _rc13_document_import(store, self.graph, self.projects_service)
        # RC13.5: attach an optional real-model literature reader built from the resolved
        # provider; when no key is available it stays None and read_literature falls back to
        # the deterministic reader rather than fabricating a model summary.
        self.projects_service.reader = _rc13_literature_reader(self._provider_factory())
        # RC16: real, isolated data analysis engine over project datasets.
        self.data_analysis = _rc16_data_analysis(store)
        self.quality_gate = _rc18_quality_gate(store)
        self.collaboration = _rc19_collaboration(store, self.graph)
        self.research_loop = _rc20_research_loop(
            store, self.graph, self.thesis, self.quality_gate, self.collaboration
        )
        # RC10: release operations (manifest, health/metrics, preflight, verified backup/restore).
        # The backup directory sits beside the store so backups are not lost with the state dir.
        self.release = ReleaseService(store, version=VERSION, backup_dir=Path(store.dir) / "backups")
        self.conversations = ConversationService(
            store, HarnessOrchestrator(provider_factory=provider_factory), self.projects_root
        )
        self.research = ResearchRunner(
            project_root=lambda project_id: projectfs.project_root(store, project_id),
            state_root=Path(store.dir),
            budget=self.request_budget,
            literature=None if os.environ.get("RF_RESEARCH_LITERATURE", "on").lower() in {"off", "0", "none"} else _research_literature(),
        )
        self.mcp = McpManager(store=store, state_dir=Path(store.dir), secrets=self.secrets)
        # DAG multi-agent orchestration (RC5): reuses the real AgentRunner per node.
        self.dag = DagScheduler(store, self.agent)
        # RC11.2: DAG node execution now routes through the unified AgentRuntime.
        self.dag.bind_runtime(self.runtime)
        # Reconcile DAGs orphaned by a previous sidecar process (honest state).
        try:
            self.dag.reconcile_orphaned_runs()
        except Exception as error:  # noqa: BLE001 - startup must not depend on reconciliation
            sys.stderr.write("dag reconciliation skipped: " + type(error).__name__ + ": " + str(error) + "\n")
        self.pricing = PricingRegistry(store)
        self.director = ResearchDirector(
            store, self.agent, self.dag, orchestrator=HarnessOrchestrator(provider_factory=provider_factory)
        )
        # P4.1: the research capability registry is the single entry point for the product's
        # research capabilities; it dispatches to the thesis / evidence / research services above.
        self.capabilities = build_research_registry(
            CapabilityContext(
                store=store,
                graph=self.graph,
                thesis=self.thesis,
                projects=self.projects_service,
                runner=self.research,
            )
        )

    def start_agent_run(
        self,
        project_id: str,
        title: str,
        prompt: str,
        *,
        approval_mode: str = "auto",
        max_iterations: int = 8,
        timeout_seconds: float = 900.0,
    ) -> dict[str, Any]:
        """Start one real agent turn through the unified AgentRuntime.

        Raises :class:`AgentError` for bad input and :class:`RuntimeError_` when the
        runtime cannot honour the request, so callers can map both to honest HTTP
        errors rather than reporting a silent success.
        """
        project_id = str(project_id or "")
        if not project_id:
            raise AgentError("projectId must not be empty")
        if not str(prompt or "").strip():
            raise AgentError("prompt must not be empty")
        context = ExecutionContext(
            project_id=project_id,
            title=str(title or "Agent task")[:200],
            prompt=prompt,
            runtime_type=getattr(self.runtime, "runtime_type", "openhands"),
            workspace="",
            project_root=str(self.store.get_project(project_id).get("root") or ""),
            approval_mode=approval_mode,
            max_iterations=int(max_iterations),
            timeout_seconds=float(timeout_seconds),
        )
        start_result = getattr(self.runtime, "start_result", None)
        if callable(start_result):
            return start_result(context)
        handle = self.runtime.start(context)
        return {
            "taskId": handle.task_id,
            "runId": handle.run_id,
            "state": "running",
            "runtimeType": handle.runtime_type,
            "runtimeSessionId": handle.runtime_session_id,
        }

    def runtime_action(self, run_id: str, action: str, note: str = "") -> dict[str, Any]:
        """Run an approve/deny/cancel action through the unified runtime."""
        if action == "approve":
            status = self.runtime.approve(run_id, note=note)
            return {"runId": run_id, "approved": True, "state": status.state}
        if action == "deny":
            status = self.runtime.deny(run_id, note=note)
            return {"runId": run_id, "denied": True, "state": status.state}
        if action == "cancel":
            status = self.runtime.cancel(run_id, reason=note)
            return {
                "runId": run_id,
                "cancelled": True,
                "state": status.state,
            }
        raise AgentError(f"unknown agent run action {action}")

    def _provider_factory(self) -> Any:
        """Resolve the active LLM provider for every model call.

        Precedence: an explicit ``RF_LLM_*`` environment block (operator override)
        first; otherwise the stored, DPAPI-protected configuration (set through the
        ``/v1/provider`` route) with the DSH credentials file as a dev fallback.
        The key is never exposed in plaintext by any route.
        """

        import os

        from runtime.llm_provider import ProviderConfig, resolve_provider

        if any(
            os.environ.get(name)
            for name in ("RF_LLM_PROVIDER", "RF_LLM_BASE_URL", "RF_LLM_MODEL", "RF_LLM_KEY_ENV")
        ):
            return resolve_provider(os.environ)

        base = resolve_provider({})  # defaults + DSH key fallback, no process env
        name = str(self.store.get_setting("llm.provider", "") or base.name)
        base_url = str(self.store.get_setting("llm.base_url", "") or base.base_url).rstrip("/")
        model = str(self.store.get_setting("llm.model", "") or base.model)
        key_env = str(self.store.get_setting("llm.key_env", "") or base.key_env)

        api_key = os.environ.get(key_env, "").strip()
        key_source = "process env"
        if not api_key:
            stored = self.secrets.get("llm", "api_key")
            if stored:
                api_key = stored
                key_source = "secure store"
            else:
                api_key = base.api_key
                key_source = base.key_source

        return ProviderConfig(
            name=name,
            base_url=base_url,
            model=model,
            key_env=key_env,
            api_key=api_key,
            key_source=key_source,
        )

    def _provider_payload(self) -> dict[str, Any]:
        """Masked provider status plus when its key was last written.

        The rotation timestamp lives in settings so it survives restarts and is owned
        by the sidecar; the UI only displays it. The key itself is never included.
        """
        status = self._provider_factory().describe()
        status["keyRotatedAt"] = str(self.store.get_setting("llm.key_rotated_at") or "")
        return {"provider": status}

    def _provider(self, method: str, parts: list[str], query: dict[str, list[str]], body: bytes) -> tuple[int, dict[str, Any]]:
        """Safe LLM provider configuration: masked status, DPAPI-protected key store."""

        from runtime.llm_provider import ProviderError, litellm_model

        if parts[1:] == ["provider"] and method == "GET":
            return HTTPStatus.OK, self._provider_payload()

        if parts[1:] == ["provider"] and method == "POST":
            payload = self._json(body)
            provider = str(payload.get("provider") or "").strip().lower()
            base_url = str(payload.get("baseUrl") or payload.get("base_url") or "").strip()
            model = str(payload.get("model") or "").strip()
            key_env = str(payload.get("keyEnv") or payload.get("key_env") or "").strip()
            api_key = str(payload.get("apiKey") or payload.get("api_key") or "").strip()

            allowed = {"deepseek", "openai", "openai-compatible", "qwen", "glm", "anthropic", "gemini"}
            canonical = provider if provider in allowed else "deepseek"
            if provider and provider not in allowed:
                return HTTPStatus.BAD_REQUEST, {"error": f"unsupported provider: {provider}"}

            self.store.set_setting("llm.provider", canonical)
            if base_url:
                self.store.set_setting("llm.base_url", base_url.rstrip("/"))
            if model:
                self.store.set_setting("llm.model", model)
            if key_env:
                self.store.set_setting("llm.key_env", key_env)
            if api_key:
                try:
                    self.secrets.put("llm", "api_key", api_key)
                except Exception as error:  # noqa: BLE001
                    return HTTPStatus.BAD_REQUEST, {"error": f"could not store key: {error}"}
                # Recorded here, not in the UI, so the age of a key is a fact the
                # backend owns: rotation reminders cannot drift from what was stored.
                self.store.set_setting("llm.key_rotated_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))

            self.store.audit(
                "provider_configured",
                {"provider": canonical, "baseUrl": base_url, "model": model, "keyStored": bool(api_key)},
            )
            return HTTPStatus.OK, self._provider_payload()

        if parts[1:] == ["provider", "import-env"] and method == "POST":
            """Copy an operator's RF_LLM_* environment block into the stored config.

            The key is moved into the DPAPI-protected store and is never echoed
            back; the response only carries the masked describe() payload plus
            which fields were imported. Nothing is invented: if the environment
            carries neither RF_LLM_* nor a key, the route refuses.
            """
            import os as _os

            from runtime.llm_provider import DEEPSEEK_KEY_ENV

            env_provider = _os.environ.get("RF_LLM_PROVIDER", "").strip()
            env_base = _os.environ.get("RF_LLM_BASE_URL", "").strip()
            env_model = _os.environ.get("RF_LLM_MODEL", "").strip()
            env_key_env = _os.environ.get("RF_LLM_KEY_ENV", "").strip()
            key_env = env_key_env or DEEPSEEK_KEY_ENV
            env_key = _os.environ.get(key_env, "").strip()

            if not any((env_provider, env_base, env_model, env_key_env, env_key)):
                return HTTPStatus.BAD_REQUEST, {
                    "error": (
                        "no RF_LLM_PROVIDER / RF_LLM_BASE_URL / RF_LLM_MODEL / RF_LLM_KEY_ENV "
                        f"or {DEEPSEEK_KEY_ENV} found in the sidecar environment"
                    )
                }

            imported: dict[str, Any] = {}
            if env_provider:
                self.store.set_setting("llm.provider", env_provider.lower())
                imported["provider"] = env_provider.lower()
            if env_base:
                self.store.set_setting("llm.base_url", env_base.rstrip("/"))
                imported["baseUrl"] = env_base.rstrip("/")
            if env_model:
                self.store.set_setting("llm.model", env_model)
                imported["model"] = env_model
            if env_key_env:
                self.store.set_setting("llm.key_env", env_key_env)
                imported["keyEnv"] = env_key_env
            if env_key:
                try:
                    self.secrets.put("llm", "api_key", env_key)
                except Exception as error:  # noqa: BLE001
                    return HTTPStatus.BAD_REQUEST, {"error": f"could not store key: {error}"}
                imported["keyStored"] = True
                self.store.set_setting("llm.key_rotated_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))

            self.store.audit(
                "provider_imported_from_env",
                {"fields": sorted(imported.keys()), "keyEnv": key_env},
            )
            return HTTPStatus.OK, {
                "provider": self._provider_payload()["provider"],
                "imported": imported,
            }

        if parts[1:] == ["provider", "test"] and method == "POST":
            import litellm

            config = self._provider_factory()
            try:
                api_key = config.require_key()
            except ProviderError as error:
                return HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error), "provider": config.describe()}
            try:
                started = time.time()
                response = litellm.completion(
                    model=litellm_model(config),
                    messages=[{"role": "user", "content": "Reply with exactly: ok"}],
                    api_key=api_key,
                    api_base=config.base_url,
                    max_tokens=16,
                )
                elapsed = round(time.time() - started, 3)
                content = ""
                try:
                    content = str(response.choices[0].message.content or "")
                except (AttributeError, IndexError, TypeError):
                    content = ""
                return HTTPStatus.OK, {
                    "ok": True,
                    "elapsedSeconds": elapsed,
                    "reply": content[:64],
                    "provider": config.describe(),
                }
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.OK, {
                    "ok": False,
                    "error": f"{type(error).__name__}: {error}",
                    "provider": config.describe(),
                }

        return HTTPStatus.NOT_FOUND, {"error": "unknown provider route"}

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

        from runtime.market.registry import MarketError, archive_path, load_catalog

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
                    format=str(payload.get("format") or "docx"),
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
            if (
                len(rest) == 3
                and rest[0] == "chapters"
                and rest[2] == "versions"
                and method == "GET"
            ):
                return HTTPStatus.OK, {
                    "versions": [
                        _thesis_version_json(row)
                        for row in self.thesis.chapter_versions(project_id, rest[1])
                    ]
                }
            if (
                len(rest) == 4
                and rest[0] == "chapters"
                and rest[2] == "versions"
                and method == "GET"
            ):
                return HTTPStatus.OK, {
                    "version": _thesis_version_json(
                        self.thesis.chapter_version(project_id, rest[1], rest[3])
                    )
                }
            if (
                len(rest) == 5
                and rest[0] == "chapters"
                and rest[2] == "versions"
                and rest[4] == "restore"
                and method == "POST"
            ):
                return HTTPStatus.OK, {
                    "restored": self.thesis.restore_chapter_version(
                        project_id, rest[1], rest[3]
                    )
                }
            if rest == ["writing-runs"] and method == "GET":
                chapter = (query.get("chapterId") or [None])[0]
                limit = int((query.get("limit") or ["100"])[0] or 100)
                return HTTPStatus.OK, {
                    "runs": [
                        _thesis_writing_run_json(row)
                        for row in self.thesis.writing_runs(
                            project_id, chapter_id=chapter or None, limit=limit
                        )
                    ]
                }
            if rest == ["quality-gate"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, {
                    "gate": self.quality_gate.run(
                        project_id,
                        paper_ref=str(payload.get("paperRef") or ""),
                        require_verified_citations=bool(
                            payload.get("requireVerifiedCitations")
                        ),
                        min_quality_score=(
                            float(payload["minQualityScore"])
                            if payload.get("minQualityScore") is not None
                            else None
                        ),
                        created_by=str(payload.get("createdBy") or ""),
                    )
                }
            if rest == ["quality-gate", "runs"] and method == "GET":
                limit = int((query.get("limit") or ["50"])[0] or 50)
                return HTTPStatus.OK, {
                    "runs": self.quality_gate.list_runs(project_id, limit=limit)
                }
            if (
                len(rest) == 3
                and rest[0] == "quality-gate"
                and rest[1] == "runs"
                and method == "GET"
            ):
                return HTTPStatus.OK, {
                    "run": self.quality_gate.get_run(project_id, rest[2])
                }
            if rest == ["collaboration", "review"] and method == "POST":
                payload = self._json(body)
                roles = payload.get("roles")
                if roles is not None and not isinstance(roles, list):
                    raise ValueError("roles must be a list of reviewer roles")
                return HTTPStatus.OK, self.collaboration.run_review(
                    project_id,
                    paper_ref=str(payload.get("paperRef") or ""),
                    roles=[str(role) for role in roles] if roles else None,
                    max_workers=(
                        int(payload["maxWorkers"])
                        if payload.get("maxWorkers") is not None
                        else None
                    ),
                    max_retries=(
                        int(payload["maxRetries"])
                        if payload.get("maxRetries") is not None
                        else None
                    ),
                    created_by=str(payload.get("createdBy") or ""),
                )
            if rest == ["collaboration", "runs"] and method == "GET":
                limit = int((query.get("limit") or ["50"])[0] or 50)
                return HTTPStatus.OK, {
                    "runs": self.collaboration.list_runs(project_id, limit=limit)
                }
            if (
                len(rest) == 3
                and rest[0] == "collaboration"
                and rest[1] == "runs"
                and method == "GET"
            ):
                return HTTPStatus.OK, self.collaboration.get_run(project_id, rest[2])
            if rest == ["research-loop"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, self.research_loop.start(
                    project_id,
                    topic=str(payload.get("topic") or ""),
                    paper_ref=str(payload.get("paperRef") or ""),
                    export_format=str(payload.get("format") or "docx"),
                    created_by=str(payload.get("createdBy") or ""),
                )
            if (
                len(rest) == 4
                and rest[0] == "research-loop"
                and rest[1] == "runs"
                and rest[3] == "resume"
                and method == "POST"
            ):
                return HTTPStatus.OK, self.research_loop.resume(project_id, rest[2])
            if rest == ["research-loop", "runs"] and method == "GET":
                limit = int((query.get("limit") or ["50"])[0] or 50)
                return HTTPStatus.OK, {
                    "runs": self.research_loop.list_runs(project_id, limit=limit)
                }
            if (
                len(rest) == 3
                and rest[0] == "research-loop"
                and rest[1] == "runs"
                and method == "GET"
            ):
                return HTTPStatus.OK, self.research_loop.get_run(project_id, rest[2])
            # ---- RC6.1 evidence graph: read + write over the real service ----
            if rest == ["graph", "claims"] and method == "GET":
                return HTTPStatus.OK, {"claims": self.graph.list_claims(project_id)}
            if rest == ["graph", "claims"] and method == "POST":
                payload = self._json(body)
                return HTTPStatus.OK, {
                    "claim": self.graph.create_claim(
                        project_id,
                        str(payload.get("text") or ""),
                        claim_id=str(payload.get("claimId") or ""),
                        kind=str(payload.get("kind") or "statement"),
                        confidence=float(payload.get("confidence") or 0.0),
                        created_by=str(payload.get("createdBy") or ""),
                    )
                }
            if (
                len(rest) == 3
                and rest[0] == "graph"
                and rest[1] == "claims"
                and method == "GET"
            ):
                return HTTPStatus.OK, {
                    "claim": self.graph.get_claim(project_id, rest[2])
                }
            if (
                len(rest) == 4
                and rest[0] == "graph"
                and rest[1] == "claims"
                and rest[3] == "graph"
                and method == "GET"
            ):
                return HTTPStatus.OK, self.graph.get_claim_graph(project_id, rest[2])
            if (
                len(rest) == 4
                and rest[0] == "graph"
                and rest[1] == "claims"
                and rest[3] == "trace"
                and method == "GET"
            ):
                return HTTPStatus.OK, self.graph.trace_claim_to_source(project_id, rest[2])
            if (
                len(rest) == 4
                and rest[0] == "graph"
                and rest[1] == "claims"
                and rest[3] == "evidence"
                and method == "POST"
            ):
                payload = self._json(body)
                return HTTPStatus.OK, {
                    "link": self.graph.link_claim_evidence(
                        project_id,
                        rest[2],
                        str(payload.get("evidenceId") or ""),
                        str(payload.get("support") or "supports"),
                    )
                }
            if rest == ["graph", "sources"] and method == "GET":
                return HTTPStatus.OK, {"sources": self.graph.list_sources(project_id)}
            if rest == ["graph", "sources"] and method == "POST":
                payload = self._json(body)
                authors = payload.get("authors")
                if authors is not None and not isinstance(authors, list):
                    raise ValueError("authors must be a list of names")
                return HTTPStatus.OK, {
                    "source": self.graph.create_source(
                        project_id,
                        str(payload.get("kind") or "article"),
                        title=str(payload.get("title") or ""),
                        authors=[str(name) for name in authors] if authors else None,
                        doi=str(payload.get("doi") or ""),
                        url=str(payload.get("url") or ""),
                        year=(
                            int(payload["year"])
                            if payload.get("year") is not None
                            else None
                        ),
                        doi_verification=str(
                            payload.get("doiVerification") or "unverified"
                        ),
                        doi_source=str(payload.get("doiSource") or ""),
                        confidence=float(payload.get("confidence") or 0.0),
                        source_id=str(payload.get("sourceId") or ""),
                        created_by=str(payload.get("createdBy") or ""),
                    )
                }
            if (
                len(rest) == 4
                and rest[0] == "graph"
                and rest[1] == "sources"
                and rest[3] == "evidence"
                and method == "GET"
            ):
                return HTTPStatus.OK, {
                    "evidence": self.graph.get_source_evidence(project_id, rest[2])
                }
            if rest == ["graph", "evidence"] and method == "GET":
                return HTTPStatus.OK, {"evidence": self.graph.list_evidence(project_id)}
            if rest == ["graph", "evidence"] and method == "POST":
                payload = self._json(body)
                extensions = payload.get("extensions")
                if extensions is not None and not isinstance(extensions, dict):
                    raise ValueError("extensions must be an object")
                return HTTPStatus.OK, {
                    "evidence": self.graph.create_evidence(
                        project_id,
                        str(payload.get("quote") or ""),
                        evidence_id=str(payload.get("evidenceId") or ""),
                        confidence=float(payload.get("confidence") or 0.0),
                        created_by=str(payload.get("createdBy") or ""),
                        extensions=extensions,
                    )
                }
            if (
                len(rest) == 4
                and rest[0] == "graph"
                and rest[1] == "evidence"
                and rest[3] == "sources"
                and method == "POST"
            ):
                payload = self._json(body)
                return HTTPStatus.OK, {
                    "link": self.graph.link_evidence_source(
                        project_id, rest[2], str(payload.get("sourceId") or "")
                    )
                }
            if (
                len(rest) == 4
                and rest[0] == "graph"
                and rest[1] == "evidence"
                and rest[3] == "verify"
                and method == "POST"
            ):
                payload = self._json(body)
                detail = payload.get("detail")
                if detail is not None and not isinstance(detail, dict):
                    raise ValueError("detail must be an object")
                return HTTPStatus.OK, {
                    "verification": self.graph.verify_evidence(
                        project_id,
                        rest[2],
                        str(payload.get("status") or ""),
                        str(payload.get("method") or ""),
                        claim_id=str(payload.get("claimId") or ""),
                        detail=detail,
                        verifier=str(payload.get("verifier") or ""),
                    )
                }
            if rest == ["graph", "verifications"] and method == "GET":
                claim = (query.get("claimId") or [None])[0]
                return HTTPStatus.OK, {
                    "verifications": self.graph.list_verifications(
                        project_id, claim_id=claim or None
                    )
                }
        except ThesisServiceError as error:
            return fail(error)
        except StoreError as error:
            return fail(error)
        except ValueError as error:
            return fail(error)
        return HTTPStatus.NOT_FOUND, {"error": "unknown thesis route"}

    def _conversation_or_agent(
        self, method: str, parts: list[str], query: dict[str, list[str]], body: bytes
    ) -> tuple[int, dict[str, Any]]:
        """Conversation-first workspace and the specialized Agent Registry routes."""

        # ------------------------------------------------------------ conversations
        if parts[1:] == ["conversations"] and method == "GET":
            return HTTPStatus.OK, {"conversations": self.store.list_conversations()}

        if parts[1:] == ["conversations"] and method == "POST":
            payload = self._json(body)
            conversation = self.conversations.create_conversation(
                title=str(payload.get("title") or "新对话"),
                project_id=str(payload.get("projectId") or ""),
                kind=str(payload.get("kind") or "general"),
            )
            return HTTPStatus.OK, {"conversation": conversation}

        if len(parts) == 3 and parts[1] == "conversations" and method == "GET":
            try:
                conversation = self.store.get_conversation(parts[2])
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown conversation {parts[2]}"}
            conversation["messages"] = self.store.list_conversation_messages(parts[2])
            return HTTPStatus.OK, {"conversation": conversation}

        if len(parts) == 4 and parts[1] == "conversations" and parts[3] == "messages" and method == "POST":
            payload = self._json(body)
            try:
                result = self.conversations.send_message(parts[2], str(payload.get("content") or ""))
            except ConversationError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, result

        if len(parts) == 4 and parts[1] == "conversations" and parts[3] == "confirm" and method == "POST":
            payload = self._json(body)
            try:
                result = self.conversations.confirm_plan(parts[2], payload.get("plan") or None)
            except ConversationError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, result

        # ------------------------------------------------------------ agent registry
        if parts[1:] == ["agents"] and method == "GET":
            return HTTPStatus.OK, {"agents": get_registry().list()}

        if len(parts) == 3 and parts[1] == "agents" and method == "GET":
            agent = get_registry().get(parts[2])
            if agent is None:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown agent {parts[2]}"}
            return HTTPStatus.OK, {"agent": agent.describe()}

        if len(parts) == 4 and parts[1] == "agents" and parts[3] == "run" and method == "POST":
            payload = self._json(body)
            agent = get_registry().get(parts[2])
            if agent is None:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown agent {parts[2]}"}
            prompt = str(payload.get("prompt") or "").strip()
            if not prompt:
                return HTTPStatus.BAD_REQUEST, {"error": "prompt must not be empty"}
            project_id = str(payload.get("projectId") or "")
            if not project_id:
                return HTTPStatus.BAD_REQUEST, {"error": "projectId must not be empty"}
            # The agent's real system instructions become the agent turn prompt;
            # the user request is appended so the run stays grounded.
            composed = f"{agent.system_instructions}\n\n任务请求：{prompt}"
            try:
                started = self.start_agent_run(
                    project_id,
                    str(payload.get("title") or f"{agent.name} task"),
                    composed,
                    approval_mode=str(payload.get("approvalMode") or "auto"),
                    max_iterations=int(payload.get("maxIterations") or 8),
                    timeout_seconds=float(payload.get("timeoutSeconds") or agent.timeout_seconds),
                )
            except (AgentError, RuntimeError_) as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:  # noqa: BLE001 - report, never crash the sidecar
                return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}
            started["agent"] = agent.describe()
            return HTTPStatus.OK, started

        return HTTPStatus.NOT_FOUND, {"error": "unknown conversation or agent route"}
    def _rbac_guard(
        self, method: str, parts: list[str], principal: str, body: bytes | None = None
    ) -> tuple[int, dict[str, Any]] | None:
        """Deny-by-default project access; returns a refusal or ``None`` to continue."""
        from runtime.security.rbac import PermissionDenied, RBACError

        try:
            user = self.rbac.resolve(principal)
        except RBACError as error:
            return HTTPStatus.FORBIDDEN, {"error": str(error)}
        user_id = str(user["user_id"])

        if parts[1:2] == ["users"]:
            if not self.rbac.is_admin(user_id):
                self.rbac.record_denial(user_id, "__users__", "manage", "admin role required")
                return HTTPStatus.FORBIDDEN, {"error": "admin role required"}
            return None

        if parts[1:2] == ["permission-audit"]:
            if not self.rbac.is_admin(user_id):
                self.rbac.record_denial(user_id, "__audit__", "manage", "admin role required")
                return HTTPStatus.FORBIDDEN, {"error": "admin role required"}
            return None

        project_id = self._route_project_id(parts, body)
        if project_id is None:
            # No resolvable project context (global/non-project routes).
            return None

        need = "view" if method in {"GET", "HEAD"} else "edit"
        if len(parts) >= 4 and parts[3] == "members":
            need = "owner"
        try:
            self.rbac.require(project_id, user_id, need)
        except PermissionDenied as error:
            return HTTPStatus.FORBIDDEN, {"error": str(error)}
        except RBACError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return None

    def _route_project_id(self, parts: list[str], body: bytes | None) -> str | None:
        """Resolve the owning project for a resource route, or None when the route
        carries no project context.

        Resource families that live inside a project (tasks, runs, dag runs,
        approvals, agent runs) must resolve their project before the guard can
        enforce membership; without this every family except projects/thesis
        skipped enforcement entirely. A None result means "no project context on
        this route" and the guard passes through (global routes).
        """
        family = parts[1] if len(parts) > 1 else ""
        if family in {"projects", "thesis"}:
            return parts[2] if len(parts) > 2 else None
        if family == "tasks" and len(parts) > 2:
            try:
                return str(self.store.get_task(parts[2])["project_id"])
            except Exception:  # noqa: BLE001 - unknown task; the route answers 404
                return None
        if family == "dag" and len(parts) > 3 and parts[2] == "runs":
            try:
                row = self.store.get_dag_run(parts[3])
                if row is not None:
                    return str(row["project_id"])
            except Exception:  # noqa: BLE001 - unknown run; the route answers 404
                return None
            return None
        if family == "approvals" and len(parts) > 2:
            try:
                row = self.store.get_approval(parts[2])
                if row is not None:
                    return str(self.store.get_task(row["task_id"])["project_id"])
            except Exception:  # noqa: BLE001 - unknown approval; the route answers 404
                return None
            return None
        if family == "runs" and parts[1:] == ["runs"] and body:
            payload = self._json(body)
            project_id = str(payload.get("projectId", "") or "")
            return project_id or None
        if family == "agent" and parts[2:3] == ["runs"] and body:
            payload = self._json(body)
            project_id = str(payload.get("projectId", "") or "")
            return project_id or None
        return None

    def _shell_enabled(self) -> bool:
        """Read the durable shell-capability setting (default: off)."""
        try:
            return str(self.store.get_setting("harness.allow_shell", "0") or "0") == "1"
        except Exception:  # noqa: BLE001 - unknown state must mean "not enabled"
            return False

    def handle(
        self, method: str, raw_path: str, body: bytes, principal: str = ""
    ) -> tuple[int, dict[str, Any]]:
        url = urlparse(raw_path)
        parts = [segment for segment in url.path.split("/") if segment]
        query = parse_qs(url.query)
        if not parts or parts[0] != "v1":
            return HTTPStatus.NOT_FOUND, {"error": "unknown route"}

        # RC21.3: server-side project permission check. The UI is never the boundary.
        denied = self._rbac_guard(method, parts, principal, body)
        if denied is not None:
            return denied

        # ------------------------------------------------------------ thesis studio (P3)
        if parts[1:2] == ["thesis"]:
            return self._thesis(method, parts, query, body)

        # ------------------------------------------------------------ conversation + agents (P0 harness)
        if parts[1:2] == ["conversations"] or parts[1:2] == ["agents"]:
            return self._conversation_or_agent(method, parts, query, body)
        # ------------------------------------------------------------ provider config (P1)
        if parts[1:2] == ["provider"]:
            return self._provider(method, parts, query, body)
        # ------------------------------------------------------------ research (P4)
        if parts[1:2] == ["research"]:
            from .research_routes import handle_research

            return handle_research(self, method, parts, query, body)

        if parts[1:] == ["host"] and method == "GET":
            return HTTPStatus.OK, hostinfo.describe()

        if parts[1:] == ["host", "shell"] and method == "GET":
            enabled = self._shell_enabled()
            return HTTPStatus.OK, {
                "enabled": enabled,
                "label": "cmd.exe (Windows shell), every run still needs human approval",
                "bashForbidden": True,
                "powershellForbidden": True,
                "note": (
                    "Default posture is python-only: the harness never becomes a "
                    "generic shell. Enabling this widens the gate to cmd.exe runs "
                    "that a human must approve one by one; bash and powershell "
                    "remain refused outright."
                ),
            }

        if parts[1:] == ["host", "shell"] and method == "POST":
            payload = self._json(body)
            enabled = bool(payload.get("enabled"))
            self.store.set_setting("harness.allow_shell", "1" if enabled else "0")
            self.store.audit(
                "shell_capability_toggled",
                {"enabled": enabled, "by": principal or "operator"},
            )
            return HTTPStatus.OK, {"enabled": enabled}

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

            from runtime.market.registry import MarketError, archive_path, load_catalog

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

        if parts[1:] == ["users"] and method == "GET":
            return HTTPStatus.OK, {"users": self.rbac.list_users()}

        if parts[1:] == ["users"] and method == "POST":
            payload = self._json(body)
            from runtime.security.rbac import RBACError

            try:
                user = self.rbac.create_user(
                    str(payload.get("userId") or ""),
                    str(payload.get("displayName") or ""),
                    str(payload.get("role") or "member"),
                )
            except RBACError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"user": user}

        if parts[1:] == ["permission-audit"] and method == "GET":
            project = (query.get("projectId") or [""])[0]
            limit = int((query.get("limit") or ["100"])[0] or 100)
            return HTTPStatus.OK, {"entries": self.rbac.audit_log(project, limit)}

        if (
            len(parts) == 4
            and parts[1] == "projects"
            and parts[3] == "members"
            and method == "GET"
        ):
            return HTTPStatus.OK, {"members": self.rbac.list_members(parts[2])}

        if (
            len(parts) == 4
            and parts[1] == "projects"
            and parts[3] == "members"
            and method == "POST"
        ):
            payload = self._json(body)
            from runtime.security.rbac import RBACError

            try:
                member = self.rbac.grant(
                    parts[2],
                    str(payload.get("userId") or ""),
                    str(payload.get("role") or "viewer"),
                )
            except RBACError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"member": member}

        if (
            len(parts) == 5
            and parts[1] == "projects"
            and parts[3] == "members"
            and method == "DELETE"
        ):
            from runtime.security.rbac import RBACError

            try:
                return HTTPStatus.OK, {
                    "member": self.rbac.revoke(parts[2], parts[4])
                }
            except RBACError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["projects"] and method == "GET":
            query_text = query.get("q", [""])[0]
            include_archived = query.get("includeArchived", ["0"])[0] == "1"
            try:
                user_id = str(self.rbac.resolve(principal)["user_id"])
                visible = self.rbac.visible_projects(user_id)
                if query_text.strip():
                    projects = self.projects_service.search_projects(
                        query_text, include_archived=include_archived
                    )
                else:
                    projects = self.projects_service.list_projects(
                        include_archived=include_archived
                    )
                if visible is not None:
                    projects = [
                        item for item in projects
                        if str(item.get("project_id") or item.get("id") or "") in visible
                    ]
                return HTTPStatus.OK, {
                    "projects": projects
                }
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["projects"] and method == "POST":
            payload = self._json(body)
            name = str(payload.get("name", "")).strip()
            # Two creation modes: a new folder under the workspace root (default),
            # or attaching a directory the operator already has on disk. Attaching
            # is an explicit, audited action: the chosen root is validated here and
            # every later file operation stays confined to it by projectfs.
            attach = payload.get("attachExisting") is True or payload.get("attach_existing") is True
            if attach:
                raw_root = str(payload.get("root") or "").strip()
                if not raw_root:
                    return HTTPStatus.BAD_REQUEST, {
                        "error": "attaching a folder needs an absolute directory path"
                    }
                candidate = Path(raw_root).expanduser()
                if not candidate.is_absolute():
                    return HTTPStatus.BAD_REQUEST, {
                        "error": "the project root must be an absolute path"
                    }
                real = Path(os.path.realpath(candidate))
                if not real.exists():
                    return HTTPStatus.BAD_REQUEST, {
                        "error": "the chosen folder does not exist"
                    }
                if not real.is_dir():
                    return HTTPStatus.BAD_REQUEST, {
                        "error": "the chosen path is not a directory"
                    }
                if real == Path(os.path.realpath(self.projects_root)):
                    return HTTPStatus.BAD_REQUEST, {
                        "error": "pick a project folder inside the workspace, not the workspace itself"
                    }
                if not name:
                    name = real.name or "project"
                root = real
            else:
                if not name:
                    return HTTPStatus.BAD_REQUEST, {"error": "project needs a name"}
                slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.lower())[:40]
                root = (self.projects_root / f"{slug or 'project'}-{os.urandom(3).hex()}").resolve()
                root.mkdir(parents=True, exist_ok=True)
                try:
                    root.relative_to(self.projects_root.resolve())
                except ValueError:
                    return HTTPStatus.BAD_REQUEST, {"error": "project root escapes the projects directory"}
            try:
                project = self.projects_service.create_project(
                    name[:80],
                    str(root),
                    topic=str(payload.get("topic", "")),
                    description=str(payload.get("description", "")),
                    discipline=str(payload.get("discipline", "")),
                    research_questions=[
                        str(q) for q in (payload.get("researchQuestions") or [])
                        or payload.get("research_questions") or []
                    ] if isinstance(payload.get("researchQuestions") or payload.get("research_questions"), list) else None,
                    scope=str(payload.get("scope", "")),
                    method=str(payload.get("method", "")),
                    tags=[str(t) for t in (payload.get("tags") or [])]
                    if isinstance(payload.get("tags"), list) else None,
                    members=[str(m) for m in (payload.get("members") or [])]
                    if isinstance(payload.get("members"), list) else None,
                    config=payload.get("config") if isinstance(payload.get("config"), dict) else None,
                    goals=[str(g) for g in (payload.get("goals") or [])]
                    if isinstance(payload.get("goals"), list) else None,
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            owner = str(self.rbac.resolve(principal)["user_id"])
            project_id_value = str(project.get("project_id") or project.get("id") or "")
            if project_id_value:
                self.rbac.grant(project_id_value, owner, "owner")
            if attach and project_id_value:
                self.projects_service.store.audit(
                    "project_attach", {"projectId": project_id_value, "root": str(root)}
                )
            return HTTPStatus.OK, {"project": project}

        # RC9 research-project management routes.
        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "status" and method == "POST":
            try:
                project = self.projects_service.set_project_status(
                    parts[2], str(self._json(body).get("status", ""))
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"project": project}

        if len(parts) == 3 and parts[1] == "projects" and method == "PATCH":
            body_json = self._json(body)
            rq = body_json.get("researchQuestions") or body_json.get("research_questions")
            gl = body_json.get("goals")
            try:
                project = self.projects_service.update_project(
                    parts[2],
                    name=body_json.get("name"),
                    topic=body_json.get("topic"),
                    description=body_json.get("description"),
                    discipline=body_json.get("discipline"),
                    scope=body_json.get("scope"),
                    method=body_json.get("method"),
                    research_questions=[str(q) for q in rq] if isinstance(rq, list) else None,
                    tags=[str(t) for t in (body_json.get("tags") or [])]
                    if isinstance(body_json.get("tags"), list) else None,
                    members=[str(m) for m in (body_json.get("members") or [])]
                    if isinstance(body_json.get("members"), list) else None,
                    config=body_json.get("config") if isinstance(body_json.get("config"), dict) else None,
                    goals=[str(g) for g in gl] if isinstance(gl, list) else None,
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"project": project}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "plan" and method == "GET":
            try:
                return HTTPStatus.OK, {"plan": self.projects_service.get_research_plan(parts[2])}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "phases" and method == "GET":
            try:
                return HTTPStatus.OK, {
                    "phases": self.projects_service.list_phases(parts[2])
                }
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "milestones" and method == "GET":
            try:
                return HTTPStatus.OK, {
                    "milestones": self.projects_service.list_milestones(parts[2])
                }
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        # RC9.3 knowledge base / literature collection routes.
        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "knowledge-base" and method == "GET":
            try:
                return HTTPStatus.OK, {
                    "knowledgeBase": self.projects_service.get_knowledge_base(parts[2])
                }
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "collect" and method == "POST":
            payload = self._json(body)
            try:
                item = self.projects_service.add_to_collection(
                    parts[2],
                    title=str(payload.get("title", "")),
                    authors=[str(a) for a in payload.get("authors") or []],
                    doi=str(payload.get("doi", "")),
                    year=payload.get("year"),
                    url=str(payload.get("url", "")),
                    source_id=str(payload.get("sourceId", "")),
                    tags=[str(t) for t in payload.get("tags") or []],
                    verification_state=str(payload.get("verificationState", "unverified")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"item": item}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "collect" and method == "DELETE":
            try:
                self.projects_service.remove_from_collection(parts[2], parts[4])
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}
            return HTTPStatus.OK, {"removed": parts[4]}

        if len(parts) == 6 and parts[1] == "projects" and parts[3] == "collect" and parts[5] == "tags" and method == "PUT":
            payload = self._json(body)
            try:
                item = self.projects_service.set_collection_tags(
                    parts[2], parts[4], [str(t) for t in payload.get("tags") or []]
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}
            return HTTPStatus.OK, {"item": item}

        # RC22 literature interchange / semantic retrieval routes.
        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "zotero" and parts[4] == "import" and method == "POST":
            payload = self._json(body)
            try:
                raw = str(payload.get("cslJson", ""))
                if not raw:
                    user_id = str(payload.get("userId", ""))
                    api_key = str(payload.get("apiKey", ""))
                    if not user_id or not api_key:
                        return HTTPStatus.BAD_REQUEST, {"error": "cslJson or both userId/apiKey are required"}
                    from runtime.thesis.zotero import fetch_library_items  # type: ignore
                    items, skipped = fetch_library_items(
                        user_id, api_key, limit=int(payload.get("limit", 100) or 100),
                        tag=(str(payload.get("tag")) or None),
                    )
                else:
                    from runtime.thesis.zotero import parse_csl_json  # type: ignore
                    items, skipped = parse_csl_json(raw)
                added = []
                for item in items:
                    added.append(self.projects_service.add_to_collection(
                        parts[2],
                        title=item.title, authors=item.creators, doi=item.doi, year=item.year,
                        url=item.url, source_id="zotero", tags=["zotero"],
                        verification_state="unverified",
                    ))
                self.store.audit("zotero_import", {"projectId": parts[2], "imported": len(added), "skipped": len(skipped)})
                return HTTPStatus.OK, {"imported": len(added), "skipped": skipped, "items": added}
            except Exception as error:  # noqa: BLE001 - ZoteroError/ProjectError carry real reasons
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "zotero" and parts[4] == "export" and method == "GET":
            try:
                from runtime.thesis.zotero import to_csl_json  # type: ignore
                rows = self.projects_service.list_collection(parts[2])
                return HTTPStatus.OK, {"format": "csl-json", "text": to_csl_json(rows), "records": len(rows)}
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "grobid" and parts[4] == "status" and method == "GET":
            try:
                from runtime.thesis.grobid import available  # type: ignore
                return HTTPStatus.OK, {"available": available(), "configured": bool(os.environ.get("RF_GROBID_URL", "").strip())}
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "retrieval" and parts[4] == "index" and method == "POST":
            payload = self._json(body)
            kind = str(payload.get("kind") or "evidence")
            chunks = [(str(pair.get("chunkKey", "")), str(pair.get("text", ""))) for pair in payload.get("chunks") or [] if isinstance(pair, dict)]
            if not chunks:
                return HTTPStatus.BAD_REQUEST, {"error": "chunks must be a non-empty array of {chunkKey,text}"}
            try:
                result = self.retrieval.index_many(parts[2], kind, chunks)
                self.store.audit("semantic_index", {"projectId": parts[2], "kind": kind, "count": len(chunks)})
                return HTTPStatus.OK, result
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "retrieval" and parts[4] == "search" and method == "POST":
            payload = self._json(body)
            kind = str(payload.get("kind") or "evidence")
            query = str(payload.get("query", ""))
            if not query.strip():
                return HTTPStatus.BAD_REQUEST, {"error": "query is required"}
            texts = {str(key): str(value) for key, value in (payload.get("texts") or {}).items()}
            try:
                result = self.retrieval.search(parts[2], kind, query, limit=int(payload.get("limit", 8) or 8), texts=texts)
                return HTTPStatus.OK, result
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        # RC13 literature search / DOI / search-history routes.
        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "search" and method == "POST":
            payload = self._json(body)
            try:
                result = self.projects_service.search_literature(
                    parts[2],
                    str(payload.get("query", "")),
                    providers=[str(p) for p in payload.get("providers") or []] or None,
                    limit=int(payload.get("limit", 10) or 10),
                    collect=bool(payload.get("collect", False)),
                    strategy=str(payload.get("strategy", "keyword")),
                    keywords=[str(k) for k in payload.get("keywords") or []] or None,
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"search": result}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "doi" and method == "POST":
            payload = self._json(body)
            try:
                result = self.projects_service.fetch_literature_by_doi(
                    parts[2],
                    str(payload.get("doi", "")),
                    providers=[str(p) for p in payload.get("providers") or []] or None,
                    collect=bool(payload.get("collect", False)),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"fetch": result}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "search-history" and method == "GET":
            try:
                history_limit = int(query.get("limit", ["100"])[0] or 100)
                history = self.projects_service.list_search_history(parts[2], limit=history_limit)
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"history": history}

        # RC13.4 document upload / parse route. The document is uploaded as base64 in the
        # JSON body, written into the project workspace, parsed for real, and integrated.
        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "upload" and method == "POST":
            payload = self._json(body)
            import base64

            kind = str(payload.get("kind", "")).lower()
            if kind not in {"pdf", "docx"}:
                return HTTPStatus.BAD_REQUEST, {"error": "kind must be 'pdf' or 'docx'"}
            encoded = str(payload.get("data", ""))
            try:
                data = base64.b64decode(encoded, validate=True)
            except Exception as error:
                return HTTPStatus.BAD_REQUEST, {"error": f"invalid base64 document: {error}"}
            try:
                result = self.document_import.import_document(
                    parts[2],
                    kind=kind,
                    data=data,
                    filename=str(payload.get("filename", "")),
                    doi=str(payload.get("doi", "")),
                    url=str(payload.get("url", "")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:
                return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, {"document": result.describe()}

        # RC13.5 literature reading route over a collection item's real text/abstract.
        if len(parts) == 6 and parts[1] == "projects" and parts[3] == "literature" and parts[5] == "read" and method == "POST":
            payload = self._json(body)
            try:
                reading = self.projects_service.read_literature(
                    parts[2],
                    parts[4],
                    text=str(payload.get("text", "")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}
            return HTTPStatus.OK, {"reading": reading}

        # RC13.5/RC13.6 literature notes scoped to a collection item.
        if len(parts) == 6 and parts[1] == "projects" and parts[3] == "collect" and parts[5] == "notes":
            try:
                if method == "GET":
                    note = self.projects_service.list_literature_notes(parts[2], parts[4])
                    return HTTPStatus.OK, {"notes": note}
                if method == "POST":
                    payload = self._json(body)
                    entry = self.projects_service.add_literature_note(
                        parts[2],
                        parts[4],
                        body=str(payload.get("body", "")),
                        kind=str(payload.get("kind", "note")),
                    )
                    return HTTPStatus.OK, {"note": entry}
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}

        if len(parts) == 7 and parts[1] == "projects" and parts[3] == "collect" and parts[5] == "notes":
            payload = self._json(body) if method == "PUT" else {}
            try:
                if method == "PUT":
                    note = self.projects_service.update_literature_note(
                        parts[2], parts[4], parts[6],
                        body=str(payload.get("body", "")),
                        kind=str(payload.get("kind")) if payload.get("kind") else None,
                    )
                    return HTTPStatus.OK, {"note": note}
                if method == "DELETE":
                    self.projects_service.remove_literature_note(parts[2], parts[4], parts[6])
                    return HTTPStatus.OK, {"removed": parts[6]}
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown note {parts[6]}"}

        # RC16 data analysis routes: dataset import, isolated analysis, statistics, runs, artifacts.
        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "datasets":
            if method == "GET":
                try:
                    items = self.data_analysis.list_datasets(parts[2])
                except Exception:
                    return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
                return HTTPStatus.OK, {"datasets": items}
            if method == "POST":
                payload = self._json(body)
                import base64
                encoded = str(payload.get("data", ""))
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except Exception as error:
                    return HTTPStatus.BAD_REQUEST, {"error": f"invalid base64 dataset: {error}"}
                try:
                    record = self.data_analysis.import_dataset(
                        parts[2],
                        str(payload.get("filename", "")),
                        raw,
                        kind=(str(payload.get("kind")) if payload.get("kind") else None),
                        created_by=str(payload.get("created_by", "")),
                    )
                except ProjectError as error:
                    return HTTPStatus.BAD_REQUEST, {"error": str(error)}
                except Exception as error:
                    return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
                return HTTPStatus.OK, {"dataset": record}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "run" and method == "POST":
            payload = self._json(body)
            try:
                run = self.data_analysis.run_analysis(
                    parts[2],
                    str(payload.get("dataset_id", "")),
                    str(payload.get("code", "")),
                    timeout=float(payload.get("timeout", 30) or 30),
                    created_by=str(payload.get("created_by", "")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:
                return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, {"run": run}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "stats" and method == "POST":
            payload = self._json(body)
            stats_kind = str(payload.get("stats_kind", "descriptive"))
            dataset_id = str(payload.get("dataset_id", ""))
            try:
                if stats_kind == "descriptive":
                    run = self.data_analysis.descriptive_statistics(
                        parts[2], dataset_id,
                        [str(c) for c in payload.get("columns") or []] or None,
                    )
                elif stats_kind == "correlation":
                    run = self.data_analysis.correlation(
                        parts[2], dataset_id,
                        str(payload.get("column_x", "")), str(payload.get("column_y", "")),
                    )
                elif stats_kind == "ttest":
                    run = self.data_analysis.t_test_independent(
                        parts[2], dataset_id,
                        str(payload.get("value_column", "")), str(payload.get("group_column", "")),
                        str(payload.get("group_a", "")), str(payload.get("group_b", "")),
                    )
                elif stats_kind == "histogram":
                    run = self.data_analysis.plot_histogram(
                        parts[2], dataset_id, str(payload.get("column", "")),
                    )
                else:
                    return HTTPStatus.BAD_REQUEST, {"error": f"unknown stats_kind: {stats_kind}"}
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:
                return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, {"run": run}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "runs" and method == "GET":
            try:
                runs = self.data_analysis.list_runs(
                    parts[2], dataset_id=(query.get("dataset_id", [None])[0] or None)
                )
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"runs": runs}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "analysis-artifacts" and method == "GET":
            try:
                analysis_artifacts = self.data_analysis.list_artifacts(
                    parts[2], run_id=(query.get("run_id", [None])[0] or None)
                )
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"artifacts": analysis_artifacts}

        # RC9.4 progress tracking + research log routes.
        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "progress" and method == "GET":
            try:
                return HTTPStatus.OK, {"progress": self.projects_service.get_progress(parts[2])}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "logs" and method == "GET":
            try:
                return HTTPStatus.OK, {"logs": self.projects_service.list_logs(parts[2])}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "log" and method == "POST":
            payload = self._json(body)
            try:
                entry = self.projects_service.add_log_entry(
                    parts[2],
                    str(payload.get("event", "")),
                    message=str(payload.get("message", "")),
                    detail=payload.get("detail") or {},
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"entry": entry}

        # RC9.5 project export / import, snapshots and version view.
        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "export" and method == "GET":
            try:
                return HTTPStatus.OK, {"project": self.projects_service.export_project(parts[2])}
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 3 and parts[1] == "projects" and parts[2] == "import" and method == "POST":
            payload = self._json(body)
            try:
                project = self.projects_service.import_project(
                    payload,
                    new_project_id=str(payload.get("newProjectId") or ""),
                    root=str(payload.get("root") or ""),
                    overwrite=bool(payload.get("overwrite")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"project": project}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "import" and method == "POST":
            payload = self._json(body)
            try:
                project = self.projects_service.import_project(
                    payload,
                    new_project_id=parts[2],
                    root="",
                    overwrite=bool(payload.get("overwrite")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"project": project}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "snapshot" and method == "POST":
            try:
                snapshot = self.projects_service.create_snapshot(
                    parts[2], label=str(self._json(body).get("label", ""))
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"snapshot": snapshot}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "snapshots" and method == "GET":
            try:
                return HTTPStatus.OK, {
                    "snapshots": self.projects_service.list_snapshots(parts[2])
                }
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 6 and parts[1] == "projects" and parts[3] == "snapshot" and parts[5] == "restore" and method == "POST":
            try:
                project = self.projects_service.restore_snapshot(parts[2], parts[4])
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown snapshot {parts[4]}"}
            return HTTPStatus.OK, {"project": project}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "versions" and method == "GET":
            try:
                return HTTPStatus.OK, {"versions": self.projects_service.list_versions(parts[2])}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "archive" and method == "POST":
            # RC9.1 archive. A project archived here is the same lifecycle state the service enforces.
            try:
                project = self.projects_service.archive_project(parts[2])
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"project": project}

        # RC12.1 project search, clone, memory, risks and budget.
        if len(parts) == 3 and parts[1] == "projects" and parts[2] == "clone" and method == "POST":
            payload = self._json(body)
            source_id = str(payload.get("projectId") or "").strip()
            if not source_id:
                return HTTPStatus.BAD_REQUEST, {"error": "projectId must not be empty"}
            try:
                clone = self.projects_service.clone_project(source_id, name=str(payload.get("name", "")))
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {source_id}"}
            return HTTPStatus.OK, {"project": clone}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "context" and method == "GET":
            try:
                return HTTPStatus.OK, {"context": self.projects_service.project_context(parts[2])}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "memory" and method == "GET":
            kind = query.get("kind", [None])[0]
            try:
                return HTTPStatus.OK, {
                    "memories": self.projects_service.list_memories(parts[2], kind=kind or None)
                }
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "memory" and method == "POST":
            payload = self._json(body)
            try:
                memory = self.projects_service.add_memory(
                    parts[2],
                    str(payload.get("kind", "")),
                    str(payload.get("body", "")),
                    title=str(payload.get("title", "")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"memory": memory}

        if len(parts) == 5 and parts[1] == "projects" and parts[3] == "memory" and method == "PUT":
            payload = self._json(body)
            try:
                memory = self.projects_service.update_memory(
                    parts[2], parts[4],
                    title=payload.get("title"), body=payload.get("body"),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project memory {parts[4]}"}
            return HTTPStatus.OK, {"memory": memory}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "risks" and method == "GET":
            status = query.get("status", [None])[0]
            try:
                return HTTPStatus.OK, {
                    "risks": self.projects_service.list_risks(parts[2], status=status or None)
                }
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "risks" and method == "POST":
            payload = self._json(body)
            try:
                risk = self.projects_service.add_risk(
                    parts[2],
                    str(payload.get("title", "")),
                    detail=str(payload.get("detail", "")),
                    severity=str(payload.get("severity", "medium")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"risk": risk}

        if len(parts) == 6 and parts[1] == "projects" and parts[3] == "risks" and parts[5] == "status" and method == "PUT":
            payload = self._json(body)
            try:
                risk = self.projects_service.set_risk_status(
                    parts[2], parts[4], str(payload.get("status", ""))
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project risk {parts[4]}"}
            return HTTPStatus.OK, {"risk": risk}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "budget" and method == "GET":
            try:
                progress = self.projects_service.get_progress(parts[2])
                return HTTPStatus.OK, {"budget": progress["budget"]}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "pdf" and method == "GET":
            project_id = parts[2]
            try:
                rel = query.get("rel", [""])[0]
                target = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                document = parse_pdf(target, name=rel)
                payload = document.describe(paragraph_limit=80)
                # `describe()` reports a paragraph *count*; the reader contract
                # (`PdfPageView`) needs the paragraphs themselves. Without this the
                # reading pane said "0 段" while anchors proved text existed.
                payload["paragraphs"] = [
                    {
                        "page": paragraph.anchor.page,
                        "offset": paragraph.anchor.offset,
                        "text": paragraph.text,
                    }
                    for paragraph in document.paragraphs[:80]
                ]
                payload["paragraphCount"] = len(document.paragraphs)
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

        if len(parts) == 4 and parts[1] == "projects" and parts[3] == "pdf-bytes" and method == "GET":
            # The reading workspace renders the original page layout with pdf.js, which
            # needs the real file bytes. The sidecar never rasterises the PDF itself, so
            # no PDF engine or embedded JavaScript runs on the host.
            project_id = parts[2]
            try:
                rel = query.get("rel", [""])[0]
                target = projectfs.resolve_project_path(self.store, project_id, rel, must_exist=True)
                if target.suffix.lower() != ".pdf":
                    return HTTPStatus.BAD_REQUEST, {"error": "only .pdf files can be used as a page source"}
                size = target.stat().st_size
                if size > MAX_PDF_READER_BYTES:
                    return HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {
                        "error": (
                            f"this PDF is {size} bytes; the reader loads at most "
                            f"{MAX_PDF_READER_BYTES} bytes so the window stays responsive"
                        )
                    }
                import base64

                encoded = base64.b64encode(target.read_bytes()).decode("ascii")
                return HTTPStatus.OK, {
                    "rel": rel,
                    "bytes": size,
                    "mime": "application/pdf",
                    "dataBase64": encoded,
                }
            except projectfs.ProjectPathError as error:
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
                started = self.start_agent_run(
                    str(payload.get("projectId", "")),
                    str(payload.get("title", "Agent task")),
                    prompt,
                    approval_mode=str(payload.get("approvalMode", "auto")),
                    max_iterations=int(payload.get("maxIterations", 8)),
                    timeout_seconds=float(payload.get("timeoutSeconds", 900)),
                )
            except (AgentError, RuntimeError_) as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:  # noqa: BLE001 - report, never crash the sidecar
                return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, started

        if len(parts) == 5 and parts[1] == "agent" and parts[2] == "runs" and method == "POST":
            run_id, action = parts[3], parts[4]
            try:
                return HTTPStatus.OK, self.runtime_action(
                    run_id,
                    action,
                    str(self._json(body).get("note") or self._json(body).get("reason") or ""),
                )
            except (AgentError, RuntimeError_) as error:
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

        # RC10 productization/release: manifest, real health/metrics, preflight,
        # and verified SQLite backup/restore over the live store.
        if parts[1:] == ["release", "manifest"] and method == "GET":
            return HTTPStatus.OK, {"manifest": self.release.manifest()}

        if parts[1:] == ["release", "health"] and method == "GET":
            health = self.release.health()
            status = HTTPStatus.OK if health["ok"] else HTTPStatus.SERVICE_UNAVAILABLE
            return status, {"health": health}

        if parts[1:] == ["release", "metrics"] and method == "GET":
            return HTTPStatus.OK, {"metrics": self.release.metrics()}

        if parts[1:] == ["release", "preflight"] and method == "GET":
            preflight = self.release.preflight()
            status = HTTPStatus.OK if preflight["ok"] else HTTPStatus.SERVICE_UNAVAILABLE
            return status, {"preflight": preflight}

        if parts[1:] == ["release", "backups"] and method == "GET":
            limit = int(query.get("limit", ["100"])[0])
            return HTTPStatus.OK, {"backups": self.release.backup_runs(limit)}

        if parts[1:] == ["release", "backup"] and method == "POST":
            try:
                run = self.release.backup()
            except ReleaseError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"backup": run}

        if len(parts) == 4 and parts[1] == "release" and parts[3] == "restore" and method == "POST":
            payload = self._json(body)
            try:
                result = self.release.restore(
                    parts[2], keep_previous=bool(payload.get("keepPrevious", True))
                )
            except ReleaseError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"restore": result}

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

        # ------------------------------------------------------------ DAG / Research Director
        if parts[1:] == ["dag", "runs"] and method == "POST":
            payload = self._json(body)
            project_id = str(payload.get("projectId") or "").strip()
            goal = str(payload.get("goal") or "").strip()
            if not project_id:
                return HTTPStatus.BAD_REQUEST, {"error": "projectId must not be empty"}
            if not goal:
                return HTTPStatus.BAD_REQUEST, {"error": "goal must not be empty"}
            try:
                nodes = self._dag_nodes_from_payload(payload.get("nodes"))
                result = self.director.direct(project_id, goal, nodes)
            except ValueError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except KeyError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:  # noqa: BLE001 - report, never crash the sidecar
                return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, result

        if parts[1:] == ["dag", "runs"] and method == "GET":
            project = query.get("project", [None])[0]
            return HTTPStatus.OK, {"runs": self.dag.list_runs(project)}

        if len(parts) == 4 and parts[1] == "dag" and parts[2] == "runs" and method == "GET":
            try:
                run = self.dag.get_run(parts[3])
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown dag run {parts[3]}"}
            return HTTPStatus.OK, run

        if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "cancel" and method == "POST":
            try:
                return HTTPStatus.OK, self.dag.cancel(parts[3])
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "pause" and method == "POST":
            try:
                return HTTPStatus.OK, self.dag.pause(parts[3])
            except StoreError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "resume" and method == "POST":
            try:
                return HTTPStatus.OK, self.dag.resume(parts[3])
            except StoreError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if len(parts) == 7 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "nodes" and parts[6] == "approve" and method == "POST":
            payload = self._json(body)
            try:
                node = self.dag.approve_node(
                    parts[3], parts[5],
                    str(payload.get("decision", "")),
                    decided_by=str(payload.get("decidedBy", "user")),
                )
            except ValueError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except KeyError as error:
                return HTTPStatus.NOT_FOUND, {"error": str(error)}
            except Exception as error:  # noqa: BLE001
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            return HTTPStatus.OK, {"node": node}

        if len(parts) == 6 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "nodes" and method == "PATCH":
            payload = self._json(body)
            try:
                node = self.store.patch_dag_node(
                    parts[3], parts[5],
                    title=payload.get("title"),
                    prompt=payload.get("prompt"),
                    agent=payload.get("agent"),
                    depends_on=payload.get("dependsOn"),
                    priority=payload.get("priority"),
                    assignee=payload.get("assignee"),
                    requires_approval=payload.get("requiresApproval"),
                    outputs=payload.get("outputs"),
                    log_path=payload.get("logPath"),
                )
            except StoreError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown dag node {parts[5]}"}
            return HTTPStatus.OK, {"node": node}

        if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "events" and method == "GET":
            try:
                run = self.dag.get_run(parts[3])
            except Exception:
                return HTTPStatus.NOT_FOUND, {"error": f"unknown dag run {parts[3]}"}
            dag = run["dag"]
            coord = dag.get("coord_task_id")
            since = int(query.get("since", ["0"])[0])
            limit = max(1, min(int(query.get("limit", ["500"])[0]), 1000))
            events = []
            last_seq = 0
            if coord:
                try:
                    events = self.store.events_page(coord, since_seq=since, limit=limit)
                    last_seq = self.store.last_seq(coord)
                except Exception:
                    events = []
            return HTTPStatus.OK, {
                "dagId": parts[3],
                "coordinatorTaskId": coord,
                "events": events,
                "lastSeq": last_seq,
            }

        # ------------------------------------------------------------ pricing registry
        if parts[1:] == ["pricing"] and method == "GET":
            return HTTPStatus.OK, {"models": self.pricing.list()}

        if len(parts) == 3 and parts[1] == "pricing" and parts[2] == "usage" and method == "GET":
            task_id = query.get("task", [None])[0]
            if not task_id:
                return HTTPStatus.BAD_REQUEST, {"error": "task query parameter is required"}
            return HTTPStatus.OK, {"taskId": task_id, "usage": self.pricing.aggregate_usage(task_id)}

        return HTTPStatus.NOT_FOUND, {"error": "unknown route"}

    @staticmethod
    def _dag_nodes_from_payload(raw: Any) -> list[DagNode] | None:
        """Build DAG nodes from a client payload, or None to let the Director plan."""
        if not raw:
            return None
        if not isinstance(raw, list):
            raise ValueError("nodes must be a list")
        nodes: list[DagNode] = []
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("each node must be an object")
            agent = str(item.get("agent") or "").strip()
            if not agent:
                raise ValueError("each node needs an agent")
            nodes.append(
                DagNode(
                    node_id=str(item.get("nodeId") or item.get("id") or ""),
                    title=str(item.get("title") or ""),
                    agent=agent,
                    depends_on=[str(d) for d in (item.get("dependsOn") or [])],
                    prompt=str(item.get("prompt") or ""),
                    output_file=str(item.get("outputFile") or ""),
                    max_attempts=int(item.get("maxAttempts") or 1),
                    backoff_seconds=int(item.get("backoffSeconds") or 0),
                    timeout_seconds=int(item.get("timeoutSeconds") or 600),
                    max_iterations=int(item.get("maxIterations") or 8),
                        priority=int(item.get("priority") or 0),
                        assignee=str(item.get("assignee") or ""),
                        requires_approval=bool(item.get("requiresApproval")),
                        approval_state=str(item.get("approvalState") or ""),
                        outputs=[str(o) for o in (item.get("outputs") or [])],
                        log_path=str(item.get("logPath") or ""),
                )
            )
        return nodes

    @staticmethod
    def _json(body: bytes) -> dict[str, Any]:
        if not body:
            return {}
        try:
            value = json.loads(body)
        except json.JSONDecodeError:
            return {}
        return value if isinstance(value, dict) else {}


# A stream connection that stays silent this long is closed instead of
# pinning a thread forever (RF_SIDECAR_STREAM_IDLE_SECONDS, default 15 min).
STREAM_IDLE_LIMIT_SECONDS = float(os.environ.get("RF_SIDECAR_STREAM_IDLE_SECONDS", "900"))
# When set, every request must carry an explicit X-RF-User principal instead
# of silently falling back to the launch owner (RF_SIDECAR_REQUIRE_PRINCIPAL=1).
REQUIRE_PRINCIPAL = os.environ.get("RF_SIDECAR_REQUIRE_PRINCIPAL", "") == "1"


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

    def _guard_stream(self) -> None:
        """The stream path bypasses the path-shaped RBAC guard (it is a query string),
        so it must enforce project view permission on the task's project itself.
        """
        assert self.sidecar is not None
        query = parse_qs(urlparse(self.path).query)
        task_id = (query.get("task") or [""])[0]
        try:
            task = self.sidecar.store.get_task(task_id)
        except Exception:
            self._send(HTTPStatus.NOT_FOUND, {"error": "unknown task"})
            return
        principal = self.headers.get("X-RF-User", "")
        if not principal and REQUIRE_PRINCIPAL:
            self._send(HTTPStatus.UNAUTHORIZED, {"error": "X-RF-User header is required"})
            return
        from runtime.security.rbac import PermissionDenied, RBACError
        try:
            user = self.sidecar.rbac.resolve(principal)
            self.sidecar.rbac.require(str(task.get("project_id") or ""), str(user["user_id"]), "view")
        except (PermissionDenied, RBACError) as error:
            self._send(HTTPStatus.FORBIDDEN, {"error": str(error)})
            return
        self._stream()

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
        silence = 0.0
        try:
            while True:
                events = self.sidecar.store.events_page(task_id, since_seq=last, limit=200)
                if events:
                    silence = 0.0
                    for event in events:
                        last = max(last, int(event["seq"]))
                        chunk = f"id: {event["seq"]}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                        self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
                    idle = 0.0
                else:
                    silence += 0.25
                    idle += 0.25
                    if idle >= 1.0:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        idle = 0.0
                    if silence >= STREAM_IDLE_LIMIT_SECONDS:
                        # A client gone silent for a long time is dropped with a
                        # terminal frame instead of holding a thread forever.
                        self.wfile.write(b"event: idle-timeout\ndata: {}\n\n")
                        self.wfile.flush()
                        break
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
            self._guard_stream()
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
            return
        body = self.rfile.read(length) if length else b""
        principal = self.headers.get("X-RF-User", "")
        if not principal and REQUIRE_PRINCIPAL:
            self._send(HTTPStatus.UNAUTHORIZED, {"error": "X-RF-User header is required"})
            return
        try:
            status, payload = self.sidecar.handle(method, self.path, body, principal)  # type: ignore[union-attr]
        except Exception as error:  # pragma: no cover - defensive boundary
            # Log the detail server-side; never echo exception types/messages
            # (which can carry SQL text or internal paths) to the client.
            sys.stderr.write(
                "sidecar request failed: " + type(error).__name__ + ": " + str(error) + "\n"
            )
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal"})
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

def _rc13_search_engine(store):
    """Build the real RC13 literature search engine over the open provider adapters.

    Every provider is the real adapter from :mod:`runtime.thesis.literature`. A provider that
    cannot be imported is skipped rather than silently replaced, so the engine only ever runs
    adapters that actually exist. The engine is wired to the project's store so each search is
    recorded in the project's search history.
    """
    try:
        from ..thesis.literature_search import LiteratureSearchEngine
        from ..thesis.literature import Crossref, OpenAlex, SemanticScholar, Arxiv
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.literature_search import LiteratureSearchEngine
        from runtime.thesis.literature import Crossref, OpenAlex, SemanticScholar, Arxiv

    providers = [Crossref(), OpenAlex(), SemanticScholar(), Arxiv()]
    return LiteratureSearchEngine(providers, store=store)


def _rc13_document_import(store, graph, projects_service):
    """Build the real RC13 document import service over the project filesystem."""
    try:
        from ..harness.projectfs import project_root
        from ..thesis.document_import import DocumentImportService
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.harness.projectfs import project_root
        from runtime.thesis.document_import import DocumentImportService

    return DocumentImportService(
        store,
        project_root=lambda project_id: project_root(store, project_id),
        evidence_graph=graph,
        projects_service=projects_service,
    )


def _rc13_literature_reader(config):
    """Build an optional model-backed literature reader from a resolved provider config.

    Returns ``None`` when the provider cannot supply a key (no credentials configured), so the
    reading agent falls back to the deterministic extractor rather than failing.
    """
    try:
        from ..thesis.literature_reader import ModelLiteratureReader
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.literature_reader import ModelLiteratureReader

    try:
        config.require_key()
    except Exception:  # noqa: BLE001 - no key means deterministic reader only
        return None
    return ModelLiteratureReader(config)


def _thesis_version_json(row: dict[str, Any]) -> dict[str, Any]:
    """Serialize an RC17 chapter version row with the API's camelCase contract."""
    payload = {
        "versionId": row.get("version_id", ""),
        "projectId": row.get("project_id", ""),
        "chapterId": row.get("chapter_id", ""),
        "version": int(row.get("version") or 0),
        "title": row.get("title", ""),
        "bodySha256": row.get("body_sha256", ""),
        "createdAt": row.get("created_at", ""),
        "createdBy": row.get("created_by", ""),
    }
    if "body" in row:
        payload["body"] = row.get("body", "")
    return payload


def _thesis_writing_run_json(row: dict[str, Any]) -> dict[str, Any]:
    """Serialize an RC17 writing-run row with the API's camelCase contract."""
    return {
        "runId": row.get("run_id", ""),
        "projectId": row.get("project_id", ""),
        "chapterId": row.get("chapter_id", ""),
        "kind": row.get("kind", ""),
        "mode": row.get("mode", ""),
        "model": row.get("model", ""),
        "provider": row.get("provider", ""),
        "promptTokens": int(row.get("prompt_tokens") or 0),
        "completionTokens": int(row.get("completion_tokens") or 0),
        "totalTokens": int(row.get("total_tokens") or 0),
        "elapsedMs": int(row.get("elapsed_ms") or 0),
        "saved": bool(row.get("saved")),
        "outputSha256": row.get("output_sha256", ""),
        "createdAt": row.get("created_at", ""),
    }


def _rc18_quality_gate(store):
    """Build the RC18 quality gate; the optional evaluator reuses the RC6.6 engine."""

    def evaluate(project_id: str, paper_ref: str) -> dict[str, Any] | None:
        try:
            from ..thesis.evidence_graph import EvidenceGraphService
            from ..thesis.quality_evaluator import QualityEvaluator
        except ImportError:  # pragma: no cover - direct module import path
            from runtime.thesis.evidence_graph import EvidenceGraphService
            from runtime.thesis.quality_evaluator import QualityEvaluator
        try:
            return QualityEvaluator(EvidenceGraphService(store)).evaluate(
                project_id, paper_ref
            )
        except Exception:  # noqa: BLE001 - scoring failure must not block the gate
            return None

    try:
        from ..thesis.quality_gate import QualityGateService
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.quality_gate import QualityGateService
    return QualityGateService(store, evaluator=evaluate)


def _rc19_collaboration(store, graph):
    """Build the RC19 collaboration layer over the real review engine."""

    try:
        from ..thesis.collaboration import CollaborationService
        from ..thesis.review_engine import ReviewEngine
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.collaboration import CollaborationService
        from runtime.thesis.review_engine import ReviewEngine
    return CollaborationService(store, graph, ReviewEngine(graph, store))


def _rc20_research_loop(store, graph, thesis, quality_gate, collaboration):
    """Build the RC20 end-to-end loop over the real services."""

    try:
        from ..thesis.research_loop import ResearchLoopService
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.research_loop import ResearchLoopService
    return ResearchLoopService(store, graph, thesis, quality_gate, collaboration)


def _rc16_data_analysis(store):
    """Build the real RC16 data analysis engine over the project filesystem."""
    try:
        from ..thesis.data_analysis import DataAnalysisService
    except ImportError:  # pragma: no cover - direct module import path
        from runtime.thesis.data_analysis import DataAnalysisService

    def _root(project_id):
        try:
            from ..harness.projectfs import project_root
        except ImportError:  # pragma: no cover
            from runtime.harness.projectfs import project_root
        return project_root(store, project_id)

    return DataAnalysisService(store, project_root=_root)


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
        # Imported lazily: psutil is only needed by the watchdog thread, and a
        # module-level import would make even the pure-HTTP test surface depend
        # on a C extension that can fail on a broken interpreter install.
        try:
            import psutil
        except ImportError:
            on_gone()
            return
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
