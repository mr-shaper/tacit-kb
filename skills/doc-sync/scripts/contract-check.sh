#!/usr/bin/env bash
# contract-check.sh
# 用途: 检查 doc-sync/SKILL.md 的 Routes Overview 表与 references/routes.md
#       的核心路由表中 KB 动作列的语义一致性。
#       不一致时 exit 1，可用于 cron 或 Stop hook 定期稽核。
# 作者: P7-India (P8-India 子任务)
# 日期: 2026-04-21

set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL_MD="${SKILL_DIR}/SKILL.md"
ROUTES_MD="${SKILL_DIR}/references/routes.md"

# ── 检查文件存在 ────────────────────────────────────────────────────────────
for f in "$SKILL_MD" "$ROUTES_MD"; do
  if [[ ! -f "$f" ]]; then
    echo "❌ 文件不存在: $f" >&2
    exit 2
  fi
done

# ── 临时文件 ─────────────────────────────────────────────────────────────────
TMP_SKILL=$(mktemp /tmp/contract_skill.XXXXXX)
TMP_ROUTES=$(mktemp /tmp/contract_routes.XXXXXX)
trap 'rm -f "$TMP_SKILL" "$TMP_ROUTES"' EXIT

# ── Parse ────────────────────────────────────────────────────────────────────
# SKILL.md: Routes Overview 段，表格列: change_type | 归档目标 | KB动作 | Wiki归档
# 取第 1 列和第 3 列
awk '
  /## Routes Overview/ { in_section=1; next }
  in_section && /^\| *`(bug_fix|arch_upgrade|new_skill|research|methodology)`/ {
    gsub(/^\|/, ""); gsub(/\|$/, "")
    n = split($0, cols, "|")
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", cols[1])
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", cols[3])
    gsub(/`/, "", cols[1])
    print cols[1] "\t" cols[3]
  }
  in_section && /^## / && !/## Routes Overview/ { in_section=0 }
' "$SKILL_MD" | sort > "$TMP_SKILL"

# routes.md: 核心路由（5 条）段，表格列: 变更类型|触发信号|Tier|归档目标|KB动作|预期Token
# 取第 1 列和第 5 列
awk '
  /## 核心路由/ { in_section=1; next }
  in_section && /^\| *`(bug_fix|arch_upgrade|new_skill|research|methodology)`/ {
    gsub(/^\|/, ""); gsub(/\|$/, "")
    n = split($0, cols, "|")
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", cols[1])
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", cols[5])
    gsub(/`/, "", cols[1])
    print cols[1] "\t" cols[5]
  }
  in_section && /^## / && !/## 核心路由/ { in_section=0 }
' "$ROUTES_MD" | sort > "$TMP_ROUTES"

# ── 归一化函数 ────────────────────────────────────────────────────────────────
normalize_kb_action() {
  echo "$1" | tr '[:upper:]' '[:lower:]' | sed \
    -e 's/[[:space:]]//g' \
    -e 's/ingest+compile/ingest_compile/g' \
    -e 's/ingestonly/ingest_only/g' \
    -e 's/exemplar\/analogy/ex_ana/g' \
    -e 's/ex\/ana/ex_ana/g' \
    -e 's/exemplar/ex/g' \
    -e 's/analogy/ana/g' \
    -e 's/decision/dec/g'
}

# ── 逐行比较 ─────────────────────────────────────────────────────────────────
CHANGE_TYPES="arch_upgrade bug_fix methodology new_skill research"
EXIT_CODE=0

for ct in $CHANGE_TYPES; do
  skill_raw=$(awk -F'\t' -v ct="$ct" '$1 == ct { print $2 }' "$TMP_SKILL")
  routes_raw=$(awk -F'\t' -v ct="$ct" '$1 == ct { print $2 }' "$TMP_ROUTES")

  if [[ -z "$skill_raw" ]]; then
    echo "❌ 契约漂移: change_type=${ct}  SKILL=MISSING  routes=${routes_raw:-MISSING}"
    EXIT_CODE=1
    continue
  fi
  if [[ -z "$routes_raw" ]]; then
    echo "❌ 契约漂移: change_type=${ct}  SKILL=${skill_raw}  routes=MISSING"
    EXIT_CODE=1
    continue
  fi

  skill_norm=$(normalize_kb_action "$skill_raw")
  routes_norm=$(normalize_kb_action "$routes_raw")

  if [[ "$skill_norm" != "$routes_norm" ]]; then
    echo "❌ 契约漂移: change_type=${ct}  SKILL=${skill_raw}  routes=${routes_raw}"
    EXIT_CODE=1
  fi
done

if [[ "$EXIT_CODE" -eq 0 ]]; then
  echo "✅ 契约一致"
fi

exit "$EXIT_CODE"
