# 最终风险清单 — Magpie / CloudBase 审计与修复

- 生成时间：2026-11-25 23:10（Asia/Shanghai）
- 覆盖：P6 配额核查、P1 并发治理、P4 compact 修复、双 Agent 回归、**P7–P10（配额核实/调度监控/故障转移/双 Agent 压测）**
- 原则：**未验证项不标记 PASS；残余风险如实列明，不粉饰。**

## 1. 已验证通过（PASS，有实测证据）

| 项 | 证据 | 报告 |
|----|------|------|
| CloudBase 服务可达、云函数/环境有效 | aiProxy ping 200，6 模型在线 | P6 |
| CloudBase 鉴权生效 | 未鉴权请求返回 401 | P6 |
| MaaS 服务可达 | `/v1/models` 200，`spark-x2.6` | P6 |
| P1 本地并发门 + 有界队列生效 | 超并发返回 "2 requests at once is its limit, queue is full (4 waiting)" | P1 |
| P1 RPM 限速生效 | `maxRPM=60` 已写入并校验 | P1 |
| P4 compact 404 已修复 | `maas/spark-x2.6`→200，`gpt-6-luna`→404（对照） | P4 |
| 主模型 `spark-x2.6` 未改动 | 修复前后 `codex.model` 均 `maas/spark-x2.6` | P4 |
| MaaS 主循环并发能力未被削弱 | 双 Agent 并发两轮 4/4 全 200 | 双 Agent |
| Codex 实际经 Magpie | 请求落于 `127.0.0.1:3425`，路由日志有记录 | 全链路 |
| P7 CloudBase/MaaS 连通性实测 | 1 在飞 3/3、2 在飞 8/8、突发后 2/2、MaaS 4 在飞 4/4 | P7 |
| P7 真实错误归属分离 | 当日 CloudBase 尝试 89.4% 上游429、0 额度耗尽、本地429 0.13% | P7 |
| P8 CloudBase 调度优化 | patience=2m+queue=8，6 并发突发 11/12、本地拒绝 0 | P8 |
| P8 MaaS 主循环未受影响 | MaaS 无调度旋钮，回归 4/4 | P8 |
| P9 DSH 跨模型故障转移 | 路由组 dsh-fallback，CloudBase 429/502 → MaaS 自动切（served=spark-x2.6） | P9 |
| P10 双 Agent 并发压测 | Codex 48/48、DSH 96/96 均 100%；CloudBase 5 次上游失败被故障转移吸收，0 透出 | P10 |
| P10 Codex 主循环未被削弱 | MaaS 承载 DSH 故障转移负载时仍 100% | P10 |

## 2. 残余风险（未消除，需后续处理）

### R1 — CloudBase 上游 429/502（中风险，已大幅缓解，未根除）
- **现象（原始）**：并发下 CloudBase 子 Agent 频繁收到上游 429（转 502）；早期双 Agent 测试成功率 50%/25%。
- **根因**：aiProxy 云函数 / 腾讯云网关侧的速率或并发配额在并发时触顶，属**真实上游错误**（P7：当日上游429 占非200尝试 89.4%，Token额度耗尽 0 次）。
- **已缓解（P8/P9/P10）**：**P8**（patience=2m + queue=8 吸收突发 429，本地拒绝归零）+ **P9**（DSH 路由组 `dsh-fallback`，CloudBase 429/502 自动故障转移至 MaaS）+ **P10**（双 Agent 压测 Codex 48/48、DSH 96/96 均 100%，5 次 CloudBase 上游失败被吸收、0 透出）。
- **为何未根除**：本轮 **禁止修改云函数/控制台配额**，上游配额触顶仍会发生，只是被本地调度 + 故障转移兜住，不再透给用户。
- **影响**：已从"用户可见失败"降为"系统自动恢复"。残留表现为 CloudBase 上游失败率仍高（当日 67.7%）、故障转移时 MaaS 承接负载上升（见 R6）。
- **建议**（后续，需授权）：控制台调高 aiProxy 配额/并发上限，从源头降低上游 429。
- **数据支撑**：P7（上游429 89.4%）、P8 §3、P9 §3、P10 §3。

### R2 — 控制台配额/RPM/TPM/剩余额度未核实（信息缺口，P7 复核确认）
- **现象**：无法读取腾讯云控制台的 RPM/TPM/并发上限/增长计划余量。
- **根因**：本机无 `tcb`/`tccli`/`cam`，无 CAM 凭据。
- **P7 复核**：`magpie quota --json` → `[]`；CloudBase/MaaS 均无 balance 端点；aiProxy 对上游配额码脱敏。控制台数值仍 **NOT VERIFIED**。
- **影响**：并发取值（=2）为保守估计，可能仍需据真实上限校准。
- **P7 决策**：实测 2 在飞被上游容忍（8/8），**无需下调到 1**，并发保持 2。
- **建议**：安装 CLI 并配置 CAM，或人工提供控制台数据后复核 P1 取值。
- **状态**：**NOT VERIFIED**（非故障，属信息缺口）。

### R3 — P1 并发降为 2 的潜在副作用（低风险，P7 复核后维持 2）
- **现象**：CloudBase 并发上限从 4 降到 2，高负载下本地排队/拒绝会增加。
- **影响**：单请求延迟可能上升（需排队）；但这是为换取上游 429 下降的有意权衡。
- **缓解**：P8 将 `queue` 提升至 `8/120s`，配合 patience，双 Agent 压测下本地拒绝归零。
- **P7 结论**：2 在飞被上游实际容忍（8/8），**无需下调到 1**；并发保持 2。
- **建议**：持续观察，据控制台真实配额（R2）复核。

