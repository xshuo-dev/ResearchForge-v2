"""Fixtures for the V2 P3 durable-engine unit suite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from runtime.harness.durable import DurableTaskEngine
from runtime.sidecar.store import Store


@pytest.fixture()
def durable_store(scratch: Path) -> Store:
    store = Store(scratch / "durable-db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def durable_project(durable_store: Store, scratch: Path) -> dict[str, Any]:
    root = scratch / "project"
    root.mkdir(parents=True, exist_ok=True)
    return durable_store.add_project("Durable probe", str(root))


@pytest.fixture()
def engine(durable_store: Store) -> DurableTaskEngine:
    return DurableTaskEngine(durable_store, worker_id="worker-test")
