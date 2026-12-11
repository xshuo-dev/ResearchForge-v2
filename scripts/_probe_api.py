"""Inspect the exact constructor surface P0-B has to drive."""
import inspect
import json
import os
from pathlib import Path

os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

from openhands.sdk import Agent, Conversation, LLM, LocalConversation, LocalWorkspace, Tool  # noqa: E402
from openhands.tools import (  # noqa: E402
    FileEditorTool,
    TaskTrackerTool,
    TerminalTool,
    get_default_tools,
)
from openhands.sdk.conversation import ConversationExecutionStatus  # noqa: E402

TARGETS = {
    "LLM": LLM,
    "Agent": Agent,
    "Conversation": Conversation,
    "LocalConversation": LocalConversation,
    "LocalWorkspace": LocalWorkspace,
    "Tool": Tool,
    "TerminalTool": TerminalTool,
    "FileEditorTool": FileEditorTool,
    "TaskTrackerTool": TaskTrackerTool,
}

for name, obj in TARGETS.items():
    print("=" * 70)
    print(name)
    try:
        print("  init:", str(inspect.signature(obj.__init__))[:600])
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        print("  init: <unavailable>", exc)
    fields = getattr(obj, "model_fields", None)
    if fields:
        print("  fields:", sorted(fields))
    for meth in ("send_message", "run", "ask", "pause", "cancel", "interrupt"):
        if hasattr(obj, meth):
            try:
                print(f"  .{meth}:", str(inspect.signature(getattr(obj, meth)))[:300])
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                pass
    if hasattr(obj, "create"):
        try:
            print("  .create:", str(inspect.signature(obj.create))[:300])
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            pass

print("=" * 70)
print("get_default_tools():", get_default_tools())
print("ConversationExecutionStatus:", [s.value for s in ConversationExecutionStatus])

print("=" * 70)
print("TerminalTool definition:")
print(json.dumps(TerminalTool.create().model_dump(), indent=1, default=str)[:1200])

print("=" * 70)
from openhands.tools.terminal import impl as term_impl  # noqa: E402

print("terminal impl file:", term_impl.__file__)
src = Path(term_impl.__file__).read_text(encoding="utf-8")
for needle in ("tmux", "powershell", "cmd.exe", "/bin/bash", "win32", "platform", "shell"):
    hits = [i for i, line in enumerate(src.splitlines(), 1) if needle in line.lower()]
    print(f"  {needle!r}: lines {hits[:12]}")
