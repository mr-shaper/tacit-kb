# sync-ops routes.md — SOP 类型 → 执行 routine 路由表

> Version: v1.0 | 2026-05-05
> SSOT: 本文件. sync-ops SKILL Step 5 执行前必参照此路由表.

## 路由表

| SOP 类型 slug | 代表文件 | 执行 routine | auto_execute | 备注 |
|---|---|---|---|---|
| `5-step-import` | `5-step-mini-sync-sop.md` | **import-routine** | false | 5 步 ssh config import. <user> 必确认 "go" |
| `schema-upgrade` | `claude-mem-schema-upgrade.md` | **schema-routine** | false | WAL+LSN 升级, 有数据风险 |
| `launch-agent` | `launch-agent-bootstrap.md` | **launchagent-routine** | false | plist install + launchctl load |
| `hook-deploy` | `L44-hook-deploy.md` | **hook-routine** | false | hook chmod+x + install verify |
| `manifest-sync` | `manifest-21-categories.md` | **manifest-routine** | false | 21 类全清单 diff + sync |
| `mini-pull-from-mbp` | `mini-pull-from-mbp-staging-sop.md` | **import-routine** | false | mini 端 5 步 pull. 跑在 mini peer |
| `mini-feedback` | `mini-feedback-to-mbp.md` | **feedback-routine** | false | mini → MBP 反馈 |
| `mini-self-check` | `mini-self-check-routine.md` | **selfcheck-routine** | true | 健康检查, 风险低 |
| `claude-mem-mini-import` | `claude-mem-mini-schema-import.md` | **schema-routine** | false | mini 端 schema import |
| `mini-cron-env` | `mini-cron-environment.md` | **cron-routine** | false | cron 4 task 维护 |
| `kb-weekly-sync` | (weekly plist) | **kb-weekly-routine** | true | weekly KB sync cron |
| `generic-sop` | any `.md` | **step-by-step** | false | fallback: 逐步执行 body steps |

---

## Routine 详解

### import-routine (5-step-import / mini-pull-from-mbp)

```
Step 1: MBP config-export.sh → staging/$HOSTNAME_PRIMARY/ push
Step 2: ssh $HOSTNAME_SECONDARY (如 ZeroTier: ssh <SECONDARY_HOST_IP>)
Step 3: mini: bash ~/.claude/scripts/config-import.sh
Step 4: verify — python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status
Step 5: ack → sync-ops-ack.sh <sop-path>
```

**触发词**: sync-ops / mini import / mbp push staging / 双机同步执行

---

### schema-routine (schema-upgrade / claude-mem-mini-import)

```
Step 1: 备份 current DB — cp ~/.claude-mem/claude-mem.db ~/.claude-mem/claude-mem.db.bak-$(date +%Y%m%d)
Step 2: 确认 claude-mem worker 停止 — pkill -f claude-mem-worker (if running)
Step 3: 执行 schema migration (按 SOP body 具体命令)
Step 4: 重启 worker + verify health
Step 5: ack → sync-ops-ack.sh
```

**风险提示**: DB 改动不可逆. auto_execute=false 必须.

---

### launchagent-routine (launch-agent-bootstrap)

```
Step 1: cp plist → ~/Library/LaunchAgents/com.<user>.<name>.plist
Step 2: launchctl load ~/Library/LaunchAgents/com.<user>.<name>.plist
Step 3: launchctl list | grep <user>.<name>  (verify loaded)
Step 4: check PID 不为 0 (非 error state)
Step 5: ack → sync-ops-ack.sh
```

---

### hook-routine (hook-deploy / L44)

```
Step 1: cp hook → ~/.claude/hooks/<hook-name>.sh (or target path)
Step 2: chmod +x ~/.claude/hooks/<hook-name>.sh
Step 3: 确认 settings.json hooks 字段含本 hook
Step 4: restart Claude session (hook 才生效)
Step 5: verify hook-trace.log 有新 entry
Step 6: ack → sync-ops-ack.sh
```

---

### manifest-routine (manifest-21-categories)

```
Step 1: Read manifest-21-categories.md 全文 (21 类清单)
Step 2: diff 本机 ~/.claude/ 子目录 vs 清单 (手动 ls 比对)
Step 3: 缺失文件/目录 按 sync 属性补齐
Step 4: OUT scope 文件不动 (严守)
Step 5: ack → sync-ops-ack.sh
```

---

### feedback-routine (mini-feedback / generic)

```
Step 1: AI 生成 feedback SOP MD (含 frontmatter + body steps)
Step 2: sync-ops-feedback.sh --title "..." --direction <dir>
Step 3: staging push (config-export.sh)
Step 4: 对方 pull 后 query-pending 可见
```

---

### selfcheck-routine (mini-self-check / system-audit)

```
Step 1: bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-self-check.sh
Step 2: bash ~/.claude/scripts/session-context.sh (config freshness)
Step 3: python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status
Step 4: report 结果给 <user>
(auto_execute=true — 风险低, 只读操作)
```

---

### step-by-step (fallback / generic-sop)

```
Step 1: AI Read SOP MD 全文
Step 2: 逐步执行 body 中每个 numbered step
Step 3: 每步完成后确认状态
Step 4: 遇到错误立即暂停 → 报告 <user> → 等待指令
Step 5: ack → sync-ops-ack.sh
```

---

## 路由选择逻辑

1. 看 SOP MD 文件名是否命中 slug pattern (精确 match 优先)
2. 看 frontmatter `type` 字段是否含 routine hint
3. 看 frontmatter `auto_execute` 决定是否跳 Step 4 confirm
4. 无精确 match → fallback: `step-by-step` routine

## 禁止行为

- AI 不得在 <user> 未说 "go" 前执行 import-routine / schema-routine (auto_execute=false)
- AI 不得跳过 sync-ops-ack.sh (每次执行必 ack)
- AI 不得修改 OUT scope 文件 (OpenClaw / CaibaoWork / Qoder / ~/.openclaw/)
