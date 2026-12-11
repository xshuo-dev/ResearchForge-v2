"""P5-18 latency probe for the cloud control plane.

This measures the real FastAPI app against a real PostgreSQL instance on *this*
workstation. It is not a 2 vCPU / 2 GiB cloud measurement, and the evidence file
says so; the point is to catch pathological latency and to record a reproducible
baseline that can be compared against a rented box later.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import platform
import socket
import statistics
import sys
import threading
import time

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from runtime.cloud import pg  # noqa: E402

ENDPOINTS = (
    ("health", "GET", "/healthz", False),
    ("session", "GET", "/v1/auth/session", True),
    ("devices", "GET", "/v1/devices", True),
    ("usage", "GET", "/v1/gateway/usage", True),
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _percentile(values: list[float], share: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(share * (len(ordered) - 1)))))
    return round(ordered[index], 2)


def _start_database(root: pathlib.Path) -> str:
    pg.ensure_postgres(root)
    return pg.sqlalchemy_url(root)


def _measure(base: str, csrf: str, cookies: dict, workspace_id: str, repeat: int, concurrency: int) -> dict:
    import httpx

    results: dict[str, dict] = {}
    for name, method, path, needs_auth in ENDPOINTS:
        params = {"workspaceId": workspace_id} if needs_auth else None

        def worker(counts: list[int]) -> None:
            with httpx.Client(
                base_url=base, timeout=30, headers={"Connection": "close"}, cookies=cookies
            ) as client:
                if needs_auth:
                    client.headers["x-rf-csrf"] = csrf
                for _ in range(counts[0]):
                    started = time.perf_counter()
                    response = client.request(method, path, params=params)
                    elapsed = (time.perf_counter() - started) * 1000
                    samples.append(elapsed)
                    if response.status_code >= 400:
                        errors.append(response.status_code)

        samples: list[float] = []
        errors: list[int] = []
        per_worker = max(1, repeat // concurrency)
        threads = [threading.Thread(target=worker, args=([per_worker],)) for _ in range(concurrency)]
        started = time.perf_counter()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        wall = time.perf_counter() - started
        results[name] = {
            "requests": len(samples),
            "errors": len(errors),
            "errorCodes": sorted(set(errors)),
            "p50Ms": _percentile(samples, 0.50),
            "p95Ms": _percentile(samples, 0.95),
            "p99Ms": _percentile(samples, 0.99),
            "maxMs": round(max(samples), 2) if samples else 0.0,
            "meanMs": round(statistics.fmean(samples), 2) if samples else 0.0,
            "requestsPerSecond": round(len(samples) / wall, 1) if wall else 0.0,
            "concurrency": concurrency,
        }
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=240)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--budget-ms", type=float, default=250.0)
    parser.add_argument("--root", default=str(REPO / ".tools" / "p5-load"))
    parser.add_argument("--out", default=str(REPO / "evidence" / "p5_load.json"))
    args = parser.parse_args(argv)

    root = pathlib.Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    uri = _start_database(root)

    import httpx
    import uvicorn

    from runtime.cloud.app import create_app
    from runtime.cloud.db import migrate
    from runtime.cloud.settings import Settings, generate_master_key

    migrate(uri)
    settings = Settings(
        environment="test",
        database_url=uri,
        master_key=__import__("base64").b64decode(generate_master_key()),
        debug=False,
        docs_enabled=False,
        cookie_secure=False,
        allowed_origins=("http://localhost:5173",),
        rate_limit_per_minute=100_000,
        data_dir=root,
        object_store_dir=root / "objects",
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="error", lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while time.time() < deadline and not server.started:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("uvicorn did not start")
    base = f"http://127.0.0.1:{port}"

    email = f"load-{int(time.time() * 1000)}@example.test"
    try:
        with httpx.Client(base_url=base, timeout=30, headers={"Connection": "close"}) as client:
            client.post("/v1/auth/register", json={"email": email, "password": "correct horse battery"})
            login = client.post("/v1/auth/login", json={"email": email, "password": "correct horse battery"})
            login.raise_for_status()
            session = login.json()
            csrf = session["csrfToken"]
            workspace_id = session["workspaces"][0]["workspaceId"]
            # One warm-up request per endpoint keeps JIT/cache noise out of the numbers.
            for _name, method, path, needs_auth in ENDPOINTS:
                client.request(method, path, params={"workspaceId": workspace_id} if needs_auth else None)

        results = _measure(base, csrf, dict(client.cookies), workspace_id, args.repeat, args.concurrency)
    finally:
        server.should_exit = True
        thread.join(timeout=20)

    worst = max(item["p95Ms"] for item in results.values())
    ok = worst <= args.budget_ms and all(item["errors"] == 0 for item in results.values())
    report = {
        "ok": ok,
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": {
            "platform": platform.platform(),
            "processor": platform.processor() or platform.machine(),
            "python": platform.python_version(),
            "logicalCpus": __import__("os").cpu_count(),
            "totalMemoryBytes": _total_memory(),
        },
        "measurement": {
            "scope": "local workstation, single process, real PostgreSQL 16 on loopback",
            "notACloudMeasurement": True,
            "note": (
                "This is not a 2 vCPU / 2 GiB cloud result. It records a reproducible local "
                "baseline; the plan's cloud P95 target must be re-measured on the rented instance "
                "before any deployment decision."
            ),
            "repeat": args.repeat,
            "concurrency": args.concurrency,
            "budgetP95Ms": args.budget_ms,
        },
        "endpoints": results,
        "worstP95Ms": worst,
    }
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": ok, "worstP95Ms": worst, "out": str(out)}, ensure_ascii=False))
    return 0 if ok else 1


def _total_memory() -> int:
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("memoryLoad", ctypes.c_ulong),
                ("totalPhys", ctypes.c_ulonglong),
                ("availPhys", ctypes.c_ulonglong),
                ("totalPageFile", ctypes.c_ulonglong),
                ("availPageFile", ctypes.c_ulonglong),
                ("totalVirtual", ctypes.c_ulonglong),
                ("availVirtual", ctypes.c_ulonglong),
                ("availExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return int(status.totalPhys)
    except Exception:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
