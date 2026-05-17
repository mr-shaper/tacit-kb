#!/usr/bin/env bash
# tacit-kb install.sh — copy/symlink tacit-kb entities to ~/.claude/
# Low-level installer. For full setup (venv, deps, Obsidian CLI), use bootstrap.sh.
# Usage: bash install.sh [--dry-run] [--force]
#
# What this installs:
#   plugins/tacit-kb/           → ~/.claude/plugins/tacit-kb/
#   plugins/compound-selfcheck-plugin/ → ~/.claude/plugins/docsync-v3-mp/plugins/compound-selfcheck-plugin/
#   skills/doc-sync/            → ~/.claude/skills/shelf/doc-sync/
#   skills/sync-ops/            → ~/.claude/skills/shelf/sync-ops/
#   scripts/kb-*.sh             → ~/.claude/scripts/
#   scripts/kb-*.py             → ~/.claude/scripts/

set -uo pipefail

DRY_RUN=false
FORCE=false
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=true ;;
    --force)   FORCE=true ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

say() { echo -e "$1"; }
maybe_cp() {
  local src="$1" dest="$2"
  if $DRY_RUN; then
    say "${YELLOW}[dry-run]${NC} cp -r $src $dest"
  else
    mkdir -p "$(dirname "$dest")"
    cp -r "$src" "$dest"
    say "${GREEN}✓${NC} Installed: $dest"
  fi
}

say "=== tacit-kb install.sh ==="
say "Repo: $REPO_ROOT"
say "Target: $CLAUDE_DIR"
$DRY_RUN && say "${YELLOW}DRY RUN MODE — no files will be changed${NC}"
say ""

# Install tacit-kb plugin
DEST_TACIT="$CLAUDE_DIR/plugins/tacit-kb"
if [ -d "$DEST_TACIT" ] && ! $FORCE; then
  say "⚠ Skip: $DEST_TACIT already exists (use --force to overwrite)"
else
  maybe_cp "$REPO_ROOT/plugins/tacit-kb/" "$DEST_TACIT"
fi

# Install compound-selfcheck-plugin
DEST_CSP="$CLAUDE_DIR/plugins/docsync-v3-mp/plugins/compound-selfcheck-plugin"
if [ -d "$DEST_CSP" ] && ! $FORCE; then
  say "⚠ Skip: $DEST_CSP already exists (use --force to overwrite)"
else
  mkdir -p "$CLAUDE_DIR/plugins/docsync-v3-mp/plugins"
  maybe_cp "$REPO_ROOT/plugins/compound-selfcheck-plugin/" "$DEST_CSP"
fi

# Install skills
for skill in doc-sync sync-ops; do
  DEST_SKILL="$CLAUDE_DIR/skills/shelf/$skill"
  if [ -d "$DEST_SKILL" ] && ! $FORCE; then
    say "⚠ Skip: $DEST_SKILL already exists (use --force to overwrite)"
  else
    maybe_cp "$REPO_ROOT/skills/$skill/" "$DEST_SKILL"
  fi
done

# Install scripts
mkdir -p "$CLAUDE_DIR/scripts"
for script in "$REPO_ROOT/scripts/"*; do
  fname="$(basename "$script")"
  DEST_SCRIPT="$CLAUDE_DIR/scripts/$fname"
  if [ -f "$DEST_SCRIPT" ] && ! $FORCE; then
    say "⚠ Skip: $DEST_SCRIPT already exists (use --force to overwrite)"
  else
    maybe_cp "$script" "$DEST_SCRIPT"
    $DRY_RUN || chmod +x "$DEST_SCRIPT"
  fi
done

# Materialize $HOME literal in fragment.json after copy (R18 律: sed 前先验证 file 存在)
FRAGMENT="$CLAUDE_DIR/plugins/docsync-v3-mp/plugins/compound-selfcheck-plugin/_user-settings-fragment.json"
if [ -f "$FRAGMENT" ] && ! $DRY_RUN; then
  sed -i.bak "s|\\\$HOME|$HOME|g" "$FRAGMENT"
  rm -f "${FRAGMENT}.bak"
  say "${GREEN}✓${NC} Expanded \$HOME in fragment.json → $HOME"
fi

say ""
say "=== Installation complete ==="
say "Run 'bash doctor.sh' to verify everything is working."
say "Or run 'python3 $CLAUDE_DIR/plugins/tacit-kb/scripts/kb.py status' to check KB status."
