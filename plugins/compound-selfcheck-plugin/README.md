# compound-selfcheck-plugin v0.1.0

doc-sync v3 Compound Engineering 三铁律自检 plugin. **Wave5 已实装** (Wave6 H1 修自欺).

## 功能

PostToolUse hook: `Write | Edit | NotebookEdit` 工具调用后,
- 若当次写入/修改 >100 LOC → stderr 打印 Compound 三铁律 reminder
- 否则 silent (0 噪声)

三铁律 (见 `iCloud/AI/Claude/05-技能库/AI系统/compound-engineering-原则.md`):
1. 摄取即结构化 — 原子性 15-20 知识点
2. Compound > one-shot — 构建越用越强的长期资产
3. 知识库是内容生产上游

## 触发

Claude Code harness 自动加载 (settings.json enabledPlugins). 无需手动调用.

## 文件

- `hooks/hooks.json` — PostToolUse matcher 定义
- `hooks/post-tool-compound-check.sh` — 60 LOC reminder 脚本 (LOC 阈值 >100)
