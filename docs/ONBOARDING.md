# New Developer Onboarding Guide

欢迎加入 ResearchForge！本指南帮助你在 10 分钟内跑通本地开发与测试。

## 前置要求

- Python 3.12+
- Node.js 20+
- pnpm 12+
- Rust 1.70+（仅桌面端需要）

## 快速开始

```bash
git clone <repo>
cd ResearchForge

# Python 环境
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.lock.txt   # Windows
# source .venv/bin/activate && pip install -r requirements.lock.txt  # macOS/Linux

# 前端依赖
pnpm install --frozen-lockfile

# 构建内置技能归档
.venv\Scripts\python.exe scripts/build_builtin_skills.py
```

## 运行测试

```bash
# Python 全量测试 + 覆盖率
.venv\Scripts\python.exe -m pytest tests/unit tests/security tests/contracts -q \
  --cov=runtime --cov-fail-under=53 --cov-report=term

# 前端类型检查与单测
pnpm typecheck
pnpm test:unit

# UI 不变性测试
pnpm exec playwright test --reporter=list
```

## 代码规范

- Python: 使用类型标注；异常不要静默吞掉，使用 `runtime/boundary.py` 的边界异常类。
- TypeScript: 严格模式，不使用 `any`。
- 所有新代码必须附带测试。

## 提交流程

1. 从 `main` 或 `develop` 创建 feature 分支。
2. 编写代码 + 测试。
3. 本地跑通上述测试命令。
4. 提交并推送，打开 Pull Request（PR 会触发完整 CI 矩阵）。

## 常见问题

**Q: pip 安装依赖失败？**
A: 默认镜像可能不可用，可加 `--index-url https://pypi.org/simple`。

**Q: CI 失败但本地通过？**
A: CI 使用 Ubuntu + Python 3.12，注意平台差异。查看 GitHub Actions 日志定位。

**Q: 覆盖率不足？**
A: 为新增逻辑补充单元测试；参考 `tests/unit/` 现有模式。

更多背景见 `docs/ADR.md` 与 `CHANGELOG.md`。
