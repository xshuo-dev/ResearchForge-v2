"""Route handler for the research endpoints (P4).

Kept in its own module so ``server.py`` stays a router. The handler is a plain
function of (sidecar, method, parts, query, body) and never touches HTTP details.

Routes
------
``POST /v1/research/runs``            start a staged workflow run
``GET  /v1/research/runs``            list the runs this install has made
``GET  /v1/research/runs/<id>``       one run, including the pending review request
``POST /v1/research/runs/<id>/resume`` approve or reject the pending review
``POST /v1/research/runs/<id>/cancel`` mark the run cancelled
``POST /v1/research/commands``        run one external command under supervision
``GET  /v1/research/commands``        list supervised commands
``POST /v1/research/commands/<id>/cancel`` stop a command and verify its tree
``GET  /v1/research/capabilities``    list the registered research capabilities
``GET  /v1/research/capabilities/<id>`` one capability's full declaration
``POST /v1/research/capabilities/<id>/execute`` run a capability against real services
"""

from __future__ import annotations
import logging
import sys

from http import HTTPStatus
from typing import Any

from runtime.harness.projectfs import ProjectPathError
from runtime.research.runner import ResearchError
from runtime.research.registry import CapabilityError, ExecutionError



_log = logging.getLogger(__name__)
def handle_research(sidecar: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes) -> tuple[int, dict[str, Any]]:
    payload: dict[str, Any] = {}
    if body:
        try:
            import json

            payload = json.loads(body.decode("utf-8"))
        except Exception:  # noqa: BLE001  # noqa: BLE001 - sidecar boundary: an unexpected failure answers 500 and keeps serving
            _log.debug("suppressed exception at %s:%d: %s", __name__, 38, sys.exc_info()[1])
            return HTTPStatus.BAD_REQUEST, {"error": "body must be JSON"}
        if not isinstance(payload, dict):
            return HTTPStatus.BAD_REQUEST, {"error": "body must be a JSON object"}
    runner = sidecar.research

    try:
        if parts[2:3] == ["capabilities"]:
            registry = sidecar.capabilities
            if len(parts) == 3 and method == "GET":
                return HTTPStatus.OK, registry.describe()
            if len(parts) >= 4 and method == "GET":
                try:
                    return HTTPStatus.OK, {"capability": registry.get(parts[3]).to_dict()}
                except CapabilityError as error:
                    # a declared-but-unknown capability is a missing resource, not a bad request
                    return HTTPStatus.NOT_FOUND, {"error": str(error)}
            if len(parts) == 5 and parts[4] == "execute" and method == "POST":
                result = registry.execute(parts[3], **payload)
                return HTTPStatus.OK, {"capabilityId": parts[3], "result": result}

        if parts[2:3] == ["runs"]:
            if len(parts) == 3 and method == "GET":
                return HTTPStatus.OK, {"runs": runner.runs()}
            if len(parts) == 3 and method == "POST":
                project_id = str(payload.get("projectId", "")).strip()
                title = str(payload.get("title", "")).strip()
                degree = str(payload.get("degree", "undergraduate")).strip()
                dataset = payload.get("dataset")
                if not project_id:
                    return HTTPStatus.BAD_REQUEST, {"error": "projectId is required"}
                if not title:
                    return HTTPStatus.BAD_REQUEST, {"error": "title is required"}
                if not dataset:
                    return HTTPStatus.BAD_REQUEST, {"error": "dataset is required"}
                # the dataset must live inside the project: research never reads outside it
                from runtime.harness import projectfs

                resolved = projectfs.resolve_project_path(sidecar.store, project_id, str(dataset), must_exist=True)
                outcome = runner.start_workflow(project_id=project_id, title=title, degree=degree, dataset=resolved)
                return HTTPStatus.OK, {"run": outcome}

            if len(parts) >= 4:
                run_id = parts[3]
                if len(parts) == 4 and method == "GET":
                    return HTTPStatus.OK, {"run": runner.status(run_id)}
                if len(parts) == 5 and parts[4] == "resume" and method == "POST":
                    decision = str(payload.get("decision", "")).strip().lower()
                    if decision not in {"approve", "approved", "reject", "rejected"}:
                        return HTTPStatus.BAD_REQUEST, {"error": "decision must be approve or reject"}
                    return HTTPStatus.OK, {"run": runner.resume_workflow(run_id=run_id, decision=decision)}
                if len(parts) == 5 and parts[4] == "cancel" and method == "POST":
                    return HTTPStatus.OK, {"run": runner.cancel_workflow(run_id)}

        if parts[2:3] == ["commands"]:
            if len(parts) == 3 and method == "GET":
                return HTTPStatus.OK, {"commands": runner.commands()}
            if len(parts) == 3 and method == "POST":
                project_id = str(payload.get("projectId", "")).strip()
                argv = payload.get("argv")
                if not project_id:
                    return HTTPStatus.BAD_REQUEST, {"error": "projectId is required"}
                if not isinstance(argv, list) or not argv or not all(isinstance(item, str) for item in argv):
                    return HTTPStatus.BAD_REQUEST, {"error": "argv must be a list of strings"}
                timeout = float(payload.get("timeoutSeconds", 600.0))
                result = runner.run_command(project_id=project_id, argv=argv, timeout_seconds=timeout)
                return HTTPStatus.OK, {"command": result}
            if len(parts) == 5 and parts[4] == "cancel" and method == "POST":
                return HTTPStatus.OK, {"command": runner.cancel_command(parts[3])}
    except ProjectPathError as error:
        # a dataset outside the project is a bad request, never a server fault
        return HTTPStatus.BAD_REQUEST, {"error": str(error)}
    except ResearchError as error:
        message = str(error)
        status = HTTPStatus.NOT_FOUND if message.startswith("unknown") else HTTPStatus.BAD_REQUEST
        return status, {"error": message}
    except (CapabilityError, ExecutionError) as error:
        # a refusal from the capability layer is a bad request, with the real reason
        return HTTPStatus.BAD_REQUEST, {"error": str(error)}
    except Exception as error:  # noqa: BLE001 - boundary: never leak a traceback to the host
        _log.debug("suppressed exception at %s:%d: %s", __name__, 117, sys.exc_info()[1])
        return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"}

    return HTTPStatus.NOT_FOUND, {"error": "unknown research route"}


__all__ = ["handle_research"]
