# Task B — installer compatibility for a normal (non-elevated) Windows user

Status: engineering work complete; two items stay **BLOCKED** because this machine cannot show them.

## What was asked

Reproduce the HKCU write failure a normal Windows user hits, fix install / upgrade / uninstall,
never require unnecessary administrator rights, and keep real cross-machine verification BLOCKED
when a second physical machine is unavailable.

## 1. Reproducing the HKCU failure

Every probe below ran in this session, on this machine.

| probe | result |
| --- | --- |
| `whoami /groups` → integrity level | **Medium Mandatory Level** (normal user token, not elevated) |
| `whoami /groups` → administrators group | `BUILTIN\Administrators` is "Group used for deny only" |
| Python child process token | integrity **Low** (`S-1-16-4096`) — the session lowers child processes |
| `Get-Acl 'HKCU:\Software'` | `<host>\<user>` FullControl Allow, `NT AUTHORITY\RESTRICTED` ReadKey, **no Deny ACE** |
| `Get-Acl 'HKCU:\...\CurrentVersion\Uninstall'` | same shape: full control for the user, no Deny |
| `winreg.CreateKeyEx(HKEY_CURRENT_USER, ...\Uninstall\ResearchForgeProbe, KEY_WRITE)` | `WRITE_REFUSED PermissionError [WinError 5] 拒绝访问。` |
| writing `HKCU\Environment`, `HKCU\Volatile Environment`, `HKCU\Software\Classes` | same `WinError 5` |
| opening `%USERPROFILE%\NTUSER.DAT` read/write | refused |

The installer log shows the same failure from the product's own code:

```
registry entry was refused: 对注册表项"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Uninstall\ResearchForge"的访问被拒绝。
```

**Conclusion.** The DACL grants the user full control and there is no Deny entry, yet every write is
refused — including writes to keys the user owns. The blocker is this session's file/registry sandbox,
not the Windows rule for a normal user. So the installer must (and now does) treat the registry write
as best effort and remain a working product without it. It is *not* evidence that a normal Windows
user cannot write HKCU, and this document says so rather than claiming a fix for a fault that was
never the operating system's.

## 2. What the installer does now

Source: `apps/desktop/scripts/p7_installer.py` (C# compiled with `csc.exe`, no NSIS/Inno/WiX available
on this machine).

- **Per-user only.** Default target is `%LOCALAPPDATA%\ResearchForge`; there is no
  `requestedExecutionLevel` manifest anywhere in the source, so Windows never prompts for elevation.
  `install-manifest.json` records `installMode: "per-user"` and `elevationRequired: false`.
- **Registry is optional.** The HKCU uninstall entry is attempted, and its outcome is written to
  `install-manifest.json` as `uninstallRegistration` = `written` or `skipped: <reason>`. On failure the
  installer still finishes with exit 0 and prints that `uninstall.cmd` removes the product. Nothing
  pretends the entry exists.
- **Upgrades are safe.** A payload list (`payload.txt`) is written at install time. On the next run the
  installer reads the previous list and deletes files this build no longer ships (skipping `user-data`),
  then prunes empty directories, then records `previousVersion`.
- **User data survives.** `user-data/` is created at install, never overwritten by an upgrade, kept by
  `--uninstall`, and removed only by `--uninstall --purge`.
- **Uninstall is idempotent.** With no install folder present it returns 0 and says so.

### Two real defects found by running it

1. `PruneEmpty` deleted an empty child directory inside the recursion and then queried that same path
   again → `DirectoryNotFoundException` surfaced as
   `setup failed: 未能找到路径"...\licences\third-party\browser-use-sdk"的一部分。`, uninstall exit **3**.
   Fixed by re-checking `Directory.Exists(child)` after the recursive call and guarding the delete.
2. An empty `user-data/` folder kept the install folder alive after uninstall, so the program directory
   never disappeared. Fixed: delete an empty `user-data/` before testing whether the target is empty.

## 3. Evidence

`evidence/p7_installer_compat.json` — produced by `scripts/p7_installer_compat.py`, which runs the real
packaged build (install → simulated previous-version payload → upgrade → uninstall → purge uninstall)
and asserts 26 checks, all true:

| check group | what it proves |
| --- | --- |
| `no_elevation_manifest_in_source`, `default_target_is_per_user`, `installer_has_no_admin_requirement_documented` | no admin rights are requested anywhere |
| `install_exit_zero`, `install_copies_the_executable`, `install_carries_the_licences`, `install_writes_a_payload_list`, `install_creates_the_user_data_folder`, `install_records_a_per_user_install`, `install_does_not_require_elevation`, `install_reports_the_registry_outcome`, `install_creates_the_shortcut` | install works for this user without elevation |
| `upgrade_exit_zero`, `upgrade_removes_stale_payload`, `upgrade_keeps_user_data`, `upgrade_records_the_previous_version`, `upgrade_keeps_the_licences` | an upgrade replaces program files, keeps data |
| `uninstall_exit_zero`, `uninstall_removes_the_payload`, `uninstall_removes_the_licences`, `uninstall_removes_the_shortcut`, `uninstall_keeps_user_data` | uninstall removes only what it installed |
| `purge_exit_zero`, `purge_removes_user_data` | `--purge` is the only path that deletes data |
| `install_leaves_files_outside_untouched`, `uninstall_leaves_files_outside_untouched` | nothing outside the install folder is touched |

`tests/test_installer.py` — 8 passed, including the four new ones for per-user defaults, the recorded
registry outcome, upgrade replacement, and `--uninstall` vs `--uninstall --purge`.

## 4. Still BLOCKED (not claimed as done)

| item | why | what would unblock it |
| --- | --- | --- |
| The uninstall entry appears in *Apps & features* for a normal user | this session cannot write HKCU at all, so the written path cannot be exercised here | run the setup once outside this sandbox on an ordinary user account and confirm the entry |
| A second physical Windows machine installs, upgrades and uninstalls | no second machine is reachable from this session; the two-device pilot ran two logical devices on one machine | grant access to a second Windows machine |

Both are recorded inside `evidence/p7_installer_compat.json` under `blocked`, with the raw registry
probe output as evidence.

## 5. Package identity

`apps/desktop/scripts/p7_installer.py::package()` assembles
`dist/ResearchForge-0.1.0-win-x64/` (setup + payload + all nine licence texts +
`licences/THIRD-PARTY-NOTICES.txt`) and a zip of it. The archive sha16 and the setup sha16 are recorded
in `evidence/p7_installer_compat.json` and `evidence/p7_licences.json` so the tested bytes and the
documented bytes can be compared.

## HUMAN REVIEW REQUIRED

- Whether to ship an installer without an uninstall registration on machines where HKCU is locked down,
  or to instruct users to run `uninstall.cmd` — product decision, not a test outcome.
- Authenticode signing of `ResearchForgeSetup.exe` is **not** done: no code-signing certificate exists in
  this project and none was purchased. Task E covers the key-handling runbook only.
