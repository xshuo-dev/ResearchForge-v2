"""Routes extracted from Sidecar.handle(): one contiguous run of branches.

Returns (status, payload) when it owns the path, None otherwise.
"""

from __future__ import annotations

from .boundary import BOUNDARY_EXCEPTIONS

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes, principal):
    if parts[1:] == ["runs"] and method == "POST":
        payload = server._json(body)
        argv = payload.get("argv")
        if isinstance(argv, str):
            argv = argv.split()
        if not isinstance(argv, list) or not argv:
            return HTTPStatus.BAD_REQUEST, {"error": "argv must be a non-empty list"}
        try:
            started = server.runner.start(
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
                return HTTPStatus.OK, server.runner.approve(run_id)
            if action == "deny":
                return HTTPStatus.OK, server.runner.deny(run_id, str(server._json(body).get("note", "operator denied")))
            if action == "cancel":
                return HTTPStatus.OK, server.runner.cancel(run_id, str(server._json(body).get("reason", "operator cancelled")))
        except RunError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.NOT_FOUND, {"error": f"unknown run action {action}"}

    if parts[1:] == ["agent", "runs"] and method == "POST":
        payload = server._json(body)
        prompt = str(payload.get("prompt", "")).strip()
        if not prompt:
            return HTTPStatus.BAD_REQUEST, {"error": "prompt must not be empty"}
        try:
            started = server.start_agent_run(
                str(payload.get("projectId", "")),
                str(payload.get("title", "Agent task")),
                prompt,
                approval_mode=str(payload.get("approvalMode", "auto")),
                max_iterations=int(payload.get("maxIterations", 8)),
                timeout_seconds=float(payload.get("timeoutSeconds", 900)),
            )
        except (AgentError, RuntimeError_) as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - report, never crash the sidecar
            return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}
        return HTTPStatus.OK, started

    if len(parts) == 5 and parts[1] == "agent" and parts[2] == "runs" and method == "POST":
        run_id, action = parts[3], parts[4]
        try:
            return HTTPStatus.OK, server.runtime_action(
                run_id,
                action,
                str(server._json(body).get("note") or server._json(body).get("reason") or ""),
            )
        except (AgentError, RuntimeError_) as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.NOT_FOUND, {"error": f"unknown agent run action {action}"}

    if parts[1:] == ["approvals"] and method == "GET":
        status = query.get("status", ["pending"])[0]
        if status == "all":
            rows = server.store.conn.execute(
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
        return HTTPStatus.OK, {"approvals": server.store.pending_approvals()}

    if len(parts) == 3 and parts[1] == "approvals" and method == "POST":
        payload = server._json(body)
        decision = str(payload.get("decision", "")).strip().lower()
        decision = {"approve": "approved", "deny": "denied"}.get(decision, decision)
        if decision not in ("approved", "denied"):
            return HTTPStatus.BAD_REQUEST, {"error": "decision must be approve or deny"}
        record = server.store.get_approval(parts[2])
        if record is None:
            return HTTPStatus.NOT_FOUND, {"error": "unknown approval"}
        if str(record.get("kind", "")).startswith("file_"):
            code, result = server.apply_approval(parts[2], decision, str(payload.get("note", "")))
            return code, result
        # Non-file approvals (skill scripts, agent tools) are decisions only: the
        # action runs later, against the state recorded when the request was made.
        updated = server.store.decide_approval(parts[2], decision, str(payload.get("note", "")))
        return HTTPStatus.OK, {"approval": updated, "applied": False, "reason": "decision recorded"}

    if parts[1:] == ["agent", "profile"] and method == "GET":
        return HTTPStatus.OK, server.agent_profile()

    if parts[1:] == ["agent", "profile"] and method in ("PUT", "POST"):
        return HTTPStatus.OK, server.save_agent_profile(server._json(body))

    # /settings routes extracted to routes_settings.py.
    from .routes_settings import handle_settings
    answered = handle_settings(server, method, parts, query, body)
    if answered is not None:
        return answered


    # Health route extracted to routes_health.py.
    from .routes_health import handle_health

    answered = handle_health(server, method, parts, query, body)
    if answered is not None:
        return answered

    # RC10 productization/release: manifest, real health/metrics, preflight,
    # and verified SQLite backup/restore over the live store.
    if parts[1:] == ["release", "manifest"] and method == "GET":
        return HTTPStatus.OK, {"manifest": server.release.manifest()}

    if parts[1:] == ["release", "health"] and method == "GET":
        health = server.release.health()
        status = HTTPStatus.OK if health["ok"] else HTTPStatus.SERVICE_UNAVAILABLE
        return status, {"health": health}

    if parts[1:] == ["release", "metrics"] and method == "GET":
        return HTTPStatus.OK, {"metrics": server.release.metrics()}

    if parts[1:] == ["release", "preflight"] and method == "GET":
        preflight = server.release.preflight()
        status = HTTPStatus.OK if preflight["ok"] else HTTPStatus.SERVICE_UNAVAILABLE
        return status, {"preflight": preflight}

    if parts[1:] == ["release", "backups"] and method == "GET":
        limit = int(query.get("limit", ["100"])[0])
        return HTTPStatus.OK, {"backups": server.release.backup_runs(limit)}

    if parts[1:] == ["release", "backup"] and method == "POST":
        try:
            run = server.release.backup()
        except ReleaseError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, {"backup": run}

    if len(parts) == 4 and parts[1] == "release" and parts[3] == "restore" and method == "POST":
        payload = server._json(body)
        try:
            result = server.release.restore(
                parts[2], keep_previous=bool(payload.get("keepPrevious", True))
            )
        except ReleaseError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, {"restore": result}

    if parts[1:] == ["runs"] and method == "GET":
        return HTTPStatus.OK, {"runs": workspaces.list_runs(server.root)}

    if len(parts) == 4 and parts[1] == "runs" and parts[3] == "events" and method == "GET":
        try:
            return HTTPStatus.OK, workspaces.read_events(server.root, parts[2])
        except FileNotFoundError as error:
            return HTTPStatus.NOT_FOUND, {"error": str(error)}
        except ValueError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if parts[1:] == ["history"] and method == "GET":
        return HTTPStatus.OK, {"version": 1, "entries": server.store.history()}

    if parts[1:] == ["history", "open"] and method == "POST":
        payload = server._json(body)
        run_id = str(payload.get("runId", ""))
        if not workspaces.valid_run_id(run_id):
            return HTTPStatus.BAD_REQUEST, {"error": f"invalid run id: {run_id}"}
        entries = server.store.record_open(
            run_id,
            str(payload.get("title", run_id))[:200],
            int(payload.get("records", 0)),
            str(payload.get("state", "unknown"))[:40],
        )
        return HTTPStatus.OK, {"version": 1, "entries": entries}

    if parts[1:] == ["history", "clear"] and method == "POST":
        cleared = server.store.clear_history()
        return HTTPStatus.OK, {"version": 1, "cleared": cleared, "entries": server.store.history()}

    # /audit routes extracted to routes_audit.py.
    from .routes_audit import handle_audit
    answered = handle_audit(server, method, parts, query, body)
    if answered is not None:
        return answered


    # ------------------------------------------------------------ DAG / Research Director
    if parts[1:] == ["dag", "runs"] and method == "POST":
        payload = server._json(body)
        project_id = str(payload.get("projectId") or "").strip()
        goal = str(payload.get("goal") or "").strip()
        if not project_id:
            return HTTPStatus.BAD_REQUEST, {"error": "projectId must not be empty"}
        if not goal:
            return HTTPStatus.BAD_REQUEST, {"error": "goal must not be empty"}
        try:
            nodes = server._dag_nodes_from_payload(payload.get("nodes"))
            result = server.director.direct(project_id, goal, nodes)
        except ValueError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except KeyError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - report, never crash the sidecar
            return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}
        return HTTPStatus.OK, result

    if parts[1:] == ["dag", "runs"] and method == "GET":
        project = query.get("project", [None])[0]
        return HTTPStatus.OK, {"runs": server.dag.list_runs(project)}

    if len(parts) == 4 and parts[1] == "dag" and parts[2] == "runs" and method == "GET":
        try:
            run = server.dag.get_run(parts[3])
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown dag run {parts[3]}"}
        return HTTPStatus.OK, run

    if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "cancel" and method == "POST":
        try:
            return HTTPStatus.OK, server.dag.cancel(parts[3])
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "pause" and method == "POST":
        try:
            return HTTPStatus.OK, server.dag.pause(parts[3])
        except StoreError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "resume" and method == "POST":
        try:
            return HTTPStatus.OK, server.dag.resume(parts[3])
        except StoreError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 7 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "nodes" and parts[6] == "approve" and method == "POST":
        payload = server._json(body)
        try:
            node = server.dag.approve_node(
                parts[3], parts[5],
                str(payload.get("decision", "")),
                decided_by=str(payload.get("decidedBy", "user")),
            )
        except ValueError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except KeyError as error:
            return HTTPStatus.NOT_FOUND, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, {"node": node}

    if len(parts) == 6 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "nodes" and method == "PATCH":
        payload = server._json(body)
        try:
            node = server.store.patch_dag_node(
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
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown dag node {parts[5]}"}
        return HTTPStatus.OK, {"node": node}

    if len(parts) == 5 and parts[1] == "dag" and parts[2] == "runs" and parts[4] == "events" and method == "GET":
        try:
            run = server.dag.get_run(parts[3])
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown dag run {parts[3]}"}
        dag = run["dag"]
        coord = dag.get("coord_task_id")
        since = int(query.get("since", ["0"])[0])
        limit = max(1, min(int(query.get("limit", ["500"])[0]), 1000))
        events = []
        last_seq = 0
        if coord:
            try:
                events = server.store.events_page(coord, since_seq=since, limit=limit)
                last_seq = server.store.last_seq(coord)
            except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
                events = []
        return HTTPStatus.OK, {
            "dagId": parts[3],
            "coordinatorTaskId": coord,
            "events": events,
            "lastSeq": last_seq,
        }

    # ------------------------------------------------------------ pricing registry
    if parts[1:] == ["pricing"] and method == "GET":
        return HTTPStatus.OK, {"models": server.pricing.list()}

    if len(parts) == 3 and parts[1] == "pricing" and parts[2] == "usage" and method == "GET":
        task_id = query.get("task", [None])[0]
        if not task_id:
            return HTTPStatus.BAD_REQUEST, {"error": "task query parameter is required"}
        return HTTPStatus.OK, {"taskId": task_id, "usage": server.pricing.aggregate_usage(task_id)}

    return None
