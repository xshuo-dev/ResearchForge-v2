"""Routes extracted from Sidecar.handle(): one contiguous run of branches.

Returns (status, payload) when it owns the path, None otherwise.
"""

from __future__ import annotations

from .boundary import BOUNDARY_EXCEPTIONS

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes, principal):
    if parts[1:] == ["tasks"] and method == "GET":
        project = query.get("project", [None])[0]
        tasks = server.store.list_tasks(project)
        for task in tasks:
            task["runs"] = server.store.runs_for_task(task["task_id"])
        return HTTPStatus.OK, {"tasks": tasks}

    if len(parts) == 3 and parts[1] == "tasks" and method == "GET":
        try:
            task = server.store.get_task(parts[2])
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown task {parts[2]}"}
        task["runs"] = server.store.runs_for_task(parts[2])
        task["events"] = server.store.events_page(parts[2], limit=500)
        task["artifacts"] = server.store.list_artifacts(task["project_id"])
        return HTTPStatus.OK, {"task": task}

    if len(parts) == 4 and parts[1] == "tasks" and parts[3] == "events" and method == "GET":
        since = int(query.get("since", ["0"])[0])
        limit = max(1, min(int(query.get("limit", ["500"])[0]), 1000))
        try:
            events = server.store.events_page(parts[2], since_seq=since, limit=limit)
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown task {parts[2]}"}
        return HTTPStatus.OK, {
            "events": events,
            "lastSeq": server.store.last_seq(parts[2]),
        }

    if len(parts) == 4 and parts[1] == "tasks" and parts[3] == "artifacts" and method == "GET":
        try:
            task = server.store.get_task(parts[2])
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown task {parts[2]}"}
        return HTTPStatus.OK, {"artifacts": server.store.list_artifacts(task["project_id"])}
    return None
