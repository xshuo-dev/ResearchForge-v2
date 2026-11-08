# P6 — 会员计费、支付沙箱与运营后台（阶段报告）

- 阶段：P6（18 项，`P6-01`..`P6-18`）
- 仓库：`E:\ResearchForge`，分支 `v6`
- 起止：2026-11-08
- 结论：**PASS**（18/18，全部真实测试；未发生真实支付，未创建任何云资源）

本阶段实现「可售卖」这一层：计划目录、额度账本、用量计价、预留/结算、订单状态机、沙箱支付、
扩展市场（发布者/审核/目录/更新与回滚）、运营后台、滥用防护与隐私中心。所有金额、额度与状态都
以 PostgreSQL 行与签名 webhook 为准，前端不做二次计算。

## 1. 提交

| 内容 | 提交 |
| --- | --- |
| 计划/账本/计价/用量/订单/沙箱支付 + 迁移 0003/0004 | `e248920` |
| 市场、审核、目录、回滚、运营后台、滥用防护、隐私中心、计费 UI、迁移 0005/0006 | 本提交 |

## 2. 任务与验收

| 任务 | 交付 | 验收（真实测试） |
| --- | --- | --- |
| P6-01 计划 schema | `runtime/billing/plans.py`，迁移 `0003_billing.sql`（`plan`/`subscription`） | `test_billing_core.py`：顺序 free/pro/team、tier 0/10/20、价格 0/3900/14900 分、同计划 409、free 不可再降级 409 |
| P6-02 额度账本 | `runtime/billing/ledger.py` | 重放同 key 余额不变且只有一条 entry；余额不足 402 且不留行；零额/负额/无 key 拒绝 |
| P6-03 用量账户 | `runtime/billing/usage.py`（`usage_hold`） | `reserve` 幂等、`settle` 二次 409、`release` 后不可 settle、未知价不计分 |
| P6-04 计价注册表 | `runtime/billing/pricing.py` | 未知价 `costMicroUsd is None` 且 `status "unknown"`；已知价整数换算 1M+500k → 280000 micro-USD |
| P6-05 订单服务 | `runtime/billing/orders.py`（`plan_order`/`order_event`） | 同 key 幂等、非法状态迁移 409、跨租户 404、member 下单 403 |
| P6-06 支付沙箱 | `runtime/billing/payments.py` | checkout 为 `sandbox://` + `sbx_`；签名 webhook 通过；篡改/缺头/过期 401；live 网关全部 `LivePaymentsRefused`(500) |
| P6-07 webhook 测试 | `test_billing_orders.py` | 重放同一 event 不重复发放；失败 event 不发放；未知 kind 400；未知订单 404 |
| P6-08 并发计费 | `orders.py:_move` + `ledger.py` | 两线程并发投递同一 event：`applied 1 / duplicate 1 / entries 1` |
| P6-09 计费 UI | `CloudConsole.tsx` 会员面板、`apps/web/src/cloud.ts` 6 个方法 | `tsc` 两个工程 0 error；bundle 含 `/v1/billing/{plans,overview,orders,subscription/preview}`（`p6_gate.py` 断言）；overview 数字来自账本 |
| P6-10 发布者注册表 | `runtime/market/publishers.py`，迁移 `0005_market.sql` | 注册即 `pending` 且不能发布 403；非法签名 key 400（不是 500） |
| P6-11 审核流水线 | `runtime/market/reviews.py` | 禁用构造产出 blocker 且批准 409；权限/许可/摘要校验；批准后其余旧版本 `superseded` |
| P6-12 市场 API | `MarketService.catalogue/package` | 目录只出 approved 版本；未批准不可见 |
| P6-13 更新与回滚 | `MarketService.check_updates` | 1.0.0→2.0.0 需确认（major）；已最新时给出 `rollback` 目标 `1.0.0` 与其 digest |
| P6-14 运营后台 | `runtime/cloud/admin.py` | `/v1/admin/*` 非 operator 403；概览只有聚合计数，无地址/无指纹/无载荷 |
| P6-15 滥用防护 | `runtime/market/abuse.py`，迁移 `0006_abuse_signals.sql` | 窗口内 30 次放行、第 31 次 429 且审计行 31 条（`outcome counted×30 / blocked×1`） |
| P6-16 隐私中心 | `runtime/cloud/privacy.py` | 导出含成员关系且不含 `scrypt$`；删除：自有且无人共享的 workspace 随账号删除，共享 workspace 转交他人 |
| P6-17 沙箱商业演练 | `test_billing_surface.py::test_full_commercial_drill_is_reproducible_without_real_money` | 选计划→下单→沙箱结账→webhook paid→60000 额度到账→用量扣 560→退款回收并回到 free→过期降级 `past_due`/`previousPlan team` |
| P6-18 阶段报告 | 本文件 + `STAGE_REPORT_P6.md` | `evidence/p6_gate.json` 四项检查 true |

