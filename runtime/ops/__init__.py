"""RC10: productization and release operations (backup, restore, release health/metrics).

The release layer is deterministic and offline-testable: every value it reports is read from the
real SQLite store, and a backup/restore is a real, verified file operation with an auditable record.
Nothing here fabricates a version, a metric, or a backup that did not actually happen.
"""

from runtime.ops.release import (
    APP_FEATURE_CHECKPOINTS,
    ReleaseError,
    ReleaseService,
)

__all__ = ["APP_FEATURE_CHECKPOINTS", "ReleaseError", "ReleaseService"]
