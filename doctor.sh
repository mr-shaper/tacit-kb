#!/usr/bin/env bash
# tacit-kb DOCTOR — health check script
# Checks all required components for tacit-kb to function correctly.
# Usage: bash doctor.sh
# Exit code: number of FAIL items (0 = all OK)
#
# Checks:
#   1. Claude Code CLI (claude command)
#   2. Python 3.11+ + venv ~/.venvs/tacit-kb + core deps
#   3. Obsidian CLI (obsidian-cli / obs)
#   4. Required CLI tools (jq, git)
#   5. jq parse of plugins/tacit-kb installation
#   6a. ZAI_EMBED_API_KEY env var (BigModel main key — embedding-3, required for cloud)
#   6b. ZAI_CODING_API_KEY env var (GLM Coding Plan key — GLM-4.7, required for cloud compile)

set -uo pipefail

PASS=0
FAIL=0
WARN=0

# Absolute path to installed plugin (used in FIX instructions so they work from any cwd)
PLUGIN_INSTALL_PATH="$HOME/.claude/plugins/tacit-kb"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

check_pass() { echo -e "${GREEN}✓ PASS${NC}: $1"; PASS=$((PASS+1)); }
check_fail() { echo -e "${RED}✗ FAIL${NC}: $1"; echo "  FIX: $2"; FAIL=$((FAIL+1)); }
check_warn() { echo -e "${YELLOW}⚠ WARN${NC}: $1"; echo "  NOTE: $2"; WARN=$((WARN+1)); }

echo "=== tacit-kb DOCTOR ==="
echo "Date: $(date)"
echo "Machine: $(hostname) | Date: $(date '+%Y-%m-%d %H:%M:%S')"
echo ""

# ── Check 1: Claude Code CLI ──────────────────────────────────────────────────
echo "## Check 1: Claude Code CLI"
if command -v claude >/dev/null 2>&1; then
  ver=$(claude --version 2>/dev/null || echo "unknown")
  check_pass "Claude Code CLI found: $ver"
else
  check_fail "Claude Code CLI NOT FOUND" \
    "Install: npm install -g @anthropic-ai/claude-code (requires Node.js 18+)"
fi
echo ""

# ── Check 2: Python 3.11+ + venv + core deps ─────────────────────────────────
echo "## Check 2: Python 3.11+ + venv ~/.venvs/tacit-kb + core deps"
if command -v python3 >/dev/null 2>&1; then
  pyver=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "0.0")
  major="${pyver%%.*}"
  minor="${pyver#*.}"
  if [ "${major}" -ge 3 ] && [ "${minor}" -ge 11 ] 2>/dev/null; then
    if [ -d "$HOME/.venvs/tacit-kb" ]; then
      venv_py="$HOME/.venvs/tacit-kb/bin/python"
      if [ -x "$venv_py" ]; then
        # Check core deps
        if "$venv_py" -c "import yaml, pathlib, json, re, hashlib, sqlite3" 2>/dev/null; then
          check_pass "Python $pyver + venv ~/.venvs/tacit-kb + (yaml, fastembed) OK"
        else
          check_fail "venv exists but missing core deps (yaml/etc)" \
            "Run: source ~/.venvs/tacit-kb/bin/activate && pip install -r $PLUGIN_INSTALL_PATH/requirements.txt"
        fi
      else
        check_fail "venv exists but python binary missing" \
          "Recreate: rm -rf ~/.venvs/tacit-kb && python3 -m venv ~/.venvs/tacit-kb && source ~/.venvs/tacit-kb/bin/activate && pip install -r $PLUGIN_INSTALL_PATH/requirements.txt"
      fi
    else
      check_fail "venv ~/.venvs/tacit-kb NOT FOUND" \
        "Create: python3 -m venv ~/.venvs/tacit-kb && source ~/.venvs/tacit-kb/bin/activate && pip install -r $PLUGIN_INSTALL_PATH/requirements.txt"
    fi
  else
    check_fail "Python $pyver found but need >= 3.11" \
      "Install: brew install python@3.11 (macOS) or apt install python3.11 (Ubuntu)"
  fi
else
  check_fail "python3 NOT FOUND" \
    "Install: brew install python@3.11 (macOS) or apt install python3.11 (Ubuntu)"
fi
echo ""

# ── Check 3: Obsidian CLI ─────────────────────────────────────────────────────
echo "## Check 3: Obsidian CLI (obsidian-cli or obs)"
OBSIDIAN_CLI=""
if command -v obsidian-cli >/dev/null 2>&1; then
  OBSIDIAN_CLI="obsidian-cli"
