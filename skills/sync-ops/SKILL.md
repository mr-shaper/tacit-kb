---
name: sync-ops
description: '双机同步操作唯一入口 SKILL. 触发词: sync-ops / 双机同步执行 / 跑 SOP / sync-ops query /
  mini import / mbp push staging / 双机同步 / 执行同步 / 同步操作. hostname-aware 自动识别本机 peer
  视角 (MBP vs mini), 通过 6-step process 锁死执行通道 防 AI 自由发挥. 类比 doc-sync 锁 KB ingest 通道.

  '
---

# sync-ops SKILL — 双机同步操作唯一入口

## Core Principle

**锁死执行通道**: AI 不直接执行 sync SOP 步骤, 必须经过本 SKILL 6-step process.
类比: doc-sync 防裸 kb.py → sync-ops 防 AI 自由发挥执行 SOP.

**hostname-aware**: 本 SKILL 所有脚本自动识别本机 peer 视角:
- `$HOSTNAME_PRIMARY` → MBP peer, KB=`knowledge-base/`, workflow=`sync-ops-mbp.md`
- `$HOSTNAME_SECONDARY` → mini peer, KB=`knowledge-base-secondary/`, workflow=`sync-ops-mini.md`

## 6-Step Process

| Step | 动作 | 工具 |
|------|------|------|
| 1 | hostname detect 本机 peer 视角 | `socket.gethostname()` (内置, scripts 里调用) |
| 2 | query pending SOP from sync-ops/ | `scripts/sync-ops-query-pending.sh` |
| 3 | Read SOP MD (frontmatter + body steps) | Read tool (AI 读 SOP MD 原文) |
| 4 | propose <user> 1 句 "go" 决策 | inline AI dialog (展示 SOP 摘要 + "请说 go 执行") |
| 5 | <user> "go" 后 orchestrate 执行 SOP body | `scripts/sync-ops-execute.sh` |
| 6 | 干完 ack + (optional) 写反馈 SOP | `scripts/sync-ops-ack.sh` + `scripts/sync-ops-feedback.sh` |

## 使用方式

### 场景 A — 查询本机 pending SOP (最常用)

```bash
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-query-pending.sh
```

输出: 本机 peer 视角 pending SOP 列表 (top 5), 含 frontmatter 摘要.

### 场景 B — 执行指定 SOP

```bash
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-execute.sh <sop-md-path>
```

SOP MD 路径从 query-pending.sh 输出获取, 或直接指定.

### 场景 C — ack 完成 SOP

```bash
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-ack.sh <sop-md-path>
```

更新 frontmatter status=done + acked_by.

**ack peer 参数语义** (s47 round 7 P9 钦定, 修法 mini round 7 honest catch #3):

`peer` 参数 (位置 2, 可选) **= 当前跑 ack 命令的 peer** (= hostname auto-detect).
- mini 端跑 ack → `acked_by: [mini]` (mini 自己 ack)
- mbp 端跑 ack → `acked_by: [mbp]` (mbp 自己 ack)
- **默认 hostname auto-detect 即对**, 不需显式传 peer 参数 (除非测试 / 跨 host 模拟)
- ❌ 反例 (round 6 cross-peer prompt 写错): mini 端跑 `bash ack.sh "$SOP" mbp` 会写 `acked_by: [mbp]`, 但语义错位 (mini 是真 ack 方, 不是 mbp ack 自己的 SOP)
- ✅ 正确: mini 端跑 `bash ack.sh "$SOP"` (无 peer arg), 自动写 `acked_by: [mini]`

### 场景 D — 写新反馈 SOP 给对方

```bash
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-feedback.sh \
  --title "SOP 标题" \
  --direction mbp-to-mini \
  --body-file /tmp/sop-body.md
```

### 场景 E — 子分区健康 self-check

```bash
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-self-check.sh
```

验证 sync-ops/ 子分区 frontmatter 字段完整 + status 状态机合法.

## AI 行为守则 (每次调用必遵守)

1. **必经 Step 1-6**: 任何 sync 操作不跳过 query → Read → propose → "go" 闭环
2. **Step 4 必等待**: AI propose 后**必须停下等 <user> 说 "go"**, 不自动跳 Step 5
3. **Step 3 必 Read**: AI 必须完整 Read SOP MD (不只看 frontmatter), 理解 body steps 后再 propose
4. **ack 是义务**: Step 5 执行完必跑 Step 6 ack, 不漏 ack
5. **feedback 是可选**: Step 6 feedback 仅当本次执行发现对方需要知道的信息时才写
6. **🔴 MBP peer 任何 ~/.claude/ 写操作后必跑 config-export 推 staging** (v2 修系统性 bug): 不论是否 outbox SOP, 任何 Edit/Write to `~/.claude/{workflows,skills,scripts,plugins,CLAUDE.md}` 完成后, **MBP peer 必跑 `bash ~/.claude/scripts/config-export.sh`** push staging. 否则 mini 拉不到 = staging gap = 跨机一致性 silent dead. 真路径 = `~/.claude/scripts/config-export.sh` (**不是** `~/Library/Mobile.../config-sync/scripts/` v1 错路径). mini peer 不需要这步 (mini ssh import 拉 MBP staging, mini 写自己 KB 走 iCloud auto sync)

### Step 5.5 — R11 watcher hook (自动激活, sprint 8a 物理化)

R11 律 watcher plugin (`r11-watcher-plugin`) PreToolUse Write|Edit|MultiEdit 已激活, 任何 `~/.claude/plugins/` 改动会 stderr 提示 config-export.sh.

```bash
# verify R11 watcher 激活状态
grep -c "r11-plugin-change-detect-hook" ~/.claude/settings.json  # ≥1
```

watcher = 提示层, 协同 P8-Walk (config-export.sh os.walk 递归长远修法) 形成 R11 律双层 defense.

## References

- [[references/routes.md]] — SOP 类型 → 执行 routine 路由表
- [[references/frontmatter-schema.md]] — sync-ops 专属 frontmatter 字段定义
- [[references/verify-checklist.md]] — 双机 ack 后 verify 清单

## 相关 Skills

- [[doc-sync]] — KB ingest 唯一入口 (本 SKILL 类比对象)
- [[system-audit]] — 系统健康验证

## Related Workflows

- `~/.claude/workflows/sync-ops-mbp.md` — MBP peer 视角完整 4 步 push/pull/query/ack
- `~/.claude/workflows/sync-ops-mini.md` — mini peer 视角完整 4 步

## Frontmatter Schema (速查)

```yaml
---
type: sync-ops-sop
domain: ai-systems
sub_domain: sync-ops
author_peer: mbp              # mbp / mini
target_peer: [mini]           # [mbp] / [mini] / [both]
direction: mbp-to-mini        # mbp-to-mini / mini-to-mbp / bidir
status: pending               # pending / in_progress / done
auto_execute: false           # true = 1 句"go"可跑, false = 必人工确认
prerequisite: ""              # optional 前置 SOP slug
acked_by: []                  # 干完 append [mbp] / [mini] / [both]
created: YYYY-MM-DD
---
```
