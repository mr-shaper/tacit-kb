# sync-ops verify-checklist.md — 双机 ack 后 verify 清单

> Version: v1.0 | 2026-05-05
> 使用时机: SOP 执行完 sync-ops-ack.sh 后, 双机 acked_by=[mbp, mini] 达成时跑本清单

---

## 通用 verify (每次 ack 后跑)

### V1. SOP frontmatter status=done + acked_by 完整

```bash
python3 - <sop-md-path> << 'PYEOF'
import re, sys
content = open(sys.argv[1]).read()
m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
if m:
    fm = m.group(1)
    status = re.search(r'^status:\s*(\S+)', fm, re.MULTILINE)
    acked = re.search(r'^acked_by:\s*\[([^\]]*)\]', fm, re.MULTILINE)
    print(f"status  : {status.group(1) if status else 'NOT FOUND'}")
    print(f"acked_by: {acked.group(1) if acked else 'NOT FOUND'}")
PYEOF
```

期望: `status: done`, `acked_by: [mbp, mini]` (或按 target_peer 对应)

---

### V2. ack log 有新 entry

```bash
tail -5 ~/.claude/logs/sync-ops-ack.log
```

期望: 见最近 ack 条目，含 PEER + STATUS=done + SOP 路径

---

### V3. execute trace log 有执行记录

```bash
tail -10 ~/.claude/logs/sync-ops-execute-trace.log
```

期望: 含 `ACTION=execute_start` + `ACTION=ack_done` 两条 entry

---

## 按 SOP 类型的专项 verify

### V-import: 5-step-import / mini-pull-from-mbp 后

```bash
# 1. mini KB dir 存在 (<user> ssh mini 跑)
# ssh $HOSTNAME_SECONDARY 'ls ~/.claude/ | head -20'

# 2. mini hostname-aware KB_DIR 正确
# ssh $HOSTNAME_SECONDARY 'python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status'
# 期望: 看到 knowledge-base-secondary/ (不是 knowledge-base/)

# 3. config-import 后 settings.json 不被覆盖错 (L35 双机内容不同是设计)
# ssh $HOSTNAME_SECONDARY 'wc -c ~/.claude/settings.json'
# 期望: ~8096B (mini 轻版), 不是 30058B (MBP 重版)

# 4. skills/ 业务区分正确 (mini 不含 MBP-only 11 个)
# ssh $HOSTNAME_SECONDARY 'ls ~/.claude/skills/shelf/ | wc -l'
# 不应出现: KA 相关 / 钉钉 / WuKong 类 skill
```

---

### V-schema: claude-mem-schema-upgrade 后

```bash
# 1. DB 文件存在 + size 合理
ls -lh ~/.claude-mem/claude-mem.db
# 期望: MBP ~776MB / mini ~1.5GB (双机 size 大差是设计, 不用 md5 verify)

# 2. WAL+LSN 字段存在 (schema migration 成功标志)
python3 -c "
import sqlite3
conn = sqlite3.connect('$HOME/.claude-mem/claude-mem.db')
cols = [row[1] for row in conn.execute('PRAGMA table_info(memories)')]
print('WAL/LSN cols:', [c for c in cols if 'lsn' in c.lower() or 'wal' in c.lower()])
conn.close()
"

# 3. claude-mem worker healthy
curl -s http://127.0.0.1:37777/health | python3 -m json.tool
```

---

### V-hook: hook-deploy / L44 后

```bash
# 1. hook 文件存在 + executable
ls -la ~/.claude/hooks/<hook-name>.sh
# 期望: -rwxr-xr-x

# 2. settings.json hooks 段含本 hook
python3 -c "
import json
s = json.load(open('$HOME/.claude/settings.json'))
hooks = s.get('hooks', {})
for event, hlist in hooks.items():
    for h in hlist:
        if isinstance(h, dict) and '<hook-name>' in h.get('command', ''):
            print(f'FOUND in {event}: {h}')
"

# 3. hook-trace.log 有新 entry (需 restart session)
tail -5 ~/.claude/logs/hook-trace.log 2>/dev/null || echo "log not yet created"
```

---

### V-launch-agent: plist install 后

```bash
# 1. plist 文件存在
ls ~/Library/LaunchAgents/com.<user>.<name>.plist

# 2. launchctl loaded
launchctl list | grep "<user>.<name>"
# 期望: 含 PID + 0 (exit code, 0=running/exited ok)

# 3. cron task 未 error (secondary host only)
# ssh $HOSTNAME_SECONDARY 'launchctl list | grep <user>'
```

---

### V-sync-ops-skill: SKILL package install 后 (本 Task G verify)

```bash
# 1. 文件结构完整
ls ~/.claude/skills/shelf/sync-ops/
# 期望: SKILL.md  references/  scripts/

ls ~/.claude/skills/shelf/sync-ops/scripts/*.sh | wc -l
# 期望: 5

ls ~/.claude/skills/shelf/sync-ops/references/*.md | wc -l
# 期望: 3

# 2. scripts 全部 +x
for s in ~/.claude/skills/shelf/sync-ops/scripts/*.sh; do
  [[ -x "$s" ]] && echo "OK $s" || echo "FAIL $s not executable"
done

# 3. self-check 健康 (sync-ops KB 子分区即使不存在也优雅退出)
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-self-check.sh

# 4. SKILL.md frontmatter 含触发词
grep -A 5 '^description:' ~/.claude/skills/shelf/sync-ops/SKILL.md | grep -i "sync-ops"
# 期望: 命中

# 5. query-pending graceful exit when subdir missing
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-query-pending.sh
# 期望: WARN + 优雅退出 exit 0 (KB subdir 待 P8-G ship)
```

---

## 双机完整 ack 完成条件

| 条件 | verify 命令 | 期望 |
|---|---|---|
| SOP status=done | grep "status:" in SOP MD | `status: done` |
| acked_by=[mbp, mini] | grep "acked_by:" | `[mbp, mini]` 或 target 对应 |
| ack-log 双条 entry | tail sync-ops-ack.log | 含 PEER=mbp + PEER=mini |
| 双机 query-pending=0 | sync-ops-query-pending.sh 双端 | pending=0 (本 SOP) |
| 业务验证 (按 SOP 类型) | 上方 V-xxx 专项 | 通过 |

双机 acked_by 全齐 = 本次 sync 操作闭环完成.
