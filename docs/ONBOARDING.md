# Onboarding Guide

Welcome to tacit-kb! This guide walks you through the 5 steps to get your knowledge base running.

---

## Step 1: Install Prerequisites

Before running bootstrap, ensure you have:

| Tool | Why needed | Install |
|------|-----------|---------|
| Node.js 18+ | Claude Code CLI requires it | https://nodejs.org |
| Homebrew (macOS) | Easiest path for most deps | https://brew.sh |
| Git | Clone the repo | Usually pre-installed |

On macOS:
```bash
# Install Homebrew (if not present)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install Node.js
brew install node
```

---

## Step 2: Clone and Bootstrap

```bash
git clone https://github.com/<your-github-username>/tacit-kb.git
cd tacit-kb
bash bootstrap.sh
```

The bootstrap script runs 10 steps automatically:
1. Environment precheck (OS, brew, git, npm)
2. Claude Code CLI install/update
3. Obsidian.app (via brew cask on macOS)
4. Obsidian CLI (npm or brew, 3-path fallback)
5. Python 3.11+ (via brew if missing)
6. Create venv `~/.venvs/tacit-kb` + pip install deps
7. Copy entities to `~/.claude/`
8. ZAI_API_KEY setup (optional — skip for local-only mode)
9. Run doctor.sh to verify
10. Print quick-start cheatsheet

**Expected output**: All 10 steps complete, doctor shows 5/5 PASS (or 4/5 + 1 WARN for ZAI_API_KEY).

---

## Step 3: Configure Your Vault

tacit-kb needs to know where your Obsidian vault is. By default it looks for iCloud:
```
<ICLOUD_DIR>/AI/Claude/knowledge-base/
```

To use a different path, edit `plugins/tacit-kb/scripts/commands/cmd_helpers.py`:
```python
# Change this line to your vault path:
ICLOUD_BASE = Path.home() / "path/to/your/vault"
```

Or set the `KB_VAULT_ROOT` environment variable:
```bash
export KB_VAULT_ROOT="$HOME/my-knowledge-base"
```

---

## Step 4: Ingest Your First Document

```bash
# Ingest a markdown document into the "general" domain
bash ~/.claude/scripts/kb-ingest-compile.sh ~/Documents/my-notes.md general

# Check it was ingested
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status
```

---

## Step 5: Query Your Knowledge Base

```bash
# Search for knowledge
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py query "how to structure knowledge" --top 5

# Extract a decision pattern from your recent AI conversation
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py extract --type decision --write

# Wake up Claude with your cognitive context
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py wakeup
```

---

## What's Next?

- Read [docs/HOW-IT-WORKS.md](HOW-IT-WORKS.md) to understand the 3-layer architecture
- Read [docs/SKILLS.md](SKILLS.md) to discover all available commands
- Run `bash doctor.sh` periodically to catch any drift
- For deep multi-source research (7 sources, 15 dimensions), see the complementary [argus](https://github.com/$USER/argus) project

---

## Optional: Daily Compile Cron

You can schedule `kb-compile-sweep.sh` to automatically enqueue uncompiled raw entries each day. This is optional — the compile step still requires human/AI ratify (Invariant #1), so no writes happen unattended.

```bash
# Open crontab
crontab -e

# Add: run sweep at 6 AM daily (log to ~/tmp/kb-sweep.log)
0 6 * * * bash "$HOME/.claude/scripts/kb-compile-sweep.sh" >> "$HOME/tmp/kb-sweep.log" 2>&1
```

After the cron runs, check and ratify queued items:

```bash
bash ~/.claude/scripts/kb-batch-compile.sh --list-ratify
bash ~/.claude/scripts/kb-ratify-nudge.sh
```

**Note**: The cron only populates `.queue/`. No KB writes happen without explicit `--do-ratify`.

---

## Troubleshooting

**"kb.py: command not found"**
```bash
# Verify installation
ls ~/.claude/plugins/tacit-kb/scripts/kb.py
# Re-run install if missing:
bash install.sh --force
```

**"YAML not available"**
```bash
source ~/.venvs/tacit-kb/bin/activate
pip install PyYAML
```

**"ZAI_API_KEY not set"**
Local-only mode still works — BM25 sparse search runs without the API key. Cloud embedding-3 + GLM-4 compile require the key.

**Doctor check fails**
Run `bash doctor.sh` for specific fix instructions per check item.
