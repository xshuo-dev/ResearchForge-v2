"""Exception policy for the sidecar boundary.

A resident process must not die because one request met a surprising value. Every
route handler and the HTTP dispatch loop therefore catch *everything*, log or
report it as a 500, and keep serving. That is a deliberate policy, so it lives in
one named constant instead of being re-typed as `except Exception` at 70+ call
sites:

    from .boundary import BOUNDARY_EXCEPTIONS
    try:
        ...
    except BOUNDARY_EXCEPTIONS as error:
        return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)}

Inside a library (the store, the harness, the CLAUDE adapters) the opposite is
true: an unexpected exception there is a bug, and it should reach the boundary
with its traceback rather than be swallowed at the point it happened. Narrow those
catches to the types the call can actually raise.

`guard()` is for new boundary code: it keeps the catch, the receipt and the log
line in one place.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import Any, Iterator

# One tuple, one policy. Narrowing this is a behavioural change, not a cleanup.
BOUNDARY_EXCEPTIONS = (Exception,)


def report(error: BaseException, where: str) -> str:
    """Turn an unexpected failure into a one-line receipt for the caller."""
    return "%s: %s: %s" % (where, type(error).__name__, error)


@contextmanager
def guard(where: str) -> Iterator[None]:
    """Catch everything at a boundary, write one line to stderr, and continue.

    The context manager form cannot return a value for the caller, so it is used
    where the failure should only be recorded; handlers that must answer with a
    500 keep the explicit `except BOUNDARY_EXCEPTIONS` form.
    """
    try:
        yield
    except BOUNDARY_EXCEPTIONS as error:  # noqa: BLE001 - the boundary is the point
        sys.stderr.write("guarded %s: %s\n" % (where, report(error, where)))
