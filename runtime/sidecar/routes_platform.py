"""Routes extracted from Sidecar.handle(): one contiguous run of branches.

Returns (status, payload) when it owns the path, None otherwise.
"""

from __future__ import annotations

from .boundary import BOUNDARY_EXCEPTIONS

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes, principal):
    if parts[1:] == ["host"] and method == "GET":
        return HTTPStatus.OK, hostinfo.describe()

    if parts[1:] == ["host", "shell"] and method == "GET":
        enabled = server._shell_enabled()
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
        payload = server._json(body)
        enabled = bool(payload.get("enabled"))
        server.store.set_setting("harness.allow_shell", "1" if enabled else "0")
        server.store.audit(
            "shell_capability_toggled",
            {"enabled": enabled, "by": principal or "operator"},
        )
        return HTTPStatus.OK, {"enabled": enabled}

    if parts[1:] == ["extensions"] and method == "GET":
        return HTTPStatus.OK, {"registry": server.registry.summary(), "builtins": server.registry.builtins()}

    if parts[1:] == ["extensions", "install"] and method == "POST":
        payload = server._json(body)
        try:
            record = server.registry.install_builtin(str(payload.get("name", "")), force=bool(payload.get("force")))
            return HTTPStatus.OK, {"extension": record}
        except (RegistryError, ExtensionInstallError) as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "extensions" and parts[3] == "state" and method == "POST":
        payload = server._json(body)
        state = str(payload.get("state", ""))
        record = server.store.get_extension(parts[2])
        if record is None:
            return HTTPStatus.NOT_FOUND, {"error": f"unknown extension: {parts[2]}"}
        if record["kind"] == "plugin" and state == "enabled":
            try:
                PluginPolicy.load(server.store).check_record(record)
            except PluginPolicyError as error:
                return HTTPStatus.FORBIDDEN, {"error": str(error)}
        try:
            return HTTPStatus.OK, {"extension": server.registry.set_state(parts[2], state)}
        except RegistryError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 3 and parts[1] == "extensions" and method == "DELETE":
        try:
            return HTTPStatus.OK, server.registry.uninstall(parts[2])
        except RegistryError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if parts[1:] == ["skills"] and method == "GET":
        return HTTPStatus.OK, {"skills": server.registry.skill_summaries()}

    if len(parts) == 4 and parts[1] == "skills" and parts[3] == "instructions" and method == "GET":
        try:
            return HTTPStatus.OK, server.registry.instructions(parts[2])
        except RegistryError as error:
            return HTTPStatus.CONFLICT, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "skills" and parts[3] == "script" and method == "POST":
        payload = server._json(body)
        rel = str(payload.get("rel") or payload.get("script") or "")
        try:
            approval = server.registry.request_script(parts[2], rel)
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
        payload = server._json(body)
        rel = str(payload.get("rel") or payload.get("script") or "")
        approval_id = str(payload.get("approvalId") or "")
        project_id = str(payload.get("projectId") or "")
        try:
            root = projectfs.project_root(server.store, project_id) if project_id else None
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        try:
            return HTTPStatus.OK, server.registry.run_script(parts[2], rel, approval_id, cwd=root)
        except RegistryError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if parts[1:] == ["mcp"] and method == "GET":
        return HTTPStatus.OK, server.mcp.status()

    if parts[1:] == ["mcp", "servers"] and method == "POST":
        payload = server._json(body)
        try:
            spec = ServerSpec.from_config(payload, Path(server.store.dir))
        except McpConfigError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, {"server": server.mcp.save_spec(spec)}

    # The client secret for an OAuth-protected MCP server is stored through DPAPI and is
    # never echoed back: the response only says that a value is now on record.
    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "secret" and method == "POST":
        payload = server._json(body)
        name = str(payload.get("name") or "clientSecret")
        value = str(payload.get("value") or "")
        try:
            server.secrets.put(parts[2], name, value)
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        server.store.audit("mcp_secret_stored", {"server": parts[2], "name": name})
        return HTTPStatus.OK, {"server": parts[2], "stored": name, "names": server.secrets.names(parts[2])}

    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "start" and method == "POST":
        try:
            return HTTPStatus.OK, server.mcp.start(parts[2])
        except (McpConfigError, McpError) as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "stop" and method == "POST":
        return HTTPStatus.OK, server.mcp.stop(parts[2])

    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "status" and method == "GET":
        try:
            return HTTPStatus.OK, server.mcp.describe(parts[2])
        except McpConfigError as error:
            return HTTPStatus.NOT_FOUND, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "drift" and method == "GET":
        try:
            return HTTPStatus.OK, server.mcp.drift(parts[2])
        except McpConfigError as error:
            return HTTPStatus.NOT_FOUND, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "approve" and method == "POST":
        payload = server._json(body)
        tools = payload.get("tools")
        try:
            return HTTPStatus.OK, server.mcp.approve_tools(parts[2], [str(item) for item in tools] if tools else None)
        except McpConfigError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "mcp" and parts[3] == "call" and method == "POST":
        payload = server._json(body)
        tool = str(payload.get("tool") or "")
        arguments = payload.get("arguments") or {}
        timeout = float(payload.get("timeout") or 30.0)
        try:
            return HTTPStatus.OK, server.mcp.call(parts[2], tool, arguments, timeout=timeout)
        except McpConfigError as error:
            return HTTPStatus.FORBIDDEN, {"error": str(error)}
        except McpError as error:
            return HTTPStatus.BAD_GATEWAY, {"error": str(error)}

    if parts[1:] == ["plugins", "policy"] and method == "GET":
        return HTTPStatus.OK, PluginPolicy.load(server.store).describe()

    if parts[1:] == ["plugins", "policy"] and method == "POST":
        payload = server._json(body)
        policy = PluginPolicy.load(server.store)
        try:
            policy.allow(str(payload.get("digest") or ""), str(payload.get("note") or ""))
        except PluginPolicyError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, policy.save(server.store)

    if len(parts) == 4 and parts[1] == "plugins" and parts[2] == "policy" and method == "DELETE":
        policy = PluginPolicy.load(server.store)
        try:
            removed = policy.revoke(parts[3])
        except PluginPolicyError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, {"revoked": removed, **policy.save(server.store)}

    if parts[1:] == ["market"] and method == "GET":
        return HTTPStatus.OK, server.market_catalog()

    if parts[1:] == ["market", "install"] and method == "POST":
        import hashlib

        from runtime.market.registry import MarketError, archive_path, load_catalog

        payload = server._json(body)
        catalog_path = Path(__file__).resolve().parents[2] / "runtime" / "skills" / "dist" / "catalog.json"
        key = server._market_key()
        if not key:
            return HTTPStatus.CONFLICT, {"error": "no publisher key is configured, so nothing can be installed"}
        try:
            catalog = load_catalog(catalog_path, key, require_signature=True)
            entry = catalog.find(str(payload.get("id") or ""))
            archive = archive_path(catalog, entry, catalog_path)
        except MarketError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        record = server.store.get_extension(entry.id)
        if record and record["state"] not in {"removed", "disabled"} and not payload.get("force"):
            return HTTPStatus.CONFLICT, {"error": f"{entry.id} is already installed; pass force to replace it"}
        try:
            receipt = server.registry.install_market(entry, archive)
        except (RegistryError, ExtensionInstallError) as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        server.store.audit(
            "market_install",
            {"id": entry.id, "version": entry.version, "digest": entry.digest, "publisher": entry.publisher},
        )
        described = receipt.describe() if hasattr(receipt, "describe") else asdict(receipt)
        return HTTPStatus.OK, {"entry": entry.describe(), "receipt": described}

    if len(parts) == 3 and parts[1] == "market" and method == "DELETE":
        try:
            return HTTPStatus.OK, server.registry.uninstall(parts[2])
        except RegistryError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if parts[1:] == ["users"] and method == "GET":
        return HTTPStatus.OK, {"users": server.rbac.list_users()}

    if parts[1:] == ["users"] and method == "POST":
        payload = server._json(body)
        from runtime.security.rbac import RBACError

        try:
            user = server.rbac.create_user(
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
        return HTTPStatus.OK, {"entries": server.rbac.audit_log(project, limit)}

    if (
        len(parts) == 4
        and parts[1] == "projects"
        and parts[3] == "members"
        and method == "GET"
    ):
        return HTTPStatus.OK, {"members": server.rbac.list_members(parts[2])}

    if (
        len(parts) == 4
        and parts[1] == "projects"
        and parts[3] == "members"
        and method == "POST"
    ):
        payload = server._json(body)
        from runtime.security.rbac import RBACError

        try:
            member = server.rbac.grant(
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
                "member": server.rbac.revoke(parts[2], parts[4])
            }
        except RBACError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    return None