## 3. 已建模块

服务端：`runtime/billing/{plans,ledger,pricing,usage,payments,orders,service}.py`、
`runtime/market/{publishers,reviews,catalog,abuse}.py`、`runtime/cloud/{admin,privacy}.py`。
迁移：`0003_billing.sql`（plan/subscription/credit_entry/usage_hold/price/plan_order/order_event）、
`0004_usage_attribution.sql`（`model_usage.user_id` 可空：设备驱动的用量没有登录用户）、
`0005_market.sql`（publisher/market_package/package_version/review_finding/abuse_report/privacy_request）、
`0006_abuse_signals.sql`（abuse_signal）。
HTTP：`/v1/billing/{plans,overview,subscription/preview,orders,orders/{id},orders/{id}/checkout,orders/{id}/cancel,webhook,credits}`、
`/v1/market/{catalogue,packages/{id},updates,publishers,publishers/me,submissions,reports}`、
`/v1/admin/{overview,reviews,reviews/{id},publishers,reports,abuse-signals}`、
`/v1/privacy/{retention,export,delete}`。
前端：`packages/workbench-ui/src/cloud/CloudConsole.tsx`（会员与额度面板）、`apps/web/src/cloud.ts`（6 个计费方法）。

## 4. 真实数值（来自演练测试的实际输出）

| 项 | 值 |
| --- | --- |
| 计划 | free 0 分 / 2 000 credits / 1 并发 / 1 席位 / 无 GPU；pro 3 900 分 / 60 000 / 2 / 3 / GPU；team 14 900 分 / 300 000 / 4 / 20 / GPU |
| 计价 | `deepseek-flash`：prompt 140 000、completion 280 000 micro-USD 每百万 token（测试注册的真实行） |
| 一次用量 | 2 000 000 prompt + 1 000 000 completion = 560 000 micro-USD = 560 credits |
| 演练余额 | 60 000 → 59 440 → 退款后 −560（已花费的额度不二次追回） |
| 到期 | 强制 `period_end` 过去 → `state past_due`、`plan free`、`previousPlan team` |
| 沙箱 checkout | `sandbox://checkout/sbx_<…>` |

