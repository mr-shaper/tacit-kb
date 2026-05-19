#!/bin/bash
# kb-batch-compile.sh — tacit-kb batch compile: .queue/ → LLM → ratify → write
#
# 流程:
#   1. 从 .queue/ 取 head N 个 prompt slug (compile_queue.py --list)
#   2. 对每个 slug: pop prompt → 调 GLM-4.7 (ZAI_CODING_API_KEY) → 暂存 .queue/ratify/<slug>.json
#   3. 输出 ratify 摘要，等待用户 ratify (STDIN y/n)  [守 Invariant #1: 无 auto-write 标志]
#   4. ratify 通过后: kb compile --write --domain D --summary '...' --concepts '[...]' --source slug
#
# Invariant #1 AI-in-the-loop: 无 auto_write / --auto 标志 — write 阶段仍需人工/AI ratify
# R18 atomic write (6 子条): 所有 .json 暂存文件走 mktemp → trap → size check → validate → atomic mv
#
# 用法:
#   bash kb-batch-compile.sh                     处理全部 .queue/
#   bash kb-batch-compile.sh --limit 5           最多处理 5 个
#   bash kb-batch-compile.sh --domain ai-systems 只处理指定域
#   bash kb-batch-compile.sh --dry-run           仅预览 .queue/ 内容，不调 API
#   bash kb-batch-compile.sh --list-ratify       列出待 ratify 的暂存 JSON
#   bash kb-batch-compile.sh --do-ratify <slug>  对指定 slug 执行 ratify → kb compile --write

set -euo pipefail

# ────────────────────────────────────────────────────────
# 路径常量
# ────────────────────────────────────────────────────────
TACIT_KB_SCRIPTS="$HOME/.claude/plugins/tacit-kb/scripts"
VENV_PYTHON="$HOME/.venvs/tacit-kb/bin/python3"
KB_PY="$TACIT_KB_SCRIPTS/kb.py"
QUEUE_PY="$TACIT_KB_SCRIPTS/compile_queue.py"
ICLOUD_AI="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"

# hostname-aware KB_DIR (R19 律 双机不对称)
_hostname=$(hostname)
if echo "$_hostname" | grep -qiE "<hostname>"; then
    KB_DIR="$ICLOUD_AI/knowledge-base-secondary"
else
    KB_DIR="$ICLOUD_AI/knowledge-base"
fi

QUEUE_DIR="$KB_DIR/.queue"
RATIFY_DIR="$QUEUE_DIR/ratify"

# Python 解释器: venv 优先, 否则 fallback system python3
if [ -x "$VENV_PYTHON" ]; then
    PYTHON="$VENV_PYTHON"
else
    PYTHON="python3"
fi

# ────────────────────────────────────────────────────────
# R18 atomic write helpers
# ────────────────────────────────────────────────────────
# ① mktemp (macOS-portable TMPDIR-aware, 不用 -t flag)
# ② trap signal cleanup EXIT INT TERM HUP (4 signal cover)
# ③ size > 0 check
# ④ json validate (python3 json.loads)
# ⑤ atomic mv (os.replace = rename(2))
# ⑥ 同源 sub script 全 audit — 本脚本唯一写路径

r18_atomic_write_json() {
    local target="$1"
    local content="$2"

    # ① mktemp — 同文件系统保证 rename(2) 原子
    local tmpdir
    tmpdir=$(dirname "$target")
    mkdir -p "$tmpdir"
    local TMPFILE
    TMPFILE=$(mktemp "${tmpdir}/.ratify-XXXXXX.tmp")

    # ② trap signal cleanup (4 signal)
    trap 'rm -f "$TMPFILE"' EXIT INT TERM HUP

    # write content to tmpfile
    printf '%s' "$content" > "$TMPFILE"

    # ③ size > 0 check
    if [ ! -s "$TMPFILE" ]; then
        echo "[R18-GUARD] atomic write failed: empty tmpfile for $target" >&2
        rm -f "$TMPFILE"
        trap - EXIT INT TERM HUP
        return 1
    fi

    # ④ json validate
    if ! "$PYTHON" -c "import sys,json; json.loads(open('$TMPFILE').read())" 2>/dev/null; then
        echo "[R18-GUARD] json validate failed for $target" >&2
        rm -f "$TMPFILE"
        trap - EXIT INT TERM HUP
        return 1
    fi

    # ⑤ atomic mv (POSIX rename(2))
    mv "$TMPFILE" "$target"

    # clear trap
    trap - EXIT INT TERM HUP
    return 0
}

# ────────────────────────────────────────────────────────
# GLM-4.7 LLM call (ZAI_CODING_API_KEY)
# ────────────────────────────────────────────────────────
# Input:  prompt text (from .queue/<slug>.prompt)
# Output: raw LLM response text to stdout
# Error:  returns non-zero exit code on API failure

