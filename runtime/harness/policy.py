"""Execution policy for the local harness (P1-07, P1-13).

Everything the harness is willing to run is decided here, not in the UI and not
by the model. Two rules carry the security weight:

* a command must start with an allow-listed executable (default: the local
  ``python``), so the harness never becomes a generic shell;
* every path must resolve inside the project root, so a script cannot escape
  by ``..``, a drive switch, or a symlink.

Anything that is not allow-listed is not rejected outright: it becomes an
*approval request*, which is how a human can still authorise a one-off command
without widening the default.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

DEFAULT_ALLOWED_PROGRAMS: tuple[str, ...] = ("python", "python3", "py")

#: Opt-in generic shell program. A shell is only ever approvable when the operator
#: explicitly widens the policy (RF_ALLOW_SHELL=1) - the harness never grows a
#: "run arbitrary shell" path by default (SEC-04, SEC-12).
OPTIONAL_SHELL_PROGRAMS: tuple[str, ...] = ("cmd.exe",)

#: A generic shell or script host is never offered as an approvable command: the
#: harness must not have a "run arbitrary shell" path at all (SEC-04, SEC-12).
FORBIDDEN_PROGRAMS: frozenset[str] = frozenset(
    {
        "powershell",
        "pwsh",
        "bash",
        "sh",
        "zsh",
        "wsl",
        "cscript",
        "wscript",
        "mshta",
        "reg",
        "schtasks",
        "net",
    }
)

#: Flags that turn an interpreter into an arbitrary shell or disable isolation.
FORBIDDEN_TOKENS: frozenset[str] = frozenset(
    {
        "&&",
        "||",
        "|",
        ";",
        ">",
        ">>",
        "<",
        "`",
        "$(",
        "&",
    }
)


class PolicyError(Exception):
    """Raised when a request cannot be represented as a safe command at all."""


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str
    argv: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "requiresApproval": self.requires_approval,
            "reason": self.reason,
            "argv": list(self.argv),
        }


def resolve_inside(root: Path, candidate: str | Path) -> Path:
    """Resolve *candidate* under *root*, refusing anything that escapes."""
    root = root.resolve()
    path = Path(candidate)
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PolicyError(f"path escapes the project root: {candidate}") from exc
    return resolved


def quote_command(argv: Sequence[str]) -> str:
    """Render argv as one command line that split_command() reads back exactly.

    The run row stores a single text column, so the argv has to survive a
    round-trip. Arguments that contain whitespace or quotes are double-quoted
    with their inner quotes escaped.
    """
    rendered: list[str] = []
    for item in argv:
        text = str(item)
        if text and not any(ch.isspace() or ch in "\"" for ch in text):
            rendered.append(text)
            continue
        escaped = text.replace("\\", "\\\\").replace("\"", "\\\"")
        rendered.append(f'"{escaped}"')
    return " ".join(rendered)


def split_command(command: str) -> list[str]:
    """Split a command line into argv, honouring single and double quotes.

    A shell is never started, so quoting only ever groups arguments here. That is
    why ``python -c "import time; time.sleep(60)"`` has to stay three arguments
    instead of being shredded on whitespace, and why ``;`` inside such a string
    is inert rather than a command separator.
    """
    argv: list[str] = []
    current: list[str] = []
    quote: str | None = None
    started = False
    index = 0
    while index < len(command):
        char = command[index]
        index += 1
        if quote is not None:
            if char == quote:
                quote = None
                continue
            if char == "\\" and quote == '"':
                # Mirror quote_command(): inside a double-quoted span, ``\\``
                # and ``\"`` are the only escapes, so read them back verbatim.
                next_char = command[index] if index < len(command) else ""
                if next_char in ("\\", '"'):
                    current.append(next_char)
                    index += 1
                    continue
            current.append(char)
            continue
        if char in ("\"", "'"):
            quote = char
            started = True
            continue
        if char.isspace():
            if started:
                argv.append("".join(current))
                current = []
                started = False
            continue
        current.append(char)
        started = True
    if quote is not None:
        raise PolicyError("unbalanced quote in the command")
    if started:
        argv.append("".join(current))
    return argv


def check_command(
    command: Sequence[str] | str,
    *,
    project_root: Path,
    allowed_programs: Iterable[str] = DEFAULT_ALLOWED_PROGRAMS,
    trusted: bool = False,
    allow_shell: bool = False,
) -> PolicyDecision:
    """Classify one command.

    ``trusted`` is set only for commands the harness itself composed (for
    example "run this script file we just wrote"), never for model or user text.

    ``allow_shell`` widens the gate for ``cmd.exe`` only when the operator set
    RF_ALLOW_SHELL=1. Shell commands still require human approval and are
    scanned for path escapes; a shell that leaves the project root is refused
    outright (SEC-01).
    """
    if isinstance(command, str):
        argv = split_command(command)
    else:
        argv = list(command)

    if not argv:
        raise PolicyError("empty command")

    program = Path(argv[0]).name.lower()
    if program.endswith(".exe"):
        program = program[: -len(".exe")]

    if program in FORBIDDEN_PROGRAMS:
        raise PolicyError(f"'{program}' is a shell and is never run by the harness")

    allowed = {p.lower() for p in allowed_programs}
    is_shell = program in {p.lower() for p in OPTIONAL_SHELL_PROGRAMS}
    if program not in allowed:
        if not (allow_shell and is_shell):
            return PolicyDecision(
                allowed=False,
                requires_approval=True,
                reason=f"'{program}' is not an allow-listed program",
                argv=argv,
            )

    for item in argv[1:]:
        if item in FORBIDDEN_TOKENS:
            return PolicyDecision(
                allowed=False,
                requires_approval=True,
                reason="shell metacharacters are not accepted in a harness command",
                argv=argv,
            )
        looks_like_path = (
            item.endswith((".py", ".txt", ".csv", ".md", ".json", ".log"))
            or "/" in item
            or "\\" in item
        )
        if not looks_like_path:
            continue
        # A path that leaves the project is never approvable: SEC-01 forbids the
        # harness from touching files outside the workspace at all.
        resolve_inside(project_root, item)

    if trusted:
        return PolicyDecision(True, False, "harness-composed command inside the project", argv)
    if is_shell:
        return PolicyDecision(
            False,
            True,
            "shell command is available because RF_ALLOW_SHELL=1; a human must approve it",
            argv,
        )
    return PolicyDecision(True, False, "allow-listed program inside the project", argv)
