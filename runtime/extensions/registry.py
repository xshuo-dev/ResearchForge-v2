"""The skills registry: reviewed built-ins, a persisted state machine, and script gates.

Three separate facts live here, exactly as the extension model demands:

* **installed** - bytes are on disk and the receipt matches the pinned SHA-256;
* **enabled** - the agent may read this skill's instructions;
* **approved to run a script** - a human granted *one* script path.

Reading instructions never implies running a script, and running a script never implies
enabling the skill for every future task.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .installer import InstallError, SkillInstaller
from .model import Extension, ExtensionError, Kind, State
from .skills import SKILL_FILE, SkillError, SkillIndex

REPO = Path(__file__).resolve().parents[2]
BUILTIN_ROOT = REPO / "runtime" / "skills" / "builtin"
BUILTIN_MANIFEST = BUILTIN_ROOT / "manifest.json"
DIST_ROOT = REPO / "runtime" / "skills" / "dist"

SCRIPT_APPROVAL_KIND = "skill_script"
MAX_SCRIPT_SECONDS = 60


class RegistryError(RuntimeError):
    """A registry request that cannot be honoured; the message names the reason."""


@dataclass
class ExtensionRegistry:
    store: Any
    installer: SkillInstaller
    builtin_root: Path = BUILTIN_ROOT
    _index: SkillIndex | None = field(default=None, repr=False)

    # ------------------------------------------------------------- built-ins

    def builtins(self) -> list[dict[str, Any]]:
        if not BUILTIN_MANIFEST.is_file():
            return []
        try:
            manifest = json.loads(BUILTIN_MANIFEST.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise RegistryError(f"built-in manifest is unreadable: {error}") from error
        packages = []
        for item in manifest.get("packages", []):
            record = self.store.get_extension(f"skill.{item['name']}")
            packages.append(
                {
                    "name": item["name"],
                    "version": item["version"],
                    "sha256": item["sha256"],
                    "bytes": item.get("bytes", 0),
                    "files": item.get("files", []),
                    "installed": bool(record),
                    "state": (record or {}).get("state", "not-installed"),
                }
            )
        return packages

    def install_builtin(self, name: str, *, force: bool = False) -> dict[str, Any]:
        entry = next((item for item in self.builtins() if item["name"] == name), None)
        if entry is None:
            raise RegistryError(f"unknown built-in skill: {name}")
        archive = DIST_ROOT / f"{name}.zip"
        if not archive.is_file():
            raise RegistryError(
                f"the packaged archive is missing: run scripts/build_builtin_skills.py ({archive})"
            )
        receipt = self.installer.install(archive, entry["sha256"], entry["version"], force=force)
        record = self.store.upsert_extension(
            receipt.skill_id,
            "skill",
            entry["name"],
            receipt.version,
            receipt.sha256,
            "installed",
            licence="MIT",
            publisher="researchforge",
            detail={"files": receipt.files, "bytes": receipt.bytes, "pinned": receipt.pinned},
        )
        self.store.audit("skill_install", {"extensionId": receipt.skill_id, "sha256": receipt.sha256})
        self._index = None
        return record

    # ------------------------------------------------------ state transitions

    def _extension(self, extension_id: str) -> Extension:
        record = self.store.get_extension(extension_id)
        if record is None:
            raise RegistryError(f"unknown extension: {extension_id}")
        return Extension(
            id=record["extension_id"],
            kind=Kind(record["kind"]),
            name=record["name"],
            version=record["version"],
            hash=record["hash"],
            source="builtin",
            state=State(record["state"]),
            licence=record["licence"],
            publisher=record["publisher"],
        )

    def _persist(self, extension: Extension, action: str) -> dict[str, Any]:
        record = self.store.upsert_extension(
            extension.id,
            extension.kind,
            extension.name,
            extension.version,
            extension.hash,
            extension.state.value,
            licence=extension.licence,
            publisher=extension.publisher,
            detail={"changedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z")},
        )
        self.store.audit(action, {"extensionId": extension.id, "state": extension.state.value})
        self._index = None
        return record

    def install_market(self, entry, archive) -> "InstallReceipt":
        """Install a catalogue entry: the signed digest is the only accepted hash."""

        receipt = self.installer.install(
            archive, expected_sha256=entry.digest, pinned_version=entry.version, force=True
        )
        extension = Extension(
            id=entry.id,
            kind=Kind.SKILL,
            name=entry.name,
            version=entry.version,
            hash=entry.digest,
            source="market",
            state=State.INSTALLED,
            licence=entry.licence,
            publisher=entry.publisher,
            permissions=list(entry.permissions),
            notes={"archive": entry.archive, "installedAt": receipt.installed_at},
        )
        self.store.upsert_extension(
            extension.id,
            str(extension.kind.value if hasattr(extension.kind, "value") else extension.kind),
            extension.name,
            extension.version,
            extension.hash,
            str(extension.state.value if hasattr(extension.state, "value") else extension.state),
            licence=extension.licence,
            publisher=extension.publisher,
            detail={"source": "market", "archive": entry.archive, "permissions": list(entry.permissions)},
        )
        return receipt

    def set_state(self, extension_id: str, state: str) -> dict[str, Any]:
        extension = self._extension(extension_id)
        try:
            if state == "enabled":
                extension.enable()
            elif state == "disabled":
                extension.disable()
            else:
                raise RegistryError(f"state {state!r} must be enabled or disabled here")
        except ExtensionError as error:
            raise RegistryError(str(error)) from error
        return self._persist(extension, f"extension_{state}")

    def uninstall(self, extension_id: str) -> dict[str, Any]:
        record = self.store.get_extension(extension_id)
        if record is None:
            raise RegistryError(f"unknown extension: {extension_id}")
        removed = self.installer.uninstall(extension_id)
        self.store.delete_extension(extension_id)
        self.store.audit("extension_uninstalled", {"extensionId": extension_id, "removed": removed})
        self._index = None
        return {"skillId": extension_id, "removed": removed}

    # -------------------------------------------------------------- reading

    def summary(self) -> dict[str, Any]:
        rows = self.store.list_extensions()
        buckets: dict[str, list[dict[str, Any]]] = {"skills": [], "mcp": [], "plugins": []}
        for row in rows:
            key = {"skill": "skills", "mcp": "mcp", "plugin": "plugins"}.get(row["kind"], "skills")
            buckets[key].append(
                {
                    "id": row["extension_id"],
                    "name": row["name"],
                    "version": row["version"],
                    "state": row["state"],
                    "licence": row["licence"],
                    "publisher": row["publisher"],
                    "sha256": row["hash"],
                    "installedAt": row["installed_at"],
                }
            )
        return {**buckets, "counts": {key: len(value) for key, value in buckets.items()}}

    def index(self) -> SkillIndex:
        if self._index is None:
            self._index = SkillIndex(self.installer.skills_root).scan()
        return self._index

    def skill_summaries(self) -> list[dict[str, Any]]:
        enabled = {
            row["extension_id"]
            for row in self.store.list_extensions("skill")
            if row["state"] == "enabled"
        }
        items = []
        for summary in self.index().summaries():
            summary["enabled"] = summary["id"] in enabled
            items.append(summary)
        return items

    def instructions(self, extension_id: str) -> dict[str, Any]:
        record = self.store.get_extension(extension_id)
        if record is None:
            raise RegistryError(f"unknown skill: {extension_id}")
        if record["state"] != "enabled":
            raise RegistryError(f"{extension_id} is {record['state']}; enable it before reading instructions")
        try:
            text = self.index().instructions(extension_id)
        except SkillError as error:
            raise RegistryError(str(error)) from error
        return {"skillId": extension_id, "characters": len(text), "instructions": text}

    # --------------------------------------------------------- script gating

    def request_script(self, extension_id: str, rel: str) -> dict[str, Any]:
        record = self.store.get_extension(extension_id)
        if record is None:
            raise RegistryError(f"unknown skill: {extension_id}")
        index = self.index()
        document = index.get(extension_id)
        if document is None:
            raise RegistryError(f"{extension_id} is not installed on disk")
        if rel not in document.manifest.scripts:
            raise RegistryError(f"{rel!r} is not a declared script of {extension_id}")
        root = (document.root / rel).resolve()
        if document.root.resolve() not in root.parents or not root.is_file():
            raise RegistryError(f"{rel!r} does not resolve inside the skill directory")
        approval = self.store.request_approval(
            task_id="skill",
            run_id=extension_id,
            kind=SCRIPT_APPROVAL_KIND,
            detail={"skillId": extension_id, "script": rel, "sha256": _sha256(root)},
        )
        self.store.audit("skill_script_requested", {"extensionId": extension_id, "script": rel})
        return approval

    def run_script(
        self, extension_id: str, rel: str, approval_id: str, cwd: Path | None = None
    ) -> dict[str, Any]:
        approval = self.store.get_approval(approval_id)
        if approval is None:
            raise RegistryError(f"unknown approval: {approval_id}")
        if approval["decision"] != "approved":
            raise RegistryError("the script has not been approved")
        detail = approval.get("detail") or {}
        if detail.get("skillId") != extension_id or detail.get("script") != rel:
            raise RegistryError("the approval is for a different skill or script")
        document = self.index().get(extension_id)
        if document is None:
            raise RegistryError(f"{extension_id} is not installed on disk")
        path = (document.root / rel).resolve()
        if not path.is_file() or _sha256(path) != detail.get("sha256"):
            raise RegistryError("the script changed after it was approved; request approval again")

        from ..harness.executor import LocalExecutor
        from ..harness.policy import DEFAULT_ALLOWED_PROGRAMS

        # A skill script runs in the *project* the user is working in, never inside the
        # skill directory: a reviewed script must not be able to rewrite its own package.
        workdir = Path(cwd).resolve() if cwd is not None else None
        if workdir is None or not workdir.is_dir():
            raise RegistryError("a script needs an existing project directory to run in")
        if document.root.resolve() == workdir or document.root.resolve() in workdir.parents:
            raise RegistryError("refusing to run a skill script inside the skill package itself")

        # The generic command policy requires every path in argv to sit inside the project.
        # A reviewed skill script by definition does not - it lives in the skills root - so
        # the gate here is narrower and stronger: the interpreter is whitelisted and the
        # script bytes must still equal the hash the operator approved.
        argv = ["python", str(path), "--root", str(workdir)]
        if argv[0].lower() not in DEFAULT_ALLOWED_PROGRAMS:
            raise RegistryError("only a whitelisted interpreter may run a skill script")

        execution = LocalExecutor().run(
            argv,
            cwd=workdir,
            timeout_seconds=MAX_SCRIPT_SECONDS,
        )
        self.store.audit(
            "skill_script_run",
            {"extensionId": extension_id, "script": rel, "exitCode": execution.exit_code},
        )
        return {
            "skillId": extension_id,
            "script": rel,
            "exitCode": execution.exit_code,
            "stdout": execution.stdout[-4000:],
            "stderr": execution.stderr[-4000:],
            "durationMs": execution.duration_ms,
            "timedOut": execution.timed_out,
        }


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


__all__ = [
    "BUILTIN_ROOT",
    "DIST_ROOT",
    "ExtensionRegistry",
    "InstallError",
    "MAX_SCRIPT_SECONDS",
    "RegistryError",
    "SCRIPT_APPROVAL_KIND",
    "SKILL_FILE",
]
