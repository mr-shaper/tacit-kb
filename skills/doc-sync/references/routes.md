# Doc Sync — 路由表 v3

> SSOT for docsyn v3 路由决策。tiers.md 保留作 fallback（exotic case 时回退）。
> 最后更新: 2026-04-16
> v2.1 (2026-04-23): research/methodology/bug_fix 全部改为 ingest+compile。原"ingest only"语义废弃——compile 是技术操作，低代价，无需按 change_type 跳过。
> v3 (2026-04-23): 新增 qa_archive change_type；新增 output_hint 列；ingest 触发词扩展（见 SKILL.md description）。

## 核心路由（6 条）

| 变更类型 | 触发信号 | Tier | 归档目标 | KB 动作 | output_hint | 预期 Token |
|---------|---------|------|---------|---------|-------------|-----------|
| `bug_fix` | 改 ≤3 文件 / 无新功能 / fingerprint=bug_fix | 最小集 | 仅 SELFCHANGELOG | ingest+compile | none | ~500 |
| `arch_upgrade` | 跨模块改动 / DP 决策 / fingerprint=arch_upgrade | 全量 Tier 1 | DOC_GUIDE + upgrade-records/ + 04-AI系统 README | ingest+compile+hint decision | `[OUTPUT-HINT] drawio` | ~3k |
| `new_skill` | 新增 SKILL.md / skill-creator 触发 / fingerprint=new_skill | Skill 路径 | skill-engineering/ + README + SELFCHANGELOG | ingest+compile | none | ~1.5k |
| `research` | 输出 RESEARCH.md / 调研报告 / fingerprint=research | 报告路径 | 06-调研报告/ + 飞书 Wiki（调研节点 `RXOsw1OwYitrVlk5R7nchjmUncn`） | ingest+compile+hint exemplar/analogy | `[OUTPUT-HINT] content` | ~2k |
| `methodology` | 输出方法论 / 框架文档 / fingerprint=methodology | 方法论路径 | 05-技能库/ + 飞书 Wiki（决策节点 `GrXowfc4Ui5O2Qkcr0scGzBxnKd`） | ingest+compile+hint decision | `[OUTPUT-HINT] ljg` | ~2k |
| `qa_archive` | <user> 说"把对话加入知识库" / "Q&A 归档" / "存档" / fingerprint=qa_archive | 摄取路径 | raw/notes/{sha256-hash}.md + wiki/concepts/ 追加来源引用 | ingest+compile | none | ~1k |

## KB 动作语义

- `ingest+compile`: 完整 raw+wiki 喂料（调用 kb-ingest-compile.sh 含 compile 阶段）
- `ingest+compile+hint {type}`: 喂料后打印 `[KB-HINT] 建议 kb.py extract --type {type} --write`（**CTO 实时手动 extract，docsyn 不自动写 patterns**）

## output_hint 语义

- `none`: 静默，不打印任何输出 skill 提示（反场景守卫：bug_fix / qa_archive / new_skill 不触发）
- `[OUTPUT-HINT] drawio`: 打印提示 → 用户可选路由到 drawio-diagram skill 生成架构图
- `[OUTPUT-HINT] ljg`: 打印提示 → 用户可选路由到 ljg-card skill 生成方法论卡片
- `[OUTPUT-HINT] content`: 打印提示 → 用户可选路由到 content-creator skill 发布调研内容

> output_hint 仅为推荐模式（打印提示），不自动执行对应 skill，防生成失控（PRD §4 第5点）。

## qa_archive 执行细节

触发词（任一）: "把对话加入知识库" / "Q&A 归档" / "存档" / "加入知识库" / "摄取" / "ingest"

执行流：
1. 生成 SHA256 前 4KB+size 16 位 hex 文件名（见 [[references/ingest-guide.md]] §哈希算法）
2. 将本次对话整理为 `raw/notes/{hash}.md`（含 frontmatter: title/confidence/last_ingested/sources/stale）
3. 在 `wiki/concepts/` 对应页面追加来源引用（不重复创建已有页面）
4. 追加 `wiki/log.md` 一行（`ingest | {date} | {hash} | qa_archive`）
5. 调 `kb-ingest-compile.sh` 完成 compile 阶段
6. output_hint = none（静默，不触发任何输出 skill）

