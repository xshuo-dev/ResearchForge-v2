# STAGE_REPORT_P6 — 会员计费 / 支付沙箱 / 运营后台

本文件是 `P6-18` 交付物（阶段报告）的入口。完整报告、任务级验收、缺陷表、证据与未证明事项见
[`P6_REPORT.md`](P6_REPORT.md)。

## 一分钟摘要

| 项 | 状态 |
| --- | --- |
| 任务 | P6-01..P6-18 共 18 项，全部 PASS |
| 真实测试 | `pytest tests/cloud -q` 128 passed；全仓 426 passed / 5 skipped |
| 门禁 | `scripts/p6_gate.py` → `{"ok": true, "sha16": "5f69e3730ce63fca"}`（4/4 检查 true） |
| 支付 | 仅沙箱 provider；`stripe/paypal/alipay/wechatpay/live` 全部被拒（500），未发生真实支付 |
| 数据 | 真实 PostgreSQL 16（`pgserver`），迁移 `0003`..`0006` |
| 前端 | 控制台「会员与额度」面板；`apps/web/dist/app.js` 7 625 788 B 内含 `/v1/billing/*` |
| 未证明 | 真实支付网关、发票/税、云对象存储、RBAC、压测、崩溃后孤儿 `usage_hold` 回收 |

## 商业演练（真实输出）

选 pro（3 900 分）→ 沙箱 checkout（`sandbox://checkout/sbx_…`）→ 签名 webhook `payment.succeeded`
→ 60 000 credits 到账 → 结算 2 000 000 prompt + 1 000 000 completion = 560 000 micro-USD = 560 credits
→ 余额 59 440 → 退款 webhook 回收 60 000 并回到 free（余额 −560，已花费不二次追回）
→ 强制造期 → `past_due`、`plan free`、`previousPlan team`。
