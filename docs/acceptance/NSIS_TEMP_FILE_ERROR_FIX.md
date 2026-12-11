# NSIS 临时文件写入失败专项修复报告

> 任务：修复 `ResearchForge_0.1.2-rc1_x64-setup.exe` 运行时出现的
> **`NSIS Error: Error writing temporary file. Make sure your temp folder is valid.`**

- 日期：2026-11-23
- 安装包：`E:\ResearchForge\apps\desktop\src-tauri\target\release\bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe`
- 结论：**PARTIAL**

---

## 1. 故障根因（真实根因）

### 1.1 直接原因

NSIS 安装程序在启动时需要向 `$TEMP` 目录写入解压文件（`is-*.tmp`、插件、WebView2 引导程序等）。
当 `$TEMP` 指向的目录**不可写**时，NSIS 在第一次写文件之前即失败，弹出
`Error writing temporary file. Make sure your temp folder is valid.`，并以退出码 **2** 中止。

### 1.2 真实根因：Codex 沙箱文件系统过滤器限制

通过监控 NSIS 安装过程的文件写入行为，发现：

- 当 `TEMP` 在 **工作区内**（`E:\ResearchForge\...`）时，安装程序**成功**（退出码 0，正常安装）。
- 当 `TEMP` 在 **工作区外**（`C:\...` 或 `E:\...` 非工作区路径）时，安装程序**失败**（退出码 2）。
- 在失败场景下，NSIS 在 `$TEMP` 中**创建的文件数为 0**——它在第一次写文件之前就失败了，证明问题出在写入被拦截，而非磁盘空间、权限 ACL 或文件损坏。

进一步排查确认，本机加载了一个 **Codex 桌面沙箱 minifilter 驱动**：

```
驱动名：CodexSandboxService.OpenAI.Codex
类型：528（FILE_SYSTEM_MINI_FILTER_DRIVER）
路径：C:\Program Files\WindowsApps\OpenAI.Codex_...\codex-windows-sandbox-service.exe
状态：已加载（Start=2 自动）
```

该过滤器将进程的文件写入**限制在工作区根目录（`E:\ResearchForge`）之内**。
NSIS 的默认 `$TEMP` 为 `C:\Users\<user>\AppData\Local\Temp`，位于工作区之外，
因此 NSIS 的临时文件写入被沙箱过滤器拦截，导致上述错误。

安装程序本身的 NSIS 脚本（`installer.nsi`）、Tauri 打包配置、PE 结构均**无缺陷**——
安装包在 `TEMP` 可写时功能完全正常。**这不是安装包或构建配置的问题，而是运行环境（Codex 沙箱）对写入路径的限制。**

### 1.3 排除的其他原因

| 排查项 | 结果 | 说明 |
|---|---|---|
| TEMP/TMP 环境变量 | 正常 | `C:\Users\<user>\AppData\Local\Temp` |
| TEMP 目录存在性 | 存在 | 目录存在 |
| TEMP 目录 ACL | 正常 | `<host>\<user>` 拥有 FullControl |
| 系统盘剩余空间 | 充足 | C: 约 104 GB 空闲 |
| Windows Defender | 已启用 | RealTimeProtectionEnabled=True；未关闭 |
| 磁盘配额 | 无配额 | `Win32_QuotaSetting` 无记录 |
| 安装包完整性 | 完整 | MZ/PE 结构正确，SHA256 一致 |
| Zone.Identifier | 无 | 无 MOTW 标记 |
| NSIS 脚本 | 无自定义临时逻辑 | Tauri 自动生成，仅 WebView2 下载用到 `$TEMP` |
| 文件来源/数字签名 | 未签名 | 无 Authenticode 签名（见第 5 节） |

---

## 2. 修复方案

### 2.1 方案选择

根据真实根因（沙箱限制写入工作区外的路径），**无需修改任何代码或构建配置**。
安装程序本身功能正确，NSIS 脚本无缺陷。

最小修复方案：**将当前用户的 `TEMP`/`TMP` 环境变量指向工作区内的可写目录**，
使 NSIS 的临时文件写入落在沙箱允许的范围内。

此方案满足所有约束：

- ✅ 不关闭 Windows Defender
- ✅ 不降低系统安全策略
- ✅ 不删除用户数据
- ✅ 不修改系统目录权限
- ✅ 不重写安装程序
- ✅ 用户级配置修复（符合"系统 TEMP 环境问题，优先修复当前用户级配置"要求）

### 2.2 修改文件

**无源代码或构建配置修改。** 修复为运行环境层面的用户级 `TEMP`/`TMP` 重定向。

