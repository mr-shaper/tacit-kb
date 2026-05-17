#!/usr/bin/env bash
# kb-audit.sh — KB patterns/ 漏写稽核（只读，R1）
# 扫 4 类信号词 (decision/exemplar/analogy/evolution) vs patterns/ 条目
# Wave 2 P8-E | docsyn v2

set -u
SCRIPT_NAME=$(basename "$0")

# patterns/ 目录探测（两处都查）
PATTERNS_DIRS=(
  "$HOME/.claude/plugins/tacit-kb/patterns"
  "${TACIT_KB_DIR:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude/knowledge-base}/patterns"
)

usage() {
  cat <<EOF
Usage:
  $SCRIPT_NAME --text {stdin_file_or_path}   # 扫文本
  $SCRIPT_NAME --file {session_id}           # 扫本 session JSONL

Reads session from (priority):
  1. ~/.claude-codepilot/projects/{slug}/{session_id}.jsonl
  2. ~/.claude/projects/{slug}/{session_id}.jsonl
  3. sqlite3 ~/.claude-mem/claude-mem.db (user_prompts fallback)
EOF
  exit 1
}

# 信号词正则（兼容 bash 3.2，不用 declare -A）
get_signal() {
  case "$1" in
    decision) echo '决策|决定|选择|DP-|选型|推荐.*因为' ;;
    exemplar) echo '范例|最佳实践|exemplar|好案例' ;;
    analogy)  echo '类比|就像|好比|analogy' ;;
    evolution)echo '演变|升级|从.*到|从.*改为|evolution' ;;
    *) echo '' ;;
  esac
}

# patterns/ 某类型文件数（两目录合计）
# v2.1 fix · 偏差 3: patterns/ 目录名映射（decision→decisions 复数，evolution→evolution 单数）
pattern_dir_name() {
  case "$1" in
    decision)  echo "decisions" ;;
    exemplar)  echo "exemplars" ;;
    analogy)   echo "analogies" ;;
    evolution) echo "evolution" ;;
    *)         echo "$1" ;;
  esac
}
count_patterns() {
  local type="$1" total=0
  local dirname=$(pattern_dir_name "$type")
  for dir in "${PATTERNS_DIRS[@]}"; do
    if [[ -d "$dir/$dirname" ]]; then
      total=$((total + $(ls "$dir/$dirname" 2>/dev/null | wc -l | tr -d ' ')))
    fi
  done
  echo "$total"
}

get_session_text() {
  local session_id="$1"
  local slug="-Users-$USER"
  local jsonl="$HOME/.claude-codepilot/projects/${slug}/${session_id}.jsonl"
  [[ ! -f "$jsonl" ]] && jsonl="$HOME/.claude/projects/${slug}/${session_id}.jsonl"
  if [[ -f "$jsonl" ]]; then
    cat "$jsonl"
  elif command -v sqlite3 >/dev/null 2>&1 && [[ -f "$HOME/.claude-mem/claude-mem.db" ]]; then
    sqlite3 "$HOME/.claude-mem/claude-mem.db" \
      "SELECT prompt_text FROM user_prompts WHERE content_session_id='${session_id}';" 2>/dev/null
  fi
}

audit_text() {
  local text="$1"
  [[ -z "$text" ]] && { echo "[KB-AUDIT] 空输入，跳过"; return 0; }

  echo "[KB-AUDIT] 扫描结果:"
  local warnings=0
  for type in decision exemplar analogy evolution; do
    local regex
    regex=$(get_signal "$type")
    local hits
    hits=$(echo "$text" | grep -cE "$regex" 2>/dev/null || true)
    hits=$(echo "${hits:-0}" | tr -d ' \n')
    local existing
    existing=$(count_patterns "$type" | tr -d ' \n')

    if [[ "$hits" -gt 0 ]]; then
      echo "  $type: 检测到 ($hits 命中) → patterns/$type: $existing 条已存在"
      if [[ "$existing" -eq 0 ]]; then
        echo "  [KB-WARN] $type 信号检测但 patterns/ 无条目，建议 CTO 运行:"
        echo "    kb.py extract --type $type --domain ai-systems --write"
        warnings=$((warnings + 1))
      fi
    else
      echo "  $type: 未检测"
    fi
  done
  echo "[KB-AUDIT] 完成，$warnings 条漏写警告"
}

main() {
  [[ $# -lt 1 ]] && usage

  case "$1" in
    --text)
      shift
      local src="${1:-/dev/stdin}"
      local text
      if [[ "$src" == "/dev/stdin" ]]; then
        text=$(cat)
      elif [[ -f "$src" ]]; then
        text=$(cat "$src")
      else
        text="$src"  # 视为字面文本
      fi
      audit_text "$text"
      ;;
    --file)
      shift
      local session_id="${1:-}"
      [[ -z "$session_id" ]] && usage
      local text
      text=$(get_session_text "$session_id")
      [[ -z "$text" ]] && { echo "[KB-AUDIT] session $session_id 无数据源"; exit 0; }
      audit_text "$text"
      ;;
    *)
      usage
      ;;
  esac
}

main "$@"
