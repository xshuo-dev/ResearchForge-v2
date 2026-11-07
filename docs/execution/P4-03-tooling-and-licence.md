# P4-03 · 文献与绘图工具选型、许可锁定

本文件记录 P4 阶段实际使用的 SciForge 类能力（文献检索、统计、绘图、GPU 探测）的来源、版本、许可与替换边界。所有版本号来自 `importlib.metadata`（真实安装环境），不是设计稿里的预期值。

## 1. 运行时依赖（P4 新增，真实安装）

| 依赖 | 版本 | 许可（元数据原文） | 用途 | 是否随产品分发 |
| --- | --- | --- | --- | --- |
| `langgraph` | 1.2.20 | MIT | 阶段图（`StateGraph`） | 是 |
| `langgraph-checkpoint-sqlite` | 3.1.3 | MIT | `SqliteSaver` checkpoint | 是 |
| `langchain-core` | 1.7.6 | MIT（classifier: MIT） | LangGraph 依赖 | 是（间接） |
| `langsmith` | 0.14.17 | MIT（classifier: MIT） | LangGraph 依赖；**默认不启用追踪** | 是（间接） |
| `pandas` | 3.1.1 | BSD-3-Clause | CSV/统计表 | 是 |
| `scipy` | 1.18.1 | BSD（SciPy Developers 版权声明） | Welch t 检验正态近似 | 是 |
| `scikit-learn` | 1.9.1 | BSD-3-Clause | 模板预留（P4 未在门禁路径调用） | 是 |
| `matplotlib` | 3.11.0 | PSF-based（classifier: Python Software Foundation License） | Agg 后端绘图 | 是 |
| `numpy` | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 数值基础 | 是（间接） |
| `joblib` | 1.6.0 | BSD-3-Clause | scikit-learn 依赖 | 是（间接） |

结论：P4 新增依赖全部为 MIT / BSD / PSF 类宽松许可，**不引入新的分发限制**。P0 阶段认定的唯一商业发布阻塞项（`lmnr-claude-code-proxy`，专有许可）仍按 ADR 0003 从分发产物中排除，与本阶段无关。

## 2. 外部服务（不打包、不缓存结果冒充数据）

| 服务 | 端点 | 许可/条款 | 使用方式 |
| --- | --- | --- | --- |
| Crossref REST API | `https://api.crossref.org/works` | 元数据可自由检索；使用需遵守 Crossref 条款与速率礼貌 | P3 文献检索、P4 `retrieve` 阶段（真实调用，失败即如实标注） |
| PyPI JSON API | `https://pypi.org/pypi/<name>/json` | 元数据公开 | P0/P2 依赖与许可审计脚本 |

- P4 门禁运行时显式设置 `RF_RESEARCH_LITERATURE=off`，**门禁不依赖第三方 API**；启用真实检索时 `retrieve` 阶段会记录 `sources` 数量，未检索到就写 `no literature provider configured; the retrieve stage returned nothing`，不编造引文。
- 图与统计**只用本地计算**：Agg 后端 + numpy/pandas，无云渲染、无可视化 SaaS。

## 3. 被拒的候选（明确不采用）

| 候选 | 否决理由 |
| --- | --- |
| AutoResearchClaw / `researchclaw` / `cr-cli` | P4-04 审计结论：上游不存在可安装版本（PyPI 404 或依赖未发布的 `cr-cli>=0.2.0`），证据 `evidence/p4_arc_audit.json`（sha16 `a6d3aa59ba22f16a`） |
| 直接调用 LLM 让模型“写数字” | 违反可核验原则；改为 `MetricVerifier` 只校验真实 metrics 与报告文本的对应关系 |
| 第三方统计外包（如云端 SPSS 类服务） | 数据出境与许可不可控 |
| `torch` 作为 P4 强制依赖 | 本机 GPU 探测结果为不可用（`torch is not installed`），强制依赖会让安装体积与失败率上升；P4-10 采用“检测 + 降级” |

## 4. 许可锁定方式

1. `scripts/license_audit.py` 扫描真实安装环境，输出 `evidence/p0a_licenses.json`；新增依赖须重跑。
2. P4 新增依赖在 `docs/execution/P4_REPORT.md` 的命令清单中可复现（`pip install --disable-pip-version-check --no-cache-dir langgraph==1.2.20 ...`）。
3. 分发产物排除专有组件（`lmnr-claude-code-proxy`），见 ADR 0003；P4 未改变该结论。
4. 免责声明边界：本文件是工程层面的许可核对，不构成法律意见；商业发布前仍需法务复核 PSF/BSD 条款的署名要求。

## 5. 未证明事项

- 未做完整 SBOM 与 SPDX 生成（P7-xx 范围）。
- Crossref 条款的商用缓存边界未做法律确认；当前实现只做一次性检索，不落库缓存元数据。
- GPU 路径未在真实 CUDA 设备上验证（本机无可用 torch/CUDA），P4-10 只证明“检测到不可用时正确降级并给出原因”。
