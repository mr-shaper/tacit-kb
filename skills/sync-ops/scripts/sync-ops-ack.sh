#!/usr/bin/env bash
# sync-ops-ack.sh
# Step 6a of 6-step process: update SOP MD frontmatter status=done + append acked_by
# Usage: bash sync-ops-ack.sh <sop-md-path> [primary|secondary]
#        peer arg is optional; auto-detected from hostname if omitted

set -euo pipefail

# ── constants ─────────────────────────────────────────────────────────────────
LOG_DIR="$HOME/.claude/logs"
ACK_LOG="$LOG_DIR/sync-ops-ack.log"
TRACE_LOG="$LOG_DIR/sync-ops-execute-trace.log"
mkdir -p "$LOG_DIR"
TIMESTAMP="$(date '+%Y-%m-%d %H:%M:%S')"

# ── args ──────────────────────────────────────────────────────────────────────
SOP_PATH="${1:-}"
PEER_ARG="${2:-}"

if [[ -z "$SOP_PATH" ]]; then
  echo "[ERROR] Usage: sync-ops-ack.sh <sop-md-path> [mbp|mini]"
  exit 1
fi
if [[ ! -f "$SOP_PATH" ]]; then
  echo "[ERROR] SOP MD not found: $SOP_PATH"
  exit 1
fi

# ── hostname detect (if peer not supplied) ────────────────────────────────────
# Configure SECONDARY_HOST in your env (e.g. ~/.zshrc) to identify the secondary host.
if [[ -n "$PEER_ARG" ]]; then
  PEER="$PEER_ARG"
else
  HOSTNAME="$(python3 -c 'import socket; print(socket.gethostname())')"
  if [[ -n "${SECONDARY_HOST:-}" ]] && echo "$HOSTNAME" | grep -qi "$SECONDARY_HOST"; then
    PEER="secondary"
  else
    PEER="primary"
  fi
fi

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  sync-ops-ack — Step 6a/6                                    ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "  peer    : $PEER"
echo "  SOP     : $SOP_PATH"
echo "  time    : $TIMESTAMP"
echo ""

# ── update frontmatter: status=done + acked_by append ────────────────────────
python3 - "$SOP_PATH" "$PEER" "$TIMESTAMP" << 'PYEOF'
import sys, re

path, peer, ts = sys.argv[1], sys.argv[2], sys.argv[3]

try:
    content = open(path).read()
    m = re.match(r'^(---\n)(.*?)(\n---)', content, re.DOTALL)
    if not m:
        print(f"[WARN] no frontmatter found in {path}. Cannot ack.")
        sys.exit(0)

    prefix = m.group(1)
    fm_text = m.group(2)
    suffix = m.group(3)
    rest = content[m.end():]

    # ① update status → done
    old_status = re.search(r'^status:\s*(\S+)', fm_text, re.MULTILINE)
    old_status_val = old_status.group(1).strip('"\'') if old_status else 'unknown'
    fm_updated = re.sub(
        r'^(status:\s*).*$',
        f'status: done',
        fm_text,
        flags=re.MULTILINE
    )

    # ② update acked_by: append peer
    acked_match = re.search(r'^acked_by:\s*\[([^\]]*)\]', fm_updated, re.MULTILINE)
    if acked_match:
        current_acked = acked_match.group(1).strip()
        if peer in current_acked:
            new_acked = current_acked  # already acked by this peer
            print(f"  [ACK] acked_by already contains '{peer}' — no change")
        else:
            new_acked = f"{current_acked}, {peer}".lstrip(', ') if current_acked else peer
        fm_updated = re.sub(
            r'^(acked_by:\s*)\[([^\]]*)\]',
            f'acked_by: [{new_acked}]',
            fm_updated,
            flags=re.MULTILINE
        )
    else:
        # add acked_by field before end of frontmatter
        fm_updated = fm_updated.rstrip() + f'\nacked_by: [{peer}]'

    new_content = prefix + fm_updated + suffix + rest
    open(path, 'w').write(new_content)

    print(f"  [OK] status: {old_status_val} → done")
    print(f"  [OK] acked_by: [{peer}] appended")
    print(f"  [OK] SOP file updated: {path}")

except Exception as e:
    print(f"  [ERROR] ack update failed: {e}")
    sys.exit(1)
PYEOF

# ── write ack-log entry ───────────────────────────────────────────────────────
SOP_BASENAME="$(basename "$SOP_PATH")"
echo "$TIMESTAMP  PEER=$PEER  STATUS=done  SOP=$SOP_BASENAME  PATH=$SOP_PATH" >> "$ACK_LOG"
echo "$TIMESTAMP peer=$PEER sop=$SOP_PATH ACTION=ack_done" >> "$TRACE_LOG"

echo ""
echo "  [LOG]   ack 记录 → $ACK_LOG"
echo "  [TRACE] 执行日志 → $TRACE_LOG"
echo ""
echo "  [NEXT] Step 6b (optional): 如发现对方需知信息 → 跑 sync-ops-feedback.sh"
echo "         bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-feedback.sh --help"