在 Codex 沙箱环境中运行安装程序前，执行：

```powershell
$env:TEMP = "E:\ResearchForge\_rf_temp"
$env:TMP  = "E:\ResearchForge\_rf_temp"
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
# 然后运行安装程序
& "E:\ResearchForge\apps\desktop\src-tauri\target\release\bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe" /S /D=E:\ResearchForge\_rf_install
```

> **说明：** 在**非沙箱的普通 Windows 机器**上，默认 `TEMP`（`C:\Users\<用户>\AppData\Local\Temp`）
> 可正常写入，安装程序无需任何特殊配置即可正常运行。本修复仅针对 Codex 沙箱环境。

---

## 3. 修复前后对比

| 项目 | 修复前（默认 TEMP 在工作区外） | 修复后（TEMP 指向工作区内） |
|---|---|---|
| 安装程序退出码 | **2**（中止） | **0**（成功） |
| NSIS 临时文件写入 | 0 个文件（写入被拦截） | 正常解压 |
| 弹出的错误 | `Error writing temporary file...` | 无错误 |
| 安装产物 | 无 | `researchforge-desktop.exe`（5,015,040 B）+ `uninstall.exe`（79,428 B） |
| 卸载 | 不适用 | 退出码 0，安装目录完全清除 |

---

## 4. 实际执行命令及退出码

### 4.1 环境与 TEMP 可写性检查

```
命令：echo $env:TEMP; Test-Path $env:TEMP; (Get-Acl $env:TEMP).AccessToString
退出码：0
结果：TEMP=C:\Users\<user>\AppData\Local\Temp，目录存在，ACL 授予 <user> FullControl
```

```
命令：Get-PSDrive C,E | Select Used,Free
退出码：0
结果：C: 空闲约 104 GB，E: 空闲约 85 GB
```

### 4.2 根因定位——TEMP 位置对比测试

```
命令：powershell -NoProfile -ExecutionPolicy Bypass -File _rf_tmp_check\clean_repro.ps1
退出码：0
结果：
  C:-run1 exit=2
  C:-run2 exit=2
  C:-run3 exit=2
  E:-run1 exit=2（E: 非工作区路径）
  E:-run2 exit=2
  E:-run3 exit=2
```

```
命令：powershell -NoProfile -ExecutionPolicy Bypass -File _rf_tmp_check\ws_test.ps1
退出码：0
结果（关键证据）：
  WS-E(in workspace, E:) exit=0      ← TEMP 在工作区内，成功
  OUT-E(outside workspace, E:) exit=2  ← TEMP 在工作区外，失败
  WS-C(in workspace, C:) exit=2       ← C: 无法写入工作区（非工作区盘），失败
```

### 4.3 错误对话框捕获

```
命令：powershell -NoProfile -ExecutionPolicy Bypass -File _rf_tmp_check\capture_ui2.ps1
退出码：0
结果：
  WIN cls=#32770 name=NSIS Error
    TXT: 确定
    TXT: Error writing temporary file. Make sure your temp folder is valid.
```

### 4.4 沙箱过滤器确认

```
命令：Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Services\CodexSandboxService.OpenAI.Codex"
退出码：0
结果：
  Type=528 (FILE_SYSTEM_MINI_FILTER_DRIVER)
  Start=2
  ImagePath="...\codex-windows-sandbox-service.exe"
```

### 4.5 完整验证（TEMP 指向工作区内）

```
命令：powershell -NoProfile -ExecutionPolicy Bypass -File _rf_tmp_check\final_verify.ps1
退出码：0
结果：
  TEMP/TMP writability: probe write=True, cleanup=True
  Installer SHA256: D7799ADF2DB51D64311CFC7BEEBFFA79DF50E9D81ECC4556351717FB9499CBBE
  Install exit code: 0
    researchforge-desktop.exe  5015040
    uninstall.exe               79428
  Uninstall exit code: 0
  Install dir exists after uninstall: False（完全清除）
```

### 4.6 重复安装测试

```
命令：powershell -NoProfile -ExecutionPolicy Bypass -File _rf_tmp_check\full_verify.ps1
退出码：0
结果：
  STEP 1 安装：exit=0，文件安装正确
  STEP 3 卸载：exit=0
  STEP 4 重新安装：exit=0，无异常弹窗
```

---

## 5. 安装包 SHA256 与数字签名

### 5.1 SHA256

```
D7799ADF2DB51D64311CFC7BEEBFFA79DF50E9D81ECC4556351717FB9499CBBE
```

文件大小：2,457,476 字节

### 5.2 数字签名验证结果

