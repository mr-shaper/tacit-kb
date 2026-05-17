#!/usr/bin/env bash
# docsyn-state.sh — session state 管理 + fingerprint 推断
# DP-2 变更指纹（非 git diff，非 PostToolUse）

set -u
SCRIPT_NAME=$(basename "$0")
STATE_DIR="$HOME/.claude"

usage() {
  cat <<EOF
Usage:
  $SCRIPT_NAME init {project}              # 创建 state 文件
  $SCRIPT_NAME touch {project} {filepath}  # 追加文件（幂等）
  $SCRIPT_NAME status {project}            # 列出 touched 文件
  $SCRIPT_NAME fingerprint {project}       # 推断变更类型
  $SCRIPT_NAME cleanup {project}           # 删除 state 文件
EOF
  exit 1
}

state_file() {
  echo "$STATE_DIR/.docsyn-touched-$1"
}

cmd_init() {
  local proj="$1"
  local f=$(state_file "$proj")
  : > "$f"  # 清空/创建
  echo "[docsyn-state] init: $f"
}

cmd_touch() {
  local proj="$1" file="$2"
  local f=$(state_file "$proj")
  [[ ! -f "$f" ]] && : > "$f"
  # 幂等: 同文件不重复 append
  grep -q "|$file$" "$f" 2>/dev/null && return 0
  echo "$(date -u +%FT%TZ)|$file" >> "$f"
}

cmd_status() {
  local proj="$1"
  local f=$(state_file "$proj")
  [[ ! -f "$f" ]] && { echo "touched: 0 files"; return 0; }
  local count=$(wc -l < "$f" | tr -d ' ')
  echo "touched: $count files"
  awk -F'|' '{print $2}' "$f"
}

cmd_fingerprint() {
  local proj="$1"
  local f=$(state_file "$proj")
  [[ ! -f "$f" ]] && { echo "type: unknown"; return 0; }

  # Wave7 修 (P8-QA FAIL #1 + #10): 加 qa_archive 分支 + new_skill 路径兼容相对路径 (^|/)
  local n_new=0 n_arch=0 n_res=0 n_meth=0 n_qa=0
  while IFS='|' read -r ts file; do
    [[ -z "$file" ]] && continue
    # qa_archive (Wave7 #1): raw/notes/ 或 wiki/log.md (routes.md L17 钦定 fingerprint=qa_archive)
    echo "$file" | grep -qE '(^|/)raw/notes/|(^|/)wiki/log\.md$' && n_qa=$((n_qa+1)) && continue
    # new_skill (Wave7 #10): regex 加 (^|/) 兼容相对路径 'skills/shelf/.../SKILL.md'
    echo "$file" | grep -qE '(^|/)skills/shelf/[^/]+/SKILL\.md$' && n_new=$((n_new+1)) && continue
    echo "$file" | grep -qE 'ARCHITECTURE|DOC_GUIDE|DP-|upgrade-records' && n_arch=$((n_arch+1)) && continue
    echo "$file" | grep -qE 'RESEARCH|06-调研报告|research' && n_res=$((n_res+1)) && continue
    echo "$file" | grep -qE 'methodology|05-技能库' && n_meth=$((n_meth+1)) && continue
  done < "$f"

  # 找最大票
  local max=$n_new type=new_skill
  [[ $n_arch -gt $max ]] && max=$n_arch && type=arch_upgrade
  [[ $n_qa   -gt $max ]] && max=$n_qa   && type=qa_archive
  [[ $n_res  -gt $max ]] && max=$n_res  && type=research
  [[ $n_meth -gt $max ]] && max=$n_meth && type=methodology

  # 平票 tiebreaker: arch > qa_archive > new_skill > research > methodology
  [[ $n_arch -eq $max && $n_arch -gt 0 ]] && type=arch_upgrade

  # 全零票 → bug_fix
  [[ $max -eq 0 ]] && type=bug_fix

  echo "type: $type"
}

cmd_cleanup() {
  local proj="$1"
  local f=$(state_file "$proj")
  rm -f "$f"
  echo "[docsyn-state] cleanup: $f"
}

# dispatch
CMD="${1:-}"; shift || true
case "$CMD" in
  init)        [[ $# -ge 1 ]] || usage; cmd_init "$1" ;;
  touch)       [[ $# -ge 2 ]] || usage; cmd_touch "$1" "$2" ;;
  status)      [[ $# -ge 1 ]] || usage; cmd_status "$1" ;;
  fingerprint) [[ $# -ge 1 ]] || usage; cmd_fingerprint "$1" ;;
  cleanup)     [[ $# -ge 1 ]] || usage; cmd_cleanup "$1" ;;
  *) usage ;;
esac