elif command -v obs >/dev/null 2>&1; then
  OBSIDIAN_CLI="obs"
fi

if [ -n "$OBSIDIAN_CLI" ]; then
  obs_ver=$($OBSIDIAN_CLI --version 2>/dev/null || echo "installed")
  check_pass "Obsidian CLI ($OBSIDIAN_CLI) found: $obs_ver"
else
  check_fail "Obsidian CLI NOT FOUND (obsidian-cli or obs)" \
    "Install: npm install -g obsidian-cli (or: brew install Yakitrak/obs/obs)"
fi
echo ""

# ── Check 4: Required CLI tools ───────────────────────────────────────────────
echo "## Check 4: Required CLI tools (jq, git)"
ALL_TOOLS_OK=true
for tool in jq git; do
  if command -v "$tool" >/dev/null 2>&1; then
    ver=$($tool --version 2>/dev/null | head -1 || echo "ok")
    echo "  ✓ $tool: $ver"
  else
    echo -e "  ${RED}✗ $tool NOT FOUND${NC}"
    ALL_TOOLS_OK=false
  fi
done
if $ALL_TOOLS_OK; then
  check_pass "jq + git all present"
else
  check_fail "One or more required tools missing" \
    "Install missing tools: brew install jq git (macOS) or apt install jq git (Ubuntu)"
fi
echo ""

# ── Check 5: tacit-kb plugin install check ────────────────────────────────────
echo "## Check 5: tacit-kb plugin installation"
PLUGIN_DIR="$HOME/.claude/plugins/tacit-kb"
if [ -d "$PLUGIN_DIR" ]; then
  if [ -f "$PLUGIN_DIR/scripts/kb.py" ]; then
    check_pass "tacit-kb plugin installed at $PLUGIN_DIR"
  else
    check_fail "Plugin dir exists but kb.py missing" \
      "Re-run install: bash install.sh"
  fi
else
  check_warn "tacit-kb not yet installed to ~/.claude/" \
    "Run: bash install.sh  (or bash bootstrap.sh for full setup)"
fi
echo ""

# ── Check 6a: ZAI_EMBED_API_KEY env ──────────────────────────────────────────
echo "## Check 6a [REQUIRED for cloud]: ZAI_EMBED_API_KEY — BigModel embedding-3"
# Source layered env.sh if present (律 #5 — zsh snapshot 不 inherit)
[ -f "$HOME/.config/tacit-kb/env.sh" ] && source "$HOME/.config/tacit-kb/env.sh"
if [ -n "${ZAI_EMBED_API_KEY:-}" ]; then
  masked_embed="${ZAI_EMBED_API_KEY:0:8}..."
  check_pass "ZAI_EMBED_API_KEY present (embedding-3 enabled, key: ${masked_embed})"
else
  check_warn "ZAI_EMBED_API_KEY not set — cloud embedding-3 disabled (local BM25 only)" \
    "To enable: set ZAI_EMBED_API_KEY in ~/.config/tacit-kb/env.sh (perm 600). See README §Quick-Start."
fi
echo ""

# ── Check 6b: ZAI_CODING_API_KEY env ─────────────────────────────────────────
echo "## Check 6b [REQUIRED for cloud]: ZAI_CODING_API_KEY — GLM-4.7 LLM compile"
if [ -n "${ZAI_CODING_API_KEY:-}" ]; then
  masked_coding="${ZAI_CODING_API_KEY:0:8}..."
  check_pass "ZAI_CODING_API_KEY present (GLM-4.7 compile enabled, key: ${masked_coding})"
else
  check_warn "ZAI_CODING_API_KEY not set — GLM-4.7 LLM compile disabled (local-only mode)" \
    "To enable: set ZAI_CODING_API_KEY in ~/.config/tacit-kb/env.sh. Uses GLM Coding Plan endpoint /api/coding/paas/v4."
fi
echo ""

# ── Summary ───────────────────────────────────────────────────────────────────
echo "=================================================="
echo "Summary: $PASS PASS / $FAIL FAIL / $WARN WARN"
if [ "$FAIL" -eq 0 ]; then
  echo -e "${GREEN}✓ All required checks passed — tacit-kb is healthy!${NC}"
else
  echo -e "${RED}✗ $FAIL check(s) failed — see FIX instructions above.${NC}"
fi
echo "=================================================="

exit $FAIL
