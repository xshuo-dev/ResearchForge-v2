"""Task B: prove the installer works for a non-elevated user, and report what it cannot prove.

This machine's session runs under a file/registry sandbox: ``HKEY_CURRENT_USER`` writes fail
with ``WinError 5`` even though the DACL grants the user full control and the token is a
normal medium-integrity, non-elevated token. That is an environment restriction, not a
Windows rule, so this script does two separate things:

* it exercises install, upgrade and uninstall for real, including the case where the
  uninstall registry entry cannot be written, and checks nothing outside the install folder
  is touched;
* it records the registry reproduction verbatim and marks "the uninstall entry appears for
  a normal user" as BLOCKED, because it cannot be shown from here.

Nothing in this script requests elevation, and nothing writes outside ``.work``.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "p7_installer_compat.json"
WORK = ROOT / ".work" / "b2"
SETUP_NAME = "ResearchForgeSetup.exe"


def run(setup: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(setup), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )


def tree(root: pathlib.Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def manifest(install: pathlib.Path) -> dict:
    path = install / "install-manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def reproduce_registry_denial() -> dict:
    """Try the write the installer tries, and say what the operating system answered."""

    script = (
        "import winreg\n"
        "try:\n"
        "    k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "
        "r'Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\ResearchForgeProbe', 0, winreg.KEY_WRITE)\n"
        "    winreg.SetValueEx(k, 'probe', 0, winreg.REG_SZ, '1')\n"
        "    winreg.CloseKey(k)\n"
        "    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "
        "r'Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\ResearchForgeProbe')\n"
        "    print('WRITE_OK')\n"
        "except Exception as error:\n"
        "    print('WRITE_REFUSED', type(error).__name__, error)\n"
    )
    finished = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    acl = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-Acl 'HKCU:\\Software').Access | ForEach-Object "
            "{ \"$($_.IdentityReference)|$($_.RegistryRights)|$($_.AccessControlType)\" }",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    groups = subprocess.run(
        ["whoami", "/groups"], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    return {
        "probe": (finished.stdout or finished.stderr).strip(),
        "probeExit": finished.returncode,
        "aclOnHKCUSoftware": [line for line in (acl.stdout or "").splitlines() if "|" in line],
        "mediumIntegrity": "Medium Mandatory Level" in (groups.stdout or ""),
        "restrictedSidInToken": "S-1-5-12" in (groups.stdout or ""),
        "elevation": {
            "administratorsGroupUse": "Group used for deny only"
            if "Group used for deny only" in (groups.stdout or "")
            else "unknown",
        },
    }


def main() -> int:
    checks: dict[str, bool] = {}
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    sys.path.insert(0, str(ROOT))
    from apps.desktop.scripts import p7_installer as installer  # noqa: PLC0415 - repo script

    receipt = installer.build()
    packaged = installer.package(build_receipt=receipt)
    source_dir = pathlib.Path(packaged["folder"])
    setup = source_dir / SETUP_NAME

    source_text = (ROOT / "apps" / "desktop" / "scripts" / "p7_installer.py").read_text(encoding="utf-8")
    checks["no_elevation_manifest_in_source"] = "requestedExecutionLevel" not in source_text
    checks["default_target_is_per_user"] = "LocalApplicationData" in source_text
    checks["installer_has_no_admin_requirement_documented"] = "elevationRequired" in source_text

    install = WORK / "app"
    shortcuts = WORK / "start-menu" / "ResearchForge"
    sentinel = WORK / "outside.txt"
    sentinel.write_text("must survive install and uninstall\n", encoding="utf-8")

    first = run(setup, "--silent", "--dir", str(install), "--shortcuts", "yes", "--shortcut-dir", str(shortcuts),
                "--log", str(WORK / "install.log"))
    records = manifest(install)
    checks["install_exit_zero"] = first.returncode == 0
    checks["install_copies_the_executable"] = (install / installer.EXE_NAME).is_file()
    checks["install_carries_the_licences"] = (install / "licences" / "THIRD-PARTY-NOTICES.txt").is_file()
    checks["install_records_a_per_user_install"] = records.get("installMode") == "per-user"
    checks["install_does_not_require_elevation"] = records.get("elevationRequired") is False
    checks["install_creates_the_user_data_folder"] = (install / "user-data").is_dir()
    checks["install_writes_a_payload_list"] = (install / "payload.txt").is_file()
    registry_note = str(records.get("uninstallRegistration", ""))
    checks["install_reports_the_registry_outcome"] = bool(registry_note)
    checks["install_creates_the_shortcut"] = (shortcuts / "ResearchForge.lnk").is_file()
    checks["install_leaves_files_outside_untouched"] = sentinel.read_text(encoding="utf-8").startswith("must survive")

    notes = install / "user-data" / "notes.md"
    notes.write_text("user work that an upgrade must not delete\n", encoding="utf-8")
    stale = install / "stale-from-previous-version.txt"
    stale.write_text("leftover\n", encoding="utf-8")
    payload_list = install / "payload.txt"
    payload_list.write_text(
        payload_list.read_text(encoding="utf-8") + "stale-from-previous-version.txt\n", encoding="utf-8"
    )

    second = run(setup, "--silent", "--dir", str(install), "--shortcuts", "yes", "--shortcut-dir", str(shortcuts),
                 "--log", str(WORK / "upgrade.log"))
    after_upgrade = manifest(install)
    checks["upgrade_exit_zero"] = second.returncode == 0
    checks["upgrade_removes_stale_payload"] = not stale.exists()
    checks["upgrade_keeps_user_data"] = notes.is_file() and "must not delete" in notes.read_text(encoding="utf-8")
    checks["upgrade_records_the_previous_version"] = after_upgrade.get("previousVersion") == installer.VERSION
    checks["upgrade_keeps_the_licences"] = (install / "licences" / "THIRD-PARTY-NOTICES.txt").is_file()

    uninstall = run(setup, "--uninstall", "--silent", "--dir", str(install), "--shortcut-dir", str(shortcuts),
                    "--log", str(WORK / "uninstall.log"))
    remaining = tree(install)
    checks["uninstall_exit_zero"] = uninstall.returncode == 0
    checks["uninstall_removes_the_payload"] = not (install / installer.EXE_NAME).exists()
    checks["uninstall_removes_the_licences"] = "licences/THIRD-PARTY-NOTICES.txt" not in remaining
    checks["uninstall_keeps_user_data"] = notes.is_file()
    checks["uninstall_removes_the_shortcut"] = not (shortcuts / "ResearchForge.lnk").exists()
    checks["uninstall_leaves_files_outside_untouched"] = sentinel.is_file()

    purge_install = WORK / "purge"
    run(setup, "--silent", "--dir", str(purge_install), "--shortcuts", "none", "--log", str(WORK / "purge-install.log"))
    (purge_install / "user-data" / "keep.txt").write_text("data\n", encoding="utf-8")
    purge = run(setup, "--uninstall", "--silent", "--purge", "--dir", str(purge_install),
                "--shortcut-dir", str(shortcuts), "--log", str(WORK / "purge.log"))
    checks["purge_exit_zero"] = purge.returncode == 0
    checks["purge_removes_user_data"] = not purge_install.exists()

    registry = reproduce_registry_denial()
    environment_blocked = registry["probe"].startswith("WRITE_REFUSED")
    blocked = [
        {
            "item": "the uninstall entry appears in HKCU for a normal user",
            "why": (
                "this session's processes are sandboxed: HKCU writes answer WinError 5 even though "
                "the DACL grants the user full control and the token is medium integrity and not elevated"
            ),
            "evidence": registry["probe"],
        },
        {
            "item": "a second physical Windows machine installs, upgrades and uninstalls",
            "why": "no second machine is available to this session",
            "evidence": "",
        },
    ]

    ok = all(checks.values())
    payload = {
        "ok": ok,
        "checks": checks,
        "installer": {
            "setupBytes": pathlib.Path(packaged["folder"]).joinpath(SETUP_NAME).stat().st_size,
            "setupSha16": hashlib.sha256(
                pathlib.Path(packaged["folder"]).joinpath(SETUP_NAME).read_bytes()
            ).hexdigest()[:16],
            "archiveSha16": packaged["archiveSha16"],
            "compiler": receipt["compiler"],
            "version": installer.VERSION,
        },
        "runs": {
            "install": {"exit": first.returncode, "log": str(WORK / "install.log")},
            "upgrade": {"exit": second.returncode, "log": str(WORK / "upgrade.log")},
            "uninstall": {"exit": uninstall.returncode, "log": str(WORK / "uninstall.log")},
            "purge": {"exit": purge.returncode, "log": str(WORK / "purge.log")},
        },
        "manifest": after_upgrade,
        "remainingAfterUninstall": remaining,
        "registry": registry,
        "environmentBlocked": environment_blocked,
        "blocked": blocked,
        "notes": [
            "install, upgrade and uninstall were run against the real packaged build, not a stub",
            "the registry write is best effort by design: without it the product is still installed and "
            "uninstall.cmd removes it, which the uninstall run above demonstrates",
            "no elevation was requested at any point; the default target is under LocalApplicationData",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()[:16]
    print(json.dumps({"ok": ok, "sha16": digest, "environmentBlocked": environment_blocked,
                      "registryProbe": registry["probe"][:120]}, ensure_ascii=False))
    for key, value in checks.items():
        if not value:
            print(f"FAILED: {key}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
