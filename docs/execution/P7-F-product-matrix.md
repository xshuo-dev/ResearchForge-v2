# 任务 F：产品能力矩阵（真实探测）

> 本文件由 `scripts/p7_feature_matrix.py` 生成，数据源是同目录的 `evidence/p7_feature_matrix.json`。
> 「已实现」= 本机文件/符号/证据探测全部通过；「部分实现」= 通过但存在明确限制；
> 「未验证」= 有代码但缺少证据；「未接入」= 依赖不存在或从未集成。

生成时间：2026-11-11T12:47:54+00:00

## 统计

| 状态 | 数量 |
| --- | --- |
| 未接入 | 1 |
| 已实现 | 20 |
| 部分实现 | 6 |

## 两个研究引擎：必须分开谈

| 引擎 | 阶段数 | 是否接入 | 依据 |
| --- | --- | --- | --- |
| LangGraph 科研流水线 | 6 | 是（已实现） | `runtime/research/workflow.py + evidence/p4_gate.json` |
| AutoResearchClaw | 23 | **否**（未接入） | `evidence/p7_arc_verification.json (upstream exists: aiming-lab/AutoResearchClaw, MIT, 23 stages in code)` |

ARC 说明：the upstream is real and was verified from primary sources; it is simply not integrated. The earlier P4-04 audit searched PyPI package names and a legacy repository instead of the repository named in the design documents, so its 'no verifiable upstream' verdict was wrong about existence. No product code under runtime/, apps/ or packages/ references ARC (regex probe).。

## 能力矩阵

