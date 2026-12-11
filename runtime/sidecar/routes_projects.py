"""Routes extracted from Sidecar.handle(): one contiguous run of branches.

Returns a (status, payload) tuple when it owns the path, and None otherwise —
the caller then continues with the branches that stayed in server.py.
"""

from __future__ import annotations

from .boundary import BOUNDARY_EXCEPTIONS

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes, principal):
    if parts[1:] == ["projects"] and method == "GET":
        query_text = query.get("q", [""])[0]
        include_archived = query.get("includeArchived", ["0"])[0] == "1"
        try:
            user_id = str(server.rbac.resolve(principal)["user_id"])
            visible = server.rbac.visible_projects(user_id)
            if query_text.strip():
                projects = server.projects_service.search_projects(
                    query_text, include_archived=include_archived
                )
            else:
                projects = server.projects_service.list_projects(
                    include_archived=include_archived
                )
            if visible is not None:
                projects = [
                    item for item in projects
                    if str(item.get("project_id") or item.get("id") or "") in visible
                ]
            return HTTPStatus.OK, {
                "projects": projects
            }
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if parts[1:] == ["projects"] and method == "POST":
        payload = server._json(body)
        name = str(payload.get("name", "")).strip()
        # Two creation modes: a new folder under the workspace root (default),
        # or attaching a directory the operator already has on disk. Attaching
        # is an explicit, audited action: the chosen root is validated here and
        # every later file operation stays confined to it by projectfs.
        attach = payload.get("attachExisting") is True or payload.get("attach_existing") is True
        if attach:
            raw_root = str(payload.get("root") or "").strip()
            if not raw_root:
                return HTTPStatus.BAD_REQUEST, {
                    "error": "attaching a folder needs an absolute directory path"
                }
            candidate = Path(raw_root).expanduser()
            if not candidate.is_absolute():
                return HTTPStatus.BAD_REQUEST, {
                    "error": "the project root must be an absolute path"
                }
            real = Path(os.path.realpath(candidate))
            if not real.exists():
                return HTTPStatus.BAD_REQUEST, {
                    "error": "the chosen folder does not exist"
                }
            if not real.is_dir():
                return HTTPStatus.BAD_REQUEST, {
                    "error": "the chosen path is not a directory"
                }
            if real == Path(os.path.realpath(server.projects_root)):
                return HTTPStatus.BAD_REQUEST, {
                    "error": "pick a project folder inside the workspace, not the workspace itself"
                }
            if not name:
                name = real.name or "project"
            root = real
        else:
            if not name:
                return HTTPStatus.BAD_REQUEST, {"error": "project needs a name"}
            slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.lower())[:40]
            root = (server.projects_root / f"{slug or 'project'}-{os.urandom(3).hex()}").resolve()
            root.mkdir(parents=True, exist_ok=True)
            try:
                root.relative_to(server.projects_root.resolve())
            except ValueError:
                return HTTPStatus.BAD_REQUEST, {"error": "project root escapes the projects directory"}
        try:
            project = server.projects_service.create_project(
                name[:80],
                str(root),
                topic=str(payload.get("topic", "")),
                description=str(payload.get("description", "")),
                discipline=str(payload.get("discipline", "")),
                research_questions=[
                    str(q) for q in (payload.get("researchQuestions") or [])
                    or payload.get("research_questions") or []
                ] if isinstance(payload.get("researchQuestions") or payload.get("research_questions"), list) else None,
                scope=str(payload.get("scope", "")),
                method=str(payload.get("method", "")),
                tags=[str(t) for t in (payload.get("tags") or [])]
                if isinstance(payload.get("tags"), list) else None,
                members=[str(m) for m in (payload.get("members") or [])]
                if isinstance(payload.get("members"), list) else None,
                config=payload.get("config") if isinstance(payload.get("config"), dict) else None,
                goals=[str(g) for g in (payload.get("goals") or [])]
                if isinstance(payload.get("goals"), list) else None,
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        owner = str(server.rbac.resolve(principal)["user_id"])
        project_id_value = str(project.get("project_id") or project.get("id") or "")
        if project_id_value:
            server.rbac.grant(project_id_value, owner, "owner")
        if attach and project_id_value:
            server.projects_service.store.audit(
                "project_attach", {"projectId": project_id_value, "root": str(root)}
            )
        return HTTPStatus.OK, {"project": project}

    # RC9 research-project management routes.
    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "status" and method == "POST":
        try:
            project = server.projects_service.set_project_status(
                parts[2], str(server._json(body).get("status", ""))
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"project": project}

    if len(parts) == 3 and parts[1] == "projects" and method == "PATCH":
        body_json = server._json(body)
        rq = body_json.get("researchQuestions") or body_json.get("research_questions")
        gl = body_json.get("goals")
        try:
            project = server.projects_service.update_project(
                parts[2],
                name=body_json.get("name"),
                topic=body_json.get("topic"),
                description=body_json.get("description"),
                discipline=body_json.get("discipline"),
                scope=body_json.get("scope"),
                method=body_json.get("method"),
                research_questions=[str(q) for q in rq] if isinstance(rq, list) else None,
                tags=[str(t) for t in (body_json.get("tags") or [])]
                if isinstance(body_json.get("tags"), list) else None,
                members=[str(m) for m in (body_json.get("members") or [])]
                if isinstance(body_json.get("members"), list) else None,
                config=body_json.get("config") if isinstance(body_json.get("config"), dict) else None,
                goals=[str(g) for g in gl] if isinstance(gl, list) else None,
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"project": project}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "plan" and method == "GET":
        try:
            return HTTPStatus.OK, {"plan": server.projects_service.get_research_plan(parts[2])}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "phases" and method == "GET":
        try:
            return HTTPStatus.OK, {
                "phases": server.projects_service.list_phases(parts[2])
            }
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "milestones" and method == "GET":
        try:
            return HTTPStatus.OK, {
                "milestones": server.projects_service.list_milestones(parts[2])
            }
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    # RC9.3 knowledge base / literature collection routes.
    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "knowledge-base" and method == "GET":
        try:
            return HTTPStatus.OK, {
                "knowledgeBase": server.projects_service.get_knowledge_base(parts[2])
            }
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "collect" and method == "POST":
        payload = server._json(body)
        try:
            item = server.projects_service.add_to_collection(
                parts[2],
                title=str(payload.get("title", "")),
                authors=[str(a) for a in payload.get("authors") or []],
                doi=str(payload.get("doi", "")),
                year=payload.get("year"),
                url=str(payload.get("url", "")),
                source_id=str(payload.get("sourceId", "")),
                tags=[str(t) for t in payload.get("tags") or []],
                verification_state=str(payload.get("verificationState", "unverified")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"item": item}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "collect" and method == "DELETE":
        try:
            server.projects_service.remove_from_collection(parts[2], parts[4])
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}
        return HTTPStatus.OK, {"removed": parts[4]}

    if len(parts) == 6 and parts[1] == "projects" and parts[3] == "collect" and parts[5] == "tags" and method == "PUT":
        payload = server._json(body)
        try:
            item = server.projects_service.set_collection_tags(
                parts[2], parts[4], [str(t) for t in payload.get("tags") or []]
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}
        return HTTPStatus.OK, {"item": item}

    # RC22 literature interchange / semantic retrieval routes.
    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "zotero" and parts[4] == "import" and method == "POST":
        payload = server._json(body)
        try:
            raw = str(payload.get("cslJson", ""))
            if not raw:
                user_id = str(payload.get("userId", ""))
                api_key = str(payload.get("apiKey", ""))
                if not user_id or not api_key:
                    return HTTPStatus.BAD_REQUEST, {"error": "cslJson or both userId/apiKey are required"}
                from runtime.thesis.zotero import fetch_library_items  # type: ignore
                items, skipped = fetch_library_items(
                    user_id, api_key, limit=int(payload.get("limit", 100) or 100),
                    tag=(str(payload.get("tag")) or None),
                )
            else:
                from runtime.thesis.zotero import parse_csl_json  # type: ignore
                items, skipped = parse_csl_json(raw)
            added = []
            for item in items:
                added.append(server.projects_service.add_to_collection(
                    parts[2],
                    title=item.title, authors=item.creators, doi=item.doi, year=item.year,
                    url=item.url, source_id="zotero", tags=["zotero"],
                    verification_state="unverified",
                ))
            server.store.audit("zotero_import", {"projectId": parts[2], "imported": len(added), "skipped": len(skipped)})
            return HTTPStatus.OK, {"imported": len(added), "skipped": skipped, "items": added}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - ZoteroError/ProjectError carry real reasons
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "zotero" and parts[4] == "export" and method == "GET":
        try:
            from runtime.thesis.zotero import to_csl_json  # type: ignore
            rows = server.projects_service.list_collection(parts[2])
            return HTTPStatus.OK, {"format": "csl-json", "text": to_csl_json(rows), "records": len(rows)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "grobid" and parts[4] == "status" and method == "GET":
        try:
            from runtime.thesis.grobid import available  # type: ignore
            return HTTPStatus.OK, {"available": available(), "configured": bool(os.environ.get("RF_GROBID_URL", "").strip())}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "retrieval" and parts[4] == "index" and method == "POST":
        payload = server._json(body)
        kind = str(payload.get("kind") or "evidence")
        chunks = [(str(pair.get("chunkKey", "")), str(pair.get("text", ""))) for pair in payload.get("chunks") or [] if isinstance(pair, dict)]
        if not chunks:
            return HTTPStatus.BAD_REQUEST, {"error": "chunks must be a non-empty array of {chunkKey,text}"}
        try:
            result = server.retrieval.index_many(parts[2], kind, chunks)
            server.store.audit("semantic_index", {"projectId": parts[2], "kind": kind, "count": len(chunks)})
            return HTTPStatus.OK, result
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "retrieval" and parts[4] == "search" and method == "POST":
        payload = server._json(body)
        kind = str(payload.get("kind") or "evidence")
        query = str(payload.get("query", ""))
        if not query.strip():
            return HTTPStatus.BAD_REQUEST, {"error": "query is required"}
        texts = {str(key): str(value) for key, value in (payload.get("texts") or {}).items()}
        try:
            result = server.retrieval.search(parts[2], kind, query, limit=int(payload.get("limit", 8) or 8), texts=texts)
            return HTTPStatus.OK, result
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    # RC13 literature search / DOI / search-history routes.
    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "search" and method == "POST":
        payload = server._json(body)
        try:
            result = server.projects_service.search_literature(
                parts[2],
                str(payload.get("query", "")),
                providers=[str(p) for p in payload.get("providers") or []] or None,
                limit=int(payload.get("limit", 10) or 10),
                collect=bool(payload.get("collect", False)),
                strategy=str(payload.get("strategy", "keyword")),
                keywords=[str(k) for k in payload.get("keywords") or []] or None,
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"search": result}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "doi" and method == "POST":
        payload = server._json(body)
        try:
            result = server.projects_service.fetch_literature_by_doi(
                parts[2],
                str(payload.get("doi", "")),
                providers=[str(p) for p in payload.get("providers") or []] or None,
                collect=bool(payload.get("collect", False)),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"fetch": result}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "search-history" and method == "GET":
        try:
            history_limit = int(query.get("limit", ["100"])[0] or 100)
            history = server.projects_service.list_search_history(parts[2], limit=history_limit)
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"history": history}

    # RC13.4 document upload / parse route. The document is uploaded as base64 in the
    # JSON body, written into the project workspace, parsed for real, and integrated.
    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "literature" and parts[4] == "upload" and method == "POST":
        payload = server._json(body)
        import base64

        kind = str(payload.get("kind", "")).lower()
        if kind not in {"pdf", "docx"}:
            return HTTPStatus.BAD_REQUEST, {"error": "kind must be 'pdf' or 'docx'"}
        encoded = str(payload.get("data", ""))
        try:
            data = base64.b64decode(encoded, validate=True)
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": f"invalid base64 document: {error}"}
        try:
            result = server.document_import.import_document(
                parts[2],
                kind=kind,
                data=data,
                filename=str(payload.get("filename", "")),
                doi=str(payload.get("doi", "")),
                url=str(payload.get("url", "")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
        return HTTPStatus.OK, {"document": result.describe()}

    # RC13.5 literature reading route over a collection item's real text/abstract.
    if len(parts) == 6 and parts[1] == "projects" and parts[3] == "literature" and parts[5] == "read" and method == "POST":
        payload = server._json(body)
        try:
            reading = server.projects_service.read_literature(
                parts[2],
                parts[4],
                text=str(payload.get("text", "")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}
        return HTTPStatus.OK, {"reading": reading}

    # RC13.5/RC13.6 literature notes scoped to a collection item.
    if len(parts) == 6 and parts[1] == "projects" and parts[3] == "collect" and parts[5] == "notes":
        try:
            if method == "GET":
                note = server.projects_service.list_literature_notes(parts[2], parts[4])
                return HTTPStatus.OK, {"notes": note}
            if method == "POST":
                payload = server._json(body)
                entry = server.projects_service.add_literature_note(
                    parts[2],
                    parts[4],
                    body=str(payload.get("body", "")),
                    kind=str(payload.get("kind", "note")),
                )
                return HTTPStatus.OK, {"note": entry}
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown collection item {parts[4]}"}

    if len(parts) == 7 and parts[1] == "projects" and parts[3] == "collect" and parts[5] == "notes":
        payload = server._json(body) if method == "PUT" else {}
        try:
            if method == "PUT":
                note = server.projects_service.update_literature_note(
                    parts[2], parts[4], parts[6],
                    body=str(payload.get("body", "")),
                    kind=str(payload.get("kind")) if payload.get("kind") else None,
                )
                return HTTPStatus.OK, {"note": note}
            if method == "DELETE":
                server.projects_service.remove_literature_note(parts[2], parts[4], parts[6])
                return HTTPStatus.OK, {"removed": parts[6]}
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown note {parts[6]}"}

    # RC16 data analysis routes: dataset import, isolated analysis, statistics, runs, artifacts.
    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "datasets":
        if method == "GET":
            try:
                items = server.data_analysis.list_datasets(parts[2])
            except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
                return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
            return HTTPStatus.OK, {"datasets": items}
        if method == "POST":
            payload = server._json(body)
            import base64
            encoded = str(payload.get("data", ""))
            try:
                raw = base64.b64decode(encoded, validate=True)
            except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
                return HTTPStatus.BAD_REQUEST, {"error": f"invalid base64 dataset: {error}"}
            try:
                record = server.data_analysis.import_dataset(
                    parts[2],
                    str(payload.get("filename", "")),
                    raw,
                    kind=(str(payload.get("kind")) if payload.get("kind") else None),
                    created_by=str(payload.get("created_by", "")),
                )
            except ProjectError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
                return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
            return HTTPStatus.OK, {"dataset": record}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "run" and method == "POST":
        payload = server._json(body)
        try:
            run = server.data_analysis.run_analysis(
                parts[2],
                str(payload.get("dataset_id", "")),
                str(payload.get("code", "")),
                timeout=float(payload.get("timeout", 30) or 30),
                created_by=str(payload.get("created_by", "")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
        return HTTPStatus.OK, {"run": run}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "stats" and method == "POST":
        payload = server._json(body)
        stats_kind = str(payload.get("stats_kind", "descriptive"))
        dataset_id = str(payload.get("dataset_id", ""))
        try:
            if stats_kind == "descriptive":
                run = server.data_analysis.descriptive_statistics(
                    parts[2], dataset_id,
                    [str(c) for c in payload.get("columns") or []] or None,
                )
            elif stats_kind == "correlation":
                run = server.data_analysis.correlation(
                    parts[2], dataset_id,
                    str(payload.get("column_x", "")), str(payload.get("column_y", "")),
                )
            elif stats_kind == "ttest":
                run = server.data_analysis.t_test_independent(
                    parts[2], dataset_id,
                    str(payload.get("value_column", "")), str(payload.get("group_column", "")),
                    str(payload.get("group_a", "")), str(payload.get("group_b", "")),
                )
            elif stats_kind == "histogram":
                run = server.data_analysis.plot_histogram(
                    parts[2], dataset_id, str(payload.get("column", "")),
                )
            else:
                return HTTPStatus.BAD_REQUEST, {"error": f"unknown stats_kind: {stats_kind}"}
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS as error:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.BAD_REQUEST, {"error": f"{type(error).__name__}: {error}"}
        return HTTPStatus.OK, {"run": run}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "runs" and method == "GET":
        try:
            runs = server.data_analysis.list_runs(
                parts[2], dataset_id=(query.get("dataset_id", [None])[0] or None)
            )
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"runs": runs}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "analysis" and parts[4] == "analysis-artifacts" and method == "GET":
        try:
            analysis_artifacts = server.data_analysis.list_artifacts(
                parts[2], run_id=(query.get("run_id", [None])[0] or None)
            )
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"artifacts": analysis_artifacts}

    # RC9.4 progress tracking + research log routes.
    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "progress" and method == "GET":
        try:
            return HTTPStatus.OK, {"progress": server.projects_service.get_progress(parts[2])}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "logs" and method == "GET":
        try:
            return HTTPStatus.OK, {"logs": server.projects_service.list_logs(parts[2])}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "log" and method == "POST":
        payload = server._json(body)
        try:
            entry = server.projects_service.add_log_entry(
                parts[2],
                str(payload.get("event", "")),
                message=str(payload.get("message", "")),
                detail=payload.get("detail") or {},
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"entry": entry}

    # RC9.5 project export / import, snapshots and version view.
    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "export" and method == "GET":
        try:
            return HTTPStatus.OK, {"project": server.projects_service.export_project(parts[2])}
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 3 and parts[1] == "projects" and parts[2] == "import" and method == "POST":
        payload = server._json(body)
        try:
            project = server.projects_service.import_project(
                payload,
                new_project_id=str(payload.get("newProjectId") or ""),
                root=str(payload.get("root") or ""),
                overwrite=bool(payload.get("overwrite")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        return HTTPStatus.OK, {"project": project}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "import" and method == "POST":
        payload = server._json(body)
        try:
            project = server.projects_service.import_project(
                payload,
                new_project_id=parts[2],
                root="",
                overwrite=bool(payload.get("overwrite")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"project": project}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "snapshot" and method == "POST":
        try:
            snapshot = server.projects_service.create_snapshot(
                parts[2], label=str(server._json(body).get("label", ""))
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"snapshot": snapshot}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "snapshots" and method == "GET":
        try:
            return HTTPStatus.OK, {
                "snapshots": server.projects_service.list_snapshots(parts[2])
            }
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 6 and parts[1] == "projects" and parts[3] == "snapshot" and parts[5] == "restore" and method == "POST":
        try:
            project = server.projects_service.restore_snapshot(parts[2], parts[4])
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown snapshot {parts[4]}"}
        return HTTPStatus.OK, {"project": project}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "versions" and method == "GET":
        try:
            return HTTPStatus.OK, {"versions": server.projects_service.list_versions(parts[2])}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "archive" and method == "POST":
        # RC9.1 archive. A project archived here is the same lifecycle state the service enforces.
        try:
            project = server.projects_service.archive_project(parts[2])
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"project": project}

    # RC12.1 project search, clone, memory, risks and budget.
    if len(parts) == 3 and parts[1] == "projects" and parts[2] == "clone" and method == "POST":
        payload = server._json(body)
        source_id = str(payload.get("projectId") or "").strip()
        if not source_id:
            return HTTPStatus.BAD_REQUEST, {"error": "projectId must not be empty"}
        try:
            clone = server.projects_service.clone_project(source_id, name=str(payload.get("name", "")))
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {source_id}"}
        return HTTPStatus.OK, {"project": clone}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "context" and method == "GET":
        try:
            return HTTPStatus.OK, {"context": server.projects_service.project_context(parts[2])}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "memory" and method == "GET":
        kind = query.get("kind", [None])[0]
        try:
            return HTTPStatus.OK, {
                "memories": server.projects_service.list_memories(parts[2], kind=kind or None)
            }
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "memory" and method == "POST":
        payload = server._json(body)
        try:
            memory = server.projects_service.add_memory(
                parts[2],
                str(payload.get("kind", "")),
                str(payload.get("body", "")),
                title=str(payload.get("title", "")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"memory": memory}

    if len(parts) == 5 and parts[1] == "projects" and parts[3] == "memory" and method == "PUT":
        payload = server._json(body)
        try:
            memory = server.projects_service.update_memory(
                parts[2], parts[4],
                title=payload.get("title"), body=payload.get("body"),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project memory {parts[4]}"}
        return HTTPStatus.OK, {"memory": memory}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "risks" and method == "GET":
        status = query.get("status", [None])[0]
        try:
            return HTTPStatus.OK, {
                "risks": server.projects_service.list_risks(parts[2], status=status or None)
            }
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "risks" and method == "POST":
        payload = server._json(body)
        try:
            risk = server.projects_service.add_risk(
                parts[2],
                str(payload.get("title", "")),
                detail=str(payload.get("detail", "")),
                severity=str(payload.get("severity", "medium")),
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}
        return HTTPStatus.OK, {"risk": risk}

    if len(parts) == 6 and parts[1] == "projects" and parts[3] == "risks" and parts[5] == "status" and method == "PUT":
        payload = server._json(body)
        try:
            risk = server.projects_service.set_risk_status(
                parts[2], parts[4], str(payload.get("status", ""))
            )
        except ProjectError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project risk {parts[4]}"}
        return HTTPStatus.OK, {"risk": risk}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "budget" and method == "GET":
        try:
            progress = server.projects_service.get_progress(parts[2])
            return HTTPStatus.OK, {"budget": progress["budget"]}
        except BOUNDARY_EXCEPTIONS:  # boundary - policy: runtime/sidecar/boundary.py
            return HTTPStatus.NOT_FOUND, {"error": f"unknown project {parts[2]}"}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "pdf" and method == "GET":
        project_id = parts[2]
        try:
            rel = query.get("rel", [""])[0]
            target = projectfs.resolve_project_path(server.store, project_id, rel, must_exist=True)
            document = parse_pdf(target, name=rel)
            payload = document.describe(paragraph_limit=80)
            # `describe()` reports a paragraph *count*; the reader contract
            # (`PdfPageView`) needs the paragraphs themselves. Without this the
            # reading pane said "0 段" while anchors proved text existed.
            payload["paragraphs"] = [
                {
                    "page": paragraph.anchor.page,
                    "offset": paragraph.anchor.offset,
                    "text": paragraph.text,
                }
                for paragraph in document.paragraphs[:80]
            ]
            payload["paragraphCount"] = len(document.paragraphs)
            payload["anchors"] = [
                {
                    "page": paragraph.anchor.page,
                    "offset": paragraph.anchor.offset,
                    "rect": paragraph.anchor.rect,
                    "text": paragraph.text[:200],
                }
                for paragraph in document.paragraphs[:80]
            ]
            payload["projectId"] = project_id
            return HTTPStatus.OK, payload
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except PdfError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) == 4 and parts[1] == "projects" and parts[3] == "pdf-bytes" and method == "GET":
        # The reading workspace renders the original page layout with pdf.js, which
        # needs the real file bytes. The sidecar never rasterises the PDF itself, so
        # no PDF engine or embedded JavaScript runs on the host.
        project_id = parts[2]
        try:
            rel = query.get("rel", [""])[0]
            target = projectfs.resolve_project_path(server.store, project_id, rel, must_exist=True)
            if target.suffix.lower() != ".pdf":
                return HTTPStatus.BAD_REQUEST, {"error": "only .pdf files can be used as a page source"}
            size = target.stat().st_size
            if size > MAX_PDF_READER_BYTES:
                return HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {
                    "error": (
                        f"this PDF is {size} bytes; the reader loads at most "
                        f"{MAX_PDF_READER_BYTES} bytes so the window stays responsive"
                    )
                }
            import base64

            encoded = base64.b64encode(target.read_bytes()).decode("ascii")
            return HTTPStatus.OK, {
                "rel": rel,
                "bytes": size,
                "mime": "application/pdf",
                "dataBase64": encoded,
            }
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) >= 4 and parts[1] == "projects" and parts[3] == "files" and method == "GET":
        project_id = parts[2]
        try:
            return HTTPStatus.OK, {"projectId": project_id, "files": projectfs.list_project_files(server.store, project_id)}
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) >= 4 and parts[1] == "projects" and parts[3] == "file":
        project_id = parts[2]
        try:
            if method == "GET":
                rel = query.get("rel", [""])[0]
                target = projectfs.resolve_project_path(server.store, project_id, rel, must_exist=True)
                if target.is_dir():
                    return HTTPStatus.BAD_REQUEST, {"error": "path is a directory"}
                return HTTPStatus.OK, server._preview(project_id, target, rel)
            if method == "POST":
                payload = server._json(body)
                rel = str(payload.get("rel", ""))
                text = str(payload.get("text", ""))
                if server._write_mode() == "always":
                    approval = server._queue_write(project_id, "write", rel, text)
                    return HTTPStatus.ACCEPTED, {
                        "approvalId": approval["approval_id"],
                        "status": "pending",
                        "rel": rel,
                        "message": "this workspace requires approval before a file is written",
                    }
                target = projectfs.resolve_project_path(server.store, project_id, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
                server.store.audit("project_write", {"projectId": project_id, "rel": rel, "bytes": len(text)})
                return HTTPStatus.OK, {"written": rel, "bytes": len(text)}
            if method == "PUT":
                payload = server._json(body)
                rel = str(payload.get("rel", ""))
                to = str(payload.get("to", ""))
                if server._write_mode() == "always":
                    approval = server._queue_write(project_id, "rename", rel, None, to)
                    return HTTPStatus.ACCEPTED, {"approvalId": approval["approval_id"], "status": "pending", "rel": rel}
                source = projectfs.resolve_project_path(server.store, project_id, rel, must_exist=True)
                destination = projectfs.resolve_project_path(server.store, project_id, to)
                destination.parent.mkdir(parents=True, exist_ok=True)
                source.replace(destination)
                server.store.audit("project_rename", {"projectId": project_id, "from": rel, "to": to})
                return HTTPStatus.OK, {"renamed": to}
            if method == "DELETE":
                rel = query.get("rel", [""])[0]
                if server._write_mode() == "always":
                    projectfs.resolve_project_path(server.store, project_id, rel, must_exist=True)
                    approval = server._queue_write(project_id, "delete", rel, None)
                    return HTTPStatus.ACCEPTED, {"approvalId": approval["approval_id"], "status": "pending", "rel": rel}
                target = projectfs.resolve_project_path(server.store, project_id, rel, must_exist=True)
                target.unlink()
                server.store.audit("project_delete", {"projectId": project_id, "rel": rel})
                return HTTPStatus.OK, {"deleted": rel}
            return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "unsupported method"}
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except OSError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}

    if len(parts) >= 4 and parts[1] == "projects" and parts[3] == "artifacts" and method == "GET":
        project_id = parts[2]
        run_id = query.get("run", [None])[0]
        try:
            projectfs.project_root(server.store, project_id)
        except projectfs.ProjectPathError as error:
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        report = artifacts.verify_artifacts(server.store, project_id, run_id)
        return HTTPStatus.OK, report

    return None
