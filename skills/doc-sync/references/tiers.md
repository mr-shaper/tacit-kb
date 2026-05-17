# Doc-Sync 文档分层详情

> **v3 SSOT 迁移 (rev J D7, 2026-04-24)**: 路由决策 SSOT 已迁至 [[routes.md]] v3. 本文件**降级为 fallback** — routes.md 未命中（exotic case）或需 tier_1/2/3 语义分层细节时回退. v3 新增语义（`ingest+compile` / `output_hint` / `qa_archive`）统一见 routes.md.

## 项目注册表

| 项目 ID | DOC_GUIDE 路径 | 说明 |
|---------|---------------|------|
| `claude` | `<KB_VAULT_ROOT>/DOC_GUIDE.md` | Claude Code 系统 |
| `openclaw` | `<ICLOUD_DIR>/com~apple~CloudDocs/AI/clawdbot-setup/DOC_GUIDE.md` | OpenClaw Bot + Cron |
| `opencode` | `<ICLOUD_DIR>/com~apple~CloudDocs/AI/Opencode/DOC_GUIDE.md` | OpenCode CLI + OpenWork |

## Grep 扫描范围

Step 1 grep 必须覆盖以下目录：

| 目录 | 说明 |
|------|------|
| `iCloud/AI/Claude/01-内容生产/` | 内容生产文档 |
| `<your-project-path>/` | KA 项目文档 |
| `iCloud/AI/Claude/03-FINANCE/` | 金融文档 |
| `iCloud/AI/Claude/04-AI系统/` | AI 系统架构 + README |
| `iCloud/AI/Claude/05-技能库/` | 技能库 |
| `iCloud/AI/Claude/06-调研报告/` | 调研报告（原 02-调研报告） |
| `iCloud/AI/Claude/记忆库/` | 决策日志 + 教训复盘 |
| `iCloud/AI/Claude/个人定位.md` | 身份定位 |
| `iCloud/AI/Claude/Claude Skills/` | 部署说明 + 配置备份 |
| `iCloud/AI/Claude/DOC_GUIDE.md` | 总纲 |
| `iCloud/AI/Claude/CLAUDE.md` | 全局指令 |
| `~/.claude/CLAUDE.md` + `~/CLAUDE.md` | 运行时指令 |
| `~/.claude/skills/shelf/` | 活跃 Skills 交叉引用 |
| `~/.claude/workflows/` | CTO 工作模式文档 |

## Tier 1 — 必做（每次工程变更，并行 Agent teams）

| 文档 | 路径 | Agent 指令 |
|------|------|-----------|
| 受影响项目 DOC_GUIDE | 见项目注册表 | Read → 合适位置加变更 → 更新版本号 → 追加时间线条目 |
| SELFCHANGELOG | `iCloud/AI/OPENCLAW_SELFCHANGELOG.md` | Read → 顶部追加 `### [日期] CTO — [版本] [描述]` |
| 04-AI系统 README | `iCloud/AI/Claude/04-AI系统/README.md` | Read → 更新系统能力/组件/版本描述 |

**最少 3 个 Agent 并行**：受影响 DOC_GUIDE(s) + SELFCHANGELOG + README。

## Tier 2 — 按需（CTO 根据变更类型判断）

| 文档 | 触发条件 | 路径 |
|------|---------|------|
| OpenCode DOC_GUIDE | 改了 OpenCode 相关 | 见注册表 |
| CLAUDE.md × 3 | 架构变更/新增系统/共享资源 | iCloud master + `~/.claude/` + `~/` |
| CTO CHANGELOG | OpenClaw 详细变更 | `iCloud/AI/clawdbot-setup/Openclaw超级升级/CHANGELOG.md` |
| iCloud 配置备份 | 改了运行时配置文件 | 见 iCloud 备份映射 |
| 飞书项目信息表 | 版本/状态变更 | CTO 直接创建 Wiki 子节点。父节点: `G9h2wbotMiOrV9km52VcYgrxn1d` (space: `<YOUR_FEISHU_WIKI_SPACE_ID>`)。3级=日期节点，4级=内容节点。命令: `feishu-doc.py full "标题" <YOUR_FEISHU_WIKI_SPACE_ID> --parent <父node_token> "内容"` |
| CTO 工作台 Wiki 归档 | 本次会话有结构化产出（决策/调研/方案/技能） | 按 CLAUDE.md「Wiki 归档规则」执行：组装 Markdown → `feishu-doc.py --app clawd full` → 统一索引回填 `tblppefWvLZQAccK`。父节点: `GUQQw0KYDiyXJfkGVM8cvGotn9e`，子节点按类型路由 |

## Tier 3 — 提醒（不自动更新，输出时提醒 <user>）

| 文档 | 场景 |
|------|------|
| 记忆库/*.md | 重大决策/踩坑教训 → 提醒追加 |
| 05-技能库/*.md | 新框架提炼 → 提醒追加 |
| ARCHITECTURE.md | 架构变更 → 提醒检查 |

## Agent 指令模板

**DOC_GUIDE Agent**:
```
更新 [项目] DOC_GUIDE: [路径]
1. Read 文件
2. 在合适位置添加变更内容
3. 更新版本号（header 行）
4. 在版本时间线追加条目: | [日期] | [版本] | [描述] |
5. 保持现有格式风格，只增不删
```

**SELFCHANGELOG Agent**:
```
更新 SELFCHANGELOG: [路径]
1. Read 文件
2. 在变更记录顶部追加：
   ### [日期] CTO — [版本] [描述]
   → 变更详情（1-3 行）
```

**README Agent**:
```
更新 04-AI系统 README: [路径]
1. Read 文件
2. 更新受影响的系统能力/组件/版本描述
3. 保持现有格式
```

## iCloud 备份映射

改了运行时配置 → 自动 cp 到 iCloud 备份位置。
**注意**: 用 `rm -f 目标 && cp 源 目标`，不用 rsync。

| 运行时文件 | 备份位置 |
|-----------|---------|
| `~/.openclaw/openclaw.json` | `iCloud/AI/Claude/Skills_MCP_BK/openclaw.json` |
| `~/.openclaw/workspace/*.md` | `iCloud/AI/Claude/Skills_MCP_BK/*.md` |
| `~/.openclaw/cron/jobs.json` | `iCloud/AI/Claude/Skills_MCP_BK/cron/jobs.json` |
| `~/.claude/settings.json` | `iCloud/AI/Claude/Claude Skills/settings.json` |
| `~/.claude/skills/shelf/doc-sync/` | `iCloud/AI/Claude/Claude Skills/doc-sync/` |
| `~/.claude/skills/shelf/content-creator/` | `iCloud/AI/Claude/Claude Skills/content-creator/` |
| `~/.claude/workflows/*.md` | `iCloud/AI/Claude/Workflows/*.md` |

## 扩展新项目

1. 在项目注册表加一行
2. 在项目目录创建 DOC_GUIDE.md
3. 完成 — CTO 自动识别并纳入同步范围
