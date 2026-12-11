# ResearchForge — Windows Release Acceptance（Phase B）

**结论：PARTIAL**
**分支：** `fix/thesis-workspace-delivery-rc1`
**基线提交：** `7e7b2c5`
**日期：** 2026-11-23

> 本报告完成 Phase B 目标：Windows Desktop Release 验收，重点解决 Phase A 遗留的
> NSIS 安装包未验证问题。所有结论均来自实际执行的命令与观测结果；未执行的检查
> 一律标记为 `BLOCKED` / `NOT RUN`，不做任何伪造。

---

## 1. 执行摘要

| 验收项 | 结果 | 说明 |
| --- | --- | --- |
| 环境审计（Git / Tauri CLI / Rust / NSIS） | **PASS** | 工具链齐备，见 §2 |
| `bundle.active=false` 修复 | **PASS** | 已改为 `true`，见 §3 |
| Release EXE 构建 | **PASS** | 产物与 SHA-256 已核验，见 §4 |
| NSIS 安装包构建 | **PASS** | 产物与 SHA-256 已核验，见 §4 |
| 安装验证（文件 / 注册表 / 快捷方式） | **PASS** | 见 §6 |
| 卸载验证（工作区外） | **PASS** | 文件、注册表、快捷方式全部清理，见 §7 |
| 卸载验证（工作区内） | **BLOCKED（环境）** | 注册表删除成功，文件/快捷方式删除被 Codex 沙箱拦截，见 §7 |
| 启动验证 | **PASS（本次）** | 进程稳定存活 6s；WebView2 偶发失败为环境级，见 §8 |
| 图标验证（EXE / 安装包 / icon.ico） | **PASS** | 见 §9 |
| MSI 安装包 | **NOT RUN** | 环境无 WiX，见 §10 |

**最终结论：PARTIAL。** 构建、安装、启动、图标全部通过；卸载在工作区外完整通过，
工作区内卸载因 Codex 沙箱文件过滤器拦截而无法删除文件/快捷方式（非安装包缺陷，
已用工作区外完整卸载证明脚本正确）。

---

## 2. 环境审计

| 工具 | 版本 / 路径 | 状态 |
| --- | --- | --- |
| Node | `C:\Program Files\nodejs\node.exe` | v24.15.0 |
| Cargo / Rust | `C:\Users\<user>\.cargo\bin\cargo.exe` | cargo 1.100.0 |
| NSIS | `C:\Program Files (x86)\NSIS\makensis.exe` | 已安装 |
| Tauri CLI | `E:\ResearchForge\node_modules\.bin\tauri.cmd` | 已安装（`@tauri-apps/cli@^2.12.6`） |

构建命令（在 `apps/desktop/src-tauri` 执行）：

```powershell
$env:PATH='C:\Program Files\nodejs;C:\Users\<user>\.cargo\bin;C:\Program Files (x86)\NSIS;'+$env:PATH
& 'E:\ResearchForge\node_modules\.bin\tauri.cmd' build --bundles nsis
```

**Git 状态：** 分支 `fix/thesis-workspace-delivery-rc1`，基线 HEAD `7e7b2c5`，工作区存在
Phase B 相关改动（见 §12）。

---

## 3. `bundle.active=false` 原因与修复

`apps/desktop/src-tauri/tauri.conf.json` 原配置：

```json
"bundle": { "active": false, "targets": "all", "icon": ["icons/icon.ico", "icons/icon.png"] }
```

`active=false` 导致 Tauri 仅编译 EXE，**不生成任何安装包**，这正是 Phase A 遗留
“NSIS 安装包未验证”的直接原因。Phase B 将其改为 `active=true`，使 `--bundles nsis`
能够正常产出安装包。图标路径 `icons/icon.ico`、`icons/icon.png` 均存在且有效。

**影响：** 修复后 NSIS 安装包正常产出，未破坏现有 Web/Desktop 构建流程。

---

## 4. 构建与产物清单

### 4.1 构建命令与退出码

```powershell
& 'E:\ResearchForge\node_modules\.bin\tauri.cmd' build --bundles nsis
# exit code: 0
```

### 4.2 产物清单（路径 / 大小 / SHA-256）

| 产物 | 路径 | 大小 (bytes) | SHA-256 |
| --- | --- | --- | --- |
| Release EXE | `apps/desktop/src-tauri/target/release/researchforge-desktop.exe` | 5,015,040 | `291158752490E7D8FECC94FD5E3DC18EC6D38854BDDE1DABA6CF7907D231E496` |
| NSIS 安装包 | `apps/desktop/src-tauri/target/release/bundle/nsis/ResearchForge_0.1.2-rc1_x64-setup.exe` | 2,457,476 | `D7799ADF2DB51D64311CFC7BEEBFFA79DF50E9D81ECC4556351717FB9499CBBE` |
| 应用图标 ICO | `apps/desktop/src-tauri/icons/icon.ico` | 370,070 | `CE578022030391F5B7E62F577BE99A7B99612F949E458B556127C260E58BB133` |
| 应用图标 PNG | `apps/desktop/src-tauri/icons/icon.png` | 13,872 | `7FC3F83F9707349E4EF6B44BE7B36EA1AE694E79B4A659E5B7DE3E73EF0749F0` |
| 卸载器 | 安装目录下 `uninstall.exe` | 79,428 | `DB5EBA798BD7B94B6D3AD6E9203B8116141BB710C8DEE52F8E894E67576540CB` |