call_glm() {
    local prompt_text="$1"

    if [ -z "${ZAI_CODING_API_KEY:-}" ]; then
        echo "[ERROR] ZAI_CODING_API_KEY 未设置，无法调用 GLM-4.7" >&2
        echo "[ERROR] ZAI_CODING_API_KEY = GLM Coding Plan key (endpoint: /api/coding/paas/v4)" >&2
        echo "[ERROR] Run: source ~/.config/tacit-kb/env.sh" >&2
        return 1
    fi

    # 调用 GLM-4.7 API (智谱 AI coding endpoint, GLM Coding Plan 包年套餐 key)
    local api_url="https://open.bigmodel.cn/api/coding/paas/v4/chat/completions"
    local model="glm-4.7"

    # 构建 JSON payload (via Python 防 shell 特殊字符)
    local payload
    payload=$("$PYTHON" - << 'PYEOF'
import sys, json, os

prompt = sys.stdin.read()
payload = {
    "model": os.environ.get("GLM_MODEL", "glm-4.7"),
    "messages": [
        {
            "role": "system",
            "content": "你是 tacit-kb 编译助手。严格按照指令输出 SUMMARY_JSON 和 CONCEPTS_JSON，不添加额外说明。"
        },
        {
            "role": "user",
            "content": prompt
        }
    ],
    "temperature": 0.1,
    "max_tokens": 16384
}
print(json.dumps(payload, ensure_ascii=False))
PYEOF
)
    # 将 prompt 传给 Python stdin
    payload=$("$PYTHON" - "$prompt_text" << 'PYEOF'
import sys, json, os

prompt = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
payload = {
    "model": os.environ.get("GLM_MODEL", "glm-4.7"),
    "messages": [
        {
            "role": "system",
            "content": "你是 tacit-kb 编译助手。严格按照 SUMMARY_JSON: 和 CONCEPTS_JSON: 格式输出，不添加其他内容。"
        },
        {
            "role": "user",
            "content": prompt
        }
    ],
    "temperature": 0.1,
    "max_tokens": 16384
}
print(json.dumps(payload, ensure_ascii=False))
PYEOF
)

    # curl 调 GLM API
    local response
    response=$(curl -sS \
        -H "Authorization: Bearer ${ZAI_CODING_API_KEY}" \
        -H "Content-Type: application/json" \
        -d "$payload" \
        "$api_url" \
        --max-time 120)

    local exit_code=$?
    if [ $exit_code -ne 0 ]; then
        echo "[ERROR] curl 失败 (exit=$exit_code)" >&2
        return 1
    fi

    # 提取 content 字段
    local content
    content=$("$PYTHON" -c "
import sys, json
r = json.loads(sys.stdin.read())
if 'choices' in r and r['choices']:
    print(r['choices'][0]['message']['content'])
else:
    print('[ERROR] 无效响应: ' + json.dumps(r)[:200], file=sys.stderr)
    sys.exit(1)
" <<< "$response")

    echo "$content"
}

# ────────────────────────────────────────────────────────
# Parse LLM response → extract SUMMARY_JSON + CONCEPTS_JSON
# ────────────────────────────────────────────────────────
parse_llm_response() {
    local response_text="$1"
    # 提取两段 JSON，输出为 {"summary": ..., "concepts": ...} 的 JSON
    #
    # Fix (P7-Fix-Parse 2026-05-16):
    #   Bug 1: outer ```json / ``` fence wraps entire LLM response → strip first
    #   Bug 2: CONCEPTS_JSON (last block) never extracted because re.MULTILINE +
    #          lazy ([\s\S]*?) + (?=\n...\Z) lookahead fails when content ends
    #          without trailing newline → remove re.MULTILINE so \Z = true end-of-string
    "$PYTHON" - "$response_text" << 'PYEOF'
import sys, json, re

text = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()

def strip_outer_fence(text):
    """Bug 1 fix: strip outer ```json...``` or ```...``` fence wrapping entire response."""
    stripped = text.strip()
    m = re.match(r'^```[a-zA-Z]*\s*\n([\s\S]*?)\n```\s*$', stripped)
    if m:
        return m.group(1)
    return text

def extract_json_block(text, marker):
    """Extract JSON block after a marker line.

    Bug 1 fix: strip outer fence FIRST before searching for marker.
    Bug 2 fix: no re.MULTILINE flag — \\Z anchors to true end-of-string,
               allowing lazy quantifier to capture the last (CONCEPTS_JSON) block.
    """
    text = strip_outer_fence(text)
    # No re.MULTILINE: \Z = end of entire string (not end of line)
    pattern = rf'{re.escape(marker)}\s*\n([\s\S]*?)(?=\nCONCEPTS_JSON:|\nSUMMARY_JSON:|\n---|\Z)'
    m = re.search(pattern, text)
    if m:
        block = m.group(1).strip()
        # Defensive: strip inner ```json ... ``` fences
        block = re.sub(r'^```(?:json)?\s*', '', block)
        block = re.sub(r'\s*```\s*$', '', block)
        return block.strip()
    return None

summary_str = extract_json_block(text, "SUMMARY_JSON:")
concepts_str = extract_json_block(text, "CONCEPTS_JSON:")

if not summary_str or not concepts_str:
    print(f"[ERROR] 无法从 LLM 响应提取 SUMMARY_JSON/CONCEPTS_JSON", file=sys.stderr)
    print(f"响应片段: {text[:300]}", file=sys.stderr)
    sys.exit(1)

try:
    summary = json.loads(summary_str)
    concepts = json.loads(concepts_str)
except json.JSONDecodeError as e:
    print(f"[ERROR] JSON 解析失败: {e}", file=sys.stderr)
    print(f"summary_str={summary_str[:200]}", file=sys.stderr)
    print(f"concepts_str={concepts_str[:200]}", file=sys.stderr)
    sys.exit(1)

result = {"summary": json.dumps(summary, ensure_ascii=False), "concepts": json.dumps(concepts, ensure_ascii=False)}
print(json.dumps(result, ensure_ascii=False))
PYEOF
}

# ────────────────────────────────────────────────────────
# Ratify display helper
# ────────────────────────────────────────────────────────
show_ratify_preview() {
    local slug="$1"
    local ratify_file="$2"
    echo ""
    echo "═══════════════════════════════════════════════════════════"
    echo "  Ratify 预览: $slug"
    echo "═══════════════════════════════════════════════════════════"
    "$PYTHON" - "$ratify_file" << 'PYEOF'
import sys, json

f = sys.argv[1]
with open(f) as fh:
    data = json.load(fh)

summary = json.loads(data.get("summary", "{}"))
concepts = json.loads(data.get("concepts", "[]"))

print(f"  焦点意识: {summary.get('focal', '(无)')}")
print(f"  附属意识: {', '.join(summary.get('subsidiary', []))[:100]}")
print(f"  概念数量: {len(concepts)}")
if concepts:
    names = [c.get('name', '') for c in concepts[:5]]
    print(f"  概念列表: {', '.join(names)}")
print()
PYEOF
}

# ────────────────────────────────────────────────────────
# Main
# ────────────────────────────────────────────────────────
main() {
    local limit=999999
    local filter_domain=""
    local dry_run=0
    local list_ratify=0
    local do_ratify_slug=""

    # 解析参数
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --limit)       limit="$2"; shift 2 ;;
            --domain)      filter_domain="$2"; shift 2 ;;
            --dry-run)     dry_run=1; shift ;;
            --list-ratify) list_ratify=1; shift ;;
            --do-ratify)   do_ratify_slug="$2"; shift 2 ;;
            --help|-h)
                grep "^# " "$0" | head -15 | sed 's/^# //'
                exit 0 ;;
            *) echo "未知参数: $1" >&2; exit 1 ;;
        esac
    done

    # --list-ratify: 列出 .queue/ratify/ 下待 ratify 的 JSON
    if [ "$list_ratify" -eq 1 ]; then
        if [ ! -d "$RATIFY_DIR" ] || [ -z "$(ls -A "$RATIFY_DIR" 2>/dev/null)" ]; then
            echo "(无待 ratify 文件)"
        else
            echo "待 ratify 文件:"
            ls "$RATIFY_DIR"/*.json 2>/dev/null | while read -r f; do
                echo "  $(basename "$f" .json)"
            done
        fi
        exit 0
    fi

    # --do-ratify <slug>: 对指定 slug 执行 kb compile --write
    if [ -n "$do_ratify_slug" ]; then
        local ratify_file="$RATIFY_DIR/${do_ratify_slug}.json"
        if [ ! -f "$ratify_file" ]; then
            echo "❌ ratify 文件不存在: $ratify_file" >&2
            exit 1
        fi

        # 提取 domain 和 source slug (格式: <domain>__<raw_slug>)
        local domain="${do_ratify_slug%%__*}"
        local raw_slug="${do_ratify_slug#*__}"
        if [ "$domain" = "$do_ratify_slug" ]; then
            echo "❌ slug 格式错误 (需要 <domain>__<raw_slug>): $do_ratify_slug" >&2
            exit 1
        fi

        local parsed
        parsed=$("$PYTHON" -c "
import sys, json
with open('$ratify_file') as f:
    d = json.load(f)
print(d.get('summary',''))
print('---SPLIT---')
print(d.get('concepts',''))
")
        local summary_json="${parsed%%---SPLIT---*}"
        local concepts_json="${parsed##*---SPLIT---}"

        echo "▶ 写入 wiki: [$domain] $raw_slug"
        "$PYTHON" "$KB_PY" compile \
            --write \
            --domain "$domain" \
            --summary "$summary_json" \
            --concepts "$concepts_json" \
            --source "$raw_slug"

        # ratify 成功后移除暂存文件
        rm -f "$ratify_file"
        echo "✅ ratify 完成，暂存文件已清理: $do_ratify_slug"
        exit 0
    fi

    # ── 主流程: 从 .queue/ 批量调 LLM ──────────────────────────

    if [ ! -d "$QUEUE_DIR" ]; then
        echo "ℹ️  .queue/ 目录不存在，请先运行: kb compile --queue-prepare-all"
        exit 0
    fi

    # 获取队列列表
    local all_slugs
    all_slugs=$("$PYTHON" "$QUEUE_PY" --list --kb-dir "$KB_DIR" 2>/dev/null | grep "^  " | sed 's/^  //' || true)

    if [ -z "$all_slugs" ]; then
        echo "✅ .queue/ 为空，无需批量编译"
        exit 0
    fi

    # 过滤域
    if [ -n "$filter_domain" ]; then
        all_slugs=$(echo "$all_slugs" | grep "^${filter_domain}__" || true)
        if [ -z "$all_slugs" ]; then
            echo "ℹ️  .queue/ 中无 domain=$filter_domain 的 prompt"
            exit 0
        fi
    fi

    # 限制数量
    local slugs
    slugs=$(echo "$all_slugs" | head -n "$limit")
    local total
    total=$(echo "$slugs" | wc -l | tr -d ' ')

    echo "🚀 kb-batch-compile: 处理 $total 个 prompt (limit=$limit)"
    echo "   KB_DIR: $KB_DIR"
    echo "   RATIFY_DIR: $RATIFY_DIR"
    echo ""

    if [ "$dry_run" -eq 1 ]; then
        echo "[dry-run] 将处理以下 slug:"
        echo "$slugs" | while read -r s; do echo "  $s"; done
        exit 0
    fi

    mkdir -p "$RATIFY_DIR"

    local processed=0
    local failed=0

    while IFS= read -r slug; do
        [ -z "$slug" ] && continue

        local prompt_file="$QUEUE_DIR/${slug}.prompt"
        if [ ! -f "$prompt_file" ]; then
            echo "  ⚠️  skip (prompt 文件不存在): $slug"
            continue
        fi

        echo "  ▶ [$((processed+1))/$total] $slug"

        # 读取 prompt
        local prompt_text
        prompt_text=$(cat "$prompt_file")

        # 调 GLM-4.7
        local llm_response
        if ! llm_response=$(call_glm "$prompt_text" 2>&1); then
            echo "    ❌ LLM 调用失败: $llm_response"
            ((failed++)) || true
            continue
        fi

        # 解析 SUMMARY_JSON + CONCEPTS_JSON
        local parsed_json
        if ! parsed_json=$(parse_llm_response "$llm_response" 2>&1); then
            echo "    ❌ 解析失败: $parsed_json"
            ((failed++)) || true
            continue
        fi

        # R18 atomic write 暂存到 .queue/ratify/<slug>.json
        local ratify_file="$RATIFY_DIR/${slug}.json"
        if ! r18_atomic_write_json "$ratify_file" "$parsed_json"; then
            echo "    ❌ R18 atomic write 失败"
            ((failed++)) || true
            continue
        fi

        # 从队列移除（pop）
        "$PYTHON" "$QUEUE_PY" --pop --slug "$slug" --kb-dir "$KB_DIR" > /dev/null 2>&1 || true

        # 显示 ratify 预览
        show_ratify_preview "$slug" "$ratify_file"

        echo "    💾 暂存: $ratify_file"
        echo "    🔍 Ratify 后运行: bash $0 --do-ratify $slug"
        ((processed++)) || true

    done <<< "$slugs"

    echo ""
    echo "══════════════════════════════════════════════════"
    echo "  批量编译完成: processed=$processed  failed=$failed"
    echo "══════════════════════════════════════════════════"
    echo ""
    echo "💡 [Invariant #1 守 AI-in-the-loop]"
    echo "   以上结果暂存在 $RATIFY_DIR/"
    echo "   Ratify 步骤 (逐个):"
    echo "     bash $0 --list-ratify"
    echo "     bash $0 --do-ratify <slug>"
    echo ""
    echo "   或手动批量 ratify (全部 auto-approve):"
    echo "     for f in \$(bash $0 --list-ratify | grep '  ' | sed 's/  //'); do bash $0 --do-ratify \"\$f\"; done"
}

main "$@"
