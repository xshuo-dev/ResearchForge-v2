"""Extension subsystem (P2).

``model`` holds the three-way Skill / MCP / Plugin data model and its invariants.
Installation, parsing, MCP transport and marketplace code hang off the same package.
"""

from .model import (
    ALLOWED,
    EXTENSION_ID_RE,
    KINDS,
    TERMINAL_STATES,
    Extension,
    ExtensionError,
    GrantState,
    Kind,
    State,
    ToolGrant,
    schema_hash,
    three_way_summary,
    validate_plugin_digest,
)

__all__ = [
    "ALLOWED",
    "EXTENSION_ID_RE",
    "KINDS",
    "TERMINAL_STATES",
    "Extension",
    "ExtensionError",
    "GrantState",
    "Kind",
    "State",
    "ToolGrant",
    "schema_hash",
    "three_way_summary",
    "validate_plugin_digest",
]
