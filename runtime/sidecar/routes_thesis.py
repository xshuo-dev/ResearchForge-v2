"""Moved out of server.py; `server` is the Sidecar instance."""

from __future__ import annotations

from typing import Any

from . import server as _server

globals().update({key: value for key, value in vars(_server).items() if not key.startswith('__')})

def handle(server: Any, method: Any, parts: Any, query: Any, body: Any):
    """Body of Sidecar._thesis."""
    """Thesis routes; every refusal carries the real reason from the service layer."""

    def fail(error: Exception) -> tuple[int, dict[str, Any]]:
        text = str(error)
        status = HTTPStatus.NOT_FOUND if "unknown project" in text or "no thesis workspace" in text else HTTPStatus.BAD_REQUEST
        return status, {"error": text}

    try:
        if parts[1:] == ["thesis"] and method == "GET":
            return HTTPStatus.OK, {"projects": server.store.list_thesis_projects()}
        if parts[1:] == ["thesis"] and method == "POST":
            payload = server._json(body)
            result = server.thesis.create(
                str(payload.get("projectId", "")),
                str(payload.get("title", "")),
                degree=str(payload.get("degree") or "undergraduate"),
                discipline=str(payload.get("discipline") or ""),
                school=str(payload.get("school") or ""),
            )
            return HTTPStatus.OK, result
        if len(parts) < 3 or parts[1] != "thesis":
            return HTTPStatus.NOT_FOUND, {"error": "unknown route"}
        project_id = parts[2]
        rest = parts[3:]
        if not rest and method == "GET":
            return HTTPStatus.OK, server.thesis.load(project_id)
        if rest == ["chapter"] and method == "PUT":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.update_chapter(
                project_id, str(payload.get("chapterId", "")), str(payload.get("body") or "")
            )
        if rest == ["template"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.set_template(project_id, str(payload.get("path", "")))
        if rest == ["export"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.export(
                project_id,
                stem=str(payload.get("stem") or "thesis"),
                force_fallback=bool(payload.get("forceFallback")),
                format=str(payload.get("format") or "docx"),
            )
        if rest == ["claims"] and method == "GET":
            return HTTPStatus.OK, server.thesis.claims(project_id)
        if rest == ["claims"] and method == "POST":
            return HTTPStatus.OK, server.thesis.add_claim(project_id, server._json(body))
        if rest == ["comments"] and method == "GET":
            return HTTPStatus.OK, {"comments": server.thesis.comments(project_id)}
        if rest == ["comments"] and method == "POST":
            return HTTPStatus.OK, {"comment": server.thesis.add_comment(project_id, server._json(body))}
        if len(rest) == 3 and rest[0] == "comments" and rest[2] == "resolve" and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, {
                "comment": server.thesis.resolve_comment(
                    project_id, rest[1], str(payload.get("state", "")), str(payload.get("resolution") or "")
                )
            }
        if rest == ["search"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.search(
                project_id,
                str(payload.get("query", "")),
                provider=str(payload.get("provider") or "crossref"),
                limit=int(payload.get("limit") or 5),
            )
        if rest == ["verify"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.verify(
                project_id,
                [str(key) for key in payload.get("keys") or []],
                provider=str(payload.get("provider") or "crossref"),
            )
        if rest == ["records"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.import_records(
                project_id, str(payload.get("text") or ""), str(payload.get("format") or "bibtex")
            )
        if rest == ["records"] and method == "GET":
            fmt = (query.get("format") or ["bibtex"])[0]
            return HTTPStatus.OK, {"format": fmt, "text": server.thesis.export_records(project_id, fmt)}
        if rest == ["diff"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.diff(
                project_id, str(payload.get("chapterId", "")), str(payload.get("before") or "")
            )
        if rest == ["outline"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.outline(
                project_id, str(payload.get("requirement") or "")
            )
        if len(rest) == 3 and rest[0] == "chapters" and rest[2] == "write" and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.thesis.write_chapter(
                project_id,
                rest[1],
                str(payload.get("requirement") or ""),
                mode=str(payload.get("mode") or "draft"),
                instruction=str(payload.get("instruction") or ""),
                use_literature=bool(payload.get("useLiterature")),
                save=bool(payload.get("save")),
            )
        if (
            len(rest) == 3
            and rest[0] == "chapters"
            and rest[2] == "versions"
            and method == "GET"
        ):
            return HTTPStatus.OK, {
                "versions": [
                    _thesis_version_json(row)
                    for row in server.thesis.chapter_versions(project_id, rest[1])
                ]
            }
        if (
            len(rest) == 4
            and rest[0] == "chapters"
            and rest[2] == "versions"
            and method == "GET"
        ):
            return HTTPStatus.OK, {
                "version": _thesis_version_json(
                    server.thesis.chapter_version(project_id, rest[1], rest[3])
                )
            }
        if (
            len(rest) == 5
            and rest[0] == "chapters"
            and rest[2] == "versions"
            and rest[4] == "restore"
            and method == "POST"
        ):
            return HTTPStatus.OK, {
                "restored": server.thesis.restore_chapter_version(
                    project_id, rest[1], rest[3]
                )
            }
        if rest == ["writing-runs"] and method == "GET":
            chapter = (query.get("chapterId") or [None])[0]
            limit = int((query.get("limit") or ["100"])[0] or 100)
            return HTTPStatus.OK, {
                "runs": [
                    _thesis_writing_run_json(row)
                    for row in server.thesis.writing_runs(
                        project_id, chapter_id=chapter or None, limit=limit
                    )
                ]
            }
        if rest == ["quality-gate"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, {
                "gate": server.quality_gate.run(
                    project_id,
                    paper_ref=str(payload.get("paperRef") or ""),
                    require_verified_citations=bool(
                        payload.get("requireVerifiedCitations")
                    ),
                    min_quality_score=(
                        float(payload["minQualityScore"])
                        if payload.get("minQualityScore") is not None
                        else None
                    ),
                    created_by=str(payload.get("createdBy") or ""),
                )
            }
        if rest == ["quality-gate", "runs"] and method == "GET":
            limit = int((query.get("limit") or ["50"])[0] or 50)
            return HTTPStatus.OK, {
                "runs": server.quality_gate.list_runs(project_id, limit=limit)
            }
        if (
            len(rest) == 3
            and rest[0] == "quality-gate"
            and rest[1] == "runs"
            and method == "GET"
        ):
            return HTTPStatus.OK, {
                "run": server.quality_gate.get_run(project_id, rest[2])
            }
        if rest == ["collaboration", "review"] and method == "POST":
            payload = server._json(body)
            roles = payload.get("roles")
            if roles is not None and not isinstance(roles, list):
                raise ValueError("roles must be a list of reviewer roles")
            return HTTPStatus.OK, server.collaboration.run_review(
                project_id,
                paper_ref=str(payload.get("paperRef") or ""),
                roles=[str(role) for role in roles] if roles else None,
                max_workers=(
                    int(payload["maxWorkers"])
                    if payload.get("maxWorkers") is not None
                    else None
                ),
                max_retries=(
                    int(payload["maxRetries"])
                    if payload.get("maxRetries") is not None
                    else None
                ),
                created_by=str(payload.get("createdBy") or ""),
            )
        if rest == ["collaboration", "runs"] and method == "GET":
            limit = int((query.get("limit") or ["50"])[0] or 50)
            return HTTPStatus.OK, {
                "runs": server.collaboration.list_runs(project_id, limit=limit)
            }
        if (
            len(rest) == 3
            and rest[0] == "collaboration"
            and rest[1] == "runs"
            and method == "GET"
        ):
            return HTTPStatus.OK, server.collaboration.get_run(project_id, rest[2])
        if rest == ["research-loop"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, server.research_loop.start(
                project_id,
                topic=str(payload.get("topic") or ""),
                paper_ref=str(payload.get("paperRef") or ""),
                export_format=str(payload.get("format") or "docx"),
                created_by=str(payload.get("createdBy") or ""),
            )
        if (
            len(rest) == 4
            and rest[0] == "research-loop"
            and rest[1] == "runs"
            and rest[3] == "resume"
            and method == "POST"
        ):
            return HTTPStatus.OK, server.research_loop.resume(project_id, rest[2])
        if rest == ["research-loop", "runs"] and method == "GET":
            limit = int((query.get("limit") or ["50"])[0] or 50)
            return HTTPStatus.OK, {
                "runs": server.research_loop.list_runs(project_id, limit=limit)
            }
        if (
            len(rest) == 3
            and rest[0] == "research-loop"
            and rest[1] == "runs"
            and method == "GET"
        ):
            return HTTPStatus.OK, server.research_loop.get_run(project_id, rest[2])
        # ---- RC6.1 evidence graph: read + write over the real service ----
        if rest == ["graph", "claims"] and method == "GET":
            return HTTPStatus.OK, {"claims": server.graph.list_claims(project_id)}
        if rest == ["graph", "claims"] and method == "POST":
            payload = server._json(body)
            return HTTPStatus.OK, {
                "claim": server.graph.create_claim(
                    project_id,
                    str(payload.get("text") or ""),
                    claim_id=str(payload.get("claimId") or ""),
                    kind=str(payload.get("kind") or "statement"),
                    confidence=float(payload.get("confidence") or 0.0),
                    created_by=str(payload.get("createdBy") or ""),
                )
            }
        if (
            len(rest) == 3
            and rest[0] == "graph"
            and rest[1] == "claims"
            and method == "GET"
        ):
            return HTTPStatus.OK, {
                "claim": server.graph.get_claim(project_id, rest[2])
            }
        if (
            len(rest) == 4
            and rest[0] == "graph"
            and rest[1] == "claims"
            and rest[3] == "graph"
            and method == "GET"
        ):
            return HTTPStatus.OK, server.graph.get_claim_graph(project_id, rest[2])
        if (
            len(rest) == 4
            and rest[0] == "graph"
            and rest[1] == "claims"
            and rest[3] == "trace"
            and method == "GET"
        ):
            return HTTPStatus.OK, server.graph.trace_claim_to_source(project_id, rest[2])
        if (
            len(rest) == 4
            and rest[0] == "graph"
            and rest[1] == "claims"
            and rest[3] == "evidence"
            and method == "POST"
        ):
            payload = server._json(body)
            return HTTPStatus.OK, {
                "link": server.graph.link_claim_evidence(
                    project_id,
                    rest[2],
                    str(payload.get("evidenceId") or ""),
                    str(payload.get("support") or "supports"),
                )
            }
        if rest == ["graph", "sources"] and method == "GET":
            return HTTPStatus.OK, {"sources": server.graph.list_sources(project_id)}
        if rest == ["graph", "sources"] and method == "POST":
            payload = server._json(body)
            authors = payload.get("authors")
            if authors is not None and not isinstance(authors, list):
                raise ValueError("authors must be a list of names")
            return HTTPStatus.OK, {
                "source": server.graph.create_source(
                    project_id,
                    str(payload.get("kind") or "article"),
                    title=str(payload.get("title") or ""),
                    authors=[str(name) for name in authors] if authors else None,
                    doi=str(payload.get("doi") or ""),
                    url=str(payload.get("url") or ""),
                    year=(
                        int(payload["year"])
                        if payload.get("year") is not None
                        else None
                    ),
                    doi_verification=str(
                        payload.get("doiVerification") or "unverified"
                    ),
                    doi_source=str(payload.get("doiSource") or ""),
                    confidence=float(payload.get("confidence") or 0.0),
                    source_id=str(payload.get("sourceId") or ""),
                    created_by=str(payload.get("createdBy") or ""),
                )
            }
        if (
            len(rest) == 4
            and rest[0] == "graph"
            and rest[1] == "sources"
            and rest[3] == "evidence"
            and method == "GET"
        ):
            return HTTPStatus.OK, {
                "evidence": server.graph.get_source_evidence(project_id, rest[2])
            }
        if rest == ["graph", "evidence"] and method == "GET":
            return HTTPStatus.OK, {"evidence": server.graph.list_evidence(project_id)}
        if rest == ["graph", "evidence"] and method == "POST":
            payload = server._json(body)
            extensions = payload.get("extensions")
            if extensions is not None and not isinstance(extensions, dict):
                raise ValueError("extensions must be an object")
            return HTTPStatus.OK, {
                "evidence": server.graph.create_evidence(
                    project_id,
                    str(payload.get("quote") or ""),
                    evidence_id=str(payload.get("evidenceId") or ""),
                    confidence=float(payload.get("confidence") or 0.0),
                    created_by=str(payload.get("createdBy") or ""),
                    extensions=extensions,
                )
            }
        if (
            len(rest) == 4
            and rest[0] == "graph"
            and rest[1] == "evidence"
            and rest[3] == "sources"
            and method == "POST"
        ):
            payload = server._json(body)
            return HTTPStatus.OK, {
                "link": server.graph.link_evidence_source(
                    project_id, rest[2], str(payload.get("sourceId") or "")
                )
            }
        if (
            len(rest) == 4
            and rest[0] == "graph"
            and rest[1] == "evidence"
            and rest[3] == "verify"
            and method == "POST"
        ):
            payload = server._json(body)
            detail = payload.get("detail")
            if detail is not None and not isinstance(detail, dict):
                raise ValueError("detail must be an object")
            return HTTPStatus.OK, {
                "verification": server.graph.verify_evidence(
                    project_id,
                    rest[2],
                    str(payload.get("status") or ""),
                    str(payload.get("method") or ""),
                    claim_id=str(payload.get("claimId") or ""),
                    detail=detail,
                    verifier=str(payload.get("verifier") or ""),
                )
            }
        if rest == ["graph", "verifications"] and method == "GET":
            claim = (query.get("claimId") or [None])[0]
            return HTTPStatus.OK, {
                "verifications": server.graph.list_verifications(
                    project_id, claim_id=claim or None
                )
            }
    except ThesisServiceError as error:
        return fail(error)
    except StoreError as error:
        return fail(error)
    except ValueError as error:
        return fail(error)
    return HTTPStatus.NOT_FOUND, {"error": "unknown thesis route"}

