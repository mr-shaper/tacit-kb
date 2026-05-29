#!/usr/bin/env bash
# sync-ops-query-pending.sh
# Step 2 of 6-step process: hostname detect + query pending SOP from sync-ops/ sub-domain
# Output: top 5 pending SOP 列表 (含 frontmatter 摘要)
# Usage: bash sync-ops-query-pending.sh [--top N] [--direction <mbp-to-mini|mini-to-mbp|bidir>]

set -euo pipefail

# ── constants ────────────────────────────────────────────────────────────────
ICLOUD_BASE="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
KB_MBP="$ICLOUD_BASE/knowledge-base"
KB_MINI="$ICLOUD_BASE/knowledge-base-secondary"
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$HOME/.claude/logs"
mkdir -p "$LOG_DIR"

# ── args ─────────────────────────────────────────────────────────────────────
TOP_N=5
FILTER_DIRECTION=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --top) TOP_N="$2"; shift 2;;
    --direction) FILTER_DIRECTION="$2"; shift 2;;
    *) shift;;
  esac
done

# ── Step 1: hostname detect ──────────────────────────────────────────────────
# Configure SECONDARY_HOST in your env (e.g. ~/.zshrc) to identify the secondary host:
#   export SECONDARY_HOST="my-other-machine.local"
# The secondary host uses "knowledge-base-secondary"; the primary uses "knowledge-base".
HOSTNAME="$(python3 -c 'import socket; print(socket.gethostname())')"
if [[ -n "${SECONDARY_HOST:-}" ]] && echo "$HOSTNAME" | grep -qi "$SECONDARY_HOST"; then
  PEER="secondary"
  KB_DIR="$KB_MINI"
  PEER_LABEL="secondary peer ($HOSTNAME)"
  WORKFLOW="sync-ops-secondary.md"
else
  PEER="primary"
  KB_DIR="$KB_MBP"
  PEER_LABEL="primary peer ($HOSTNAME)"
  WORKFLOW="sync-ops-primary.md"
fi

# ── 双 vault scan: 各 peer 写自己 vault outbox, query 跨 vault 看双方 inbox+outbox ─
# 真设计 (<user> 钦定): sync-ops 各挂各 KB, query 时跨 vault scan iCloud 完整路径
# - MBP peer: scan 自己 KB_MBP/sync-ops + 对方 KB_MINI/sync-ops (mini 给 MBP 的)
# - mini peer: scan 自己 KB_MINI/sync-ops + 对方 KB_MBP/sync-ops (MBP 给 mini 的)
SYNC_OPS_DIR_SELF="$KB_DIR/raw/ai-systems/sync-ops"
if [[ "$PEER" == "secondary" ]]; then
  SYNC_OPS_DIR_OTHER="$KB_MBP/raw/ai-systems/sync-ops"
  OTHER_PEER_LABEL="primary peer"
else
  SYNC_OPS_DIR_OTHER="$KB_MINI/raw/ai-systems/sync-ops"
  OTHER_PEER_LABEL="secondary peer (${SECONDARY_HOST:-not configured})"
fi

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  sync-ops-query-pending — Step 2/6 (双 vault scan)           ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "  本机 peer  : $PEER_LABEL"
echo "  对方 peer  : $OTHER_PEER_LABEL"
echo "  hostname   : $HOSTNAME"
echo "  KB self    : $KB_DIR"
echo "  KB other   : $(dirname "$SYNC_OPS_DIR_OTHER" | xargs dirname | xargs dirname)"
echo "  workflow   : ~/.claude/workflows/$WORKFLOW"
echo ""

# ── check sync-ops dirs ───────────────────────────────────────────────────────
SCAN_DIRS=()
[[ -d "$SYNC_OPS_DIR_SELF" ]] && SCAN_DIRS+=("$SYNC_OPS_DIR_SELF") || echo "  [WARN] self sync-ops 不存在: $SYNC_OPS_DIR_SELF (跳过)"
[[ -d "$SYNC_OPS_DIR_OTHER" ]] && SCAN_DIRS+=("$SYNC_OPS_DIR_OTHER") || echo "  [WARN] other sync-ops 不存在: $SYNC_OPS_DIR_OTHER (跳过)"

