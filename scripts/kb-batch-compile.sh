#!/bin/bash
# kb-batch-compile.sh — tacit-kb batch compile: .queue/ → LLM → ratify → write
#
# Flow:
#   1. Fetch head N prompt slugs from .queue/ (compile_queue.py --list)
#   2. For each slug: pop prompt → call LLM (ZAI_CODING_API_KEY) → stage to .queue/ratify/<slug>.json
#   3. Print ratify summary, wait for user ratify (STDIN y/n)  [Invariant #1: no auto-write flag]
#   4. After ratify: kb compile --write --domain D --summary '...' --concepts '[...]' --source slug
#
# Invariant #1 AI-in-the-loop: no auto_write / --auto flag — write stage still requires human/AI ratify
# R18 atomic write (6 sub-rules): all .json staging files use mktemp → trap → size check → validate → atomic mv
#
# Usage:
#   bash kb-batch-compile.sh                     process entire .queue/
#   bash kb-batch-compile.sh --limit 5           process at most 5
#   bash kb-batch-compile.sh --domain ai-systems process specified domain only
#   bash kb-batch-compile.sh --dry-run           preview .queue/ contents, no API call
#   bash kb-batch-compile.sh --list-ratify       list staged JSON files awaiting ratify
#   bash kb-batch-compile.sh --do-ratify <slug>  ratify specified slug → kb compile --write

set -euo pipefail

# ────────────────────────────────────────────────────────
# Path constants
# ────────────────────────────────────────────────────────
TACIT_KB_SCRIPTS="$HOME/.claude/plugins/tacit-kb/scripts"
VENV_PYTHON="$HOME/.venvs/tacit-kb/bin/python3"
KB_PY="$TACIT_KB_SCRIPTS/kb.py"
QUEUE_PY="$TACIT_KB_SCRIPTS/compile_queue.py"
ICLOUD_AI="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"

# KB_DIR: defaults to "knowledge-base". Override via TACIT_KB_DIR env var for
# custom paths or multi-host setups.
KB_DIR="${TACIT_KB_DIR:-$ICLOUD_AI/knowledge-base}"

QUEUE_DIR="$KB_DIR/.queue"
RATIFY_DIR="$QUEUE_DIR/ratify"

# Python interpreter: prefer venv, fallback to system python3
if [ -x "$VENV_PYTHON" ]; then
    PYTHON="$VENV_PYTHON"
else
    PYTHON="python3"
fi

# ────────────────────────────────────────────────────────
# R18 atomic write helpers
# ────────────────────────────────────────────────────────
# ① mktemp (macOS-portable TMPDIR-aware, no -t flag)
# ② trap signal cleanup EXIT INT TERM HUP (4 signal cover)
# ③ size > 0 check
# ④ json validate (python3 json.loads)
# ⑤ atomic mv (os.replace = rename(2))
# ⑥ same-source sub script full audit — this script is the sole write path

