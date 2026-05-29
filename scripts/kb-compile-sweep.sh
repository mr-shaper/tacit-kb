#!/bin/bash
# kb-compile-sweep.sh — KB compile pipeline orchestrator (keystone)
# discover → prepare → enqueue → batch
#
# Flow:
#   1. discover: kb.py compile --all [--domain D] → list uncompiled raw files
#   2. prepare:  kb.py compile --prepare "<raw_relative_path>" --domain D → prompt
#   3. enqueue:  compile_queue.py --enqueue <prompt_file> --slug <slug>
#   4. batch:    kb-batch-compile.sh --limit N → pop queue → LLM → ratify/
#
# Bug1 guard: slug taken from filename (raw/<domain>/<file>.md → strip raw/<domain>/ prefix)
#             NOT from title (title may contain multibyte chars / spaces / special chars)
# Bug2 guard: slug includes subdir (sync-ops/2026-05-20-xxx.md, not just basename)
#
# Invariant #1: no auto-write — only enqueue+batch staging; write requires manual ratify
# R18 atomic: prompt temp files use mktemp + trap + size check + atomic usage
#
# Usage:
#   bash kb-compile-sweep.sh                     sweep all domains, limit=100
#   bash kb-compile-sweep.sh --dry-run           only discover and report count, 0 LLM calls
#   bash kb-compile-sweep.sh --limit N           enqueue+batch at most N items
#   bash kb-compile-sweep.sh --domain D          process only specified domain
#   bash kb-compile-sweep.sh --dry-run --domain ai-systems

set -euo pipefail

# ────────────────────────────────────────────────────────
# Path constants
# ────────────────────────────────────────────────────────
SCRIPTS_DIR="$HOME/.claude/scripts"
TACIT_KB_SCRIPTS="$HOME/.claude/plugins/tacit-kb/scripts"
KB_PY="$TACIT_KB_SCRIPTS/kb.py"
QUEUE_PY="$TACIT_KB_SCRIPTS/compile_queue.py"
LOG_FILE="$HOME/.claude/logs/kb-compile-sweep.log"
mkdir -p "$(dirname "$LOG_FILE")"
ICLOUD_AI="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"

# Single-host KB_DIR (public single-machine edition); TACIT_KB_DIR env override for Linux/custom paths
KB_DIR="${TACIT_KB_DIR:-$ICLOUD_AI/knowledge-base}"

QUEUE_DIR="$KB_DIR/.queue"
RATIFY_DIR="$QUEUE_DIR/ratify"

# Python interpreter: venv preferred, fallback system python3
VENV_PYTHON="$HOME/.venvs/tacit-kb/bin/python3"
if [ -x "$VENV_PYTHON" ]; then
    PYTHON="$VENV_PYTHON"
else
    PYTHON="python3"
fi

# ────────────────────────────────────────────────────────
# Logging
# ────────────────────────────────────────────────────────
log() {
    local ts
    ts=$(date '+%Y-%m-%d %H:%M:%S')
    echo "[$ts] $*" | tee -a "$LOG_FILE"
}

# ────────────────────────────────────────────────────────
# Argument parsing
# ────────────────────────────────────────────────────────
DRY_RUN=false
LIMIT=100
DOMAIN_ARG=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)    DRY_RUN=true; shift ;;
        --limit)      LIMIT="$2"; shift 2 ;;
        --domain)     DOMAIN_ARG="$2"; shift 2 ;;
        -h|--help)
            grep '^#' "$0" | head -30 | sed 's/^# //'
            exit 0
            ;;
        *) echo "Unknown argument: $1" >&2; exit 1 ;;
    esac
done

# ────────────────────────────────────────────────────────
# R18: prompt temp file mktemp + trap cleanup
# ────────────────────────────────────────────────────────
TMPFILE=""
cleanup_tmp() {
    if [ -n "$TMPFILE" ]; then
        rm -f "$TMPFILE"
    fi
    return 0
}
trap 'cleanup_tmp' EXIT INT TERM HUP

# ────────────────────────────────────────────────────────
# Backlog guard
# ────────────────────────────────────────────────────────
ratify_backlog=0
if [ -d "$RATIFY_DIR" ]; then
    ratify_backlog=$(find "$RATIFY_DIR" -maxdepth 1 -name "*.json" 2>/dev/null | wc -l | tr -d ' ')
fi

if [ "$ratify_backlog" -gt 50 ]; then
    log "⚠️  [BACKLOG-GUARD] ratify backlog $ratify_backlog >50, drain first before compiling, skipping LLM calls" >&2
    echo "⚠️  ratify backlog $ratify_backlog>50: forcing --dry-run mode, no LLM calls" >&2
    DRY_RUN=true
fi

# ────────────────────────────────────────────────────────
# Step 1: discover uncompiled
# ────────────────────────────────────────────────────────
log "=== kb-compile-sweep start (dry-run=$DRY_RUN, limit=$LIMIT, domain=${DOMAIN_ARG:-all}) ==="

DISCOVER_ARGS="--all"
# Note: kb.py compile --all --domain D does NOT filter output by domain.
# We post-filter by domain ourselves after capturing all paths.
[ -n "$DOMAIN_ARG" ] && DISCOVER_ARGS="$DISCOVER_ARGS --domain $DOMAIN_ARG"

# Capture discover output (including stderr; kb.py reports go to stdout)
DISCOVER_OUT=$("$PYTHON" "$KB_PY" compile $DISCOVER_ARGS 2>&1) || true

# Extract raw/ path lines from output (format: "    raw/<domain>/<file>.md")
# If --domain specified, post-filter to only keep that domain's paths
if [ -n "$DOMAIN_ARG" ]; then
    RAW_PATHS=$(echo "$DISCOVER_OUT" | grep -E "^\s+raw/${DOMAIN_ARG}/" | sed 's/^[[:space:]]*//' | head -n "$LIMIT") || true
