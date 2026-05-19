#!/usr/bin/env bash
# tacit-kb bootstrap.sh — One-shot installer for new machines
# Installs all prerequisites + tacit-kb entities in 10 steps.
# Usage: bash bootstrap.sh
#
# Prerequisites handled:
#   1. Precheck: macOS / brew / git / npm
#   2. Claude Code CLI install/update
#   3. Obsidian.app (if missing, via brew cask)
#   4. Obsidian CLI (Yakitrak obsidian-cli, 3-path fallback)
#   5. Python 3.11+ (via brew if missing)
#   6. Create venv ~/.venvs/tacit-kb + pip install deps
#   7. Copy/symlink plugins + skills + scripts to ~/.claude/
#   8. ZAI_EMBED_API_KEY + ZAI_CODING_API_KEY setup (required for cloud mode)
#   9. Run doctor.sh → verify all checks pass
#  10. Print welcome guide (CHEATSHEET)

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$HOME/.venvs/tacit-kb"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'
BOLD='\033[1m'

say()    { echo -e "$1"; }
warn()   { echo -e "${YELLOW}⚠ WARN${NC}: $1"; }
fail()   { echo -e "${RED}✗ FAIL${NC}: $1"; exit 1; }
banner() { say "\n${BLUE}${BOLD}── Step $1: $2 ──${NC}"; }

say "${BOLD}=== tacit-kb bootstrap.sh ===${NC}"
say "One-shot installer for new machines"
say "Repo: $REPO_ROOT"
say ""

# ── Step 1: Precheck ─────────────────────────────────────────────────────────
banner "1/10" "Precheck: macOS / brew / git / npm"

OS="$(uname -s)"
case "$OS" in
  Darwin) say "✓ macOS detected" ;;
  Linux)  say "✓ Linux detected (Ubuntu/Debian recommended)" ;;
  *)      warn "Untested OS: $OS — proceeding but may need manual steps" ;;
esac

for tool in git; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    fail "$tool not found — install Xcode Command Line Tools: xcode-select --install"
  fi
  say "✓ $tool found"
done

if [[ "$OS" == "Darwin" ]] && ! command -v brew >/dev/null 2>&1; then
  warn "Homebrew not found — some steps may require manual install"
  say "Install Homebrew: /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
fi

# ── Step 2: Claude Code CLI ──────────────────────────────────────────────────
banner "2/10" "Claude Code CLI install/update"
if command -v claude >/dev/null 2>&1; then
  say "✓ Claude Code already installed: $(claude --version 2>/dev/null || echo 'ok')"
else
  if command -v npm >/dev/null 2>&1; then
    say "Installing Claude Code via npm..."
    npm install -g @anthropic-ai/claude-code || fail "npm install failed — check Node.js installation"
    say "✓ Claude Code installed"
  else
    fail "npm not found — install Node.js 18+ from nodejs.org then re-run"
  fi
fi

# ── Step 3: Obsidian.app ─────────────────────────────────────────────────────
banner "3/10" "Obsidian.app (KB reader, required for vault operations)"
if [[ "$OS" == "Darwin" ]]; then
  if [ -d "/Applications/Obsidian.app" ]; then
    say "✓ Obsidian.app found"
  else
    if command -v brew >/dev/null 2>&1; then
      say "Installing Obsidian via brew cask..."
      brew install --cask obsidian || warn "brew install obsidian failed — install manually from obsidian.md"
    else
      warn "Obsidian not found and brew unavailable — install manually: https://obsidian.md/download"
    fi
  fi
else
  say "Linux: install Obsidian via AppImage from obsidian.md/download"
fi

# ── Step 4: Obsidian CLI (Yakitrak) ──────────────────────────────────────────
banner "4/10" "Obsidian CLI (Yakitrak/obsidian-cli) — 3-path fallback"
OBSIDIAN_CLI_OK=false

# Path 1: npm global install
if command -v obsidian-cli >/dev/null 2>&1 || command -v obs >/dev/null 2>&1; then
  say "✓ Obsidian CLI already installed"
  OBSIDIAN_CLI_OK=true
fi

if ! $OBSIDIAN_CLI_OK && command -v npm >/dev/null 2>&1; then
  say "Trying npm install obsidian-cli..."
  npm install -g obsidian-cli 2>/dev/null && OBSIDIAN_CLI_OK=true && say "✓ obsidian-cli installed via npm"
fi

# Path 2: brew tap (Yakitrak)
if ! $OBSIDIAN_CLI_OK && command -v brew >/dev/null 2>&1; then
  say "Trying brew install Yakitrak/obs/obs..."
  brew tap Yakitrak/obs 2>/dev/null && brew install obs 2>/dev/null && OBSIDIAN_CLI_OK=true && say "✓ obs installed via brew"
fi

# Path 3: build from source
if ! $OBSIDIAN_CLI_OK; then
  warn "Obsidian CLI is a prerequisite for KB vault operations. Install manually:"
  say "  npm install -g obsidian-cli"
  say "  OR: brew tap Yakitrak/obs && brew install obs"
  say "  OR: build from source at github.com/Yakitrak/obsidian-cli"
fi

