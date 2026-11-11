# 任务 E：更新签名私钥的运行手册（草案）

> **状态：草案。DRAFT — HUMAN REVIEW REQUIRED。**
> 本手册描述"应当怎么做"，不代表已经完成。当前仓库内**没有任何真实私钥**；
> 唯一的密钥服务是更新清单签名（Ed25519），安装包 Authenticode 签名仍为 BLOCKED（未购买证书）。

版本：草案 v0.1 · 2026-11-09
适用：ResearchForge 桌面端更新包（`runtime/updater.py`）与安装包（`apps/desktop/scripts/p7_installer.py`）

---

## 1. 保护对象与威胁模型

| 资产 | 被谁威胁 | 签名带来的保护 |
| --- | --- | --- |
| 更新清单 `update.json` | 传输链路上的中间人、被篡改的更新源 | 改动任何字段都会使 Ed25519 签名失效 |
| 更新包 zip | 被替换的下载文件 | 清单里的 `digestSha256` 必须与下载字节一致 |
| 降级攻击 | 攻击者推送旧版以利用已修漏洞 | `version` 必须大于当前版本，且不低于 `minSupportedVersion` |
| 私钥本身 | 内部人员滥用、备份泄露、设备丢失 | 本节 2–5 的保管与轮换流程 |
| 安装包可执行文件 | 用户无法确认发布者 | **未覆盖**——Authenticode 需要代码签名证书（BLOCKED） |

明确**不**被更新的签名保护的事项：

- 已经在用户机器上运行的恶意代码；
- 通过非更新通道（手动拷贝 exe）替换程序文件的行为；
- 更新服务器被完全接管且攻击者同时拿到私钥（此时签名失去意义，只能靠轮换与吊销响应）。

## 2. 私钥生成（离线）

1. 在一台**不联网**的机器上操作（或在联网机器上断开网络）。
2. 使用仓库内的工具，但私钥目录必须在仓库之外：

   ```powershell
   python scripts/p7_signing_key.py generate --out D:\keys\researchforge-2026
   ```

   工具会拒绝仓库内路径（除非显式 `--ephemeral`，仅用于测试用的可丢弃密钥），
   私钥文件以 owner-only 权限写入，并且**不会**打印私钥。
3. 记录输出的 `fingerprint`（sha256 前 64 位十六进制）——这是对外公布的密钥指纹。
4. 立即进行第 3 节的离线备份，再断开离线机器。

## 3. 离线备份（两份、异地、可验证）

| 介质 | 内容 | 存放 | 验证频率 |
| --- | --- | --- | --- |
| 加密 U 盘 A | `researchforge-signing.key`（私钥） | 保险柜/异地办公室 | 每季度读回并做一次签名验证 |
| 密封信封 B | 私钥的 base64 文本打印件 + 指纹 | 银行保管箱/异地 | 每半年检查封印完整 |
| 公钥（可公开） | `researchforge-signing.pub` | 仓库 `runtime/updater.py` 内嵌 + 官网 | 每次发版核对指纹 |

规则：

- 备份介质**不得**与任何联网设备长期连接；
- 信封外只写"ResearchForge 更新签名私钥 2026 · 指纹 27d77748…"，不写密钥内容；
- 每次读回验证都记录到发布检查表（日期、执行人、指纹、结果）。

## 4. 访问控制

| 角色 | 权限 | 人数 |
| --- | --- | --- |
| 密钥保管人（Custodian） | 持有介质 A 或 B 之一，执行签名 | 1 |
| 备份保管人（Backup） | 持有另一份介质，独立保管 | 1 |
| 发布批准人（Approver） | 批准发版，不接触私钥 | 1 |

- 签名动作必须由 Custodian 在**两台互不相关**的设备上完成：一台签名、另一台复核指纹与清单；
- 任何签名操作都要有书面记录（谁、何时、签哪个版本、指纹、产物 sha256）；
- 离任/换人时立即执行第 6 节的轮换，不转移私钥。

## 5. 日常发版流程

```text
1. 构建并打包            → dist/ResearchForge-<ver>-win-x64.zip（记录 sha256）
2. 生成 update.json      → version / publishedAt / digestSha256 / url / notes / channel / minSupportedVersion
3. 离线机器上签名        → python scripts/p7_signing_key.py sign --key <私钥> --manifest update.json --out update.sig
4. 回到联网机器复核      → python scripts/p7_signing_key.py verify --public <公钥> --manifest update.json --signature update.sig
5. 客户端校验            → runtime.updater.verify_update(...)（签名 → 版本 → minSupported → 包 digest）
```

第 5 步的客户端行为已由 `tests/test_update_signing.py` 与 `scripts/p7_signing_gate.py`（15 项检查）覆盖。

## 6. 轮换（关键：不能让已安装副本变砖）

客户端的 `verify_update` 支持**多把公钥**（`public_keys=`）。轮换必须分两步，且两次发版都要发：

1. **准备版**：新私钥生成后，把 `public_keys=(旧, 新)` 一起编入客户端并发布。此时两把 key 都能验证。
2. **切换版**：用**新私钥**签名发布；观察一个周期（建议 ≥2 个版本或 30 天），确认已安装副本都已升级到"准备版"或更高。
3. **收尾版**：移除旧公钥，只保留新公钥。此后旧私钥签名的清单一律被拒。

轮换证据（可在本机复跑，使用可丢弃密钥）：

```powershell
python scripts/p7_signing_gate.py
# {"ok": true, "checks": 15}  → evidence/p7_update_signing.json
```

其中 `a_rotation_window_accepts_the_new_key`、`a_retired_key_is_refused_after_the_window`、
`an_empty_key_list_is_refused` 直接证明上述第 1 与第 3 步的行为。

## 7. 丢失 / 泄露处置

| 情形 | 立即动作 | 后续 |
| --- | --- | --- |
| 私钥泄露（怀疑或确认） | 停止使用旧 key 签名；发紧急公告；准备版客户端改用新 key | 执行第 6 节轮换；旧 key 从下一个版本移除；评估是否已被用于分发恶意更新 |
| 介质 A 丢失 | 用介质 B 继续签名，重新制作 A | 记录事件；若 B 同时丢失 → 走"私钥丢失"流程 |
| 介质 A、B 同时丢失 | **无法再签发可信更新** | 只能让用户手动下载新版本并重新安装；发公告说明原因与校验方式 |
| 保管人离任 | 不交接私钥，直接轮换 | 走第 6 节 |

## 8. 当前状态与未完成项

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 更新清单签名机制 | ✅ 已实现并有 15 项检查 | `runtime/updater.py` + `scripts/p7_signing_key.py` + gate 证据 |
| 多公钥轮换 | ✅ 已实现 | `public_keys=` 参数，gate 覆盖窗口期与退休后拒绝 |
| 仓库内无私钥 | ✅ 已实现（工具层强制） | 拒绝仓库内路径，不打印私钥 |
| 真实私钥生成与备份 | [ ] 未完成 | 需产品所有者在自己的离线机器上执行第 2、3 节 |
| Authenticode 代码签名 | **BLOCKED** | 未购买证书（费用与主体资质），安装包当前无签名 |
| 密钥托管/HSM | [ ] 未实现 | 当前为文件+离线介质；HSM 属后续能力 |
| 吊销列表（CRL/OCSP） | [ ] 未实现 | 轮换靠版本升级而非在线吊销 |

**HUMAN REVIEW REQUIRED**：第 3 节的介质与存放地点、第 4 节的人员指定、第 7 节的对外公告措辞，
以及是否采购代码签名证书，均需产品所有者与法务确认。
