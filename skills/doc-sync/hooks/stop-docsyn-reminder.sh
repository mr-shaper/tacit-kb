#!/usr/bin/env bash
# stop-docsyn-reminder.sh — Claude Code Stop hook (docsyn v3)
# DP-4/5: 提醒式非强制。失败 exit 0 不阻塞其他 hook
# v3 T10: 扩展名白名单过滤 — 纯代码文件 (.py/.go/.rs/.ts/.js) 不触发 docsyn-reminder
_cleanup() { find "$HOME/.claude" -maxdepth 1 -name '.docsyn-touched-*' -mtime +7 -delete 2>/dev/null || true; }; trap _cleanup EXIT
HOOK_INPUT=$(cat 2>/dev/null || echo "{}")
CWD=$(echo "$HOOK_INPUT" | grep -o '"cwd":"[^"]*"' | cut -d'"' -f4)
[[ -z "$CWD" ]] && CWD="$PWD"
SESSION_ID=$(echo "$HOOK_INPUT" | grep -o '"session_id":"[^"]*"' | cut -d'"' -f4)
PROJECT=""
STATE_FILE=""

# L1: stdin session_id 精确定位（防子 agent mtime 污染）
if [[ -n "$SESSION_ID" ]]; then
  _SID_FILE="$HOME/.claude/.docsyn-touched-${SESSION_ID}"
  [[ -f "$_SID_FILE" ]] && { PROJECT="$SESSION_ID"; STATE_FILE="$_SID_FILE"; }
fi

# L2: harness state
if [[ -z "$PROJECT" ]]; then
  [[ -f "${CWD}/.harness/state" ]] && \
    PROJECT=$(grep '^project=' "${CWD}/.harness/state" 2>/dev/null | cut -d= -f2)
fi

# L3: 扫最近 .docsyn-touched-*（B 级 fallback）
if [[ -z "$PROJECT" ]]; then
  TOUCHED=$(ls -t "$HOME/.claude/.docsyn-touched-"* 2>/dev/null | head -1)
  [[ -n "$TOUCHED" ]] && PROJECT="${TOUCHED##*-touched-}"
fi

# L4: 全无则退出
[[ -z "$PROJECT" ]] && exit 0
[[ -z "$STATE_FILE" ]] && STATE_FILE="$HOME/.claude/.docsyn-touched-${PROJECT}"
[[ ! -f "$STATE_FILE" ]] && exit 0

SCRIPTS="$HOME/.claude/skills/shelf/doc-sync/scripts"
ROUTES="$HOME/.claude/skills/shelf/doc-sync/references/routes.md"

STATUS=$("$SCRIPTS/docsyn-state.sh" status "$PROJECT" 2>/dev/null || echo "touched: 0 files")
COUNT=$(echo "$STATUS" | head -1 | awk '{print $2}')
[[ "${COUNT:-0}" -eq 0 ]] && exit 0

# T10: 扩展名白名单过滤
# 白名单: .md .txt .json  → 触发 docsyn-reminder
# 静默:   .py .go .rs .ts .js 等纯代码文件 → 不触发
# Wave6 M1 修 (RF1 owner 反思): 显式契约保护
#   state 文件格式: {ISO-ts}|{abs-fpath} (见 scripts/docsyn-state.sh write 函数)
#   若格式漂移 → fpath 不以 / 开头 → 守卫拦截避免静默误判
_ext_filter_pass() {
  # 从 state 文件读取所有 touched 文件，判断是否有白名单文件
  local state_f="$HOME/.claude/.docsyn-touched-${PROJECT}"
  [[ ! -f "$state_f" ]] && return 0  # fallback: 无 state 则允许
  local whitelist_count=0
  while IFS='|' read -r ts fpath; do
    [[ -z "$fpath" ]] && continue
    # Wave6 M1 path 合法性守卫: 防 docsyn-state 写入格式漂移导致误判
    [[ "$fpath" != /* ]] && { echo "[docsyn-reminder][WARN] state 格式漂移: '$fpath' 非绝对路径, 跳过" >&2; continue; }
    case "${fpath##*.}" in
      md|txt|json) whitelist_count=$((whitelist_count+1)) ;;
    esac
  done < "$state_f"
  [[ "$whitelist_count" -gt 0 ]]
}

if ! _ext_filter_pass; then
  # 所有 touched 文件均为纯代码文件 (.py/.go/.rs/.ts/.js 等)，静默退出
  exit 0
fi

TYPE=$("$SCRIPTS/docsyn-state.sh" fingerprint "$PROJECT" 2>/dev/null | cut -d' ' -f2)
ROUTE_LINE=$(grep -E "^\| \`$TYPE\`" "$ROUTES" 2>/dev/null | head -1)

# v2.1-patch: display 层 friendly name 反推（L1/L2/L3 定位逻辑不动）
FRIENDLY_NAME=$(awk -F'|' '{print $2}' "$STATE_FILE" 2>/dev/null | \
  grep -oE '/skills/shelf/[^/]+' | head -1 | awk -F'/' '{print $NF}')
[[ -z "$FRIENDLY_NAME" ]] && FRIENDLY_NAME="${PROJECT:0:8}"
DISPLAY_PROJECT="$FRIENDLY_NAME"
echo "[docsyn-reminder] 本 session 碰过 $COUNT 个文件 (project: $DISPLAY_PROJECT)"
echo "推断变更类型: $TYPE"
[[ -n "$ROUTE_LINE" ]] && echo "路由建议: $ROUTE_LINE"

# KB 漏写稽核（timeout 5 防大 JSONL 卡退出）
if [[ -n "$SESSION_ID" ]]; then
  timeout 5 "$SCRIPTS/kb-audit.sh" --file "$SESSION_ID" 2>/dev/null | grep -E '^\[KB-WARN\]' || true
fi

echo "运行 doc-sync? (CTO 决策)"
exit 0
