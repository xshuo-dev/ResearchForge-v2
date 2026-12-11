#!/usr/bin/env python3
"""Resolve and download a complete wheel set for a pinned requirement list.

Why this exists
---------------
Under the DSH audit sandbox (Low integrity, DSH-managed ACLs) pip's *downloader*
fails: it fetches the PEP 658 `<wheel>.metadata` sidecar into a `pip-unpack-*`
directory that the sandbox then makes inaccessible (Errno 13). Installing from an
already-local wheel works fine.

So acquisition is done here -- pure urllib over the PyPI JSON API -- and pip is
only ever asked to install from a local `--find-links` directory. This also
produces the SBOM/licence manifest that P0-A requires.

Resolution model
----------------
Two phases:

1. discovery    - breadth-first walk of per-version `requires_dist`, evaluating
                  environment markers for CPython 3.12 on Windows x86_64.
2. refinement   - for each package take the INTERSECTION of every constraint its
                  dependants impose, re-pick the highest satisfying version, and
                  repeat until the selection stops changing (or MAX_ROUNDS).

Two details that are easy to get wrong are handled explicitly:

* `https://pypi.org/pypi/<name>/json` reports `info` for the LATEST release only,
  so per-version metadata MUST come from `.../<name>/<version>/json`. Using the
  package-level `info` silently expands the newest release's dependency pins even
  after the resolver has chosen an older version.
* Some releases satisfy an sdist-only dependency; `func-timeout` is one. Wheels
  built locally by `scripts/build_sdist_wheel.py` are accepted as satisfiers.

This is a heuristic solver, not pip. pip remains the authority: the final
`pip install --no-index --find-links` run is the acceptance test.

Outputs
-------
.wheels/<wheel files>
evidence/wheels_manifest.json   versions, hashes, licences, dependency edges

Re-running is idempotent: files already present with a matching sha256 are kept.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

# pip vendors `packaging`; reusing it avoids adding a bootstrap dependency.
from pip._vendor.packaging.markers import default_environment
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.specifiers import SpecifierSet
from pip._vendor.packaging.utils import canonicalize_name
from pip._vendor.packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
WHEELS = ROOT / ".wheels"
MANIFEST = ROOT / "evidence" / "wheels_manifest.json"
CACHE = ROOT / "evidence" / "pypi_cache"
PYPI_PKG = "https://pypi.org/pypi/{name}/json"
PYPI_VER = "https://pypi.org/pypi/{name}/{version}/json"
MAX_ROUNDS = 15

TARGET = {
    "python_version": "3.12",
    "python_full_version": "3.12.14",
    "sys_platform": "win32",
    "platform_system": "Windows",
    "platform_machine": "AMD64",
    "os_name": "nt",
    "implementation_name": "cpython",
    "platform_python_implementation": "CPython",
    "implementation_version": "3.12.14",
    "extra": "",
}

_ABI3 = tuple(f"cp3{minor}" for minor in range(2, 13))  # cp32..cp312
_ALLOWED_PY_TAGS = {"py3", "py2.py3", "py312", "py311", "py310", "py39"}
_ALLOWED_PLAT = {"any", "win_amd64"}
FAIL: list[str] = []


def wheel_ok(filename: str) -> bool:
    """True when this wheel can be installed into CPython 3.12 / Windows x64."""
    if not filename.endswith(".whl"):
        return False
    parts = filename[: -len(".whl")].split("-")
    if len(parts) < 5:
        return False
    pytag, abi, plat = parts[-3], parts[-2], parts[-1]
    if plat not in _ALLOWED_PLAT:
        return False
    py_tags = pytag.split(".")
    if "cp312" in py_tags and abi in {"cp312", "none", "abi3"}:
        return True
    if any(t in _ABI3 for t in py_tags) and abi == "abi3":
        return True
    return any(t in _ALLOWED_PY_TAGS for t in py_tags) and abi == "none"


def _cached_get(url: str, cache_file: Path) -> dict | None:
    CACHE.mkdir(parents=True, exist_ok=True)
    if cache_file.exists():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - corrupt cache falls through to network
            pass
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        FAIL.append(f"{url} -> HTTP {exc.code}")
        return None
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        FAIL.append(f"{url} -> {type(exc).__name__}: {exc}")
        return None
    cache_file.write_text(json.dumps(data), encoding="utf-8")
    return data


def package_json(name: str) -> dict | None:
    key = canonicalize_name(name)
    return _cached_get(PYPI_PKG.format(name=name), CACHE / f"{key}.json")


def version_json(name: str, version: str) -> dict | None:
    key = canonicalize_name(name)
    return _cached_get(
        PYPI_VER.format(name=name, version=version), CACHE / f"{key}@{version}.json"
    )


def _spec_mentions_prerelease(spec: SpecifierSet) -> bool:
    """`==0.66b2` / `>=0.54b0` deliberately target pre-releases."""
    for clause in str(spec).split(","):
        clause = clause.strip()
        if clause.startswith("==") and any(c in clause for c in ("a", "b", "rc", "dev")):
            return True
        if clause.startswith(">=") and any(c in clause for c in ("b0", "b1", "b2", "rc")):
            return True
    return False


def pick_version(data: dict, spec: SpecifierSet) -> str | None:
    allow_pre = _spec_mentions_prerelease(spec)
    candidates = []
    for raw, files in (data.get("releases") or {}).items():
        if not files:
            continue
        try:
            ver = Version(raw)
        except Exception:  # noqa: BLE001 - skip unparseable legacy versions
            continue
        if not allow_pre and (ver.is_prerelease or ver.is_devrelease):
            continue
        try:
            if not spec.contains(ver, prereleases=True):
                continue
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            continue
        candidates.append(ver)
    if not candidates:
        return None
    return str(max(candidates))


def download(url: str, dest: Path) -> str:
    data = urllib.request.urlopen(url, timeout=300).read()
    dest.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def parse_children(raw_requires, extra: str) -> list[Requirement]:
    env = dict(default_environment())
    env.update(TARGET)
    env["extra"] = extra
    out = []
    for raw in raw_requires or []:
        try:
            req = Requirement(raw)
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            continue
        if req.marker is not None:
            try:
                if not req.marker.evaluate(env):
                    continue
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                continue
        out.append(req)
    return out


class Resolver:
    def __init__(self, roots: list[str]) -> None:
        self.roots = [Requirement(r) for r in roots]
        self.root_extras = {canonicalize_name(r.name): sorted(r.extras) for r in self.roots}
        self.selected: dict[str, str] = {}
        self.edges: dict[str, list[Requirement]] = {}

    def _expand(self, key: str, version: str, extras: set[str]) -> list[Requirement]:
        """Dependency edges = base requirements + every requested extra's requirements.

        Extras are transitive: if anything in the graph asks for `fastmcp[client]`,
        then `mcp<2.0` becomes a hard constraint for the whole resolution.
        """
        info = (version_json(key, version) or {}).get("info") or {}
        if not info:
            FAIL.append(f"{key}=={version} -> no per-version metadata")
            return []
        merged: dict[str, Requirement] = {}
        for extra in {""} | set(extras):
            for req in parse_children(info.get("requires_dist"), extra):
                merged.setdefault(canonicalize_name(req.name), req)
        return list(merged.values())

    def requested_extras(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for r in self.roots:
            out.setdefault(canonicalize_name(r.name), set()).update(r.extras)
        for deps in self.edges.values():
            for r in deps:
                if r.extras:
                    out.setdefault(canonicalize_name(r.name), set()).update(r.extras)
        return out

    def discover(self) -> None:
        pending: list[Requirement] = list(self.roots)
        while pending:
            req = pending.pop(0)
            key = canonicalize_name(req.name)
            if key in self.edges:
                continue
            data = package_json(req.name)
            if data is None:
                continue
            version = pick_version(data, req.specifier)
            if version is None:
                FAIL.append(f"{req} -> no version satisfies {req.specifier or '(any)'}")
                continue
            self.selected[key] = version
            self.edges[key] = self._expand(key, version, set(req.extras))
            pending.extend(self.edges[key])

    def incoming(self) -> dict[str, SpecifierSet]:
        parts: dict[str, list[str]] = {}
        for r in self.roots:
            key = canonicalize_name(r.name)
            parts.setdefault(key, [])
            if str(r.specifier):
                parts[key].append(str(r.specifier))
        for deps in self.edges.values():
            for r in deps:
                key = canonicalize_name(r.name)
                parts.setdefault(key, [])
                if str(r.specifier):
                    parts[key].append(str(r.specifier))
        return {k: SpecifierSet(",".join(v)) for k, v in parts.items()}

    def refine(self) -> None:
        for _round in range(MAX_ROUNDS):
            changed = False
            for key, spec in self.incoming().items():
                data = package_json(key)
                if data is None:
                    continue
                best = pick_version(data, spec)
                if best is None:
                    FAIL.append(f"{key} -> unsatisfiable constraint set {spec}")
                    self.selected.pop(key, None)
                    continue
                if self.selected.get(key) != best:
                    self.selected[key] = best
                    changed = True
            # Re-expand every edge set with the extras now being requested.
            extras_map = self.requested_extras()
            for key, version in list(self.selected.items()):
                new_edges = self._expand(key, version, extras_map.get(key, set()))
                old = [str(r) for r in self.edges.get(key, [])]
                new = [str(r) for r in new_edges]
                if sorted(old) != sorted(new):
                    self.edges[key] = new_edges
                    changed = True
            if not changed:
                return
        FAIL.append(f"resolution did not stabilise within {MAX_ROUNDS} rounds")

    def materialise(self) -> dict[str, dict]:
        packages: dict[str, dict] = {}
        for key, version in sorted(self.selected.items()):
            data = package_json(key)
            if data is None:
                continue
            files = (data.get("releases") or {}).get(version) or []
            chosen = next((f for f in files if wheel_ok(f["filename"])), None)
            info = (version_json(key, version) or {}).get("info") or {}
            common = {
                "name": info.get("name") or key,
                "canonical_name": key,
                "version": version,
                "license": (info.get("license") or "").strip() or None,
                "license_expression": info.get("license_expression"),
                "classifiers_license": [
                    c for c in (info.get("classifiers") or []) if c.startswith("License ::")
                ],
                "requires_python": info.get("requires_python"),
                "depends_on": sorted(
                    {canonicalize_name(r.name) for r in self.edges.get(key, [])}
                ),
            }
            if chosen is None:
                local = sorted(WHEELS.glob(f"{key.replace('-', '_')}-{version}-*.whl")) + sorted(
                    WHEELS.glob(f"{key}-{version}-*.whl")
                )
                if local:
                    built = local[0]
                    packages[key] = {
                        **common,
                        "filename": built.name,
                        "sha256": hashlib.sha256(built.read_bytes()).hexdigest(),
                        "sha256_matches_pypi": None,
                        "url": "locally built from sdist (scripts/build_sdist_wheel.py)",
                        "locally_built": True,
                    }
                    continue
                sdists = [
                    f["filename"] for f in files if f["filename"].endswith((".tar.gz", ".zip"))
                ]
                FAIL.append(
                    f"{key}=={version} -> NO COMPATIBLE WHEEL for cp312/win_amd64"
                    + (f"; sdists: {sdists}" if sdists else "; NO FILES AT ALL")
                )
                continue
            dest = WHEELS / chosen["filename"]
            if dest.exists():
                sha = hashlib.sha256(dest.read_bytes()).hexdigest()
            else:
                try:
                    sha = download(chosen["url"], dest)
                except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                    FAIL.append(f"{key}=={version} -> download failed: {exc}")
                    continue
            packages[key] = {
                **common,
                "filename": chosen["filename"],
                "sha256": sha,
                "sha256_matches_pypi": sha == chosen["digests"]["sha256"],
                "url": chosen["url"],
                "locally_built": False,
            }
        return packages


def main(argv: list[str]) -> int:
    roots = argv[1:] or ["openhands-sdk==1.60.1", "openhands-tools==1.60.1"]
    WHEELS.mkdir(parents=True, exist_ok=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)

    resolver = Resolver(roots)
    resolver.discover()
    resolver.refine()
    packages = resolver.materialise()

    unresolved = sorted(set(FAIL))
    MANIFEST.write_text(
        json.dumps(
            {
                "target": TARGET,
                "roots": roots,
                "package_count": len(packages),
                "packages": list(packages.values()),
                "unresolved": unresolved,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"resolved {len(packages)} packages -> {WHEELS}")
    print(f"manifest -> {MANIFEST}")
    bad = [p["filename"] for p in packages.values() if p.get("sha256_matches_pypi") is False]
    if bad:
        print(f"!! sha256 mismatch vs PyPI: {bad}")
    if unresolved:
        print(f"\n!! {len(unresolved)} UNRESOLVED:")
        for f in unresolved:
            print("  -", f)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
