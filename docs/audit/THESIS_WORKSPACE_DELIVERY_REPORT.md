# 论文工作区交付报告（F2 / F3 / F4 及工作区本体）

日期：2026-11-22
基线 HEAD：`3de685d6b348696196a1be1dcbb81f3e3e0fc814`
修复分支：`fix/thesis-workspace-delivery-rc1`

---

## 0. 一句话结论

论文工作室的**代码、存储、路由、DOCX 导出本来就是真实的**；之前用户进不去，是**两道门禁**（必须 sidecar ready + 必须已选项目）
加**发行包缺运行时**共同造成的。本轮解除门禁后，用户在**未选择任何项目**的情况下也能打开论文工作室、现场新建工作区、
建章、写正文、保存，并**在关闭重开后内容仍在**；文献真实检索 Crossref，DOCX 真实导出且可打开。
**AI 写作不在此报告宣称通过**（见 `AI_WRITING_INTEGRATION_AUDIT.md`）。

---

## 1. F2：开放论文工作区入口

### 1.1 解除的两道门禁

修改前（`Workbench.tsx`）：

```
disabled={!live || !selectedProjectId}          // 入口按钮被双重门禁锁死
{thesisOpen && live && selectedProjectId && (   // 渲染条件再次要求已选项目
```

修改后：

- 论文工作室按钮 `disabled={!live}` —— **只保留运行时门禁**（没有 sidecar 就没有后端，这是真实依赖）。
- `ThesisPanel` 渲染条件 `thesisOpen && live`，**不再要求已选项目**。
- 面板内新增**项目选择 + 新建项目**，以及**新建工作区**入口：新建后自动进入对应项目。
- 只有真正依赖项目的操作（载入 / 新建工作区 / 保存章节 / 检索 / 导出等）在未选项目时给出真实提示并**不发起调用**，
  不跳过后端数据校验（后端 `ThesisService` 仍对 `unknown project` 报错）。

### 1.2 不使用静态假页面

`ThesisPanel` 是真实组件（章节/文献/证据/校对/导出五个标签页），未用任何静态假页面替代。

### 1.3 验收证据（独立发行包）

- 打开论文工作室时**未选择任何项目**：`thesis_open_no_project = ""`（证明无项目可达）。
- 现场新建项目：`project_selected = prj_9f4d03883f08`。
- 新建工作区：`chapters = 10`（本科 10 章模板）。
- 写入并保存：`save_notice = 已保存 摘要（版本 1）`。
- 关闭重开：`chapters_after_restart = 10`，`body_persisted = true`。
- 数据库核对：`thesis_projects=1, thesis_chapters=10, thesis_documents=5`。

---

## 2. F3：真实运行状态

详见 `STARTUP_RUNTIME_FIX_REPORT.md` §3。状态全部来自 `bootstrap` 真实字段：
`initializing / live / failed / replay`，并新增「关闭中」由生命周期体现。顶部 chip 实测：

- 启动前：`正在初始化 · 执行器 正在启动 · v0.1.0 · Python —`
- 就绪后：`实时执行已连接 · 执行器已连接 :53279 · v0.1.1-rc1 · Python 3.12.14`

不再出现硬编码的「历史事件回放 / 未连接」。

---

## 3. F4：诊断面板

详见 `STARTUP_RUNTIME_FIX_REPORT.md` §4。论文工作区打开时，用户可点顶部状态 chip 查看：
Python 路径 / 版本 / 解释器来源、Sidecar 状态与错误、API 健康、工作区根、Shell 版本、最近采集时间；
**不展示任何密钥**（仅 `apiKeyPresent` 布尔）。

---

## 4. 工作区本体实现保留

以下既有实现**全部保留，未改动业务逻辑**：

| 能力 | 位置 |
|---|---|
| 论文管理 / 章节 | `runtime/thesis/model.py`、`service.py`、`store.py`（`thesis_projects/chapters/documents`，schema v5） |
| 文献（Crossref 真实检索） | `runtime/thesis/literature.py` |
| 证据 / 断言 | `runtime/thesis/evidence.py` |
| 校对 / 审查 | `runtime/thesis/review.py` |
| 文献条目导入导出 | `runtime/thesis/bibliography.py` |
| DOCX 导出 | `runtime/thesis/docx.py` |
| 编号 | `runtime/thesis/numbering.py` |
| 前端面板 | `packages/workbench-ui/src/components/ThesisPanel.tsx` |
| Tauri 命令 | `apps/desktop/src-tauri/src/lib.rs`（15 个 `thesis_*`） |
| sidecar 路由 | `runtime/sidecar/server.py::_thesis`（16 条分支） |

---

## 5. 验收证据摘要

**文献（真实 Crossref）**：

```
Is Attention All You Need?                                  crossref · 921ms
Attention Is All You Need: An Analysis Of The Valuation ... crossref · 921ms
All You Need Is LSD                                         crossref · 921ms
```

**DOCX 导出**：

```
路径     = C:\Users\<user>\AppData\Roaming\com.researchforge.desktop\projects\rc1-验收论文项目-163fb6\thesis\thesis.docx
字节数   = 37200
SHA256   = 8575340b2bdfe4749c55c79d943ffb6ab3be03867f6bc69b002874dd6d044c27
可打开    = true（python-docx 读回，15 段）
```

截图见 `evidence/screenshots/rc1-02-studio-no-project.png`、`rc1-03-chapters.png`、`rc1-04-literature.png`、`rc1-05-export.png`、`rc1-06-restart-content.png`。

---

## 6. 尚未解决

- **AI 写作缺失**：生成大纲、章节初稿、文献辅助写作、改写/扩写/润色、保存到章节，**当前均无真实模型调用链**，
  全部标记 **MISSING**（见 `AI_WRITING_INTEGRATION_AUDIT.md`）。本轮按任务书**未擅自实现**，验收中 `ai_writing = BLOCKED`。
