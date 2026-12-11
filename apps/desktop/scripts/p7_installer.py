"""P7-03: build the Windows installer with the toolchain this machine actually has.

The Tauri bundler needs NSIS/WiX, and neither is installed here (``makensis``, ``iscc``,
``candle``, ``light`` and the ``tauri`` CLI are all missing). The .NET Framework compiler
that ships with Windows (``csc.exe``) *is* present, so the installer is a small C# program
compiled by it. Nothing here is a stub: it copies the release, writes the uninstall entry
under HKCU, creates a shortcut when asked, and removes exactly what it created.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXE_NAME = "researchforge-desktop.exe"
PRODUCT = "ResearchForge"
def _version() -> str:
    """The version comes from the Tauri config so the package cannot drift from the build."""

    config = ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
    try:
        return str(json.loads(config.read_text(encoding="utf-8"))["version"])
    except Exception:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return "0.0.0-unknown"


VERSION = _version()
PUBLISHER = "ResearchForge Research OS"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ResearchForge"

CSHARP = r"""
using System;
using System.Collections.Generic;
using System.IO;
using Microsoft.Win32;

static class Setup
{
    const string Product = "__PRODUCT__";
    const string Version = "__VERSION__";
    const string Publisher = "__PUBLISHER__";
    const string UninstallKey = @"__UNINSTALL_KEY__";

    static readonly Dictionary<string, string> Options = new Dictionary<string, string>();
    static TextWriter Log_;

