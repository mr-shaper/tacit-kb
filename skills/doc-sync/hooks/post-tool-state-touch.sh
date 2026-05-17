#!/usr/bin/env bash
# post-tool-state-touch.sh — docsyn v2.1 PostToolUse 自动喂 state
# 不调 init (清空), 多字段 fallback, R8 禁外部副作用, fail-safe exit 0
HOOK_INPUT=$(cat 2>/dev/null || echo "{}")
SID=$(echo "$HOOK_INPUT" | jq -r '.session_id // empty' 2>/dev/null)
FP=$(echo "$HOOK_INPUT" | jq -r '
  .tool_input.file_path //
  .tool_input.path //
  .tool_input.notebook_path //
  empty' 2>/dev/null)
[[ -z "$SID" || -z "$FP" ]] && exit 0
STATE_SH="$HOME/.claude/skills/shelf/doc-sync/scripts/docsyn-state.sh"
[[ ! -x "$STATE_SH" ]] && exit 0
"$STATE_SH" touch "$SID" "$FP" 2>/dev/null
exit 0