> 注: 实际 kb.py 命令由 `kb-ingest-compile.sh` 实现，此处只定义语义契约。
> qa_archive 详细流程见 [[references/ingest-guide.md]]；三铁律自查见 [[references/compound-checklist.md]]。

## 飞书 Wiki 节点速查

| 类型 | 节点 token | 触发变更类型 |
|------|-----------|------------|
| 调研报告 | `RXOsw1OwYitrVlk5R7nchjmUncn` | research |
| 决策与方案 | `GrXowfc4Ui5O2Qkcr0scGzBxnKd` | methodology / arch_upgrade |
| 工程记录 | `LPyDwarkKiOt1xkFRzIcTraFn3d` | bug_fix / new_skill |
| 技能提炼 | `Y7u1wOGD7ih1CtkUNlUc6Ihvnyh` | methodology |

Wiki space: `<YOUR_FEISHU_WIKI_SPACE_ID>`

## 项目注册表（继承自 tiers.md，保留不变）

| 项目 ID | DOC_GUIDE 路径 | 说明 |
|---------|---------------|------|
| `claude` | `<KB_VAULT_ROOT>/DOC_GUIDE.md` | Claude Code 系统 |
| `openclaw` | `<ICLOUD_DIR>/com~apple~CloudDocs/AI/clawdbot-setup/DOC_GUIDE.md` | OpenClaw Bot + Cron |
| `opencode` | `<ICLOUD_DIR>/com~apple~CloudDocs/AI/Opencode/DOC_GUIDE.md` | OpenCode CLI + OpenWork |

## iCloud 备份映射（继承自 tiers.md）

> 改了运行时配置 → 用 `rm -f 目标 && cp 源 目标`（禁用 rsync，Mac Mini 2026-04-14 踩坑）

| 运行时文件 | 备份位置 |
|-----------|---------|
| `~/.claude/settings.json` | `iCloud/AI/Claude/Claude Skills/settings.json` |
| `~/.claude/skills/shelf/doc-sync/` | `iCloud/AI/Claude/Claude Skills/doc-sync/` |
| `~/.claude/workflows/*.md` | `iCloud/AI/Claude/Workflows/*.md` |

## Tier 执行附录（路由命中后调用）

当路由表选 **"全量 Tier 1"**（即 `arch_upgrade`）时，照此附录执行：

**并行 Agent 三件套（最少 3 个 Agent 并行）**:

| 文档 | 路径 | Agent 指令 |
|------|------|-----------|
| 受影响项目 DOC_GUIDE | 见项目注册表 | Read → 合适位置加变更 → 更新版本号 → 追加时间线条目 |
| SELFCHANGELOG | `iCloud/AI/OPENCLAW_SELFCHANGELOG.md` | Read → 顶部追加 `### [日期] CTO — [版本] [描述]` |
| 04-AI系统 README | `iCloud/AI/Claude/04-AI系统/README.md` | Read → 更新系统能力/组件/版本描述 |

**Tier 2 按需**（CTO 根据变更类型判断）:

| 文档 | 触发条件 |
|------|---------|
| CLAUDE.md × 3 | 架构变更/新增系统/共享资源 |
| CTO CHANGELOG | OpenClaw 详细变更 |
| iCloud 配置备份 | 改了运行时配置文件 |
| 飞书 CTO 工作台 Wiki | 本次会话有结构化产出（决策/调研/方案/技能）[SKIP — <user> 永久律 2026-04-28, 禁主动 feishu Wiki, doc-sync 主入口仅归档 KB] |

**Tier 3 提醒**（不自动更新，输出时提醒 <user>）:

| 文档 | 场景 |
|------|------|
| 记忆库/*.md | 重大决策/踩坑教训 → 提醒追加 |
| 05-技能库/*.md | 新框架提炼 → 提醒追加 |
| ARCHITECTURE.md | 架构变更 → 提醒检查 |

## Fallback

若 routes.md 无法覆盖当前变更类型（exotic case），回退到 `references/tiers.md` 走传统 Tier 1/2/3 流程 + `doc-sync-check.sh --force`。
