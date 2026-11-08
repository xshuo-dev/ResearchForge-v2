# P7 阶段报告 — 安全加固、打包与发布候选

- 阶段：P7（23 项，`Module = release / hardening / pilot`）
- 日期：2026-11-08
- 结论：**Gate 7 = 预发布候选（closed pilot）通过；公开发布未通过**（原因见第 7 节，均为需要外部方签署的项，不是代码缺陷）
- 全仓测试：`564 passed, 6 skipped, 570 collected in 259.54s`

## 1. 提交

| 提交 | 内容 |
| --- | --- |
| `36c0f53` | P7-07 路径穿越/NTFS ADS/保留设备名加固 |
| `f1f9ef8` | P7-01 SBOM（657 组件许可分类）+ P7-02 OSV 审计与依赖升级 |
| `821c173` | P7-10 密钥轮转 `KeyRing` + 日志脱敏 `RedactionFilter` |
| `1abb0c0` | P7-08 技能/MCP 注入红队（控制字符、反斜杠穿越） |
| `1a039f5` | P7-09 五个同步路由补 `require_workspace`（真实越权漏洞） |
| `3a62454` | P7-11 导出/删除/保留/备份恢复，覆盖全部 29 张迁移表 |
| `78e41aa` | P7-15 缺 key / 死端点 / 无 GPU / 文献不可达的类型化失败 |
| `cd0a46f` | P7-16 本科与硕士两套回归 + 图注编号 |
| `0f3be28` | P7-12 故障注入（损坏库拒启动）+ P7-17 扩展全流程回归 |
| `ea99325` | P7-13 压测探针 + P7-14 无障碍与布局门禁 |
| `aa00963` | P7-03 csc 安装器 + P7-04 更新包签名 + P7-05 升级兼容 |
| `121122a` | P7-18 双设备试点 + P7-19 可复现构建 + P7-20 独立实例恢复 + P7-21/22 文档 |

## 2. 23 项任务与证据