## 5. 命令与退出码

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests/cloud -q` | **128 passed**（135 s，真实 PostgreSQL 16） |
| `python -m pytest -q`（全仓） | **426 passed, 5 skipped**（210 s） |
| `tsc -p apps/desktop/tsconfig.json --noEmit` / `-p apps/web/tsconfig.json --noEmit` | exit 0 |
| `node apps/web/scripts/build.mjs` | `dist/app.js 7 625 788 B`、`app.css 102 060 B` |
| `python scripts/p6_gate.py` | `{"ok": true, "sha16": "5f69e3730ce63fca"}`，4/4 检查 true |

## 6. 本阶段由真实运行暴露并修复的缺陷

| # | 缺陷 | 现象 | 修复 |
| --- | --- | --- | --- |
| 1 | `model_usage.user_id` NOT NULL | `NotNullViolation`：设备驱动的用量没有登录用户 | 迁移 `0004` 放开可空，归因到 workspace |
| 2 | `order_event.payload` 传 dict | `cannot adapt type 'dict'` | `json.dumps` + `CAST(:p AS jsonb)` |
| 3 | 账本「先查后写」 | 并发重放 `duplicate key value violates unique constraint "credit_entry_…"` | 依赖唯一约束：`ON CONFLICT DO NOTHING RETURNING` |
| 4 | 发布者签名 key 未校验 | 任意文本 → `binascii.Error: Incorrect padding` 500 | `_validated_fingerprint()`（base64 + 32 字节 → 400） |
| 5 | `require_can_publish` 读错键 | `KeyError: 'publicKey'` | 改读 `hasKey` |
| 6 | 新版送审把已批准包下架 | `market_package.state` 无条件置 `in_review` | `CASE WHEN EXISTS(approved) THEN 'approved' ELSE 'in_review'` |
| 7 | 驳回同样下架已批准包 | `decide(approve=False)` 无条件置 `rejected` | 同上判断 |
| 8 | 运营概览 SQL 列错 | `psycopg.errors.UndefinedColumn: column p.plan_id does not exist` | `SELECT s.plan_id … GROUP BY s.plan_id` |
| 9 | 导出 artifact 缺 `excludes` | 落盘文件看起来是完整数据 | 写盘前写入 `excludes` 元组 |
| 10 | 测试 fixture 复用同一客户端 | 第二个账号轮换掉第一个的会话 cookie → 403 | 新增 `login(client, email)`，多用户改用独立客户端 |
| 11 | 删除账号级联删掉自有 workspace 与订阅 | `NoResultFound`：与「workspace 被保留」的承诺矛盾 | 有其它成员则转交 owner，无人可见才删除；只对仍存在的订阅置 `cancelled` |
| 12 | 退款不回退订阅 | 退款后仍是 pro，等于白拿 | 订阅仍指向被退款计划时回退 free，否则记明「未改动」 |
| 13 | 回滚永远不会被提示 | `check_updates` 在 `comparison <= 0` 时 `continue` | 该分支改为产出 `rollback` 目标（接受 `superseded` 版本） |
| 14 | 滥用拦截丢证据 | 事务内抛 429 导致审计行回滚 | 先插入并提交审计行，再抛 429 |
| 15 | 类型未从包入口导出 | `TS2305: Module '"@rf/workbench-ui"' has no exported member 'CloudOrder'` | `index.ts` 补 4 个类型导出 |
| 16 | JSX 片段插入位置错 | `TS2657`/`TS1005`（`</>` 落在错误层级） | 按配对计数重排后 `tsc` 通过 |

## 7. 证据

| 证据 | 位置 | 摘要 |
| --- | --- | --- |
| P6 门禁 | `evidence/p6_gate.json` | `ok: true`，`sha16 5f69e3730ce63fca`；四检（P6 套件、计划目录、live 支付拒绝、UI bundle）全 true |
| 计费核心 | `tests/cloud/test_billing_core.py` | 14 passed |
| 订单与 webhook | `tests/cloud/test_billing_orders.py` | 11 passed |
| 商业面 | `tests/cloud/test_billing_surface.py` | 11 passed（含完整演练） |
| 市场与隐私 | `tests/cloud/test_market.py` | 9 passed |
| 全仓 | `pytest -q` | 426 passed, 5 skipped |

## 8. 未证明事项（必须如实保留）

1. **没有任何真实支付发生**：只有沙箱 provider；`stripe/paypal/alipay/wechatpay/live` 全部抛 `LivePaymentsRefused`（500）。真实网关的签名格式、税费与退款审批流未验证。
2. **金额单位不是货币结算**：内部用 `micro_usd` 与 `credits` 记账，没有发票、税、汇率与对账文件。
3. **对象存储是本地目录**：文件加密（AES-GCM）与私有下载已验证，但没有云对象存储的签名 URL 与生命周期策略。
4. **并发只到「两线程同事件」**：证明幂等与行锁，不等于负载压测；P5-18 的延迟数字也只是本机测量。
5. **运营后台没有 RBAC**：operator 是部署白名单（`RF_OPERATOR_EMAILS`），不是数据库角色，也没有审计留痕表。
6. **版本比较是 semver-ish 文本比较**：不处理 `+build` 元数据与 `^`/`~` 范围。
7. **计费 UI 没有截图级证据**：只有 `tsc` + bundle 字符串断言 + 手动构建；P6-09 未做 CDP 截图门禁。
8. **额度是「预留后结算」的进程内状态**：跨进程崩溃后的孤儿 `usage_hold` 没有回收作业。

## 9. Token 消耗

| 来源 | 请求 | 输入 | 缓存 | 输出 |
| --- | --- | --- | --- | --- |
| P6 阶段（相对 P5 收尾 2 348 req / 481.93M in） | 196 | 34.74M | 34.56M（99.4%） | 0.15M |
| 会话累计（`acp_cache`） | 2 544 | 516.67M | 513.83M（99.4%） | 1.61M |

模型侧计费：P6 未调用付费模型（计价与限流在 reserve/settle 层验证，未打真实上游）。

## 10. 残留风险

- **R1 退款与额度**：退款只回收该订单发放的额度；已花费部分形成负余额（演练中 `−560`），需要业务决定是否允许或追加催收。
- **R2 计划变更历史**：`subscription` 只保留当前行，没有订阅变更流水；对账需要靠 `order_event` 反推。
- **R3 市场信任**：审核是规则引擎 + 人工决策，不做制品重放执行；签名只覆盖发布者身份与摘要，不覆盖构建可复现性。
- **R4 隐私删除**：删除即物理删除 `app_user` 行；共享 workspace 上的历史账本仍在（审计需要），文档已说明。

## 11. 下一阶段

P7（安全加固、打包、发布候选，23 项）。P6 遗留项按第 8 节处理：真实支付网关、云对象存储、
RBAC 与孤儿 `usage_hold` 回收需在新的授权下另行验证。

## 12. 门禁

- `scripts/p6_gate.py` → `{"ok": true, "sha16": "5f69e3730ce63fca"}`。
- 任务板：`P6-01`..`P6-18` 全部 PASS（依赖已满足，`validate` 通过）。
- **Gate：PASS**。理由：18 项验收均由真实 PostgreSQL 测试或真实构建命令支撑，且未伪造任何外部系统交互。
