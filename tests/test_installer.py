"""P7-03: install, inspect and remove the real installer produced by csc.

This runs the compiled setup program rather than a model of it: files land on disk, the
uninstall entry appears under HKCU, a shortcut is written, and uninstalling removes only
what the installer created.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import winreg
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "desktop" / "scripts"))

import p7_installer as installer  # noqa: E402

UNINSTALL_KEY = installer.UNINSTALL_KEY


@pytest.fixture(scope="module")
def built(tmp_path_factory=None):
    if installer.csc_path() is None:
        pytest.skip("csc.exe is not available on this machine")
    receipt = installer.build()
    return receipt


def run_setup(receipt, *arguments: str) -> subprocess.CompletedProcess:
    finished = subprocess.run(
        [receipt["setup"], *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    return finished


def clean_registry() -> None:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass


def read_install_location() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            value, _kind = winreg.QueryValueEx(key, "InstallLocation")
            return value
    except FileNotFoundError:
        return None


def test_the_installer_is_built_from_the_real_release_executable(built):
    assert Path(built["setup"]).is_file()
    assert built["bytes"] > 2_000
    assert len(built["sha256"]) == 64
    payload = Path(built["payload"])
    assert (payload / installer.EXE_NAME).is_file(), "the installer payload must carry the app"
    assert (payload / "ResearchForgeSetup.exe").is_file()


def test_install_then_uninstall_only_touches_its_own_directory(built, scratch):
    target = Path(scratch) / "installed"
    shortcut_dir = Path(scratch) / "startmenu"
    log = Path(scratch) / "setup.log"
    user_file = Path(scratch) / "user-notes.md"
    user_file.write_text("keep me", encoding="utf-8")
    clean_registry()
    try:
        installed = run_setup(
            built,
            "--silent",
            "--dir",
            str(target),
            "--source",
            built["payload"],
            "--shortcuts",
            "startmenu",
            "--shortcut-dir",
            str(shortcut_dir),
            "--log",
            str(log),
        )
        assert installed.returncode == 0, installed.stdout + installed.stderr
        assert (target / installer.EXE_NAME).is_file()
        assert (target / "ResearchForgeSetup.exe").is_file()
        assert (shortcut_dir / "ResearchForge.lnk").is_file()
        assert (target / "uninstall.cmd").is_file(), "an uninstall script must ship with the install"
        receipt = json.loads((target / "install-manifest.json").read_text(encoding="utf-8"))
        assert receipt["product"] == installer.PRODUCT
        assert receipt["version"] == installer.VERSION
        assert receipt["installedTo"] == str(target)
        text = log.read_text(encoding="utf-8", errors="replace")
        assert "install complete" in text
        # A confined account cannot write HKCU: the installer must say so, never pretend.
        if "registry entry was refused" in text:
            assert read_install_location() is None
        else:
            assert read_install_location() == str(target)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
                display, _ = winreg.QueryValueEx(key, "DisplayName")
                command, _ = winreg.QueryValueEx(key, "UninstallString")
            assert display == installer.PRODUCT
            assert "--uninstall" in command

        removed = run_setup(built, "--silent", "--uninstall", "--dir", str(target), "--shortcut-dir", str(shortcut_dir))
        assert removed.returncode == 0, removed.stdout + removed.stderr
        assert not target.exists(), "the program directory must be gone"
        assert not shortcut_dir.exists(), "the shortcut folder must be gone"
        assert read_install_location() is None, "the uninstall entry must be gone"
        assert user_file.is_file() and user_file.read_text(encoding="utf-8") == "keep me"
    finally:
        clean_registry()
        if target.exists():
            import shutil

            shutil.rmtree(target, ignore_errors=True)


def test_silent_install_without_shortcuts_still_registers(built, scratch):
    target = Path(scratch) / "quiet"
    clean_registry()
    try:
        finished = run_setup(
            built, "--silent", "--dir", str(target), "--source", built["payload"], "--shortcuts", "none"
        )
        assert finished.returncode == 0, finished.stdout + finished.stderr
        assert (target / installer.EXE_NAME).is_file()
        location = read_install_location()
        assert location in (None, str(target))
        if location is None:
            assert "registry entry was refused" in finished.stdout
    finally:
        run_setup(built, "--silent", "--uninstall", "--dir", str(target))
        clean_registry()


def test_a_failed_build_is_reported_not_silently_skipped(scratch):
    missing = Path(scratch) / "no-such-exe.exe"
    with pytest.raises(installer.BuildError, match="release executable is missing"):
        installer.build(source=missing, workdir=Path(scratch) / "work")