| 任务 | 交付 | 证据（真实执行） |
| --- | --- | --- |
| P7-01 | SBOM 与许可分类 | `evidence/p7_sbom.json`（280 178 B，sha16 `e267aac225976400`）：657 组件 = pypi 232 + crates 409 + npm 16；permissive 641、file-copyleft 8、weak-copyleft 5、proprietary 1、unknown 2；`blocking = ["lmnr-claude-code-proxy@0.2.0"]` |
| P7-02 | 供应链漏洞 | `evidence/p7_osv_audit.json`（sha16 `5556455c8bbc7d98`）：首轮 46 条 → 升级 `python-multipart 0.0.33`、`filelock 4.2.9`、`pip 26.3`、`pydantic-settings 2.16.2` → 6 条残余（pytest 开发期、npm `diff`、cargo `glib`、`proc-macro-error`） |
| P7-03 | 安装器/卸载器 | `evidence/p7_installer.json`（sha16 `9879b1257b74fdef`）：`csc.exe` 编译 10 240 B setup，安装后 `researchforge-desktop.exe`、`uninstall.cmd`、`install-manifest.json`、开始菜单 `.lnk` 全部落地；卸载后程序目录与快捷方式消失 |
| P7-04 | 签名更新包 | `tests/test_update_signing.py` 11 passed：篡改 manifest、他人私钥、包与 digest 不符、降级/同版本、`minSupportedVersion`、未来 manifest 版本全部拒绝 |
| P7-05 | 升级与回滚 | `tests/test_upgrade_compat.py` 4 passed：旧库升级保留 `projects` 行、回退一步再前进数据仍在、**来自更新构建的库被拒绝**（修复前是 `KeyError: 10`） |
| P7-06 | 本地代码隔离策略 | `tests/security/test_sandbox_policy.py` 6 passed：本机检测结论是 `directory` 级，第三方代码（skill/mcp/plugin）要求 `restricted_token`，故**保持禁用** |
| P7-07 | 路径/符号链接/UNC | `tests/security/test_path_safety.py` 37 passed：`../`、`..\`、绝对路径、`C:\`、UNC、`\\?\`、`file.txt:stream`、NUL、超长段、CON/NUL/COM1 全部拒绝；真实 junction 不被列出 |
| P7-08 | 扩展红队 | `tests/security/test_injection_redteam.py` 19 passed + 1 skipped（junction 需特权）：YAML 对象构造、锚点、`${jndi:}`、tab 缩进、NUL、`..\` 成员、symlink 外指、MCP SSRF、4 MiB 超帧 |
| P7-09 | 云端红队 | `tests/cloud/test_cloud_redteam.py` 9 passed：跨租户读写、撤销设备立即失效、伪造 cookie、他人 CSRF、operator 端点、不可枚举、BYOK 密文、member 自升权、token 只存哈希 |
| P7-10 | 密钥轮转与脱敏 | `tests/cloud/test_rotation.py` 10 + `test_rotation_api.py` 3 passed：轮换后旧密文可读、丢 key 后报错、reencrypt 生效、日志中邮箱/`sk-`/token/密文全被替换 |
| P7-11 | 数据生命周期 | `tests/cloud/test_data_lifecycle.py` 6 passed：导出（含 `excludes`）、删除（workspace 转交）、保留策略、备份恢复到全新库、篡改与错 key 被拒 |
| P7-12 | 故障注入 | `tests/test_fault_injection.py` 5 passed：硬 kill 后 `PRAGMA integrity_check = ok`、损坏库**拒绝启动**、死端口给 `httpx.HTTPError` |
| P7-13 | 压力与成本 | `evidence/p7_stress.json`（sha16 `a2a89619eba8dd79`）：冷启动 0.49 s、空闲 RSS 4.3 MB、`append_events` 40 846 事件/s、150 B/事件、云端 p95 58.41 ms（8 并发 240 次），`notACloudMeasurement: true` |
| P7-14 | UX/无障碍 | `evidence/p7_ux.json`（sha16 `e4e8e431abc5a1a8`）：8/8 检查通过，3 张真实截图（1280×720、4K、文字 200%） |
| P7-15 | 降级 | `tests/test_degradation.py` 7 passed：缺 key 抛 `ProviderError`、`describe()` 不含明文、无 GPU 走 CPU 或抛 `GpuError`、文献不可达抛 `LiteratureError` |
| P7-16 | 学术回归 | `tests/test_academic_regression.py` 5 passed：本科/硕士各 3 章导出真实 docx（>5 000 B，两份不同）、本科 ≥6 章、「如图 9 所示」被报为 `figure` 问题 |
| P7-17 | 扩展全流程 | `tests/test_extension_regression.py` 5 passed：安装→索引→读取→卸载；篡改 digest、zip-slip 被拒；声明脚本的包安装后仍不能执行 |
| P7-18 | 封闭试点 | `evidence/p7_pilot.json`（sha16 `8dd4bfa7b9333937`）：11/11 检查 true——两个设备身份 + 控制台，各自只看到自己的邀约，事件 ack 且凭据已脱敏，上传文件磁盘无明文 |
| P7-19 | 可复现构建 | `evidence/p7_reproducible_build.json`（sha16 `dc677f7224cbd466`）：两个 apps 各构建两次，字节完全一致（修复 vendor CSS 排序后） |
| P7-20 | 独立实例恢复 | `evidence/p7_restore_drill.json`（sha16 `e0a81aa78f26d3f3`）：两个独立 PostgreSQL 实例（不同 data 目录），备份 4 172 B、29 张表、12 行，内容校验和一致，目标实例可登录 |
| P7-21 | 使用手册 | `docs/execution/P7-21-user-guide.md` |
| P7-22 | 合规清单 | `docs/execution/P7-22-compliance-review.md` |

## 3. 真实缺陷（全部由真实执行暴露并修复）

| # | 缺陷 | 暴露方式 | 修复 |
| --- | --- | --- | --- |
| 1 | `Cargo.lock` 不带 license，SBOM 无法分类 409 个 crate | 首次跑 SBOM | 改用 `cargo metadata --offline` |
| 2 | Windows 上 `PATH` 与 `Path` 并存，子进程找不到 cargo（`WinError 2`） | SBOM | 先删所有大小写变体再设 `PATH`，用绝对路径 |
| 3 | cargo 输出按 GBK 解码（`UnicodeDecodeError: 0x94`） | SBOM | `encoding="utf-8", errors="replace"` |
| 4 | OSV 查询 400 `invalid ecosystem` | P7-02 | 映射 `pypi→PyPI`、`cargo→crates.io`、`npm→npm` |
| 5 | **五个同步路由缺工作区成员校验**：非成员 `POST /v1/sync/events` 返回 200 | P7-09 红队 | 五处补 `require_workspace`；提交 `1a039f5` |
| 6 | 备份 `TABLES` 只覆盖 P5 时代 15 张表，billing/market 的 13 张表丢失 | P7-11 | 扩到 29 张 + `missing_tables()` 断言 |
| 7 | `backup.load` 的读文件在 try 之外，尾部损坏抛 `UnicodeDecodeError` 而不是 `BackupError` | P7-11 | 捕获 `(OSError, UnicodeDecodeError)` |
| 8 | 打开"存在但不可读"的库时静默重建 schema（把损坏历史当空历史） | P7-12 | `_verify_existing_file()` + `PRAGMA quick_check`，拒绝启动 |
| 9 | 三个面板不能用 Escape 关闭、overlay 无 `role="dialog"`、无 `:focus-visible`、4K 下内容拉满 3840px | P7-14 门禁 | 全部修复，8/8 检查通过 |
| 10 | 文献请求的 `transport()` 在 try 之外，网络失败以裸 `OSError` 逃出 | P7-15 | 包成 `LiteratureError` |
| 11 | `Store.migrate()` 未检查"当前版本高于本构建"，取 `MIGRATIONS[10]` → `KeyError: 10` | P7-05 | 开头检查 `current > SCHEMA_VERSION` 并给出明确消息 |
| 12 | 技能的 `_safe_member()` 用 `/` 分割，`..\outside.md` 逃过检查；front matter 标量允许控制字符 | P7-08 | 先 `replace("\\","/")`；`_scalar()` 拒绝 `<0x20`/`0x7F` |
| 13 | 安装器首次编译报 CS0016 写入失败（输出文件被占用） | P7-03 | 输出到独立 `bin/`、重定向 `TEMP`、最多重试 3 次 |
| 14 | 受限账户下安装器写 HKCU 被拒 | P7-03 | 改为记录 `registry entry was refused: ...` 并继续，测试按日志断言真实结果 |
| 15 | vendor CSS 收集顺序随 rollup 并发加载变化 → 两次构建字节不同 | P7-19 | 按 module id 排序后再拼接 |
| 16 | `pytest.ini` 的 `testpaths` 只列子目录，**根级测试文件从不进入默认套件** | 核对收集数 | 改为 `testpaths = tests`；收集数 528 → 570（此前阶段报告引用的 522 未覆盖根级套件，已更正） |

## 4. 命令与退出码

```
pytest -q                                          → 564 passed, 6 skipped in 259.54s (exit 0)
python scripts/p7_sbom.py                         → exit 0
python scripts/p7_osv_audit.py                    → exit 0
python apps/desktop/scripts/p7_installer.py       → exit 0 (setup 10 240 B)
python apps/desktop/scripts/p7_ux_gate.py         → {"ok": true} (exit 0)
python scripts/p7_stress.py                       → exit 0
python scripts/p7_reproducible_build.py           → {"ok": true} (exit 0)
python scripts/p7_restore_drill.py                → {"ok": true} (exit 0)
python scripts/p7_pilot.py                        → {"ok": true, 11 checks} (exit 0)
tsc -p apps/desktop/tsconfig.json --noEmit        → exit 0
tsc -p apps/web/tsconfig.json --noEmit            → exit 0
cargo build --release                             → Finished in 51.81s
```

## 5. 明确**未**证明的事项

1. **没有两台物理 Windows 设备**：P7-18 的两个"设备"是同一台机器上的两个密钥对与会话；协议隔离是真的，跨机器网络条件不是。
2. **没有在 2C2G 云主机上实测**：P7-13 的 p95 58.41 ms 来自本机（24 线程），报告字段 `notACloudMeasurement: true`。
3. **安装器的注册表项在受限账户下写不进去**：本机子进程写 HKCU 被拒，安装器如实记录；标准账户下的行为未能在本机复现验证。
4. **更新签名私钥的保管流程不存在**：代码能验签，但谁持有私钥、如何轮换未定义。
5. **9 个组件缺许可证全文**：SBOM 记录 `missingLicenceText = 9`，安装包目前只带 `sbom.json`。
6. **真实支付未接**：`LIVE_PROVIDERS` 全部被显式拒绝，这是设计选择，不是遗漏。
7. **沙箱不是操作系统沙箱**：`detect_isolation()` 明确返回 `directory`，第三方扩展代码因此保持禁用。

## 6. Token 消耗

| 项目 | 值 |
| --- | --- |
| P7 阶段新增请求 | 见 `docs/execution/COST_LEDGER.csv` 的 `P7-phase` 行 |
| 模型侧花费 | 0（P7 全部为本地真实执行，未调用付费模型） |
| 证据 | `acp_cache` 会话累计与阶段差额 |

## 7. Gate 7 判定

| 检查 | 结果 |
| --- | --- |
| 发行物可安装/可卸载 | 通过（本机真实安装、卸载） |
| 更新包不可篡改 | 通过（签名、digest、版本三重校验） |
| 供应链清单与漏洞可见 | 通过（657 组件 + 6 条残余风险明列） |
| 安全红队 | 通过（云端 9 项、扩展 19 项、越权漏洞已修） |
| 数据生命周期 | 通过（导出/删除/保留/独立实例恢复） |
| 可靠性与故障 | 通过（硬 kill 一致、损坏库拒启动） |
| 可复现构建 | 通过（两次构建字节一致） |
| 双设备封闭试点 | 通过（单机双设备，已标注） |
| **公开发布** | **不通过**：许可证全文、支付渠道、隐私政策、签名私钥保管四项需人签署（见 P7-22） |

**Gate 7 结论：预发布/封闭试点可以签；公开发布必须等第 7 节的四项由人补齐。**
