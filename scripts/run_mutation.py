"""Mutation testing runner for ResearchForge (mutmut 3.x compatible).

mutmut 3.x reads config from setup.cfg [mutmut] section and has no
--paths-to-mutate CLI flag. This script writes a temporary setup.cfg pointing
at the requested module, runs mutmut, then restores the original config.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

CORE_MODULES = [
    "runtime.security.installer_signing",
    "runtime.market.registry",
    "runtime.market.catalog",
]
SETUP_CFG = Path("setup.cfg")
BACKUP = Path("setup.cfg.mutation-backup")


def module_to_path(module: str) -> Path:
    return Path(module.replace(".", "/") + ".py")


def run_one(module: str) -> None:
    path = module_to_path(module)
    if not path.exists():
        print(f"skip {module}: {path} not found")
        return
    print(f"\n=== Mutating {module} ===")
    SETUP_CFG.write_text(
        "[mutmut]\nsource_paths = " + path.as_posix() + "\nrunner = python -m pytest -x -q\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "mutmut", "run", "--max-children", "2"], check=False
    )
    if result.returncode != 0:
        print(f"mutmut exited {result.returncode} for {module}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--module")
    group.add_argument("--all-core", action="store_true")
    args = parser.parse_args()

    if SETUP_CFG.exists():
        shutil.copy(SETUP_CFG, BACKUP)
    try:
        for module in (CORE_MODULES if args.all_core else [args.module]):
            run_one(module)
        subprocess.run([sys.executable, "-m", "mutmut", "results"], check=False)
        print("\nTarget mutation score: >= 60% on core modules.")
    finally:
        if BACKUP.exists():
            shutil.move(BACKUP, SETUP_CFG)


if __name__ == "__main__":
    main()