| ID | 领域 | 能力 | 状态 | 探测 | 已知限制 |
| --- | --- | --- | --- | --- | --- |
| F-01 | 桌面工作台 | Tauri 桌面壳 + 本地 sidecar，实时事件流与历史回放 | 已实现 | 3/3 | 事件回放读取 execution.log，不是重新执行 Agent 回合 |
| F-02 | Agent 执行 | OpenHands SDK 真实模型回合、工具调用与产物落盘 | 已实现 | 3/3 | 只在 deepseek-flash 这一条通道上验证过（用户自带 API key）<br>litellm 没有该模型价格映射 → 成本显示为 unknown 而不是 0 |
| F-03 | Agent 执行 | 命令审批门（pending → approve/reject）与两阶段取消（survivors 复核） | 已实现 | 3/3 | 取消是进程级击杀 + 复核，不是内核级作业对象沙箱 |
| F-04 | 文件与预览 | 项目文件浏览、Monaco 编辑、写入审批、CSV/图片/PDF 预览 | 已实现 | 2/2 | PDF 预览依赖 pdfjs，文本层可复制但不做 OCR |
| F-05 | 扩展系统 | Skills 解析/安装/索引，安装≠授权≠启用 | 已实现 | 3/3 | 技能脚本默认被沙箱策略拒绝执行（`.contained` 为 false 时） |
| F-06 | 扩展系统 | MCP stdio + Streamable HTTP（协议协商、工具级授权、SSRF 防护） | 已实现 | 3/3 | HTTP 传输默认只允许 https，loopback http 需显式 opt-in |
| F-07 | 扩展系统 | 插件默认关闭 + 可执行二进制白名单/摘要校验 | 已实现 | 2/2 | 没有 Windows 级隔离（AppContainer/Job Object），只做策略拒绝 |
| F-08 | 论文工作室 | 章节编辑、文献检索（Crossref）、证据登记、交叉引用与 Word 导出 | 已实现 | 3/3 | Word 保真为结构性（样式/编号/目录域），不是像素级排版一致<br>引用核验依赖第三方元数据（Crossref），不判断论文真伪 |
| F-09 | 深度科研 | LangGraph 六阶段科研流水线（plan→retrieve→experiment→verify→review→write） | 已实现 | 3/3 | 六阶段是本科/硕士默认图；阶段内工具循环由 OpenHands 单轮驱动<br>retrieve 阶段在门禁里关闭了外部文献源（RF_RESEARCH_LITERATURE=off） |
| F-10 | 深度科研 | AutoResearchClaw 23 阶段研究引擎集成 | 未接入 | 3/3 | 上游确实存在（aiming-lab/AutoResearchClaw，MIT，代码内 23 阶段），P4-04 的审计查错了目标 → **未接入**是范围缺口，不是外部阻塞<br>接入需要：拉取源码、配置 ACP/LLM 后端、把 5/9/20 审核闸映射到本产品审批模型、做真实运行与成本核算；本次未尝试 |
| F-11 | 深度科研 | ExperimentManifest（种子/依赖锁/哈希）+ MetricVerifier 报告数字核验 | 已实现 | 3/3 | 数字核验是 token 相等匹配 + 容差，不做单位换算语义推理 |
| F-12 | 深度科研 | GPU 检测与降级到 CPU | 部分实现 | 1/1 | 本机未安装 torch → 只能证明检测与降级路径，未证明真实 CUDA 训练 |
| F-13 | 云控制面 | FastAPI + PostgreSQL 控制面：账号/租户/设备/同步/模型网关 | 已实现 | 3/3 | 只在本机/隔离环境验证，未在真实云主机部署<br>2C2G 压测为本地测量，非云实测 |
| F-14 | 云控制面 | 设备配对、撤销与桌面出站 WSS（不开本地入站端口） | 部分实现 | 3/3 | 试点中的两台设备在同一台机器上以逻辑设备模拟，未做真实跨机 |
| F-15 | 云控制面 | 事件 seq 重放/ack、凭据脱敏、加密对象存储与选择性文件同步 | 已实现 | 2/2 | 文件默认不上传，必须显式选中；加密用主密钥 AES-GCM，未做 KMS 托管 |
| F-16 | 商业能力 | 计划/订阅/信用额账本/计价/用量预留与结算 | 已实现 | 3/3 | 未知模型价格时成本为 null，不显示 0<br>额度单位是内部 credit，不是货币 |
| F-17 | 商业能力 | 沙箱支付（订单/webhook 幂等/退款）与真实支付拒绝 | 已实现 | 3/3 | **真实支付被代码强制禁用**；未接任何真实支付渠道 |
| F-18 | 市场 | 发布者注册、审核流水线、目录/更新/回滚、举报与配额 | 已实现 | 3/3 | 审核是规则 + 人工决定，不是自动化安全认证<br>市场无真实第三方上架 |
| F-19 | 隐私 | 数据导出、删除（转移/删除 workspace）与保留策略 | 已实现 | 2/2 | 备份默认未加密（runbook 已标风险） |
| F-20 | 运营 | 运营后台（审核/发布者/举报/用量/密钥轮换 API） | 部分实现 | 2/2 | 只有 API 与 CLI 视角，没有独立运营前端页面 |
| F-21 | Web 控制台 | 浏览器侧账号/设备批准/预算/订阅界面 | 已实现 | 2/2 | 无 SSR/多语言；只做必要功能，不是完整 SaaS 前台 |
| F-22 | 发布工程 | 按用户安装（无需管理员）、升级清理、卸载与 purge | 部分实现 | 2/2 | 安装包未做 Authenticode 签名（无证书）<br>真实跨机安装未验证 |
| F-23 | 发布工程 | 更新清单签名、篡改拒绝与多公钥轮换 | 已实现 | 3/3 | 真实私钥尚未生成与托管；无在线吊销（CRL/OCSP） |
| F-24 | 发布工程 | 第三方许可证全文、SBOM 与 OSV 漏洞审计 | 已实现 | 3/3 | 仍有 6 条未修漏洞（dev/传递/构建期），已记录为残风险 |
| F-25 | 部署 | 2 vCPU / 2 GB 最小部署套件（内存上限、健康检查、备份、回滚） | 部分实现 | 3/3 | 全部在本机隔离环境验证，未部署到真实云主机 |
| F-26 | 可靠性 | 崩溃数据完整性、损坏库拒绝启动、断网降级、可复现构建 | 已实现 | 3/3 | 无真实断电测试；只有进程级 kill |
| F-27 | 可用性 | 1280×720 与 4K 布局、Escape 关闭、焦点可见与可访问名称 | 部分实现 | 1/1 | 未做屏幕阅读器实测；只验证结构属性与布局 |

## 读法（不要误读）

- status reflects probes on this machine only; 'implemented' does not mean commercially mature, audited, or validated at scale。
- 任务板 161/161 PASS 说明「计划内的任务都做过并有证据」，**不**说明上表每一行都达到商业成熟度。
- 「部分实现」的行是发布前最需要补齐的：真实跨机、真实云主机、代码签名证书、GPU 实机、屏幕阅读器。
- 「未接入」只有一行：AutoResearchClaw。任何对外材料都不得声称已接入 ARC 23 阶段引擎。