else
    RAW_PATHS=$(echo "$DISCOVER_OUT" | grep -E '^\s+raw/' | sed 's/^[[:space:]]*//' | head -n "$LIMIT") || true
fi

if [ -z "$(echo "$RAW_PATHS" | tr -d '[:space:]')" ]; then
    total=0
else
    total=$(echo "$RAW_PATHS" | grep -c . 2>/dev/null) || total=0
fi

log "discover: found $total uncompiled (limit=$LIMIT)"

if [ "$DRY_RUN" = true ]; then
    echo ""
    echo "=== DRY-RUN REPORT ==="
    echo "Uncompiled count: $total"
    if [ "$total" -gt 0 ]; then
        echo ""
        echo "Item list (slug format: <domain>__<raw_slug>):"
        echo "$RAW_PATHS" | while IFS= read -r raw_path; do
            [ -z "$raw_path" ] && continue
            _d=$(echo "$raw_path" | cut -d'/' -f2)
            _rs=$(echo "$raw_path" | sed "s|^raw/${_d}/||")
            _slug="${_d}__${_rs}"
            echo "  slug=$_slug  (path=$raw_path)"
        done
    fi
    echo ""
    echo "0 LLM calls (--dry-run mode)"
    log "dry-run complete, 0 LLM calls"
    exit 0
fi

if [ "$total" -eq 0 ]; then
    log "All items already compiled, no sweep needed"
    echo "✅ All items already compiled, no sweep needed"
    exit 0
fi

# ────────────────────────────────────────────────────────
# Step 2+3: prepare → enqueue (per item)
# ────────────────────────────────────────────────────────
enqueue_count=0
skip_count=0

while IFS= read -r raw_path; do
    [ -z "$raw_path" ] && continue

    # Extract domain: raw/<domain>/... → take 2nd segment
    domain=$(echo "$raw_path" | cut -d'/' -f2)
    [ -z "$domain" ] && { log "WARN: cannot extract domain from $raw_path, skipping"; ((skip_count++)) || true; continue; }

    # Bug1+Bug2+Fix3: slug = <domain>__<raw_slug> (includes subdir)
    # --do-ratify splits by __ to get domain vs raw_slug (kb-batch-compile.sh:419-420)
    # e.g. raw/ai-systems/sync-ops/2026-05-20-xxx.md → ai-systems__sync-ops/2026-05-20-xxx.md
    # e.g. raw/ai-systems/2026-05-25-xxx.md          → ai-systems__2026-05-25-xxx.md
    raw_slug=$(echo "$raw_path" | sed "s|^raw/${domain}/||")
    slug="${domain}__${raw_slug}"
    [ -z "$slug" ] && { log "WARN: slug is empty from $raw_path, skipping"; ((skip_count++)) || true; continue; }

    log "prepare: $raw_path (domain=$domain, slug=$slug)"

    # R18 ①: mktemp (macOS-portable, TMPDIR-aware)
    TMPFILE=$(mktemp "${TMPDIR:-/tmp}/kb-sweep-prompt-XXXXXX")

    # Step 2: prepare → write to temp file
    if ! "$PYTHON" "$KB_PY" compile --prepare "$raw_path" --domain "$domain" > "$TMPFILE" 2>&1; then
        log "WARN: prepare failed ($raw_path), skipping"
        rm -f "$TMPFILE"; TMPFILE=""
        ((skip_count++)) || true
        continue
    fi

    # R18 ③: size > 0 check
    if [ ! -s "$TMPFILE" ]; then
        log "WARN: prepare output empty ($raw_path), skipping"
        rm -f "$TMPFILE"; TMPFILE=""
        ((skip_count++)) || true
        continue
    fi

    # Verify contains ===SUMMARY_BEGIN=== (prepare contract validation)
    if ! grep -q "===SUMMARY_BEGIN===" "$TMPFILE" 2>/dev/null; then
        log "WARN: prepare output missing ===SUMMARY_BEGIN=== ($raw_path), skipping"
        rm -f "$TMPFILE"; TMPFILE=""
        ((skip_count++)) || true
        continue
    fi

    # Step 3: enqueue
    if "$PYTHON" "$QUEUE_PY" --enqueue "$TMPFILE" --slug "$slug" 2>&1 | tee -a "$LOG_FILE"; then
        log "enqueued: slug=$slug"
        ((enqueue_count++)) || true
    else
        log "WARN: enqueue failed ($slug), skipping"
        ((skip_count++)) || true
    fi

    # cleanup tmp (trap also cleans up, this is an early cleanup)
    rm -f "$TMPFILE"; TMPFILE=""

done <<< "$RAW_PATHS"

log "enqueue complete: $enqueue_count succeeded, $skip_count skipped"

# ────────────────────────────────────────────────────────
# Step 4: batch compile (only when new items enqueued)
# ────────────────────────────────────────────────────────
if [ "$enqueue_count" -gt 0 ]; then
    log "batch: calling kb-batch-compile.sh --limit $LIMIT"
    bash "$SCRIPTS_DIR/kb-batch-compile.sh" --limit "$LIMIT" 2>&1 | tee -a "$LOG_FILE" || {
        log "WARN: kb-batch-compile.sh exited abnormally (exit=$?)"
    }
else
    log "No new enqueues, skipping batch"
fi

log "=== kb-compile-sweep complete: processed=$enqueue_count, skipped=$skip_count ==="
echo ""
echo "=== SWEEP COMPLETE ==="
echo "Processed: $enqueue_count items enqueued → batch"
echo "Skipped: $skip_count items"
echo "Log: $LOG_FILE"
