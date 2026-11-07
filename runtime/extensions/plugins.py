"""P2-19: third-party executables are denied unless their digest is on the allow list.

A plugin is the only extension kind that can run a binary inside the harness process, so it
gets a second gate on top of the installed/enabled state: the SHA-256 of the artifact must
appear on an operator-managed allow list. There is no "trust the publisher" shortcut and no
"remember my choice" - the digest is the identity, because a publisher can publish twice.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

POLICY_KEY = "plugins.policy"
DIGEST_RE_LEN = 64


class PluginPolicyError(RuntimeError):
    """A plugin that the policy refuses to load."""


@dataclass
class PluginPolicy:
    """An explicit allow list of artifact digests, plus the risk notes we owe the operator."""

    allowed: set[str] = field(default_factory=set)
    notes: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, store: Any) -> "PluginPolicy":
        raw = store.get_setting(POLICY_KEY)
        if not raw:
            return cls()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return cls()
        if not isinstance(payload, dict):
            return cls()
        allowed = {str(item).lower() for item in payload.get("allowed") or [] if _looks_like_digest(str(item))}
        notes = {
            str(key): str(value)
            for key, value in (payload.get("notes") or {}).items()
            if _looks_like_digest(str(key))
        }
        return cls(allowed=allowed, notes=notes)

    def save(self, store: Any) -> dict[str, Any]:
        payload = {"allowed": sorted(self.allowed), "notes": dict(sorted(self.notes.items()))}
        store.set_setting(POLICY_KEY, json.dumps(payload, ensure_ascii=False))
        store.audit("plugin_policy_saved", {"allowed": sorted(self.allowed)})
        return payload

    # ------------------------------------------------------------------ rules

    def allow(self, digest: str, note: str = "") -> None:
        cleaned = _require_digest(digest)
        self.allowed.add(cleaned)
        if note:
            self.notes[cleaned] = note[:500]

    def revoke(self, digest: str) -> bool:
        cleaned = _require_digest(digest)
        existed = cleaned in self.allowed
        self.allowed.discard(cleaned)
        self.notes.pop(cleaned, None)
        return existed

    def check(self, extension: Any) -> None:
        """Raise unless this plugin may be loaded right now."""

        kind = getattr(extension, "kind", None)
        kind_value = getattr(kind, "value", str(kind))
        if kind_value != "plugin":
            raise PluginPolicyError("this policy only applies to plugin extensions")
        digest = _require_digest(str(getattr(extension, "hash", "")))
        if digest not in self.allowed:
            raise PluginPolicyError(
                "plugin digests are denied by default; add this digest to the allow list first"
            )
        if not getattr(extension, "licence", ""):
            raise PluginPolicyError("the plugin has no recorded licence, so its distribution is unclear")
        state = getattr(getattr(extension, "state", None), "value", str(getattr(extension, "state", "")))
        if state != "enabled":
            raise PluginPolicyError(f"the plugin is {state}, not enabled for execution")
        # The model keeps its own digest gate: an extension must have recorded this exact
        # digest in its permissions, so enabling it cannot be done without naming the build.
        if digest not in getattr(extension, "permissions", []):
            raise PluginPolicyError(
                "the plugin did not record its own digest in permissions; reinstall it from a verified artifact"
            )


    def check_record(self, record: dict[str, Any]) -> None:
        """Same rules, applied to a row straight out of the extensions table."""

        from .model import Extension, Kind, State

        extension = Extension(
            id=str(record["extension_id"]),
            kind=Kind(str(record["kind"])),
            name=str(record["name"]),
            version=str(record["version"]),
            hash=str(record["hash"]),
            source="local",
            state=State(str(record["state"])),
            licence=str(record.get("licence") or ""),
            permissions=list(record.get("permissions") or []),
        )
        self.check(extension)

    def describe(self) -> dict[str, Any]:
        return {
            "allowed": sorted(self.allowed),
            "notes": dict(sorted(self.notes.items())),
            "default": "deny",
            "warning": "an allow-listed plugin is still a local binary running with this user's rights",
        }


def _looks_like_digest(value: str) -> bool:
    cleaned = value.strip().lower()
    return len(cleaned) == DIGEST_RE_LEN and all(ch in "0123456789abcdef" for ch in cleaned)


def _require_digest(value: str) -> str:
    cleaned = str(value).strip().lower()
    if not _looks_like_digest(cleaned):
        raise PluginPolicyError("a plugin digest must be a 64 character hex sha256")
    return cleaned


__all__ = ["PluginPolicy", "PluginPolicyError", "POLICY_KEY"]
