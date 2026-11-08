"""ASGI entrypoint for the ResearchForge cloud control plane (P5-02).

Configuration comes only from `RF_*` environment variables; there is no config
file to ship. Run it as:

    uvicorn apps.api.main:app --host 127.0.0.1 --port 8787

In production the same module is what the deployment checklist points at, with
`RF_ENVIRONMENT=production` so `Settings.validate()` refuses insecure defaults.
"""

from __future__ import annotations

import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:  # pragma: no cover - import shim for uvicorn
    sys.path.insert(0, str(REPO))

from runtime.cloud.app import create_app  # noqa: E402
from runtime.cloud.settings import load_settings  # noqa: E402

settings = load_settings()
settings.validate()
app = create_app(settings)
