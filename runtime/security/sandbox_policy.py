"""What isolation this build can actually promise (P7-06).

The honest answer decides whether third-party code may run. Directory confinement and
kill-the-tree are *not* an OS sandbox: a process confined to a directory can still read
`%USERPROFILE%\\.ssh`, talk to the network and survive a partial kill. So this module
models isolation as a ladder and refuses third-party execution unless the build reaches
the rung that actually contains code.

`detect_isolation()` never claims a rung it cannot check at runtime: on Windows without a
Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, a restricted token (AppContainer) or
a VM, the answer is `directory`.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

#: Ordered from weakest to strongest. A policy may only require a rung, never skip one.
LEVELS = ("none", "directory", "job_object", "restricted_token", "vm")
RANK = {name: index for index, name in enumerate(LEVELS)}

#: Below this rung a process can leave the directory it was told to stay in.
CONTAINED_FROM = "restricted_token"


class SandboxError(RuntimeError):
    """Raised when a caller asks for isolation this build cannot provide."""


@dataclass(frozen=True)
class Isolation:
    """The guarantee this process can actually make, with the evidence for it."""

    level: str
    reason: str
    directory_confinement: bool
    kill_tree: bool
    network_blocked: bool
    filesystem_readonly_outside: bool

    @property
    def contained(self) -> bool:
        """True only when arbitrary third-party code is genuinely contained."""

        return RANK.get(self.level, 0) >= RANK[CONTAINED_FROM]

    def describe(self) -> dict:
        return {
            "level": self.level,
            "contained": self.contained,
            "reason": self.reason,
            "directoryConfinement": self.directory_confinement,
            "killTree": self.kill_tree,
            "networkBlocked": self.network_blocked,
            "filesystemReadonlyOutside": self.filesystem_readonly_outside,
        }


@dataclass(frozen=True)
class CodeDecision:
    """Whether one kind of code may run, and why not when it may not."""

    kind: str
    allowed: bool
    reason: str
    required_level: str
    isolation: dict

    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "allowed": self.allowed,
            "reason": self.reason,
            "requiredLevel": self.required_level,
            "isolation": self.isolation,
        }


def detect_isolation() -> Isolation:
    """Report the confinement this process really has, not the one we wish for."""

    if sys.platform == "win32":
        # No AppContainer, no Job Object limit, no VM: the sidecar confines writes to the
        # project directory in Python and kills its own process tree. Both are real and
        # both are bypassable by any binary the user (or an extension) starts.
        return Isolation(
            level="directory",
            reason=(
                "writes are confined to the project directory by the sidecar and the agent's "
                "process tree is killed on cancel, but there is no AppContainer, no Job Object "
                "with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE and no virtual machine"
            ),
            directory_confinement=True,
            kill_tree=True,
            network_blocked=False,
            filesystem_readonly_outside=False,
        )
    return Isolation(
        level="directory",
        reason=(
            "no OS-level sandbox is configured for this platform; directory confinement and "
            "process-tree kills are the only enforced boundaries"
        ),
        directory_confinement=True,
        kill_tree=True,
        network_blocked=False,
        filesystem_readonly_outside=False,
    )


#: Which rung each kind of code needs before it may run unattended.
REQUIRED_LEVEL = {
    "workspace-script": "none",  # the user's own code, in the user's own project
    "first-party-tool": "none",  # shipped with the build, reviewed in this repository
    "skill-script": CONTAINED_FROM,
    "mcp-server": CONTAINED_FROM,
    "plugin-binary": CONTAINED_FROM,
}

#: Why each rung exists, quoted in refusals so the user knows what is missing.
RUNG_MEANING = {
    "none": "no isolation is needed because the code is the user's own",
    "directory": "directory confinement plus process-tree kill",
    "job_object": "a Windows Job Object that kills the tree when the owner closes",
    "restricted_token": "a restricted token or AppContainer: no access outside the workspace",
    "vm": "a virtual machine or equivalent hardware boundary",
}


def isolation_for(kind: str) -> str:
    if kind not in REQUIRED_LEVEL:
        raise SandboxError(f"unknown code kind {kind!r}")
    return REQUIRED_LEVEL[kind]


def decide(kind: str, *, isolation: Isolation | None = None) -> CodeDecision:
    """Decide whether `kind` may run here, and say exactly what is missing."""

    current = isolation or detect_isolation()
    required = isolation_for(kind)
    if RANK[current.level] >= RANK[required]:
        return CodeDecision(
            kind=kind,
            allowed=True,
            reason=f"{kind} runs at isolation level {current.level}",
            required_level=required,
            isolation=current.describe(),
        )
    return CodeDecision(
        kind=kind,
        allowed=False,
        reason=(
            f"{kind} requires isolation level {required!r} "
            f"({RUNG_MEANING.get(required, required)}); this build provides {current.level!r} "
            f"({RUNG_MEANING.get(current.level, current.level)}). "
            "Arbitrary third-party code stays disabled until that gap is closed."
        ),
        required_level=required,
        isolation=current.describe(),
    )


def describe_policy() -> dict:
    """The full ladder plus the verdict for every kind of code the product can run."""

    current = detect_isolation()
    return {
        "isolation": current.describe(),
        "levels": list(LEVELS),
        "containedFrom": CONTAINED_FROM,
        "kinds": {kind: decide(kind, isolation=current).describe() for kind in REQUIRED_LEVEL},
        "environment": {
            "platform": sys.platform,
            "user": os.environ.get("USERNAME") or os.environ.get("USER") or "unknown",
        },
    }