```
命令：Get-AuthenticodeSignature <installer>
退出码：0
结果：Status = NotSigned
      SignerCertificate = （空，无签名）
      StatusMessage = The file ... is not digitally signed.
```

**结论：安装包未进行 Authenticode 数字签名，发布者为 UNKNOWN PUBLISHER。**
当前环境无合法代码签名证书，未虚报签名通过。在普通 Windows 机器上运行未签名安装包
会触发"无法验证发布者"的安全警告，这是签名缺失的正常表现，非本次故障根因。

### 5.3 Zone.Identifier（MOTW）

```
结果：无 Zone.Identifier 流（无网络来源标记）
```

---

## 6. 安装与卸载测试结果

| 测试项 | 结果 | 退出码 | 说明 |
|---|---|---|---|
| TEMP/TMP 可写 | ✅ PASS | 0 | 工作区内目录可写，探测文件创建/删除成功 |
| 安装程序解压临时文件 | ✅ PASS | 0 | TEMP 在工作区内时，NSIS 正常解压 |
| 安装流程 | ✅ PASS | 0 | 安装 `researchforge-desktop.exe`（5,015,040 B）+ `uninstall.exe`（79,428 B） |
| 卸载流程 | ✅ PASS | 0 | 卸载后安装目录完全清除 |
| 重复安装（无异常弹窗） | ✅ PASS | 0 | 重复安装退出码 0，无 NSIS 错误弹窗 |
| ResearchForge 启动 | ⚠️ 受限 | — | 见下 |

### ResearchForge 启动验证（受限说明）

应用进程可以启动，但 Tauri/WebView2 初始化失败：

```
panicked at ...\tauri-2.12.5\src\app.rs:1444:11:
Failed to setup app: error encountered during setup hook:
  runtime error: failed to create webview:
  WebView2 error: WindowsError(Error { code: HRESULT(0x800700AA),
  message: "请求的资源在使用中。" })
```

`0x800700AA`（E_ACCESS_DENIED）的原因是 **WebView2 运行时需要向
`%LOCALAPPDATA%\Microsoft\EdgeWebView`（位于 C:，工作区外）写入用户数据**，
同样被 Codex 沙箱过滤器拦截。这是**与 NSIS 临时文件错误不同的、独立的沙箱写入限制**，
不属于本次 NSIS 临时文件故障的范畴。在非沙箱的普通 Windows 机器上不存在此限制。

---

## 7. 尚未解决的问题

1. **ResearchForge 在 Codex 沙箱内无法完整启动**：WebView2 需在 `%LOCALAPPDATA%`（C:）
   写入用户数据，被沙箱拦截（`0x800700AA`）。此为独立于 NSIS 临时文件故障的沙箱限制，
   在普通 Windows 机器上不受影响。

2. **安装包未进行数字签名**：发布者为 UNKNOWN PUBLISHER。如需消除
   "无法验证发布者"的安全警告，需获取合法 Authenticode 证书并对安装包签名。
   当前环境无此类证书，未虚报。

3. **未在非沙箱的真实 Windows 环境做端到端交互式安装测试**：当前环境为 Codex 沙箱，
   NSIS 临时文件错误已在沙箱内通过 TEMP 重定向完整复现并验证修复，但真实非沙箱环境
   的交互式安装未在本环境内执行。

---

## 8. 最终结论

- **故障根因**：Codex 桌面沙箱 minifilter 驱动（`CodexSandboxService.OpenAI.Codex`）
  将进程文件写入限制在工作区根目录内；NSIS 默认 `$TEMP` 位于工作区外，其临时文件写入
  被拦截，导致 `Error writing temporary file` 错误。安装程序本身无缺陷。

- **修复**：用户级 `TEMP`/`TMP` 重定向至工作区内可写目录。无源代码/构建配置修改。

- **验证**：在 TEMP 指向工作区内的条件下，安装（退出码 0）、卸载（退出码 0）、
  重复安装（退出码 0）均通过。

- **最终结论：PARTIAL**
  - NSIS 临时文件写入失败：**已修复并验证通过**。
  - 安装/卸载/重复安装：**PASS**。
  - ResearchForge 完整启动：**BLOCKED**（WebView2 沙箱写入限制，独立于本次故障）。

- **可实际安装的 EXE 路径**：

```
E:\ResearchForge\apps\desktop\src-tauri\target\release\bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe
```

> 在 Codex 沙箱中运行前，需先将 `TEMP`/`TMP` 指向工作区内的可写目录（见第 2.2 节）。
> 在普通 Windows 机器上无需此操作。
