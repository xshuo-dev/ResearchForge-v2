"""FastAPI application for the cloud control plane.

The app is intentionally boring: cookie sessions, CSRF double-submit on every unsafe
method, an Origin allow-list, a hard body-size limit, security headers, and JSON
error shapes. It never proxies model traffic (that is the local sidecar's job) and it
never fetches user-supplied URLs, so there is no SSRF surface here by construction.
"""

from __future__ import annotations
import logging
import sys

import contextlib
import datetime
import json
import pathlib
import time
from typing import Any, Callable, Iterable, Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.middleware.base import BaseHTTPMiddleware

from ..billing import BillingService, OrderError, PaymentError
from ..market import (
    AbuseError,
    AbuseGuard,
    MarketError,
    MarketService,
    PublisherError,
    PublisherRegistry,
    ReviewError,
    ReviewPipeline,
)
from .admin import AdminConsole
from .privacy import PrivacyError, PrivacyPortal
from .auth import AuthError, AuthService, RegistrationError
from .devices import DeviceError, DeviceRegistry
from .gateway import BudgetExceeded, GatewayError, ModelGateway, RateLimited
from .keys import KeyRing
from .rotation import RotationService
from .security import SecurityError, Sealer
from .settings import Settings
from .store import Database, StoreError
from .sync import SyncError, SyncService
from .tenants import TenantError, TenantPolicy

STARTED_AT = time.time()

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cache-Control": "no-store",
}

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT = {
    "/v1/auth/login",
    "/v1/auth/register",
    "/v1/auth/reset",
    "/v1/auth/reset/complete",
    # The payment provider cannot hold a session cookie; it authenticates with an
    # HMAC signature over the body instead (verified in BillingService.webhook).
    "/v1/billing/webhook",
}
#: Endpoints that must work without a session cookie. Everything else under /v1/
#: (including /v1/auth/session and /v1/auth/logout) resolves an identity first.
ANONYMOUS_PATHS = frozenset(CSRF_EXEMPT)



_log = logging.getLogger(__name__)
class Container:
    """Wires services once per app; tests build one per fixture."""

    def __init__(self, settings: Settings, db: Database):
        self.settings = settings
        self.db = db
        self.sealer = Sealer(settings.master_key)
        # BYOK ciphertext goes through the ring so a rotation can re-key it;
        # workspace file blobs stay on the plain sealer until objects are re-encrypted.
        self.keys = KeyRing([settings.master_key])
        self.auth = AuthService(db, settings)
        self.tenants = TenantPolicy(db)
        self.devices = DeviceRegistry(db)
        self.sync = SyncService(db, devices=self.devices, sealer=self.sealer)
        self.gateway = ModelGateway(
            db,
            tenants=self.tenants,
            sealer=self.sealer,
            keys=self.keys,
            rate_limit_per_minute=settings.rate_limit_per_minute,
        )
        self.billing = BillingService(db, master_key=settings.master_key)
        self.publishers = PublisherRegistry(db)
        self.reviews = ReviewPipeline(db)
        self.market = MarketService(db)
        self.abuse = AbuseGuard(db)
        self.admin = AdminConsole(db)
        self.privacy = PrivacyPortal(db, export_dir=settings.data_dir / "privacy")
        self.rotation = RotationService(db, self.keys)


class LimitsMiddleware(BaseHTTPMiddleware):
    """Body-size limit + request id + timing; runs before routing."""

    def __init__(self, app, *, max_body_bytes: int):
        super().__init__(app)
        self.max_body_bytes = max_body_bytes
        self._rate: dict[str, list[float]] = {}

    async def dispatch(self, request: Request, call_next: Callable):
        length = request.headers.get("content-length")
        if length is not None:
            try:
                if int(length) > self.max_body_bytes:
                    return _error(413, "request body too large")
            except ValueError:
                return _error(400, "content-length is not a number")
        request.state.started = time.perf_counter()
        response = await call_next(request)
        response.headers["x-rf-duration-ms"] = f"{(time.perf_counter() - request.state.started) * 1000:.1f}"
        return response


class SecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, settings: Settings):
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next: Callable):
        origin = request.headers.get("origin")
        path = request.url.path
        if request.method in UNSAFE_METHODS:
            if origin:
                allowed = set(self.settings.allowed_origins)
                if not allowed:
                    # Development default (no allow-list configured): derive the
                    # same-origin origin from the Host header so genuine same-site
                    # browser requests still pass while cross-site POSTs (which
                    # carry an Origin that cannot match) are rejected.
                    scheme = request.headers.get("x-forwarded-proto", "http")
                    host = request.headers.get("host", "")
                    allowed = {f"{scheme}://{host}"} if host else set()
                if origin not in allowed:
                    return _error(403, "origin is not allowed")
            if path not in CSRF_EXEMPT:
                cookie_token = request.cookies.get(self.settings.csrf_cookie_name, "")
                header_token = request.headers.get(self.settings.csrf_header_name, "")
                if not cookie_token or not header_token or cookie_token != header_token:
                    return _error(403, "csrf token is missing or does not match")
        response = await call_next(request)
        for header, value in SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        if origin and origin in (self.settings.allowed_origins or ()):
            response.headers["access-control-allow-origin"] = origin
            response.headers["access-control-allow-credentials"] = "true"
            response.headers["access-control-allow-headers"] = "content-type, x-rf-csrf"
            response.headers["access-control-allow-methods"] = "GET, POST, PATCH, DELETE"
            response.headers["vary"] = "origin"
        return response


def _error(status: int, message: str, *, headers: dict | None = None, **extra) -> JSONResponse:
    body = {"error": {"message": message, "status": status}}
    if extra:
        body["error"].update(extra)
    return JSONResponse(status_code=status, content=body, headers=headers)


def _session_token(request: Request, settings: Settings) -> str:
    return request.cookies.get(settings.cookie_name, "")


def _require_user(request: Request) -> dict:
    container: Container = request.app.state.container
    identity = request.state.identity
    if identity is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return identity


def _require_operator(request: Request, container: Container) -> dict:
    identity = _require_user(request)
    # The operator decision is the database role (`app_user.is_operator`), seeded
    # from RF_OPERATOR_EMAILS at registration time only when the deployment owner
    # explicitly listed it. A role can be revoked with one UPDATE; an allowlist
    # that merely compares emails can be preempted by whoever registers first.
    if not identity.get("isOperator"):
        raise TenantError("operator access is required for this endpoint", status=403)
    return identity


def _own_publisher(container: Container, identity: dict, slug: str) -> dict:
    """A publisher is owned by the account whose email matches its contact address."""

    email = str(identity.get("email", "")).lower()
    if not slug:
        for item in container.publishers.list(limit=500):
            if item["contact"].lower() == email:
                return item
        raise MarketError("register a publisher first", status=404)
    publisher = container.publishers.by_slug(slug)
    if publisher["contact"].lower() != email:
        raise MarketError("this publisher belongs to another account", status=403)
    return publisher


