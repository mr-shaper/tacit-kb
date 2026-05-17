---
name: doc-sync
description: 'Stop hook 触发式 KB 上游路由器。 触发词: doc-sync / docsyn / 文档同步 / 更新文档 / /doc-sync
  / Stop-hook 自动。 输入层触发词: 摄取 / ingest / 加入知识库 / 存档 / Q&A 归档 / 把对话加入知识库。 按变更类型查 references/routes.md
  路由，执行归档 + KB 喂料 + 输出层提示。

  '
---

# Doc Sync v3 — Stop hook 触发式路由器

## Core Principle

路由优先：fingerprint → [[references/routes.md]] → 执行归档 + KB ingest + output dispatch。
输入层（摄取/Q&A）与输出层（drawio/ljg/content）统一路由，Compound 三铁律内化。

## Process

**Step 1 — 读取 state**
读 `.docsyn-touched-{project}` state 文件，获取变更摘要。

**Step 2 — 推断变更类型**
调 `scripts/docsyn-state.sh fingerprint` → `change_type`：
`bug_fix` / `arch_upgrade` / `new_skill` / `research` / `methodology` / `qa_archive`

**Step 3 — 查路由规则**
打开 [[references/routes.md]]，找对应 change_type 行，读取：归档目标、KB 动作、output_hint。

**Step 4 — 执行路由规则**
按 routes.md 规则并行执行归档。细节见 [[references/tiers.md]]。

**Step 5 — KB 喂料与稽核**
- 调 `scripts/kb-ingest-compile.sh` 喂料 + 调 `scripts/kb-audit.sh` 稽核
- `qa_archive` 类型走 [[references/ingest-guide.md]] 的 Q&A 流程
- 自查三铁律见 [[references/compound-checklist.md]]

**Step 6 — Output Dispatch（v3 新增）**
读 routes.md 中当前 change_type 的 `output_hint` 列：
- `[OUTPUT-HINT] drawio` → 提示路由到 drawio-diagram skill（架构/系统图）
- `[OUTPUT-HINT] ljg` → 提示路由到 ljg-card skill（方法论/技能卡片）
- `[OUTPUT-HINT] content` → 提示路由到 content-creator skill（调研内容发布）
- `none` → 静默，不打印任何输出 skill 提示（反场景守卫）

## Routes Overview

完整规则见 [[references/routes.md]]。6 条核心路由简表：

| change_type   | 主归档目标                        | KB 动作                              | Wiki 归档 |
|---------------|----------------------------------|--------------------------------------|-----------|
| `bug_fix`     | 仅 SELFCHANGELOG                  | ingest+compile                       | 否        |
| `arch_upgrade`| DOC_GUIDE + README + CLAUDE.md   | ingest+compile+hint decision         | 是        |
| `new_skill`   | DOC_GUIDE + upgrade-records      | ingest+compile                       | 是        |
| `research`    | 06-调研报告 + 统一内容索引         | ingest+compile+hint exemplar/analogy | 是        |
| `methodology` | 05-技能库 + KB patterns           | ingest+compile+hint decision         | 是        |
| `qa_archive`  | raw/notes/ + wiki concepts       | ingest+compile                       | 否        |

## Related Skills

- [[system-audit]] — 验证 doc-sync 已正确执行
- [[skill-creator]] — 新建 skill 后路由到 `new_skill` 通道
