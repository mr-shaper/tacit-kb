#!/usr/bin/env bash
# tacit-kb v4.5.0 smoke test — 4 cases
# 运行: bash ~/.claude/plugins/tacit-kb/scripts/tests/test-v4-5.sh
set -euo pipefail

KB_PY="python3 $HOME/.claude/plugins/tacit-kb/scripts/kb.py"
PASS=0
FAIL=0

_ok()  { echo "  ✅ PASS: $1"; PASS=$((PASS+1)); }
_fail(){ echo "  ❌ FAIL: $1"; FAIL=$((FAIL+1)); }

echo "========================================"
echo "tacit-kb v4.5.0 Smoke Test"
echo "========================================"

# ── Case 1: --translate-to-cn flag 在 compile --help 中可见 ──────────────
echo ""
echo "Case 1: compile --help | grep translate-to-cn"
if $KB_PY compile --help 2>&1 | grep -q "translate-to-cn"; then
    _ok "--translate-to-cn flag 存在"
else
    _fail "--translate-to-cn flag 不存在于 compile --help"
fi

# ── Case 2: archive-query --help exit 0 ─────────────────────────────────
echo ""
echo "Case 2: archive-query --help exit 0"
if $KB_PY archive-query --help > /dev/null 2>&1; then
    _ok "archive-query --help exit 0"
else
    _fail "archive-query --help 返回非 0"
fi

# ── Case 3: archive-query 创建 wiki 文件 + frontmatter sources.query 字段 ─
echo ""
echo "Case 3: archive-query 创建文件 + frontmatter query 字段"
_ANSWER_FILE="/tmp/test-v4-5-answer-$$.md"
_WIKI_FILE="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude/knowledge-base/wiki/general/concepts/v4-5-smoke-test.md"

printf "## 测试答案\n\n这是 v4.5.0 smoke test 自动生成的答案内容。\n" > "$_ANSWER_FILE"
rm -f "$_WIKI_FILE"

if $KB_PY archive-query "v4-5 smoke test 问题" \
    --answer-wiki "$_ANSWER_FILE" \
    --domain general \
    --title "v4-5 smoke test" > /dev/null 2>&1; then

    if [ -f "$_WIKI_FILE" ]; then
        if grep -q "sources.query" "$_WIKI_FILE"; then
            _ok "wiki 文件已创建 + sources.query 字段存在"
        else
            _fail "wiki 文件存在但缺少 sources.query 字段"
        fi
    else
        _fail "wiki 文件未创建: $_WIKI_FILE"
    fi
else
    _fail "archive-query 命令执行失败"
fi

rm -f "$_ANSWER_FILE"

# ── Case 4: v4.4 回归 — kb status 仍正常运行 (98% 基线) ─────────────────
echo ""
echo "Case 4: v4.4 回归 — kb status 正常运行"
STATUS_OUT=$($KB_PY status 2>&1)
if echo "$STATUS_OUT" | grep -q "tacit-kb"; then
    # 清理 case 3 残留的 smoke test wiki 文件
    rm -f "$_WIKI_FILE"
    _ok "kb status 正常运行 (含 tacit-kb 标识)"
else
    _fail "kb status 输出异常: $STATUS_OUT"
fi

# ── 汇总 ──────────────────────────────────────────────────────────────────
echo ""
echo "========================================"
echo "结果: PASS=$PASS  FAIL=$FAIL"
echo "========================================"

if [ "$FAIL" -eq 0 ]; then
    echo "🎉 All $PASS cases PASSED — tacit-kb v4.5.0 ship-ready"
    exit 0
else
    echo "🚨 $FAIL case(s) FAILED — 请检查上方错误"
    exit 1
fi
