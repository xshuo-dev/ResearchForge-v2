"""Command policy: quoting, argv round-trip and the never-a-shell rule."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.harness.policy import PolicyError, check_command, quote_command, split_command


def test_split_respects_quotes() -> None:
    assert split_command('python -c "import time; time.sleep(2)"') == [
        "python",
        "-c",
        "import time; time.sleep(2)",
    ]


def test_split_handles_single_quotes_and_spaces() -> None:
    assert split_command("python -c 'print(1 + 1)'") == ["python", "-c", "print(1 + 1)"]


def test_split_rejects_unbalanced_quotes() -> None:
    with pytest.raises(PolicyError):
        split_command('python -c "unterminated')


def test_quote_command_round_trips() -> None:
    argv = ["python", "-c", "import time; time.sleep(2)", "--label", "a b"]
    assert split_command(quote_command(argv)) == argv


def test_quoted_metacharacters_are_allowed(scratch) -> None:
    decision = check_command('python -c "import time; time.sleep(2)"', project_root=scratch)
    assert decision.allowed is True
    assert decision.argv == ["python", "-c", "import time; time.sleep(2)"]


def test_redirect_token_is_still_refused(scratch) -> None:
    decision = check_command("python run.py > out.txt", project_root=scratch)
    assert decision.allowed is False
    assert decision.requires_approval is True


def test_shells_are_never_run(scratch) -> None:
    # A shell is never run silently: "cmd" is not allow-listed, so the command
    # parks for human approval (SEC-04, SEC-12).
    decision = check_command("cmd /c whoami", project_root=scratch)
    assert decision.allowed is False
    assert decision.requires_approval is True
    # cmd.exe is only ever approvable when the operator widens the policy.
    widened = check_command("cmd.exe /c whoami", project_root=scratch, allow_shell=True)
    assert widened.allowed is False
    assert widened.requires_approval is True
    strict = check_command("cmd.exe /c whoami", project_root=scratch)
    assert strict.allowed is False
    assert strict.requires_approval is True


def test_path_escaping_is_refused(scratch) -> None:
    with pytest.raises(PolicyError):
        check_command("python ../outside.py", project_root=scratch)
