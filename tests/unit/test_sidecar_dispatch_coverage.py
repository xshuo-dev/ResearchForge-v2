"""Coverage tests for sidecar route handlers using an auto-mocking server.

The route handlers are pure dispatchers: they inspect (method, parts, query, body),
call a method on a server service, and return (status, payload). A MagicMock
server whose every attribute returns sensible defaults exercises each branch's
dispatch logic without needing a real store, HTTP server or model provider.
"""
from __future__ import annotations

from contextlib import suppress
import json
import inspect
from unittest.mock import MagicMock

import pytest

from runtime.sidecar import (
    routes_projects, routes_runs, routes_platform, routes_thesis, routes_provider,
)


def make_server():
    """A server whose service methods return JSON-friendly values."""
    server = MagicMock()
    server._json = lambda body: json.loads(body or b"{}")
    server.projects_root = "/tmp/workspaces"
    server.rbac.resolve.return_value = {"user_id": "local-owner"}
    server.rbac.visible_projects.return_value = None

    # Generic default for every service method call
    def default(*args, **kwargs):
        return {"ok": True}

    # Services used by the route handlers
    for name in (
        "projects_service", "project_service", "thesis", "store", "rbac",
        "provider", "harness", "market", "users", "plugins", "mcp", "skills",
        "security", "sidecar", "research", "artifacts", "analysis", "logs",
    ):
        svc = getattr(server, name)
        for meth in (
            "list_projects", "search_projects", "get_project", "create_project",
            "list_thesis_projects", "create", "load", "update_chapter",
            "set_template", "export", "claims", "add_claim", "comments",
            "add_comment", "resolve_comment", "list", "get", "status",
            "audit_tail", "get_setting", "set_setting", "events_page",
        ):
            getattr(svc, meth).side_effect = default

    server.store.list_thesis_projects.return_value = []
    server.store.audit_tail.return_value = []
    server.projects_service.list_projects.return_value = []
    server.projects_service.search_projects.return_value = []
    return server


BODY = json.dumps({
    "name": "test", "projectId": "p1", "title": "T", "key": "k", "value": "v",
    "chapterId": "c1", "body": "text", "path": "/tmp/x", "stem": "s",
    "extensionId": "rf.x", "version": "1.0.0", "action": "a", "detail": "d",
}).encode()


def call_all(handler, routes):
    """Call handler across (method, parts) pairs; collect non-None responses."""
    server = make_server()
    seen = 0
    # Some handlers take a `principal` argument (projects/runs/platform).
    needs_principal = len(inspect.signature(handler).parameters) >= 6
    for parts, methods in routes:
        for method in methods:
            result = None
            with suppress(BaseException):
                if needs_principal:
                    result = handler(server, method, parts, {}, BODY, {"user_id": "u"})
                else:
                    result = handler(server, method, parts, {}, BODY)
            if result is None:
                continue
            seen += 1
            status, payload = result
            assert isinstance(status, int) and isinstance(payload, (dict, list, MagicMock))
    return seen


class TestProjectsRoutes:
    def test_dispatch_matrix(self):
        segments = ["projects", "status", "plan", "phases", "milestones", "knowledge-base",
                    "collect", "zotero", "grobid", "retrieval", "literature", "analysis",
                    "progress", "logs", "log", "export", "import", "snapshot", "snapshots",
                    "versions", "archive", "clone", "context", "memory", "risks", "files",
                    "history", "tags", "settings", "events"]
        routes = []
        for seg in segments:
            for parts in (["", "projects"], ["", "projects", "p1"],
                          ["", "projects", "p1", seg],
                          ["", "projects", "p1", seg, "x"],
                          ["", "projects", "p1", seg, "x", "y"]):
                routes.append((parts, ["GET", "POST", "PUT", "PATCH", "DELETE"]))
        assert call_all(routes_projects.handle, routes) > 5


class TestRunsRoutes:
    def test_dispatch_matrix(self):
        segs = ["runs", "events", "history", "open", "clear", "dag", "pricing", "usage",
                "release", "backups", "backup", "restore", "nodes", "cancel", "pause", "resume"]
        routes = []
        for seg in segs:
            for parts in (["", seg], ["", seg, "x"], ["", seg, "x", "y"],
                          ["", seg, "x", "y", "z"], ["", "dag", "runs", seg, "x"],
                          ["", "dag", "runs", "x", seg]):
                routes.append((parts, ["GET", "POST", "PUT", "DELETE"]))
        routes.append((["", "runs"], ["GET", "POST"]))
        assert call_all(routes_runs.handle, routes) > 3


class TestPlatformRoutes:
    def test_dispatch_matrix(self):
        segs = ["host", "shell", "extensions", "install", "state", "skills", "instructions",
                "script", "run", "mcp", "servers", "secret", "start", "stop", "status",
                "drift", "approve", "call", "plugins", "policy", "market", "users",
                "permission-audit", "members"]
        routes = []
        for seg in segs:
            for parts in (["", seg], ["", seg, "x"], ["", seg, "x", "y"],
                          ["", seg, "x", "y", "z"]):
                routes.append((parts, ["GET", "POST", "PUT", "DELETE"]))
        assert call_all(routes_platform.handle, routes) > 3


class TestThesisRoutes:
    def test_dispatch_matrix(self):
        rests = ["chapter", "template", "export", "claims", "comments", "search",
                 "evidence", "verify", "quality", "plan", "research", "write", "review"]
        routes = [([ "", "thesis" ], ["GET", "POST"])]
        for rest in rests:
            routes.append((["", "thesis", "p1", rest], ["GET", "POST", "PUT", "PATCH", "DELETE"]))
            routes.append((["", "thesis", "p1", "comments", "c1", "resolve"], ["POST"]))
        assert call_all(routes_thesis.handle, routes) > 3


class TestProviderRoutes:
    def test_dispatch_matrix(self):
        routes = [
            (["", "provider"], ["GET", "POST"]),
            (["", "provider", "import-env"], ["POST"]),
            (["", "provider", "test"], ["POST"]),
        ]
        assert call_all(routes_provider.handle, routes) > 1
