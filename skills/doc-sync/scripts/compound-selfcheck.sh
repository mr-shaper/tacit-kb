#!/usr/bin/env bash
# compound-selfcheck.sh — routing 前 inline 自查三铁律 (≤50 LOC)
# 三铁律: (a)摄取即结构化 (b)Compound>one-shot (c)知识库是内容生产上游
set -euo pipefail
SHA_HASH="$(dirname "${BASH_SOURCE[0]}")/sha256-inc-hash.sh"
[[ $# -lt 2 ]] && { echo "Usage: $(basename "$0") <file> <domain>"; exit 1; }
FILE="$1"; DOMAIN="$2"; WARN=0

# 铁律(a): 摄取即结构化 — 检查 frontmatter 存在
if awk '/^---/{c++} c>=2{found=1;exit} END{exit !found}' "$FILE" 2>/dev/null; then
  echo "[COMPOUND-OK] 铁律(a): frontmatter 存在"
else
  echo "[COMPOUND-WARN] 铁律(a): $FILE 缺失 frontmatter — 摄取前应先结构化" >&2
  WARN=$((WARN+1))
fi

# 铁律(b): Compound > one-shot — 检查增量 hash 状态
if [[ -x "$SHA_HASH" ]]; then
  status=$(bash "$SHA_HASH" --check "$FILE" 2>/dev/null || echo "unknown")
  case "$status" in
    new)       echo "[COMPOUND-OK] 铁律(b): 新文件首次摄取 (compound 起点)" ;;
    changed)   echo "[COMPOUND-OK] 铁律(b): 文件已变更，增量更新 (compound 复利)" ;;
    unchanged) echo "[COMPOUND-WARN] 铁律(b): 内容未变，可能重复摄取" >&2; WARN=$((WARN+1)) ;;
    *)         echo "[COMPOUND-WARN] 铁律(b): hash 状态未知 (${status})" >&2; WARN=$((WARN+1)) ;;
  esac
else
  echo "[COMPOUND-WARN] 铁律(b): sha256-inc-hash.sh 不可执行" >&2; WARN=$((WARN+1))
fi

# 铁律(c): 知识库是内容生产上游 — 检查 domain 白名单 (rev J D5: env override 去硬编码)
# 优先级: DOCSYN_VALID_DOMAINS env > kb.py list-domains (若存在) > 内置默认
VALID="${DOCSYN_VALID_DOMAINS:-}"
if [[ -z "$VALID" ]]; then
  KB_PY="$HOME/.claude/plugins/tacit-kb/scripts/kb.py"
  if [[ -x "$KB_PY" ]]; then
    VALID="$(python3 "$KB_PY" status 2>/dev/null | awk -F'[:,]' '/^domains/{gsub(/[ \t]/,""); for(i=2;i<=NF;i++) printf "%s ", $i}' | tr -s ' ')"
  fi
  [[ -z "$VALID" ]] && VALID="ai-systems skills quant content general cainiao-ka"
fi
if echo "$VALID" | grep -qw "$DOMAIN"; then
  echo "[COMPOUND-OK] 铁律(c): domain='${DOMAIN}' 合法"
else
  echo "[COMPOUND-WARN] 铁律(c): domain='${DOMAIN}' 不在白名单 (${VALID})" >&2; WARN=$((WARN+1))
fi

[[ $WARN -eq 0 ]] && echo "[COMPOUND-PASS] 三铁律全过" || echo "[COMPOUND-WARN] ${WARN} 项未过，CTO 确认后继续"
exit 0  # 仅警告，CTO 决策权保留
