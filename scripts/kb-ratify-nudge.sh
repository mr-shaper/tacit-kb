#!/usr/bin/env bash
# kb-ratify-nudge.sh — SessionStart hook: nudge the user if GLM-compiled items await ratify
# Called by: ~/.claude/settings.json SessionStart hook
# R18-compliant: no intermediate file writes; read-only check + stderr output only

set -euo pipefail

KB_BASE="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
RATIFY_DIR="${KB_BASE}/knowledge-base/.queue/ratify"

# Count .json files in ratify queue
if [ ! -d "${RATIFY_DIR}" ]; then
    # Queue dir doesn't exist yet → nothing to ratify, silent exit
    exit 0
fi

COUNT=$(find "${RATIFY_DIR}" -maxdepth 1 -name "*.json" 2>/dev/null | wc -l | tr -d ' ')

if [ "${COUNT}" -gt 0 ]; then
    echo "KB-RATIFY-NUDGE: ${COUNT} GLM-compiled items await ratify → bash ~/.claude/scripts/kb-batch-compile.sh --list-ratify to view, --do-ratify <slug> to approve" >&2
fi

exit 0