if [[ ${#SCAN_DIRS[@]} -eq 0 ]]; then
  echo "  [WARN] 双 vault sync-ops 都不存在, 优雅退出 (exit 0)"
  echo "  [TIP]  跑 sync-ops-self-check.sh 查 health 状态"
  exit 0
fi

# ── scan pending SOP MDs (双 vault) ───────────────────────────────────────────
for d in "${SCAN_DIRS[@]}"; do
  echo "  [SCAN] $d"
done
echo ""

PENDING_FILES=()
DONE_COUNT=0
IN_PROGRESS_COUNT=0

while IFS= read -r -d '' md_file; do
  # skip _README.md and _schema.md (index/meta files)
  basename_file="$(basename "$md_file")"
  if [[ "$basename_file" == _* ]]; then
    continue
  fi

  # extract frontmatter status
  STATUS=$(python3 - "$md_file" << 'PYEOF'
import sys, re
path = sys.argv[1]
try:
    content = open(path).read()
    # extract YAML frontmatter between --- delimiters
    m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
    if m:
        fm = m.group(1)
        sm = re.search(r'^status:\s*(\S+)', fm, re.MULTILINE)
        print(sm.group(1).strip(chr(34) + chr(39)) if sm else 'unknown')
    else:
        print('no-frontmatter')
except Exception as e:
    print('error')
PYEOF
)

  case "$STATUS" in
    pending|in_progress)
      # optional direction filter
      if [[ -n "$FILTER_DIRECTION" ]]; then
        DIR_VAL=$(python3 - "$md_file" << 'PYEOF'
import sys, re
path = sys.argv[1]
try:
    content = open(path).read()
    m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
    if m:
        dm = re.search(r'^direction:\s*(\S+)', m.group(1), re.MULTILINE)
        print(dm.group(1).strip(chr(34) + chr(39)) if dm else '')
    else:
        print('')
except:
    print('')
PYEOF
)
        if [[ "$DIR_VAL" != "$FILTER_DIRECTION" ]]; then
          continue
        fi
      fi
      PENDING_FILES+=("$md_file")
      [[ "$STATUS" == "in_progress" ]] && ((IN_PROGRESS_COUNT++)) || true
      ;;
    done) ((DONE_COUNT++)) || true;;
  esac
done < <(find "${SCAN_DIRS[@]}" -name "*.md" -print0 | sort -z)

PENDING_COUNT=${#PENDING_FILES[@]}
TOTAL_COUNT=$((PENDING_COUNT + DONE_COUNT))

echo "  [SUMMARY] pending/in_progress=$PENDING_COUNT  done=$DONE_COUNT  total=$TOTAL_COUNT"
echo ""

if [[ $PENDING_COUNT -eq 0 ]]; then
  echo "  [OK] 本机 pending SOP = 0. 无待执行项."
  echo ""
  exit 0
fi

# ── print top N pending SOPs ──────────────────────────────────────────────────
SHOWN=0
for md_file in "${PENDING_FILES[@]}"; do
  if [[ $SHOWN -ge $TOP_N ]]; then
    echo "  ... 还有 $((PENDING_COUNT - SHOWN)) 个 (--top N 可调)"
    break
  fi
  ((SHOWN++)) || true

  # extract key frontmatter fields
  python3 - "$md_file" "$SHOWN" << 'PYEOF'
import sys, re
path, idx = sys.argv[1], sys.argv[2]
try:
    content = open(path).read()
    m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
    fm = m.group(1) if m else ''
    def get(key):
        mm = re.search(rf'^{key}:\s*(.+)', fm, re.MULTILINE)
        return mm.group(1).strip(chr(34) + chr(39)).strip() if mm else '—'
    print(f"  [{idx}] {path.split('/')[-1]}")
    print(f"       status     : {get('status')}")
    print(f"       direction  : {get('direction')}")
    print(f"       author_peer: {get('author_peer')}")
    print(f"       target_peer: {get('target_peer')}")
    print(f"       created    : {get('created')}")
    print(f"       path       : {path}")
    print()
except Exception as e:
    print(f"  [{idx}] {path} — parse error: {e}")
PYEOF
done

echo "  [NEXT] Step 3: Read SOP MD 原文 → Step 4: AI propose → <user> 说「go」 → Step 5 执行"
echo "         bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-execute.sh <sop-md-path>"
echo ""

# ── log trace ─────────────────────────────────────────────────────────────────
LOG_FILE="$LOG_DIR/sync-ops-query-trace.log"
echo "$(date '+%Y-%m-%d %H:%M:%S') peer=$PEER pending=$PENDING_COUNT done=$DONE_COUNT" >> "$LOG_FILE"
