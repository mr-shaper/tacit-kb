#!/usr/bin/env bash
# sync-ops-feedback.sh
# Step 6b of 6-step process: write new SOP MD into this peer's sync-ops/ inbox
# After staging push, target peer pulls and sees it in their query-pending output
# Usage: bash sync-ops-feedback.sh --title "..." --direction <mbp-to-mini|mini-to-mbp|bidir> \
#                                   [--body-file /tmp/body.md] [--target-peer <mbp|mini|both>]
#                                   [--auto-execute <true|false>] [--prerequisite <slug>]

set -euo pipefail

# ── constants ─────────────────────────────────────────────────────────────────
ICLOUD_BASE="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
KB_MBP="$ICLOUD_BASE/knowledge-base"
KB_MINI="$ICLOUD_BASE/knowledge-base-secondary"
LOG_DIR="$HOME/.claude/logs"
mkdir -p "$LOG_DIR"
TIMESTAMP_HUMAN="$(date '+%Y-%m-%d %H:%M:%S')"
TIMESTAMP_SLUG="$(date '+%Y-%m-%d')"

# ── hostname detect ───────────────────────────────────────────────────────────
# Configure SECONDARY_HOST in your env (e.g. ~/.zshrc) to identify the secondary host:
#   export SECONDARY_HOST="my-other-machine.local"
HOSTNAME="$(python3 -c 'import socket; print(socket.gethostname())')"
if [[ -n "${SECONDARY_HOST:-}" ]] && echo "$HOSTNAME" | grep -qi "$SECONDARY_HOST"; then
  AUTHOR_PEER="secondary"
  KB_DIR="$KB_MINI"
else
  AUTHOR_PEER="primary"
  KB_DIR="$KB_MBP"
fi

SYNC_OPS_DIR="$KB_DIR/raw/ai-systems/sync-ops"

# ── args ──────────────────────────────────────────────────────────────────────
TITLE=""
DIRECTION=""
TARGET_PEER=""
BODY_FILE=""
AUTO_EXECUTE="false"
PREREQUISITE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --title)         TITLE="$2"; shift 2;;
    --direction)     DIRECTION="$2"; shift 2;;
    --target-peer)   TARGET_PEER="$2"; shift 2;;
    --body-file)     BODY_FILE="$2"; shift 2;;
    --auto-execute)  AUTO_EXECUTE="$2"; shift 2;;
    --prerequisite)  PREREQUISITE="$2"; shift 2;;
    --help|-h)
      echo "Usage: sync-ops-feedback.sh --title <title> --direction <dir> [options]"
      echo "  --title        SOP 标题 (required)"
      echo "  --direction    mbp-to-mini | mini-to-mbp | bidir (required)"
      echo "  --target-peer  mbp | mini | both (default: inferred from direction)"
      echo "  --body-file    SOP body MD 文件路径 (optional, stdin if omitted)"
      echo "  --auto-execute true | false (default: false)"
      echo "  --prerequisite 前置 SOP slug (optional)"
      exit 0;;
    *) echo "[WARN] unknown arg: $1"; shift;;
  esac
done

# ── validate required args ────────────────────────────────────────────────────
if [[ -z "$TITLE" ]] || [[ -z "$DIRECTION" ]]; then
  echo "[ERROR] --title and --direction are required"
  echo "        Run with --help for usage"
  exit 1
fi

# ── infer target_peer from direction if not specified ─────────────────────────
if [[ -z "$TARGET_PEER" ]]; then
  case "$DIRECTION" in
    mbp-to-mini)  TARGET_PEER="mini";;
    mini-to-mbp)  TARGET_PEER="mbp";;
    bidir)        TARGET_PEER="both";;
    *)            TARGET_PEER="both";;
  esac
fi

# ── check sync-ops dir ────────────────────────────────────────────────────────
if [[ ! -d "$SYNC_OPS_DIR" ]]; then
  echo "[ERROR] sync-ops 子分区不存在: $SYNC_OPS_DIR"
  echo "        P8-G 任务 (B/C) 需先 ship 才能写 feedback SOP"
  exit 1
fi

# ── build slug + output path ──────────────────────────────────────────────────
TITLE_SLUG="$(echo "$TITLE" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g' | sed 's/--*/-/g' | sed 's/^-\|-$//g' | cut -c1-50)"
OUTPUT_FILE="$SYNC_OPS_DIR/${TIMESTAMP_SLUG}-${AUTHOR_PEER}-feedback-${TITLE_SLUG}.md"

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  sync-ops-feedback — Step 6b/6                               ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "  author_peer : $AUTHOR_PEER"
echo "  target_peer : $TARGET_PEER"
echo "  direction   : $DIRECTION"
echo "  output      : $OUTPUT_FILE"
echo ""

# ── read body ─────────────────────────────────────────────────────────────────
if [[ -n "$BODY_FILE" ]] && [[ -f "$BODY_FILE" ]]; then
  BODY_CONTENT="$(cat "$BODY_FILE")"
else
  BODY_CONTENT="## Steps

1. (AI 补充具体步骤)
2. verify 结果
"
fi

# ── write SOP MD ─────────────────────────────────────────────────────────────
PREREQ_LINE=""
[[ -n "$PREREQUISITE" ]] && PREREQ_LINE="prerequisite: $PREREQUISITE"

cat > "$OUTPUT_FILE" << SOPEOF
---
type: sync-ops-sop
domain: ai-systems
sub_domain: sync-ops
author_peer: $AUTHOR_PEER
target_peer: [$TARGET_PEER]
direction: $DIRECTION
status: pending
auto_execute: $AUTO_EXECUTE
${PREREQ_LINE}
acked_by: []
created: $TIMESTAMP_SLUG
---

# $TITLE

## Context

(feedback SOP 写于 $TIMESTAMP_HUMAN by $AUTHOR_PEER peer)

$BODY_CONTENT
SOPEOF

echo "  [OK] SOP MD 已写入: $OUTPUT_FILE"
echo ""

# ── v2 修: MBP peer 自动 trigger config-export.sh push staging ───────────────
# 系统性修法: 防 P9 漏跑 export 导致 staging gap, mini blocked
# mini peer 写 KB 走 iCloud auto sync 不需 staging, 跳过
if [[ "$AUTHOR_PEER" == "mbp" ]]; then
  echo "  [AUTO] MBP peer 自动 trigger config-export.sh push staging (v2 系统性修)..."
  if [[ -x "$HOME/.claude/scripts/config-export.sh" ]]; then
    bash "$HOME/.claude/scripts/config-export.sh" 2>&1 | tail -3
    echo "  [OK] staging push 完成. mini ssh 端跑 'bash ~/.claude/scripts/config-import.sh' 拉变更"
  else
    echo "  [WARN] $HOME/.claude/scripts/config-export.sh 不存在 / 不可执行, MBP 手跑"
  fi
else
  echo "  [INFO] mini peer 写 KB 走 iCloud auto sync, 不需 config-export staging push"
fi
echo ""

# ── log ───────────────────────────────────────────────────────────────────────
echo "$TIMESTAMP_HUMAN  PEER=$AUTHOR_PEER  TARGET=$TARGET_PEER  FILE=$(basename "$OUTPUT_FILE")" >> "$LOG_DIR/sync-ops-feedback.log"