# ── Step 5: Python 3.11+ ────────────────────────────────────────────────────
banner "5/10" "Python 3.11+"
if command -v python3 >/dev/null 2>&1; then
  pyver=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "0.0")
  major="${pyver%%.*}"
  minor="${pyver#*.}"
  if [ "${major}" -ge 3 ] && [ "${minor}" -ge 11 ] 2>/dev/null; then
    say "✓ Python $pyver found"
  else
    warn "Python $pyver found but 3.11+ required"
    if command -v brew >/dev/null 2>&1; then
      say "Installing python@3.11 via brew..."
      brew install python@3.11 || fail "brew install python@3.11 failed"
    else
      fail "Python 3.11+ required — install manually from python.org"
    fi
  fi
else
  fail "python3 not found — install Python 3.11+ from python.org"
fi

# ── Step 6: Create venv ~/.venvs/tacit-kb + pip install deps ─────────────────
banner "6/10" "Create venv ~/.venvs/tacit-kb + pip install deps"
mkdir -p "$HOME/.venvs"
if [ ! -d "$VENV" ]; then
  say "Creating venv..."
  python3 -m venv "$VENV" || fail "venv creation failed"
fi
say "Installing dependencies..."
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r "$REPO_ROOT/plugins/tacit-kb/requirements.txt" || \
  fail "pip install failed — check requirements.txt and network connectivity"
say "✓ venv + deps installed"

# ── Step 7: Install plugins + skills + scripts → ~/.claude/ ───────────────────
banner "7/10" "Install tacit-kb entities to ~/.claude/"
bash "$REPO_ROOT/install.sh" --force
say "✓ Installation complete"

# ── Step 8: ZAI key setup (required for cloud mode) ──────────────────────────
banner "8/10" "ZAI key setup — BigModel cloud embedding + GLM Coding LLM"
say "tacit-kb cloud mode requires TWO separate API keys (sprint-14 split,律 #7):"
say "  ZAI_EMBED_API_KEY  — BigModel main 按量 key (bigmodel.cn) for embedding-3"
say "  ZAI_CODING_API_KEY — GLM Coding Plan key (bigmodel.cn/api/coding) for GLM-4.7 LLM"
say ""
say "Without these keys, tacit-kb runs in local-only mode (BM25 sparse, no cloud compile)."
say "Recommended: use layered env.sh stored at ~/.config/tacit-kb/env.sh (perm 600)."
say ""
say "Example env.sh:"
say "  export ZAI_EMBED_API_KEY=\"<your-bigmodel-main-key>\""
say "  export ZAI_CODING_API_KEY=\"<your-coding-plan-key>\""
say ""
say "Then add to your shell profile:"
say "  echo '[ -f \"\$HOME/.config/tacit-kb/env.sh\" ] && source \"\$HOME/.config/tacit-kb/env.sh\"' >> ~/.zshrc"
say ""

# Check for already-configured split keys
_embed_ok=0
_coding_ok=0
[ -n "${ZAI_EMBED_API_KEY:-}" ] && _embed_ok=1
[ -n "${ZAI_CODING_API_KEY:-}" ] && _coding_ok=1

# Fallback: check if layered env.sh exists and source it
if [ -f "$HOME/.config/tacit-kb/env.sh" ]; then
  # shellcheck source=/dev/null
  source "$HOME/.config/tacit-kb/env.sh"
  [ -n "${ZAI_EMBED_API_KEY:-}" ] && _embed_ok=1
  [ -n "${ZAI_CODING_API_KEY:-}" ] && _coding_ok=1
fi

if [ "$_embed_ok" -eq 1 ] && [ "$_coding_ok" -eq 1 ]; then
  say "✓ ZAI_EMBED_API_KEY and ZAI_CODING_API_KEY already set — cloud mode ready"
else
  [ "$_embed_ok" -eq 0 ] && warn "ZAI_EMBED_API_KEY not set (embedding-3 disabled)"
  [ "$_coding_ok" -eq 0 ] && warn "ZAI_CODING_API_KEY not set (GLM-4.7 compile disabled)"
  say "See README §Quick-Start for layered env.sh setup instructions."
fi

# ── Step 9: Run doctor.sh ─────────────────────────────────────────────────────
banner "9/10" "Run doctor.sh — verify all components"
bash "$REPO_ROOT/doctor.sh" || warn "Some doctor checks failed — see output above"

# ── Step 10: Welcome guide ────────────────────────────────────────────────────
banner "10/10" "Welcome to tacit-kb!"
say ""
say "${BOLD}=== QUICK START CHEATSHEET ===${NC}"
say ""
say "# Ingest a document into your KB:"
say "  bash ~/.claude/scripts/kb-ingest-compile.sh <path/to/doc.md> <domain>"
say ""
say "# Query your KB:"
say "  python3 ~/.claude/plugins/tacit-kb/scripts/kb.py query \"your question\" --domain ai-systems --top 5"
say ""
say "# Check KB status:"
say "  python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status"
say ""
say "# Run doctor again anytime:"
say "  bash doctor.sh"
say ""
say "# Activate venv for manual use:"
say "  source ~/.venvs/tacit-kb/bin/activate"
say ""
say "See docs/ONBOARDING.md for the full walkthrough."
say ""
say "${GREEN}${BOLD}✓ Bootstrap complete! tacit-kb is ready.${NC}"