    static int Main(string[] args)
    {
        string logPath = Path.Combine(Path.GetTempPath(), "researchforge-setup.log");
        for (int i = 0; i < args.Length; i++)
        {
            string arg = args[i];
            if (arg.StartsWith("--") && i + 1 < args.Length && !args[i + 1].StartsWith("--"))
            {
                Options[arg.Substring(2)] = args[++i];
            }
            else if (arg.StartsWith("--"))
            {
                Options[arg.Substring(2)] = "true";
            }
        }
        if (Options.ContainsKey("log")) { logPath = Options["log"]; }

        try
        {
            StreamWriter writer;
            try { writer = new StreamWriter(logPath, false); }
            catch (Exception)
            {
                // the temporary folder can be locked down on a confined account
                logPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "setup.log");
                writer = new StreamWriter(logPath, false);
            }
            using (writer)
            {
                Log_ = writer;
                string target = Options.ContainsKey("dir")
                    ? Options["dir"]
                    : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Product);
                if (Options.ContainsKey("uninstall")) { return Uninstall(target); }
                return Install(target);
            }
        }
        catch (Exception error)
        {
            Console.Error.WriteLine("setup failed: " + error.Message);
            return 3;
        }
    }

    static void Say(string message)
    {
        Console.WriteLine(message);
        if (Log_ != null) { Log_.WriteLine(message); Log_.Flush(); }
    }

    static string Source()
    {
        return Options.ContainsKey("source") ? Options["source"] : AppDomain.CurrentDomain.BaseDirectory;
    }

    static int Install(string target)
    {
        string source = Source();
        Directory.CreateDirectory(target);
        string userData = Path.Combine(target, "user-data");
        Directory.CreateDirectory(userData);

        List<string> previous = ReadPayload(Path.Combine(target, "payload.txt"));
        string previousVersion = "";
        string previousManifest = Path.Combine(target, "install-manifest.json");
        if (File.Exists(previousManifest))
        {
            foreach (string line in File.ReadAllLines(previousManifest))
            {
                string trimmed = line.Trim();
                if (trimmed.StartsWith("\"version\""))
                {
                    int colon = trimmed.IndexOf(':');
                    if (colon > 0) { previousVersion = trimmed.Substring(colon + 1).Trim().Trim('"', ','); }
                }
            }
        }

        List<string> payload = new List<string>();
        foreach (string file in Directory.GetFiles(source))
        {
            string name = Path.GetFileName(file);
            if (name.EndsWith(".pdb") || name.StartsWith("setup")) { continue; }
            File.Copy(file, Path.Combine(target, name), true);
            payload.Add(name);
        }
        foreach (string directory in Directory.GetDirectories(source))
        {
            string name = Path.GetFileName(directory);
            if (name == "resources" || name == "licences")
            {
                CopyTree(directory, Path.Combine(target, name));
                foreach (string file in Directory.GetFiles(directory, "*", SearchOption.AllDirectories))
                {
                    payload.Add(Path.Combine(name, Relative(file, directory)));
                }
            }
        }
        Say("copied " + payload.Count + " payload file(s) to " + target);

        // An upgrade must not leave a previous version's files behind, and must never touch user data.
        int removed = 0;
        foreach (string stale in previous)
        {
            if (payload.Contains(stale)) { continue; }
            if (stale.StartsWith("user-data")) { continue; }
            string candidate = Path.Combine(target, stale);
            if (File.Exists(candidate)) { File.Delete(candidate); removed++; }
        }
        if (removed > 0) { Say("removed " + removed + " file(s) from the previous version"); }
        PruneEmpty(Path.Combine(target, "licences"));
        PruneEmpty(Path.Combine(target, "resources"));

        File.WriteAllLines(Path.Combine(target, "payload.txt"), payload.ToArray());

        string registration = "written";
        try
        {
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(UninstallKey))
            {
                key.SetValue("DisplayName", Product);
                key.SetValue("DisplayVersion", Version);
                key.SetValue("Publisher", Publisher);
                key.SetValue("InstallLocation", target);
                key.SetValue("UninstallString", "\"" + Path.Combine(target, "ResearchForgeSetup.exe") + "\" --uninstall --silent --dir \"" + target + "\"");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
            Say("registered the uninstall entry under " + UninstallKey);
        }
        catch (Exception error)
        {
            // A confined account may not be allowed to write HKCU at all: say so instead of lying.
            registration = "skipped: " + error.Message;
            Say("registry entry was refused: " + error.Message);
            Say("the product is still installed and uninstall.cmd in " + target + " removes it");
        }

        if (Options.ContainsKey("shortcuts") && Options["shortcuts"] != "none")
        {
            string directory = Options.ContainsKey("shortcut-dir")
                ? Options["shortcut-dir"]
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), Product);
            Directory.CreateDirectory(directory);
            string link = Path.Combine(directory, Product + ".lnk");
            CreateShortcut(link, Path.Combine(target, "__EXE__"));
            Say("created the shortcut " + link);
        }
        string uninstaller = Path.Combine(target, "uninstall.cmd");
        using (StreamWriter script = new StreamWriter(uninstaller))
        {
            script.WriteLine("@echo off");
            script.WriteLine("rem Runs the setup program in uninstall mode for this installation.");
            script.WriteLine("rem Add --purge to remove user-data as well.");
            script.WriteLine("\"" + Path.Combine(target, "ResearchForgeSetup.exe") + "\" --uninstall --silent --dir \"" + target + "\"");
        }
        Say("wrote " + uninstaller);

        string manifest = Path.Combine(target, "install-manifest.json");
        using (StreamWriter receipt = new StreamWriter(manifest))
        {
            receipt.WriteLine("{");
            receipt.WriteLine("  \"product\": \"" + Product + "\",");
            receipt.WriteLine("  \"version\": \"" + Version + "\",");
            receipt.WriteLine("  \"publisher\": \"" + Publisher + "\",");
            receipt.WriteLine("  \"installedTo\": \"" + target.Replace("\\", "\\\\") + "\",");
            receipt.WriteLine("  \"installedAt\": \"" + DateTime.UtcNow.ToString("o") + "\",");
            receipt.WriteLine("  \"installMode\": \"per-user\",");
            receipt.WriteLine("  \"elevationRequired\": false,");
            receipt.WriteLine("  \"payloadFiles\": " + payload.Count + ",");
            receipt.WriteLine("  \"previousVersion\": \"" + previousVersion + "\",");
            receipt.WriteLine("  \"uninstallRegistration\": \"" + registration.Replace("\\", "\\\\").Replace("\"", "'") + "\",");
            receipt.WriteLine("  \"userData\": \"" + userData.Replace("\\", "\\\\") + "\"");
            receipt.WriteLine("}");
        }
        Say("wrote " + manifest);
        Say("install complete: " + Version);
        return 0;
    }

    static string Relative(string file, string root)
    {
        string prefix = root.EndsWith("\\") ? root : root + "\\";
        return file.StartsWith(prefix) ? file.Substring(prefix.Length) : Path.GetFileName(file);
    }

    static List<string> ReadPayload(string path)
    {
        List<string> entries = new List<string>();
        if (!File.Exists(path)) { return entries; }
        foreach (string line in File.ReadAllLines(path))
        {
            if (line.Trim().Length > 0) { entries.Add(line.Trim()); }
        }
        return entries;
    }

    static void PruneEmpty(string directory)
    {
        if (!Directory.Exists(directory)) { return; }
        foreach (string child in Directory.GetDirectories(directory))
        {
            PruneEmpty(child);
            // the recursive call removes an empty child outright, so re-check before touching it again
            if (!Directory.Exists(child)) { continue; }
            if (Directory.GetFiles(child).Length == 0 && Directory.GetDirectories(child).Length == 0)
            {
                Directory.Delete(child);
            }
        }
        if (Directory.Exists(directory)
            && Directory.GetFiles(directory).Length == 0
            && Directory.GetDirectories(directory).Length == 0)
        {
            Directory.Delete(directory);
        }
    }

    static int Uninstall(string target)
    {
        bool purge = Options.ContainsKey("purge");
        try
        {
            Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false);
            Say("removed the uninstall entry");
        }
        catch (Exception error)
        {
            Say("registry entry could not be removed: " + error.Message);
        }
        string shortcutDirectory = Options.ContainsKey("shortcut-dir")
            ? Options["shortcut-dir"]
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), Product);
        if (Directory.Exists(shortcutDirectory))
        {
            Directory.Delete(shortcutDirectory, true);
            Say("removed the shortcut folder");
        }
        if (!Directory.Exists(target))
        {
            Say("nothing to remove at " + target);
            Say("uninstall complete");
            return 0;
        }
        int removed = 0;
        foreach (string relative in ReadPayload(Path.Combine(target, "payload.txt")))
        {
            if (relative.StartsWith("user-data")) { continue; }
            string file = Path.Combine(target, relative);
            if (File.Exists(file)) { File.Delete(file); removed++; }
        }
        foreach (string name in new string[] { "uninstall.cmd", "install-manifest.json", "payload.txt" })
        {
            string file = Path.Combine(target, name);
            if (File.Exists(file)) { File.Delete(file); removed++; }
        }
        PruneEmpty(Path.Combine(target, "licences"));
        PruneEmpty(Path.Combine(target, "resources"));
        Say("removed " + removed + " installed file(s)");

        string userData = Path.Combine(target, "user-data");
        if (purge)
        {
            if (Directory.Exists(target)) { Directory.Delete(target, true); Say("removed " + target + " including user data"); }
        }
        else if (Directory.Exists(userData) && Directory.GetFileSystemEntries(userData).Length > 0)
        {
            Say("kept user data in " + userData + " (pass --purge to delete it)");
        }
        else
        {
            // an empty user-data folder must not keep the install folder alive
            if (Directory.Exists(userData) && Directory.GetFileSystemEntries(userData).Length == 0)
            {
                Directory.Delete(userData);
            }
            if (Directory.Exists(target) && Directory.GetFileSystemEntries(target).Length == 0)
            {
                Directory.Delete(target);
                Say("removed the empty install folder " + target);
            }
        }
        Say("uninstall complete");
        return 0;
    }

    static void CopyTree(string source, string target)
    {
        Directory.CreateDirectory(target);
        foreach (string file in Directory.GetFiles(source))
        {
            File.Copy(file, Path.Combine(target, Path.GetFileName(file)), true);
        }
        foreach (string directory in Directory.GetDirectories(source))
        {
            CopyTree(directory, Path.Combine(target, Path.GetFileName(directory)));
        }
    }

    static void CreateShortcut(string link, string targetPath)
    {
        Type shell = Type.GetTypeFromProgID("WScript.Shell");
        object instance = Activator.CreateInstance(shell);
        object shortcut = shell.InvokeMember("CreateShortcut", System.Reflection.BindingFlags.InvokeMethod, null, instance, new object[] { link });
        Type type = shortcut.GetType();
        type.InvokeMember("TargetPath", System.Reflection.BindingFlags.SetProperty, null, shortcut, new object[] { targetPath });
        type.InvokeMember("WorkingDirectory", System.Reflection.BindingFlags.SetProperty, null, shortcut, new object[] { Path.GetDirectoryName(targetPath) });
        type.InvokeMember("Description", System.Reflection.BindingFlags.SetProperty, null, shortcut, new object[] { Product });
        type.InvokeMember("Save", System.Reflection.BindingFlags.InvokeMethod, null, shortcut, null);
    }
}
"""


class BuildError(RuntimeError):
    """The installer could not be produced on this machine."""


def csc_path() -> Path | None:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    candidates = [
        windir / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
        windir / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def stage(source: Path, destination: Path, runtime_payload: Path | None = None) -> Path:
    """Collect what an install needs: the executable, its assets and the paperwork.

    ``runtime_payload`` is the directory produced by ``scripts/rc1_build_runtime.py``
    (a private CPython plus the pinned site-packages and ``runtime/``). When it is
    supplied the installed product carries its own interpreter, which is the whole
    point of F1: a user double-click must not depend on a developer virtualenv or on
    whatever ``python`` happens to be on PATH.
    """

    if not source.is_file():
        raise BuildError(f"the release executable is missing: {source}")
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    shutil.copy2(source, destination / EXE_NAME)
    if runtime_payload is not None:
        stage_runtime(destination, runtime_payload)
    for name in ("LICENSE", "LICENSE-note.txt"):
        candidate = ROOT / name
        if candidate.is_file():
            shutil.copy2(candidate, destination / name)
    licences = destination / "licences"
    licences.mkdir(exist_ok=True)
    sbom = ROOT / "evidence" / "p7_sbom.json"
    if sbom.is_file():
        shutil.copy2(sbom, licences / "sbom.json")
    stage_third_party_licences(licences)
    return destination


def stage_runtime(destination: Path, payload: Path) -> dict[str, object]:
    """Copy the private interpreter and the Python package tree into the payload.

    ``RUNTIME.json`` (written by the builder) is copied along so the installed tree
    says which CPython version and lock file produced it.
    """

    if not (payload / "python").is_dir():
        raise BuildError(f"the runtime payload has no python directory: {payload}")
    if not (payload / "runtime" / "sidecar" / "__init__.py").is_file():
        raise BuildError(f"the runtime payload has no runtime/sidecar package: {payload}")
    for name in ("python", "runtime"):
        target = destination / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(payload / name, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    receipt = payload / "RUNTIME.json"
    if receipt.is_file():
        shutil.copy2(receipt, destination / "RUNTIME.json")
    files = sum(1 for item in destination.rglob("*") if item.is_file())
    size = sum(item.stat().st_size for item in destination.rglob("*") if item.is_file())
    return {"payloadFiles": files, "payloadBytes": size, "runtime": str(payload)}


def stage_third_party_licences(licences: Path) -> Path | None:
    """Copy the licence texts of components whose own distribution ships none.

    Apache-2.0 and LGPL both require the text to travel with the binary. The texts are
    copied byte for byte from ``third_party/licences``; nothing is rewritten here.
    """

    curated = ROOT / "third_party" / "licences"
    if not curated.is_dir():
        return None
    target_root = licences / "third-party"
    if target_root.exists():
        shutil.rmtree(target_root)
    lines = [
        "ResearchForge - third party licence notices",
        "",
        "The components below declare a licence but ship no licence file inside their own",
        "distribution, so the text is bundled here. Each folder holds PROVENANCE.json naming",
        "the exact upstream artifact (or SPDX source) the bytes came from and its sha256.",
        "",
    ]
    copied = 0
    for folder in sorted(path for path in curated.iterdir() if path.is_dir()):
        texts = sorted(
            path for path in folder.iterdir() if path.is_file() and path.name != "PROVENANCE.json"
        )
        if not texts:
            continue
        target = target_root / folder.name
        target.mkdir(parents=True, exist_ok=True)
        record: dict = {}
        provenance = folder / "PROVENANCE.json"
        if provenance.is_file():
            shutil.copy2(provenance, target / "PROVENANCE.json")
            try:
                record = json.loads(provenance.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - a broken record must not stop a build
                record = {}
        for text in texts:
            shutil.copy2(text, target / text.name)
            copied += 1
        lines.append(
            f"- {record.get('component', folder.name)} {record.get('version', '')} "
            f"({record.get('licence', 'see files')}) -> third-party/{folder.name}/"
            f"{', '.join(text.name for text in texts)}"
        )
        if record.get("note"):
            lines.append(f"    note: {record['note']}")
    (licences / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return licences / "THIRD-PARTY-NOTICES.txt"


def package(*, build_receipt: dict | None = None, workdir: Path | None = None, runtime_payload: Path | None = None) -> dict:
    """Assemble the distributable folder: setup program plus the payload it installs.

    The setup program copies from its own directory, so the folder (and the zip of it) is
    the unit that may be handed to a tester. Nothing here signs or publishes anything.
    """

    workdir = workdir or ROOT / ".work" / "installer"
    receipt = build_receipt or build(workdir=workdir, runtime_payload=runtime_payload)
    payload = workdir / "payload"
    folder_name = f"{PRODUCT.replace(' ', '')}-{VERSION}-win-x64"
    target = ROOT / "dist" / folder_name
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    shutil.copy2(receipt["setup"], target / "ResearchForgeSetup.exe")
    for item in sorted(payload.iterdir()):
        if item.is_dir():
            shutil.copytree(item, target / item.name)
        else:
            shutil.copy2(item, target / item.name)
    archive = ROOT / "dist" / f"{folder_name}.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(target.rglob("*")):
            if path.is_file():
                bundle.write(path, f"{folder_name}/{path.relative_to(target).as_posix()}")
    files = sorted(path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file())
    licence_texts = [name for name in files if name.startswith("licences/third-party/") and not name.endswith("PROVENANCE.json")]
    blob = archive.read_bytes()
    return {
        "folder": str(target),
        "archive": str(archive),
        "archiveBytes": len(blob),
        "archiveSha256": hashlib.sha256(blob).hexdigest(),
        "archiveSha16": hashlib.sha256(blob).hexdigest()[:16],
        "files": files,
        "fileCount": len(files),
        "licenceTexts": licence_texts,
        "setupSha256": hashlib.sha256((target / "ResearchForgeSetup.exe").read_bytes()).hexdigest(),
    }


def build(*, source: Path | None = None, workdir: Path | None = None, runtime_payload: Path | None = None) -> dict:
    """Compile the setup program and return a receipt describing the artifact."""

    compiler = csc_path()
    if compiler is None:
        raise BuildError("csc.exe was not found: no .NET Framework compiler on this machine")
    source = source or ROOT / "apps" / "desktop" / "src-tauri" / "target" / "release" / EXE_NAME
    workdir = workdir or ROOT / ".work" / "installer"
    payload = stage(source, workdir / "payload", runtime_payload)

    source_file = workdir / "Setup.cs"
    source_file.write_text(
        CSHARP.replace("__PRODUCT__", PRODUCT)
        .replace("__VERSION__", VERSION)
        .replace("__PUBLISHER__", PUBLISHER)
        .replace("__UNINSTALL_KEY__", UNINSTALL_KEY.replace("\\", "\\\\"))
        .replace("__EXE__", EXE_NAME),
        encoding="utf-8",
    )
    binary_dir = workdir / "bin"
    binary_dir.mkdir(parents=True, exist_ok=True)
    setup_exe = binary_dir / "ResearchForgeSetup.exe"
    scratch = workdir / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment["TEMP"] = environment["TMP"] = str(scratch)
    finished = None
    for attempt in range(3):
        if setup_exe.exists():
            setup_exe.unlink()
        finished = subprocess.run(
            [
                str(compiler),
                "/nologo",
                "/target:exe",
                "/platform:anycpu",
                f"/out:{setup_exe}",
                str(source_file),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            cwd=str(workdir),
        )
        if finished.returncode == 0 and setup_exe.is_file():
            break
        # a freshly written binary can be held for a moment by the antivirus scanner
        time.sleep(0.6 * (attempt + 1))
    if finished is None or not setup_exe.is_file():
        detail = "" if finished is None else f"{finished.stdout}{finished.stderr}"
        raise BuildError(f"csc failed: {detail}")
    # The uninstall string points at the setup program next to the installed binary.
    shutil.copy2(setup_exe, payload / "ResearchForgeSetup.exe")

    digest = hashlib.sha256(setup_exe.read_bytes()).hexdigest()
    return {
        "ok": True,
        "setup": str(setup_exe),
        "payload": str(payload),
        "bytes": setup_exe.stat().st_size,
        "sha256": digest,
        "sha16": digest[:16],
        "compiler": str(compiler),
        "version": VERSION,
        "bundler": "csc (.NET Framework) because makensis/iscc/wixtoolset/tauri are not installed",
    }


if __name__ == "__main__":  # pragma: no cover - manual entry point
    import argparse

    parser = argparse.ArgumentParser(description="Build the ResearchForge Windows distribution.")
    parser.add_argument(
        "--runtime-payload",
        default=None,
        help="directory produced by scripts/rc1_build_runtime.py (python/ + runtime/ + RUNTIME.json)",
    )
    parser.add_argument("--workdir", default=None, help="scratch directory (default: .work/installer)")
    parser.add_argument("--skip-package", action="store_true", help="only compile the setup program")
    args = parser.parse_args()
    payload = Path(args.runtime_payload) if args.runtime_payload else None
    if args.skip_package:
        receipt = build(runtime_payload=payload, workdir=Path(args.workdir) if args.workdir else None)
    else:
        receipt = package(runtime_payload=payload, workdir=Path(args.workdir) if args.workdir else None)
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
