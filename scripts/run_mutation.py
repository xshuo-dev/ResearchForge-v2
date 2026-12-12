"""Mutation testing configuration and runner for ResearchForge.

Mutation testing measures test *effectiveness* — not just which lines ran, but
whether tests actually detect behavioural changes.

NOTE: A full run over runtime/ produces thousands of mutants and can take hours.
It is intentionally NOT part of the default CI gate. Run it locally or via the
manual `workflow_dispatch` mutation job in .github/workflows/mutation.yml.

Usage:
    python scripts/run_mutation.py --module runtime.thesis.quality_gate
    python scripts/run_mutation.py --module runtime.research.manifest
    python scripts/run_mutation.py --all-core   # curated core modules
"""
import argparse
import subprocess
import sys

CORE_MODULES = [
    "runtime.thesis.quality_gate",
    "runtime.thesis.evidence",
    "runtime.research.manifest",
    "runtime.security.rbac",
    "runtime.harness.workspace_policy",
]


def module_to_path(module: str) -> str:
    return module.replace(".", "/") + ".py"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--module", help="Dotted module path to mutate")
    group.add_argument("--all-core", action="store_true", help="Run curated core modules")
    args = parser.parse_args()

    modules = CORE_MODULES if args.all_core else [args.module]

    for module in modules:
        path = module_to_path(module)
        print(f"\n=== Mutating {module} ({path}) ===")
        result = subprocess.run(
            [sys.executable, "-m", "mutmut", "run", "--paths-to-mutate", path],
            check=False,
        )
        if result.returncode != 0:
            print(f"mutmut exited with {result.returncode} for {module}")

    print("\n=== Results ===")
    subprocess.run([sys.executable, "-m", "mutmut", "results"], check=False)
    print("\nTarget mutation score: >= 60% on core modules.")


if __name__ == "__main__":
    main()
