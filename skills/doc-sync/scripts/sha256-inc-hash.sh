#!/usr/bin/env bash
# sha256-inc-hash.sh — doc-sync 层独立增量 hash wrapper
# 算法 (Wave6 B2 修, Foxtrot v7 假设破 A 实证 5096B 同前缀+同 size 不同尾碰撞):
#   SHA256(前 4096 字节 + 文件 size + 末尾 32 字节) → 取前 16 hex
# 加末尾 32 字节作尾部判别子, 解决 Q&A 存档常见同结构碰撞场景
# 与 tacit-kb cmd_helpers.py content_hash (全文 SHA256) 语义隔离:
#   - doc-sync hash = 摄取侧 scan 权威 (new/changed/done 三分类)
#   - tacit-kb hash = 编译侧 compile 权威 (判重)
# ARCH §3 落点 #1 — 禁改 tacit-kb 本体

set -euo pipefail

INDEX_FILE="${HOME}/.claude/skills/shelf/doc-sync/.docsync-sha256-index.json"

content_hash_inc() {
  local f="$1"
  # Wave7 修 (P8-QA FAIL #3 真 bug, 不是误判):
  # bash $(...) command substitution 会 strip trailing newlines
  # 导致 head -c 4096 / tail -c 32 输出含 \n 时被 bash 吃掉
  # → 脚本 hash 与文档 Python reference 不一致 (回归 newline 文件失败)
  # 改用 Python 实现避免 bash 坑, 保持算法 = SHA256(前4096 + size字符串 + 末32) [:16]
  python3 - "$f" <<'PYEOF'
import hashlib, sys
data = open(sys.argv[1], 'rb').read()
first4k = data[:4096]
size = str(len(data)).encode()
last32 = data[-32:]
print(hashlib.sha256(first4k + size + last32).hexdigest()[:16])
PYEOF
}

usage() {
  cat <<EOF
Usage:
  $(basename "$0") <file>              # 计算 hash (stdout)
  $(basename "$0") --check <file>      # 对比 index: new|changed|unchanged
  $(basename "$0") --update <file>     # 更新 index 中该文件的 hash
  $(basename "$0") --get <file>        # 从 index 读取存储的 hash
EOF
  exit 1
}

ensure_index() {
  if [[ ! -f "$INDEX_FILE" ]]; then
    printf '{}' > "$INDEX_FILE"
  fi
}

cmd_hash() {
  local f="$1"
  [[ ! -f "$f" ]] && { echo "[FATAL] sha256-inc-hash: file not found: $f" >&2; exit 1; }
  content_hash_inc "$f"
}

cmd_check() {
  local f="$1"
  [[ ! -f "$f" ]] && { echo "[FATAL] sha256-inc-hash: file not found: $f" >&2; exit 1; }
  ensure_index
  local current stored
  current=$(content_hash_inc "$f")
  stored=$(python3 -c "
import json, sys
d = json.load(open('${INDEX_FILE}'))
print(d.get('${f}', ''))
" 2>/dev/null || echo "")
  if [[ -z "$stored" ]]; then
    echo "new"
  elif [[ "$current" == "$stored" ]]; then
    echo "unchanged"
  else
    echo "changed"
  fi
}

cmd_update() {
  local f="$1"
  [[ ! -f "$f" ]] && { echo "[FATAL] sha256-inc-hash: file not found: $f" >&2; exit 1; }
  ensure_index
  local h
  h=$(content_hash_inc "$f")
  python3 -c "
import json, sys
idx = json.load(open('${INDEX_FILE}'))
idx['${f}'] = '${h}'
json.dump(idx, open('${INDEX_FILE}', 'w'), indent=2)
print('[sha256-inc] updated: ${f} → ${h}')
"
}

cmd_get() {
  local f="$1"
  ensure_index
  python3 -c "
import json
d = json.load(open('${INDEX_FILE}'))
h = d.get('${f}', '')
print(h if h else '[sha256-inc] not in index')
"
}

[[ $# -lt 1 ]] && usage
case "$1" in
  --check)  [[ $# -ge 2 ]] || usage; cmd_check "$2" ;;
  --update) [[ $# -ge 2 ]] || usage; cmd_update "$2" ;;
  --get)    [[ $# -ge 2 ]] || usage; cmd_get "$2" ;;
  -h|--help) usage ;;
  -*)       usage ;;
  *)        cmd_hash "$1" ;;
esac