def create_app(settings: Settings, *, db: Database | None = None) -> FastAPI:
    settings.validate()
    database = db or Database(settings.database_url)
    container = Container(settings, database)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        # The plan catalogue is required data: a workspace cannot buy what is not for
        # sale, so this fails loudly rather than serving a half-configured instance.
        container.billing.bootstrap()
        yield

    app = FastAPI(
        title="ResearchForge control plane",
        version="5.0.0",
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.container = container
    app.state.settings = settings
    app.add_middleware(LimitsMiddleware, max_body_bytes=settings.max_body_bytes)
    app.add_middleware(SecurityMiddleware, settings=settings)

    @app.middleware("http")
    async def identify(request: Request, call_next: Callable):
        request.state.identity = None
        path = request.url.path
        anonymous = path in ANONYMOUS_PATHS
        if path.startswith("/v1/") and not anonymous:
            token = _session_token(request, settings)
            if token:
                try:
                    request.state.identity = container.auth.authenticate(token)
                except AuthError:
                    request.state.identity = None
        response = await call_next(request)
        return response

    # -- health ---------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        return {
            "ok": True,
            "uptimeSeconds": round(time.time() - STARTED_AT, 1),
            "settings": settings.describe(),
        }

    @app.get("/readyz")
    def readyz():
        try:
            with container.db.read() as conn:
                conn.execute(_sql("SELECT 1"))
            tables = conn_tables(container)
        except Exception as exc:  # noqa: BLE001 - readiness must report, not raise
            _log.debug("suppressed exception at %s:%d: %s", __name__, 266, sys.exc_info()[1])
            return _error(503, f"database is not ready: {exc}")
        return {"ok": True, "tables": tables}

    # -- auth -----------------------------------------------------------
    @app.post("/v1/auth/register")
    def register(payload: dict):
        try:
            result = container.auth.register(payload.get("email", ""), payload.get("password", ""))
        except RegistrationError as exc:
            return _error(exc.status, str(exc))
        return JSONResponse(status_code=202, content=result)

    @app.post("/v1/auth/login")
    def login(payload: dict, request: Request, response: Response):
        try:
            session, profile = container.auth.login(
                payload.get("email", ""),
                payload.get("password", ""),
                client_hint=request.headers.get("user-agent", ""),
            )
        except AuthError as exc:
            if exc.status == 429:
                return _error(429, str(exc), retryAfter=exc.retry_after)
            return _error(401, str(exc))
        _set_session_cookies(response, settings, session.token, session.csrf_token, session.expires_at)
        return {"userId": profile["userId"], "csrfToken": profile["csrfToken"], "workspaces": profile["workspaces"]}

    @app.post("/v1/auth/logout")
    def logout(request: Request, response: Response):
        token = _session_token(request, settings)
        if token:
            container.auth.logout(token)
        response.delete_cookie(settings.cookie_name)
        response.delete_cookie(settings.csrf_cookie_name)
        return {"ok": True}

    @app.get("/v1/auth/session")
    def session_info(request: Request):
        identity = _require_user(request)
        return {
            "userId": identity["userId"],
            "email": identity.get("email"),
            "csrfToken": identity["csrfToken"],
            "workspaces": identity["workspaces"],
        }

    @app.post("/v1/auth/reset")
    def request_reset(payload: dict):
        return JSONResponse(status_code=202, content=container.auth.request_reset(payload.get("email", "")))

    @app.post("/v1/auth/reset/complete")
    def complete_reset(payload: dict):
        try:
            container.auth.complete_reset(payload.get("token", ""), payload.get("password", ""))
        except (AuthError, RegistrationError) as exc:
            return _error(getattr(exc, "status", 400), str(exc))
        return {"ok": True}

    # -- workspaces -----------------------------------------------------
    @app.get("/v1/workspaces")
    def list_workspaces(request: Request):
        identity = _require_user(request)
        return {"workspaces": container.tenants.workspaces_for(identity["userId"])}

    @app.post("/v1/workspaces/{workspace_id}/members")
    def add_member(workspace_id: str, payload: dict, request: Request):
        identity = _require_user(request)
        with container.db.begin() as conn:
            container.tenants.add_member(
                conn,
                actor_id=identity["userId"],
                workspace_id=workspace_id,
                user_id=payload.get("userId", ""),
                role=payload.get("role", "member"),
            )
        return {"ok": True}

    # -- devices --------------------------------------------------------
    @app.post("/v1/devices/pairing")
    def start_pairing(payload: dict, request: Request):
        identity = _require_user(request)
        result = container.devices.start_pairing(
            user_id=identity["userId"],
            workspace_id=payload.get("workspaceId", ""),
            device_name=payload.get("deviceName", ""),
            public_key=payload.get("publicKey", ""),
        )
        return result

    @app.post("/v1/devices/pairing/complete")
    def complete_pairing(payload: dict, request: Request):
        identity = _require_user(request)
        return container.devices.complete_pairing(
            code=payload.get("code", ""),
            approver_id=identity["userId"],
            workspace_id=payload.get("workspaceId", ""),
        )

    @app.get("/v1/devices")
    def list_devices(request: Request, workspaceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return {"devices": container.devices.list(workspace_id=workspaceId)}

    @app.post("/v1/devices/{device_id}/approve")
    def approve_device(device_id: str, request: Request, workspaceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId, roles=("owner", "admin"))
        return container.devices.approve(device_id=device_id, workspace_id=workspaceId)

    @app.post("/v1/devices/{device_id}/revoke")
    def revoke_device(device_id: str, request: Request, workspaceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId, roles=("owner", "admin"))
        return container.devices.revoke(device_id=device_id, workspace_id=workspaceId)

    # -- sync -----------------------------------------------------------
    @app.post("/v1/sync/offers")
    def create_offer(payload: dict, request: Request):
        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id)
        return container.sync.offer(
            workspace_id=workspace_id,
            device_id=payload.get("deviceId", ""),
            user_id=identity["userId"],
            title=payload.get("title", "Remote task"),
            payload=payload.get("payload") or {},
        )

    @app.get("/v1/sync/offers")
    def pending_offers(request: Request, workspaceId: str, deviceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return {"offers": container.sync.pending_offers(device_id=deviceId, workspace_id=workspaceId)}

    @app.post("/v1/sync/offers/{offer_id}/decision")
    def decide_offer(offer_id: str, payload: dict, request: Request):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], payload.get("workspaceId", ""))
        return container.sync.approve(
            offer_id=offer_id,
            device_id=payload.get("deviceId", ""),
            workspace_id=payload.get("workspaceId", ""),
            approved=bool(payload.get("approved")),
        )

    @app.post("/v1/sync/events")
    def append_events(payload: dict, request: Request):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], payload.get("workspaceId", ""))
        return {
            "events": container.sync.append_events(
                device_id=payload.get("deviceId", ""),
                workspace_id=payload.get("workspaceId", ""),
                events=payload.get("events") or [],
            )
        }

    @app.get("/v1/sync/events")
    def replay_events(request: Request, workspaceId: str, deviceId: str, sinceSeq: int = 0, limit: int = 500):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return container.sync.replay(
            device_id=deviceId, workspace_id=workspaceId, since_seq=sinceSeq, limit=limit
        )

    @app.post("/v1/sync/ack")
    def ack_events(payload: dict, request: Request):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], payload.get("workspaceId", ""))
        return container.sync.ack(
            device_id=payload.get("deviceId", ""),
            workspace_id=payload.get("workspaceId", ""),
            up_to_seq=int(payload.get("seq", 0)),
        )

    @app.post("/v1/sync/files")
    def upload_file(payload: dict, request: Request):
        import base64

        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id)
        try:
            content = base64.b64decode(payload.get("content", ""), validate=True)
        except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 453, sys.exc_info()[1])
            return _error(400, "content must be base64")
        return container.sync.upload(
            workspace_id=workspace_id,
            device_id=payload.get("deviceId", ""),
            path=payload.get("path", ""),
            content=content,
            content_type=payload.get("contentType", "application/octet-stream"),
            selected=bool(payload.get("selected")),
            max_bytes=settings.max_upload_bytes,
            allowed_types=settings.allowed_upload_types,
            store_root=settings.object_store_dir,
        )

    @app.get("/v1/sync/files/{file_id}")
    def download_file(file_id: str, request: Request, workspaceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        data, meta = container.sync.download(
            workspace_id=workspaceId, file_id=file_id, store_root=settings.object_store_dir
        )
        # Headers belong on the returned response; the injected one is discarded.
        filename = meta["path"].rsplit("/", 1)[-1]
        return Response(
            content=data,
            media_type=meta["contentType"],
            headers={
                "x-rf-sha256": meta["sha256"],
                "x-rf-file-id": meta["fileId"],
                "content-disposition": f'attachment; filename="{filename}"',
            },
        )

    # -- gateway --------------------------------------------------------
    @app.post("/v1/gateway/admit")
    def admit(payload: dict, request: Request):
        identity = _require_user(request)
        return container.gateway.admit(
            user_id=identity["userId"],
            workspace_id=payload.get("workspaceId", ""),
            model=payload.get("model", ""),
            request_id=payload.get("requestId", ""),
            estimate_micro_usd=int(payload.get("estimateMicroUsd", 0)),
        )

    @app.post("/v1/gateway/settle")
    def settle(payload: dict, request: Request):
        identity = _require_user(request)
        return container.gateway.settle(
            user_id=identity["userId"],
            workspace_id=payload.get("workspaceId", ""),
            model=payload.get("model", ""),
            request_id=payload.get("requestId", ""),
            prompt_tokens=int(payload.get("promptTokens", 0)),
            completion_tokens=int(payload.get("completionTokens", 0)),
            cost_micro_usd=payload.get("costMicroUsd"),
            released_reservation_micro_usd=int(payload.get("releasedReservationMicroUsd", 0)),
        )

    @app.post("/v1/gateway/budget")
    def set_budget(payload: dict, request: Request):
        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id, roles=("owner", "admin"))
        return container.gateway.set_budget(
            workspace_id=workspace_id, monthly_micro_usd=int(payload.get("monthlyMicroUsd", 0))
        )

    @app.get("/v1/gateway/usage")
    def usage(request: Request, workspaceId: str, limit: int = 50):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return {
            "budget": container.gateway.budget_status(workspace_id=workspaceId),
            "usage": container.gateway.usage(workspace_id=workspaceId, limit=limit),
        }

    @app.post("/v1/gateway/byok")
    def store_byok(payload: dict, request: Request):
        identity = _require_user(request)
        return container.gateway.store_key(
            user_id=identity["userId"],
            provider=payload.get("provider", ""),
            api_key=payload.get("apiKey", ""),
        )

    @app.get("/v1/gateway/byok")
    def byok_hint(request: Request):
        identity = _require_user(request)
        return container.gateway.key_hint(user_id=identity["userId"])

    # -- billing ---------------------------------------------------------
    @app.get("/v1/billing/plans")
    def billing_plans(request: Request):
        _require_user(request)
        return {"plans": container.billing.plans.all(), "provider": "sandbox", "sandbox": True}

    @app.get("/v1/billing/overview")
    def billing_overview(request: Request, workspaceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return container.billing.overview(workspace_id=workspaceId)

    @app.post("/v1/billing/subscription/preview")
    def billing_preview(payload: dict, request: Request):
        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id, roles=("owner", "admin"))
        current = container.billing.plans.current(workspace_id=workspace_id)["plan"]["planId"]
        return container.billing.plans.check_transition(current, payload.get("planId", ""))

    @app.post("/v1/billing/orders")
    def billing_create_order(payload: dict, request: Request):
        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id, roles=("owner", "admin"))
        return container.billing.orders.create(
            workspace_id=workspace_id,
            plan_id=payload.get("planId", ""),
            idempotency_key=payload.get("idempotencyKey", ""),
        )

    @app.get("/v1/billing/orders")
    def billing_orders(request: Request, workspaceId: str, limit: int = 50):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return {"orders": container.billing.orders.list(workspace_id=workspaceId, limit=limit)}

    @app.get("/v1/billing/orders/{order_id}")
    def billing_order(request: Request, order_id: str, workspaceId: str):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return container.billing.orders.get(workspace_id=workspaceId, order_id=order_id)

    @app.post("/v1/billing/orders/{order_id}/checkout")
    def billing_checkout(request: Request, order_id: str, payload: dict):
        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id, roles=("owner", "admin"))
        return container.billing.checkout(workspace_id=workspace_id, order_id=order_id)

    @app.post("/v1/billing/orders/{order_id}/cancel")
    def billing_cancel(request: Request, order_id: str, payload: dict):
        identity = _require_user(request)
        workspace_id = payload.get("workspaceId", "")
        container.tenants.require_workspace(identity["userId"], workspace_id, roles=("owner", "admin"))
        return container.billing.orders.cancel(workspace_id=workspace_id, order_id=order_id)

    @app.post("/v1/billing/webhook")
    async def billing_webhook(request: Request):
        """Provider -> server. Authenticated by HMAC signature, never by a cookie."""

        body = await request.body()
        headers = {key.lower(): value for key, value in request.headers.items()}
        return container.billing.webhook(body=body, headers=headers)

    @app.get("/v1/billing/credits")
    def billing_credits(request: Request, workspaceId: str, limit: int = 50):
        identity = _require_user(request)
        container.tenants.require_workspace(identity["userId"], workspaceId)
        return {
            "balance": container.billing.ledger.balance(workspace_id=workspaceId),
            "entries": container.billing.ledger.entries(workspace_id=workspaceId, limit=limit),
        }

    # -- error handling --------------------------------------------------
    # -- market ----------------------------------------------------------
    @app.get("/v1/market/catalogue")
    def market_catalogue(request: Request, kind: str | None = None, limit: int = 100):
        _require_user(request)
        return {"packages": container.market.catalogue(kind=kind, limit=limit)}

    @app.get("/v1/market/packages/{extension_id}")
    def market_package(extension_id: str, request: Request):
        _require_user(request)
        return container.market.package(extension_id=extension_id)

    @app.post("/v1/market/updates")
    def market_updates(payload: dict, request: Request):
        _require_user(request)
        installed = payload.get("installed")
        if not isinstance(installed, list):
            raise MarketError("installed must be a list of {extensionId, version}")
        return container.market.check_updates(installed=installed)

    @app.post("/v1/market/publishers")
    def market_register_publisher(payload: dict, request: Request):
        identity = _require_user(request)
        return container.publishers.register(
            slug=str(payload.get("slug", "")),
            name=str(payload.get("name", "")),
            contact=str(payload.get("contact", "")) or str(identity.get("email", "")),
            public_key=payload.get("publicKey") or None,
        )

    @app.get("/v1/market/publishers/me")
    def market_my_publisher(request: Request):
        identity = _require_user(request)
        email = str(identity.get("email", "")).lower()
        for item in container.publishers.list(limit=500):
            if item["contact"].lower() == email:
                return {"publisher": item}
        return {"publisher": None}

    @app.post("/v1/market/submissions")
    def market_submit(payload: dict, request: Request):
        identity = _require_user(request)
        publisher = _own_publisher(container, identity, str(payload.get("publisher", "")))
        container.publishers.require_can_publish(publisher_id=publisher["publisherId"])
        container.abuse.guard(
            action="submission",
            subject=publisher["publisherId"],
            detail={"extensionId": str(payload.get("extensionId", ""))},
        )
        quota = container.abuse.check_submission_quota(publisher_id=publisher["publisherId"])
        if not quota["allowed"]:
            raise AbuseError(str(quota["reason"]), status=429)
        return container.reviews.submit(
            publisher_id=publisher["publisherId"],
            extension_id=str(payload.get("extensionId", "")),
            kind=str(payload.get("kind", "")),
            name=str(payload.get("name", "")),
            version=str(payload.get("version", "")),
            digest_sha256=str(payload.get("digestSha256", "")),
            size_bytes=int(payload.get("sizeBytes", 0) or 0),
            manifest=payload.get("manifest") or {},
            permissions=payload.get("permissions") or [],
            licence=str(payload.get("licence", "unknown")),
            summary=str(payload.get("summary", "")),
        )

    @app.post("/v1/market/reports")
    def market_report(payload: dict, request: Request):
        identity = _require_user(request)
        workspace_id = str(payload.get("workspaceId", ""))
        container.tenants.require_workspace(workspace_id=workspace_id, user_id=str(identity["userId"]))
        container.abuse.guard(
            action="report",
            subject=workspace_id,
            detail={"extensionId": str(payload.get("extensionId", ""))},
        )
        return container.abuse.report(
            workspace_id=workspace_id,
            extension_id=str(payload.get("extensionId", "")),
            reason=str(payload.get("reason", "")),
            detail=str(payload.get("detail", "")),
        )

    # -- operator console (P6-14) ----------------------------------------
    @app.get("/v1/admin/overview")
    def admin_overview(request: Request):
        _require_operator(request, container)
        return container.admin.overview()

    @app.get("/v1/admin/reviews")
    def admin_reviews(request: Request, limit: int = 100):
        _require_operator(request, container)
        return {"pending": container.reviews.pending(limit=limit)}

    @app.get("/v1/admin/reviews/{version_id}")
    def admin_review(version_id: str, request: Request):
        _require_operator(request, container)
        return {"findings": container.reviews.findings(version_id=version_id)}

    @app.post("/v1/admin/reviews/{version_id}/decision")
    def admin_review_decision(version_id: str, payload: dict, request: Request):
        operator = _require_operator(request, container)
        return container.reviews.decide(
            version_id=version_id,
            approve=bool(payload.get("approve")),
            operator_id=str(operator["userId"]),
            notes=str(payload.get("notes", "")),
        )

    @app.get("/v1/admin/publishers")
    def admin_publishers(request: Request, state: str | None = None):
        _require_operator(request, container)
        return {"publishers": container.publishers.list(state=state, limit=200)}

    @app.post("/v1/admin/publishers/{publisher_id}/state")
    def admin_publisher_state(publisher_id: str, payload: dict, request: Request):
        _require_operator(request, container)
        return container.publishers.set_state(
            publisher_id=publisher_id,
            state=str(payload.get("state", "")),
            note=payload.get("note") or None,
        )

    @app.get("/v1/admin/abuse-signals")
    def admin_abuse_signals(request: Request, limit: int = 200, action: str | None = None):
        _require_operator(request, container)
        return {"signals": container.abuse.signals(limit=limit, action=action)}

    @app.get("/v1/admin/reports")
    def admin_reports(request: Request, limit: int = 100):
        _require_operator(request, container)
        return {"reports": container.abuse.list_open(limit=limit)}

    @app.post("/v1/admin/reports/{report_id}/triage")
    def admin_report_triage(report_id: str, payload: dict, request: Request):
        _require_operator(request, container)
        return container.abuse.triage(report_id=report_id, dismiss=bool(payload.get("dismiss")))

    # -- privacy portal (P6-16) ------------------------------------------
    @app.get("/v1/admin/key-rotation")
    def key_rotation_report(request: Request):
        """What is sealed, with which key id, and what a rotation still has to rewrite."""

        _require_operator(request, container)
        return container.rotation.report()

    @app.post("/v1/admin/key-rotation/reencrypt")
    def key_rotation_reencrypt(request: Request):
        """Rewrite every sealed value under the current key. Operator only, idempotent."""

        _require_operator(request, container)
        return container.rotation.reencrypt()

    @app.get("/v1/privacy/retention")
    def privacy_retention(request: Request):
        _require_user(request)
        return PrivacyPortal.retention()

    @app.post("/v1/privacy/export")
    def privacy_export(request: Request):
        identity = _require_user(request)
        return container.privacy.export(user_id=str(identity["userId"]))

    @app.post("/v1/privacy/delete")
    def privacy_delete(payload: dict, request: Request, response: Response):
        identity = _require_user(request)
        if payload.get("confirm") is not True:
            raise PrivacyError('send {"confirm": true} to delete this account; nothing was deleted')
        container.abuse.guard(action="privacy-delete", subject=str(identity["userId"]))
        result = container.privacy.delete(user_id=str(identity["userId"]))
        response.delete_cookie(container.settings.cookie_name, path="/")
        response.delete_cookie(container.settings.csrf_cookie_name, path="/")
        return result

    @app.exception_handler(TenantError)
    def tenant_error(_: Request, exc: TenantError):
        return _error(exc.status, str(exc))

    @app.exception_handler(DeviceError)
    def device_error(_: Request, exc: DeviceError):
        return _error(exc.status, str(exc))

    @app.exception_handler(SyncError)
    def sync_error(_: Request, exc: SyncError):
        return _error(exc.status, str(exc))

    @app.exception_handler(GatewayError)
    def gateway_error(_: Request, exc: GatewayError):
        status = exc.status
        if isinstance(exc, RateLimited):
            # Clients need the standard header, not just the JSON field, to back off.
            return _error(
                status,
                str(exc),
                headers={"Retry-After": str(exc.retry_after)},
                retryAfter=exc.retry_after,
            )
        if isinstance(exc, BudgetExceeded):
            return _error(status, str(exc))
        return _error(status, str(exc))

    @app.exception_handler(AuthError)
    def auth_error(_: Request, exc: AuthError):
        return _error(exc.status, str(exc))

    @app.exception_handler(OrderError)
    def order_error(_: Request, exc: OrderError):
        return _error(exc.status, str(exc))

    @app.exception_handler(PaymentError)
    def payment_error(_: Request, exc: PaymentError):
        return _error(exc.status, str(exc))

    @app.exception_handler(SecurityError)
    def security_error(_: Request, exc: SecurityError):
        return _error(400, str(exc))

    for error_type in (MarketError, PublisherError, ReviewError, AbuseError, PrivacyError):
        _register_domain_handler(app, error_type)

    @app.exception_handler(StoreError)
    def store_error(_: Request, exc: StoreError):
        return _error(400, str(exc))

    from .ws import register as register_device_socket

    register_device_socket(container, app)

    return app


def _register_domain_handler(app: FastAPI, error_type) -> None:
    @app.exception_handler(error_type)
    def _handle(_: Request, exc):
        return _error(getattr(exc, "status", 400), str(exc))


def _set_session_cookies(
    response: Response, settings: Settings, token: str, csrf: str, expires_at: float
) -> None:
    max_age = max(0, int(expires_at - time.time()))
    response.set_cookie(
        settings.cookie_name,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _sql(sql: str):
    from sqlalchemy import text

    return text(sql)


def conn_tables(container: Container) -> list[str]:
    with container.db.read() as conn:
        rows = conn.execute(
            _sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        )
        return [row[0] for row in rows]
