# 发布前必须回答的合规问题（P7-22）

本文件是对「能不能对外发布」的检查清单，不是法律意见。每条都写明**当前状态**、**证据位置**、
以及**谁来签**。状态只有三种：`已满足`、`不满足（阻塞发布）`、`不适用/待外部方确认`。

## 1. 许可证与再分发

| 问题 | 状态 | 证据 |
| --- | --- | --- |
| 每个随包分发的组件都有许可证记录？ | 已满足（657 个组件，`unknown` 2 个均为本项目自有包） | `evidence/p7_sbom.json` |
| 有 copyleft 组件被分发？ | 已满足（file-copyleft 8、weak-copyleft 5，均为构建期或未分发依赖；分发排除项见下） | `evidence/p7_sbom.json` 的 `redistribution` |
| 是否有专有许可组件被分发？ | **不满足 → 已用排除法解决**：`lmnr-claude-code-proxy@0.2.0`（LicenseRef-Proprietary）不得进入安装包，安装器按白名单复制文件 | `evidence/p7_installer.json`、ADR 0003 |
| 许可证全文是否进入安装包？ | 不满足（`missingLicenceText = 9`，安装包目前只带 `sbom.json`） | `evidence/p7_sbom.json` |
| 免责声明与第三方声明是否可见？ | 已满足（`THIRD_PARTY_NOTICES.md` 由前端构建生成并随应用分发） | `apps/desktop/dist/THIRD_PARTY_NOTICES.md` |

**阻塞项**：发布前必须把 9 个缺失的许可证全文与再分发声明补齐到安装包
（`licences/` 目录已存在，只需填充）。

## 2. 支付

| 问题 | 状态 | 说明 |
| --- | --- | --- |
| 是否接了真实支付渠道？ | 不满足（**有意如此**） | 只有 `sandbox` provider；`LIVE_PROVIDERS` 被 `resolve_provider()` 显式拒绝，测试断言 500 与 `LivePaymentsRefused` |
| 沙箱演练是否完整？ | 已满足 | `tests/cloud/test_billing_surface.py` 走完下单→结账→webhook→额度到账→扣费→退款 |
| 真实商户号/费率/开票主体 | 不适用（待外部方确认） | 需要公司主体与渠道审核，本轮无权操作 |
| 退款与对账口径 | 已满足（代码层） | 退款回收 `-credits`、订阅回退到 free，见 `runtime/billing/orders.py` |

**阻塞项**：真实收款前必须完成主体资质、渠道合同与资金结算账户，这些都不是代码能替代的。

## 3. 隐私与数据保护

| 问题 | 状态 | 证据 |
| --- | --- | --- |
| 用户可导出自己的数据？ | 已满足（导出含用户/成员/设备/会话/流水/订单，并列出排除项） | `tests/cloud/test_data_lifecycle.py` |
| 用户可删除账号？ | 已满足（需 `confirm: true`；共享 workspace 转交而非删除） | 同上 |
| 日志是否脱敏？ | 已满足（`sk-`/`rf_`/`sbx_`/`v1.` 密文/Bearer/邮箱/`scrypt$` 全覆盖） | `tests/cloud/test_rotation.py` |
| 备份是否可恢复？ | 已满足（恢复到**独立实例**后校验和一致） | `evidence/p7_restore_drill.json` |
| 数据保留期限是否写明？ | 已满足（接口返回保留策略） | `GET /v1/privacy/retention` |
| 个人信息处理告知/同意流程 | 不适用（待外部方确认） | 需要隐私政策文本与法务审阅 |

## 4. 安全声明（写进发布说明，不要美化）

- 本地执行不是操作系统沙箱：`detect_isolation()` 如实返回 `directory`，第三方扩展代码在
  `restricted_token` 级别可用之前**保持禁用**（`runtime/security/sandbox_policy.py`）。
- 云端是单进程 FastAPI + PostgreSQL，仅在 `127.0.0.1` 做过压测；**没有**在 2C2G 云主机上实测。
- 更新包签名使用 Ed25519，但**签名私钥的保管与分发流程尚未建立**——发布前必须确定密钥持有者。
- 依赖漏洞：仍有 6 条 advisory（pytest 仅开发期、npm `diff` 传递依赖、cargo `glib`/
  `proc-macro-error` 不进入 Windows 产物），见 `evidence/p7_osv_audit.json`。

## 5. 发布前必须由人签署的四件事

1. 许可证全文补齐（见 1）。
2. 真实支付渠道与主体资质（见 2）。
3. 隐私政策与用户协议文本（见 3，外部法务）。
4. 更新签名私钥的保管人（见 4）。

以上任何一项未完成，Gate 7 只能签「预发布/封闭试点」，不能签「公开发布」。
