#!/usr/bin/env bash
# sync-ops-execute.sh
# Step 5 of 6-step process: orchestrate SOP execution after <user> says "go"
# Usage: bash sync-ops-execute.sh <sop-md-path>
# Note: AI calls this AFTER Step 4 propose + <user> "go" confirmation

set -euo pipefail

# ── constants ─────────────────────────────────────────────────────────────────
LOG_DIR="$HOME/.claude/logs"
TRACE_LOG="$LOG_DIR/sync-ops-execute-trace.log"
mkdir -p "$LOG_DIR"
TIMESTAMP="$(date '+%Y-%m-%d %H:%M:%S')"

# ── args ──────────────────────────────────────────────────────────────────────
SOP_PATH="${1:-}"
if [[ -z "$SOP_PATH" ]]; then
  echo "[ERROR] Usage: sync-ops-execute.sh <sop-md-path>"
  echo "        Get SOP path from: sync-ops-query-pending.sh"
  exit 1
fi

if [[ ! -f "$SOP_PATH" ]]; then
  echo "[ERROR] SOP MD not found: $SOP_PATH"
  exit 1
fi

# ── Step 1: hostname detect ───────────────────────────────────────────────────
# Configure your peer identity via SECONDARY_HOST env var (e.g., in ~/.zshrc):
#   export SECONDARY_HOST="my-other-machine.local"
# If SECONDARY_HOST is set and matches current hostname, this host is "secondary".
# Otherwise, this host is "primary" (default).
HOSTNAME="$(python3 -c 'import socket; print(socket.gethostname())')"
if [[ -n "${SECONDARY_HOST:-}" ]] && echo "$HOSTNAME" | grep -qi "$SECONDARY_HOST"; then
  PEER="secondary"
  PEER_LABEL="secondary peer"
else
  PEER="primary"
  PEER_LABEL="primary peer"
fi

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  sync-ops-execute — Step 5/6                                  ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "  peer    : $PEER_LABEL ($HOSTNAME)"
echo "  SOP     : $SOP_PATH"
echo "  time    : $TIMESTAMP"
echo ""

# ── parse SOP frontmatter ─────────────────────────────────────────────────────
python3 - "$SOP_PATH" "$PEER" << 'PYEOF'
import sys, re, json

sop_path, current_peer = sys.argv[1], sys.argv[2]

try:
    content = open(sop_path).read()
    m = re.match(r'^---\n(.*?)\n---\s*\n(.*)', content, re.DOTALL)
    if not m:
        print("[WARN] frontmatter not found — proceeding with body only")
        print("BODY_ONLY=true")
        sys.exit(0)

    fm_text = m.group(1)
    body = m.group(2)

    def get_fm(key):
        mm = re.search(rf'^{key}:\s*(.+)', fm_text, re.MULTILINE)
        return mm.group(1).strip('"\'').strip() if mm else '—'

    status = get_fm('status')
    direction = get_fm('direction')
    target_peer = get_fm('target_peer')
    auto_execute = get_fm('auto_execute').lower()
    prerequisite = get_fm('prerequisite')

    print(f"  [FM] status      : {status}")
    print(f"  [FM] direction   : {direction}")
    print(f"  [FM] target_peer : {target_peer}")
    print(f"  [FM] auto_execute: {auto_execute}")
    if prerequisite and prerequisite != '—' and prerequisite != '""':
        print(f"  [FM] prerequisite: {prerequisite}  ← check this first!")
    print()

    # guard: status check
    if status == 'done':
        print("[WARN] status=done — SOP already completed. Run ack again? (skipping execution)")
        print("STATUS_DONE=true")
        sys.exit(0)

    # guard: target_peer check
    if current_peer not in target_peer and 'both' not in target_peer:
        print(f"[WARN] target_peer={target_peer} but current_peer={current_peer}")
        print("       This SOP is NOT targeted at this machine.")
        print("       Proceed only if <user> explicitly says so.")
        print("TARGET_MISMATCH=true")

    # extract body steps summary
    lines = body.strip().split('\n')
    step_lines = [l for l in lines if re.match(r'^\s*\d+\.|^\s*[-*]\s+', l)]
    print("  [BODY STEPS PREVIEW]")
    for i, sl in enumerate(step_lines[:10], 1):
        print(f"    {sl.strip()}")
    if len(step_lines) > 10:
        print(f"    ... ({len(step_lines)-10} more steps)")
    print()

except Exception as e:
    print(f"[ERROR] parse SOP: {e}")
    sys.exit(1)
PYEOF

# ── update status to in_progress ─────────────────────────────────────────────
python3 - "$SOP_PATH" << 'PYEOF'
import sys, re

path = sys.argv[1]
try:
    content = open(path).read()
    # update status: pending → in_progress
    updated = re.sub(
        r'^(status:\s*)pending(\s*)$',
        r'\1in_progress\2',
        content,
        flags=re.MULTILINE
    )
    if updated != content:
        open(path, 'w').write(updated)
        print("  [STATUS] pending → in_progress")
    else:
        print("  [STATUS] already in_progress (or not pending)")
except Exception as e:
    print(f"  [WARN] status update failed: {e}")
PYEOF

echo ""
echo "  [EXECUTE] AI 请按 SOP body 逐步执行以下内容:"
echo "  ─────────────────────────────────────────────"
echo "  (AI 读取 SOP MD 原文 body 段, 逐步执行其中的 bash/操作步骤)"
echo "  (每步完成后确认, 遇到错误立即暂停报告给 <user>)"
echo "  ─────────────────────────────────────────────"
echo ""
echo "  SOP 全文路径: $SOP_PATH"
echo "  → AI: 请 Read 上述 MD 全文, 逐步按 body 执行. 完成后跑 sync-ops-ack.sh."
echo ""

# ── log trace ─────────────────────────────────────────────────────────────────
echo "$TIMESTAMP peer=$PEER sop=$SOP_PATH ACTION=execute_start" >> "$TRACE_LOG"
echo "  [TRACE] 执行日志: $TRACE_LOG"