r18_atomic_write_json() {
    local target="$1"
    local content="$2"

    # ① mktemp — same filesystem guarantees rename(2) atomicity
    local tmpdir
    tmpdir=$(dirname "$target")
    mkdir -p "$tmpdir"
    local TMPFILE
    TMPFILE=$(mktemp "${tmpdir}/.ratify-XXXXXX.tmp")

    # ② trap signal cleanup (4 signals)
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
# LLM call (ZAI_CODING_API_KEY)
# ────────────────────────────────────────────────────────
# Input:  prompt text (from .queue/<slug>.prompt)
# Output: raw LLM response text to stdout
# Error:  returns non-zero exit code on API failure

call_glm() {
    local prompt_text="$1"

    if [ -z "${ZAI_CODING_API_KEY:-}" ]; then
        echo "[ERROR] ZAI_CODING_API_KEY not set — cannot call LLM API" >&2
        return 1
    fi

    local api_url="https://open.bigmodel.cn/api/coding/paas/v4/chat/completions"

    # Build JSON payload via Python to safely handle shell special chars
    local payload
    payload=$("$PYTHON" - "$prompt_text" << 'PYEOF'
import sys, json, os

prompt = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
payload = {
    "model": os.environ.get("GLM_MODEL", "glm-4.7"),
    "messages": [
        {
            "role": "system",
            "content": "You are a tacit-kb compile assistant. Output strictly in SUMMARY_JSON: and CONCEPTS_JSON: format, no extra commentary."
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

    # Call LLM API
    local response
    response=$(curl -sS \
        -H "Authorization: Bearer ${ZAI_CODING_API_KEY}" \
        -H "Content-Type: application/json" \
        -d "$payload" \
        "$api_url" \
        --max-time 120)

    local exit_code=$?
    if [ $exit_code -ne 0 ]; then
        echo "[ERROR] curl failed (exit=$exit_code)" >&2
        return 1
    fi

    # Extract content field
    local content
    content=$("$PYTHON" -c "
import sys, json
r = json.loads(sys.stdin.read())
if 'choices' in r and r['choices']:
    print(r['choices'][0]['message']['content'])
else:
    print('[ERROR] invalid response: ' + json.dumps(r)[:200], file=sys.stderr)
    sys.exit(1)
" <<< "$response")

    echo "$content"
}

# ────────────────────────────────────────────────────────
# Parse LLM response → extract SUMMARY_JSON + CONCEPTS_JSON
# ────────────────────────────────────────────────────────
parse_llm_response() {
    local response_text="$1"
    # Extract two JSON blocks, output as {"summary": ..., "concepts": ...}
    #
    # Triple-path dual-compat parser:
    #   Path 1 (primary):  ===SUMMARY_BEGIN=== / ===SUMMARY_END=== separator
    #   Path 2 (fallback): legacy SUMMARY_JSON: / CONCEPTS_JSON: marker
    #   Path 3 (fallback): balanced bracket scan — first {…} + first […] (worst-case LLM drift)
    #
    # Bug 1 fix: strip outer ```json...``` fence wrapping entire response first
    # Bug 2 fix: no re.MULTILINE so \Z = true end-of-string (catches last CONCEPTS_JSON block)
    "$PYTHON" - "$response_text" << 'PYEOF'
import sys, json, re

text = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()

def strip_outer_fence(text):
    """Strip outer ```json...``` or ```...``` fence wrapping entire response."""
    stripped = text.strip()
    m = re.match(r'^```[a-zA-Z]*\s*\n([\s\S]*?)\n```\s*$', stripped)
    if m:
        return m.group(1)
    return text

def extract_json_block(text, marker):
    """Extract JSON block after a legacy marker line."""
    text = strip_outer_fence(text)
    pattern = rf'{re.escape(marker)}\s*\n([\s\S]*?)(?=\nCONCEPTS_JSON:|\nSUMMARY_JSON:|\n---|\Z)'
    m = re.search(pattern, text)
    if m:
        block = m.group(1).strip()
        block = re.sub(r'^```(?:json)?\s*', '', block)
        block = re.sub(r'\s*```\s*$', '', block)
        return block.strip()
    return None

def extract_separator_block(text, begin_marker, end_marker):
    """Path 1: extract content between ===BEGIN=== / ===END=== separator lines."""
    text = strip_outer_fence(text)
    pattern = re.escape(begin_marker) + r'\s*\n([\s\S]*?)\n' + re.escape(end_marker)
    m = re.search(pattern, text)
    if m:
        block = m.group(1).strip()
        block = re.sub(r'^```(?:json)?\s*', '', block)
        block = re.sub(r'\s*```\s*$', '', block)
        return block.strip()
    return None

def parse_balanced(text, open_char, close_char):
    """Path 3: scan text for first balanced {…} or […] JSON block.

    State machine handles strings (skip brackets inside strings, handle escapes).
    Returns the matched substring, or None if not found.
    """
    start = None
    counter = 0
    in_string = False
    escape_next = False

    for i, ch in enumerate(text):
        if escape_next:
            escape_next = False
            continue
        if in_string:
            if ch == '\\':
                escape_next = True
            elif ch == '"':
                in_string = False
            continue
        # outside string
        if ch == '"':
            in_string = True
            continue
        if ch == open_char:
            if start is None:
                start = i
            counter += 1
        elif ch == close_char:
            if start is not None:
                counter -= 1
                if counter == 0:
                    return text[start:i+1]
    return None

# ── Path 1: separator format ──────────────────────────────────────────────────
summary_str = extract_separator_block(text, "===SUMMARY_BEGIN===", "===SUMMARY_END===")
concepts_str = extract_separator_block(text, "===CONCEPTS_BEGIN===", "===CONCEPTS_END===")

path_used = "path1_separator"

# ── Path 2: legacy marker format ─────────────────────────────────────────────
if not summary_str or not concepts_str:
    summary_str = extract_json_block(text, "SUMMARY_JSON:")
    concepts_str = extract_json_block(text, "CONCEPTS_JSON:")
    path_used = "path2_legacy_marker"

# ── Path 3: balanced bracket fallback ────────────────────────────────────────
if not summary_str or not concepts_str:
    clean = strip_outer_fence(text)
    summary_str = parse_balanced(clean, '{', '}')
    if summary_str:
        obj_end = clean.find(summary_str) + len(summary_str)
        concepts_str = parse_balanced(clean[obj_end:], '[', ']')
    else:
        concepts_str = parse_balanced(clean, '[', ']')
    path_used = "path3_balanced_bracket"

if not summary_str or not concepts_str:
    print("[ERROR] Failed to extract SUMMARY_JSON/CONCEPTS_JSON (all 3 paths failed)", file=sys.stderr)
    print(f"Response excerpt: {text[:300]}", file=sys.stderr)
    sys.exit(1)

try:
    summary = json.loads(summary_str)
    concepts = json.loads(concepts_str)
except json.JSONDecodeError as e:
    print(f"[ERROR] JSON parse failed ({path_used}): {e}", file=sys.stderr)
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
    echo "  Ratify preview: $slug"
    echo "═══════════════════════════════════════════════════════════"
    "$PYTHON" - "$ratify_file" << 'PYEOF'
import sys, json

f = sys.argv[1]
with open(f) as fh:
    data = json.load(fh)

summary = json.loads(data.get("summary", "{}"))
concepts = json.loads(data.get("concepts", "[]"))

print(f"  focal awareness   : {summary.get('focal', '(none)')}")
print(f"  subsidiary        : {', '.join(summary.get('subsidiary', []))[:100]}")
print(f"  concept count     : {len(concepts)}")
if concepts:
    names = [c.get('name', '') for c in concepts[:5]]
    print(f"  concepts (top 5)  : {', '.join(names)}")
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

    # Parse args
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
            *) echo "Unknown arg: $1" >&2; exit 1 ;;
        esac
    done

    # --list-ratify: list pending JSON files in .queue/ratify/
    if [ "$list_ratify" -eq 1 ]; then
        if [ ! -d "$RATIFY_DIR" ] || [ -z "$(ls -A "$RATIFY_DIR" 2>/dev/null)" ]; then
            echo "(no pending ratify files)"
        else
            echo "Pending ratify files:"
            ls "$RATIFY_DIR"/*.json 2>/dev/null | while read -r f; do
                echo "  $(basename "$f" .json)"
            done
        fi
        exit 0
    fi

    # --do-ratify <slug>: run kb compile --write for specified slug
    if [ -n "$do_ratify_slug" ]; then
        local ratify_file="$RATIFY_DIR/${do_ratify_slug}.json"
        if [ ! -f "$ratify_file" ]; then
            echo "[ERROR] ratify file not found: $ratify_file" >&2
            exit 1
        fi

        # Extract domain and source slug (format: <domain>__<raw_slug>)
        local domain="${do_ratify_slug%%__*}"
        local raw_slug="${do_ratify_slug#*__}"
        if [ "$domain" = "$do_ratify_slug" ]; then
            echo "[ERROR] slug format invalid (expected <domain>__<raw_slug>): $do_ratify_slug" >&2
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

        echo "[WRITE] domain=[$domain] slug=$raw_slug"
        "$PYTHON" "$KB_PY" compile \
            --write \
            --domain "$domain" \
            --summary "$summary_json" \
            --concepts "$concepts_json" \
            --source "$raw_slug"

        # Remove staging file after successful ratify
        rm -f "$ratify_file"
        echo "[OK] ratify complete, staging file cleaned: $do_ratify_slug"
        exit 0
    fi

    # ── Main flow: batch LLM calls from .queue/ ───────────────────────────────

    if [ ! -d "$QUEUE_DIR" ]; then
        echo "[INFO] .queue/ directory not found. Run: bash kb-compile-sweep.sh first."
        exit 0
    fi

    # Get queue listing
    local all_slugs
    all_slugs=$("$PYTHON" "$QUEUE_PY" --list --kb-dir "$KB_DIR" 2>/dev/null | grep "^  " | sed 's/^  //' || true)

    if [ -z "$all_slugs" ]; then
        echo "[OK] .queue/ is empty, nothing to compile"
        exit 0
    fi

    # Filter by domain
    if [ -n "$filter_domain" ]; then
        all_slugs=$(echo "$all_slugs" | grep "^${filter_domain}__" || true)
        if [ -z "$all_slugs" ]; then
            echo "[INFO] No prompts in .queue/ for domain=$filter_domain"
            exit 0
        fi
    fi

    # Apply limit
    local slugs
    slugs=$(echo "$all_slugs" | head -n "$limit")
    local total
    total=$(echo "$slugs" | wc -l | tr -d ' ')

    echo "[START] kb-batch-compile: processing $total prompts (limit=$limit)"
    echo "  KB_DIR    : $KB_DIR"
    echo "  RATIFY_DIR: $RATIFY_DIR"
    echo ""

    if [ "$dry_run" -eq 1 ]; then
        echo "[dry-run] Would process slugs:"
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
            echo "  [SKIP] prompt file not found: $slug"
            continue
        fi

        echo "  [PROC] [$((processed+1))/$total] $slug"

        # Read prompt
        local prompt_text
        prompt_text=$(cat "$prompt_file")

        # Call LLM
        local llm_response
        if ! llm_response=$(call_glm "$prompt_text" 2>&1); then
            echo "    [FAIL] LLM call failed: $llm_response"
            ((failed++)) || true
            continue
        fi

        # Parse SUMMARY_JSON + CONCEPTS_JSON
        local parsed_json
        if ! parsed_json=$(parse_llm_response "$llm_response" 2>&1); then
            echo "    [FAIL] parse failed: $parsed_json"
            ((failed++)) || true
            continue
        fi

        # R18 atomic write staging to .queue/ratify/<slug>.json
        local ratify_file="$RATIFY_DIR/${slug}.json"
        if ! r18_atomic_write_json "$ratify_file" "$parsed_json"; then
            echo "    [FAIL] R18 atomic write failed"
            ((failed++)) || true
            continue
        fi

        # Pop from queue
        "$PYTHON" "$QUEUE_PY" --pop --slug "$slug" --kb-dir "$KB_DIR" > /dev/null 2>&1 || true

        # Show ratify preview
        show_ratify_preview "$slug" "$ratify_file"

        echo "    [STAGED] $ratify_file"
        echo "    [NEXT]   bash $0 --do-ratify $slug"
        ((processed++)) || true

    done <<< "$slugs"

    echo ""
    echo "══════════════════════════════════════════════════"
    echo "  Batch compile done: processed=$processed  failed=$failed"
    echo "══════════════════════════════════════════════════"
    echo ""
    echo "[Invariant #1: AI-in-the-loop preserved]"
    echo "  Results staged in $RATIFY_DIR/"
    echo "  Ratify steps (per slug):"
    echo "    bash $0 --list-ratify"
    echo "    bash $0 --do-ratify <slug>"
    echo ""
    echo "  Or bulk approve all:"
    echo "    for f in \$(bash $0 --list-ratify | grep '  ' | sed 's/  //'); do bash $0 --do-ratify \"\$f\"; done"
}

main "$@"