### R4 — DSH 子 Agent 单点依赖 CloudBase（已解决）
- **原现象**：DSH `agent-default-model` 固定指向 `cloudbase/deepseek-v4.1-flash-1017`，CloudBase 上游不稳时整体受影响。
- **已解决（P9）**：DSH 绑定到 Magpie 路由组 `dsh-fallback`（CloudBase 主 → MaaS 备，`routing=order`）。CloudBase 429/502 自动切 MaaS，P10 验证 0 透出、0 本地错误。
- **残留**：故障转移会把 CloudBase 失败转由 MaaS 承担，抬升 MaaS 负载（见 R6）。

### R5 — 控制台配额数值不可读（信息缺口，NOT VERIFIED）
- **现象**：腾讯云控制台真实 RPM/TPM/并发上限/增长计划余量无法从本机读取。
- **根因**：无 `tcb`/`tccli`/`cam`，无 CAM 凭据；`magpie quota --json` 为空。
- **影响**：`account-concurrency=2` 为保守取值，未能据真实上限精确校准。
- **建议**：安装 CLI + 配置 CAM，或人工提供控制台数据后复核。

### R6 — 故障转移抬升 MaaS 负载（低-中风险，需持续观测）
- **现象**：CloudBase 上游失败（429/502）越多，P9 故障转移让更多请求由 MaaS 承接。
- **影响**：MaaS 无速率限制，突发期延迟可能上升；P10 高负载 Codex p95 达 17.7s。
- **缓解**：MaaS 主循环 P10 仍 100%；Codex 主模型 `spark-x2.6` 未变。
- **建议**：持续观测 MaaS 延迟；如上升明显，评估为 MaaS 侧加温和限速或调整路由组权重。

## 3. 边界与合规确认

- **未发生**：充值、购买套餐、修改 API Key/密钥、修改云函数、删除 Provider、任何付费操作。
- **保留**：`spark-x2.6` 主模型不变；P1 未削弱 MaaS 主循环。
- **备份与回滚**：
  - P1：`E:\ResearchForge\.rf-p1-backup-20261125_2115\`（`providers.json` 等）。
  - P4：`E:\ResearchForge\.rf-p4-backup-20261125_2125\`（`config.toml`、`magpie-models.json`）。
  - 修改前总备份：`E:\ResearchForge\.rf-pre-repair-backup-20261125_2100\`。
  - P8：`E:\ResearchForge\.rf-p8-backup-20261125_2226\`（providers.json / applied.json）。
  - P9：`E:\ResearchForge\.rf-p9-backup-20261125_2248\`（cordis.patch.yml）。
- **所有报告均脱敏**：仅引用密钥尾号（如 `…0fcA`、`ak-1…6f9c`），无完整密钥。

## 4. 六问最终回答（对应任务要求）

1. **Magpie 能否直接调用 CloudBase Bridge？** **能。** aiProxy ping 200、6 模型在线，路由日志与实测均确认。
2. **CloudBase Bridge 能否成功调用腾讯云模型？** **能，但受上游限流制约。** 实测 2 在飞可正常返回真实文本（P7 8/8）；上游配额触顶产生 429（R1），已由 P8 调度 + P9 故障转移兜住。
3. **Codex 是否真的经过 Magpie？** **是。** 请求经 `127.0.0.1:3425`，路由日志有 provider=cloudbase/maas 记录。
4. **Codex 是否兼容当前模型 API 协议？** **是。** MaaS Responses/Chat 均 200；`spark-x2.6` 主模型与 `maas/spark-x2.6` 压缩模型实测可用。
5. **故障发生在哪一层？** **上游限流层（R1）**。本地配置（P1）与协议（P4）均正常；CloudBase 故障主因是上游 429，非本地或协议。
6. **如何以最小改动修复？** 已做的最小修复：**P1** 降低 CloudBase 并发+有界队列+RPM；**P4** 将 compact_model 改为真实存在的 `maas/spark-x2.6`；**P8** 调度调优（patience+queue）；**P9** DSH 路由组跨模型故障转移。**上游 429 由本地调度 + 故障转移自动兜住（P10 验证 0 透出）；从源头根除需控制台调整配额（本轮禁止改云函数，未消除）。**

## 5. 交付物清单

- `docs/audit/P6_QUOTA_CHECK_REPORT.md` — 配额只读核查
- `docs/audit/P1_CONCURRENCY_GOVERNANCE_REPORT.md` — 并发治理
- `docs/audit/P4_COMPACT_MODEL_FIX_REPORT.md` — 上下文压缩修复
- `docs/audit/DUAL_AGENT_REGRESSION_REPORT.md` — 双 Agent 回归
- `docs/audit/P7_QUOTA_VERIFICATION_REPORT.md` — 配额只读核实
- `docs/audit/P8_CONCURRENCY_SCHEDULING_REPORT.md` — 调度与监控优化
- `docs/audit/P9_CROSS_MODEL_FAILOVER_REPORT.md` — DSH 跨模型故障转移
- `docs/audit/P10_DUAL_AGENT_STRESS_REPORT.md` — 双 Agent 压测与故障恢复
- `docs/audit/FINAL_RISK_LIST.md` — 本清单

---
*未验证项（控制台配额/R2/R5）均未标记 PASS；R1 已大幅缓解、R4 已解决；R2/R5（控制台配额）与 R6（故障转移负载）需后续授权/观测处理。*
