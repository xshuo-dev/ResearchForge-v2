# ResearchForge GitHub 建仓 — P3 仓库准备状态记录

- **记录时间**: 2026-11-26 (Asia/Shanghai)
- **执行者**: Codex (agent)
- **目标仓库**: `ResearchForge`（**Private**）
- **建议描述**: AI-powered Research Agent Platform

---

## 1. 目标

在 GitHub 上建立 **Private** 仓库 `ResearchForge`，描述为
`AI-powered Research Agent Platform`，用于承接本地 `E:\ResearchForge` 的迁移与双人协作。

## 2. 实际执行的检查

| 检查项 | 命令 | 实际结果 |
| --- | --- | --- |
| GitHub CLI 是否安装 | `Get-Command gh` | **NOT FOUND（未安装）** |
| GitHub 登录状态 | `gh auth status` | **未执行——`gh` 不存在** |
| `GITHUB_TOKEN` 环境变量 | 环境变量探测 | **不存在** |
| `GH_TOKEN` 环境变量 | 环境变量探测 | **不存在** |
| Git 凭据助手 | `git config --global --get-regexp 'credential\|http'` | 已配置 `git-credential-manager.exe`（Git 凭据管理器），并选中 `manager`；另有 `gitee.com` 的 generic provider。**未发现 GitHub 凭据已确认存在。** |

## 3. 结论

> **状态：BLOCKED —— 等待用户登录 GitHub。**

按任务书 P3 的明确规定：

> "如果没有 GitHub CLI 或未登录：暂停远程创建，告诉我如何完成登录。"

当前环境 **既未安装 GitHub CLI（`gh`），也不存在可用于 GitHub 的已确认凭据或环境变量 Token**，
因此 **无法实际创建 GitHub 仓库**，也 **无法验证同名仓库是否已存在**。

**未执行任何远程创建操作。** 未创建仓库、未设置 `origin`、未执行任何 `git push`。

## 4. 如何完成登录（需要用户操作）

任选其一，完成后告知 Codex，即可继续 P3/P6：

**方式 A（推荐）：安装 GitHub CLI 并登录**

```powershell
# 1. 安装 gh（Winget）
winget install --id GitHub.cli -e --accept-source-agreements --accept-package-agreements

# 2. 重新打开终端，确认安装
gh --version

# 3. 交互式登录（浏览器会打开，完成 OAuth）
gh auth login
#   选择 GitHub.com → HTTPS → 按需选择作用域（repo 权限即可）

# 4. 验证登录状态与当前用户
gh auth status
gh api user --jq '.login'
```

**方式 B：使用经典 GitHub Token（PAT）**

```powershell
# 1. 在 GitHub → Settings → Developer settings → Personal access tokens 生成 PAT
#    建议勾选 `repo`（或细粒度：对目标仓库的 Contents/Metadata 读写权限）

# 2. 通过 gh 使用该 Token（不要写进任何文件或日志）
gh auth login --with-token

# 或仅作为环境变量临时使用（会话结束即失效）
$env:GITHUB_TOKEN = "<你的PAT>"   # 切勿写入代码/配置/日志
```

**登录后 Codex 将执行的后续步骤**

1. `gh auth status` + `gh api user` 确认当前 GitHub 用户；
2. `gh repo list` / `gh repo view ResearchForge` 检查**是否已存在同名仓库**（**绝不覆盖已有仓库**）；
3. 若不存在，创建 **Private** 仓库 `ResearchForge`，描述 `AI-powered Research Agent Platform`；
4. 配置 `origin` 并进入 P4/P5/P6。

## 5. 合规声明

- **未创建任何 GitHub 仓库。**
- **未配置任何远程地址。**
- **未执行任何 `git push`。**
- **未在代码、配置、日志中写入任何 Token**（本文件仅记录命令名称与状态，不含凭据值）。