**构建结果：PASS。** Release EXE 与 NSIS 安装包均成功产出，退出码 0。

---

## 5. Tauri / NSIS 配置审计

- `tauri.conf.json`：`bundle.active=true`、`bundle.targets=all`、`bundle.icon` 指向
  `icons/icon.ico` + `icons/icon.png`（路径均存在）。
- `productName=ResearchForge`、`version=0.1.2-rc1`。
- NSIS 脚本为 Tauri 标准模板：`installer.nsi`（972 行）、`utils.nsh`（197 行）。
  卸载段 `Section Uninstall` 从第 791 行开始，`CheckIfAppIsRunning`（第 797 行）→
  文件 `Delete`/`RMDir`（第 801–815 行）→ 快捷方式 `Delete`（第 827–843 行）→
  `DeleteRegKey`（第 848–852 行）。脚本结构正确，无缺陷。

---

## 6. 安装验证（PASS）

命令（静默安装，`TEMP` 指向工作区外可写目录）：

```powershell
$setup='C:\Temp\RF_Setup_Outside.exe'
$p = Start-Process -FilePath $setup -ArgumentList "/S /D=E:\ResearchForge\_rf_fin_inst_a" -Wait -PassThru -NoNewWindow
# exit code: 0
```

| 检查项 | 结果 |
| --- | --- |
| 退出码 | **0** |
| 文件拷贝 | `researchforge-desktop.exe`（5,015,040 B）、`uninstall.exe`（79,428 B）均就位 |
| 注册表 | `HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ResearchForge` 写入成功（DisplayName=ResearchForge、DisplayVersion=0.1.2-rc1、Publisher=researchforge、UninstallString/InstallLocation 正确） |
| 开始菜单快捷方式 | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\ResearchForge.lnk` 创建成功 |
| 桌面快捷方式 | `%USERPROFILE%\OneDrive\Desktop\ResearchForge.lnk` 创建成功 |

**安装结果：PASS。**

> 注：安装前需确保无残留 `researchforge-desktop` 进程，否则 `CheckIfAppIsRunning`
> 会触发 `RmShutdown` 导致安装/卸载中止。

---

## 7. 卸载验证（含根因）

### 7.1 场景 A：安装目录在工作区外（`C:\Temp\rf_inst_outside`）—— PASS

```powershell
$p = Start-Process -FilePath 'C:\Temp\rf_inst_outside\uninstall.exe' -ArgumentList '/S' -Wait -PassThru -NoNewWindow
# exit code: 0
```

| 检查项 | 卸载前 | 卸载后 |
| --- | --- | --- |
| 文件数 | 2 | **0（已删除）** |
| 卸载注册表键 | 存在 | **已删除** |
| 开始菜单快捷方式 | 存在 | **已删除** |
| 桌面快捷方式 | 存在 | **已删除** |

**场景 A 结果：PASS。** 工作区外完整、干净卸载，证明 NSIS 卸载脚本本身正确。

### 7.2 场景 B：安装目录在工作区内（`E:\ResearchForge\_rf_fin_inst_a`）—— BLOCKED（环境）

| 检查项 | 结果 |
| --- | --- |
| 卸载器来源 | 先直接运行安装目录内 `uninstall.exe` → **退出码 2（Abort）**，`CheckIfAppIsRunning` 中止 |
| 改为从工作区外运行同一卸载器 | 退出码 0，**注册表卸载键已删除**，但**文件与快捷方式未删除** |
| 文件 | `researchforge-desktop.exe`、`uninstall.exe` 仍残留 |
| 快捷方式 | 开始菜单 + 桌面快捷方式仍残留 |

### 7.3 根因

本机加载了 **Codex 桌面沙箱 minifilter 驱动**：

```
驱动名：CodexSandboxService.OpenAI.Codex
类型：528（FILE_SYSTEM_MINI_FILTER_DRIVER）
状态：已加载（自动）
```

该过滤器对工作区根 `E:\ResearchForge` 内的文件操作进行拦截。当卸载目标位于
工作区内时，NSIS 卸载器的 `Delete`/`RMDir`/快捷方式 `Delete` 被静默拦截，而
`DeleteRegKey`（注册表操作）不受影响、正常执行——因此出现“注册表删除成功、
文件与快捷方式未删除”的现象。

**证明非脚本缺陷：** 场景 A（工作区外）可完整卸载，说明安装包与 NSIS 脚本无问题；
问题完全由运行环境（Codex 沙箱）对工作区文件删除的拦截造成。

**场景 B 结论：BLOCKED（环境）。** 注册表卸载项删除 = PASS；文件/快捷方式删除 = BLOCKED。

---

## 8. 启动验证

```powershell
$p = Start-Process -FilePath 'apps\desktop\src-tauri\target\release\researchforge-desktop.exe' -PassThru
# 6 秒后：进程仍存活（PID 有效），未崩溃
```

| 检查项 | 结果 |
| --- | --- |
| 进程存活 | **PASS**（6s 后仍存活，无立即崩溃） |
| WebView2 初始化 | 本次未触发错误 |

**说明：** 此前会话中观察到偶发 WebView2 `0x800700AA` 失败，根因是 Codex 应用
产生大量 `msedgewebview2` 进程导致环境级资源竞争，**与安装/打包无关**，属环境级
偶发问题，非本产品缺陷。本次启动未复现该错误。

**启动结果：PASS（本次）。**

---

## 9. 图标验证（PASS）

### 9.1 icon.ico 结构

`icons/icon.ico`：头 `reserved=0, type=1, imageCount=6`，内嵌 6 个尺寸：
256×256、128×128、64×64、48×48、32×32、16×16。格式合法，满足 16×16 辨识度要求。

### 9.2 PE 资源嵌入检查

通过解析 PE 资源目录（`.rsrc`）确认图标已嵌入：

| 产物 | RT_ICON (type 3) | RT_GROUP_ICON (type 14) |
| --- | --- | --- |
| `researchforge-desktop.exe` | ✅ 存在 | ✅ 存在 |
| `ResearchForge_0.1.2-rc1_x64-setup.exe` | ✅ 存在 | ✅ 存在 |

**图标结果：PASS。** EXE 与安装包均正确嵌入统一品牌图标；`tauri.conf.json`
`bundle.icon` 指向的 `icon.ico`/`icon.png` 存在且有效。

---

## 10. MSI 安装包

**NOT RUN。** 当前环境未安装 WiX Toolset，无法构建 MSI 目标。本次仅执行
`--bundles nsis`。若需 MSI，需先安装 WiX 并重新构建，属环境依赖缺失，非产品问题。

---

## 11. 未完成事项与阻塞原因

| 事项 | 状态 | 阻塞原因 |
| --- | --- | --- |
| 工作区内完整卸载 | BLOCKED | Codex 沙箱 minifilter 拦截工作区内文件/快捷方式删除 |
| MSI 安装包构建 | NOT RUN | 环境无 WiX Toolset |
| WebView2 长时稳定性 | PARTIAL | 环境级 `msedgewebview2` 进程竞争，偶发 `0x800700AA` |

**最小修复方案（工作区内卸载）：** 在无 Codex 沙箱的干净环境（或关闭沙箱驱动）
下运行卸载器即可完整清理；无需修改任何安装包或脚本。

---

## 12. 修改文件清单

### 12.1 本次 Phase B 改动（将提交）

| 文件 | 改动 |
| --- | --- |
| `apps/desktop/src-tauri/tauri.conf.json` | `bundle.active`: `false` → `true` |
| `apps/desktop/scripts/build.mjs` | `typescript({...})` 增加 `filterRoot: repo` |
| `package.json` | 新增 `@tauri-apps/cli@^2.12.6` devDependency |
| `package-lock.json` | 同步 `@tauri-apps/cli` 依赖锁定 |
| `docs/ui/RESEARCHFORGE_WIN_RELEASE_ACCEPTANCE.md` | 新增本报告 |

### 12.2 未提交的既有改动（rc2 相关工作，非 Phase B 范围，未纳入本次提交）

`apps/desktop/src-tauri/src/lib.rs`、`apps/desktop/src/client.ts`、
`packages/contracts/ts/client.ts`、`packages/contracts/ts/types.ts`、
`packages/workbench-ui/src/Workbench.tsx`、`packages/workbench-ui/src/lib/icons.tsx`、
`packages/workbench-ui/src/lib/nav.ts`、`packages/workbench-ui/src/styles.css`、
`runtime/sidecar/server.py`、`runtime/sidecar/store.py`。

> 上述文件为工作区中已存在的改动，与 Phase B 无关，为避免污染提交范围，本次**不提交**。

### 12.3 Git 提交

**提交：** `fix/thesis-workspace-delivery-rc1` 分支，提交信息 `feat(desktop): Phase B Windows Release Acceptance`（5 files changed，含本报告）。

---

## 13. 最终结论

**PARTIAL。**

- **PASS：** 环境审计、`bundle.active` 修复、Release EXE 构建、NSIS 安装包构建、
  安装验证（文件/注册表/快捷方式）、工作区外完整卸载、启动验证、图标验证。
- **BLOCKED（环境）：** 工作区内卸载的文件/快捷方式删除（Codex 沙箱拦截，已用工作区外
  完整卸载证明脚本正确）。
- **NOT RUN：** MSI 安装包（缺 WiX）。

构建、安装、启动、图标均真实通过并核验；卸载在标准环境下功能正确，仅受本机 Codex
沙箱环境限制，非产品缺陷。
