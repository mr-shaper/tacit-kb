# DOCTOR — Health Check Guide

`bash doctor.sh` is the self-check script for tacit-kb. Run it after installation and periodically to catch component drift.

---

## Check 1: Claude Code CLI

**What it checks**: `command -v claude` + version string

**Why needed**: tacit-kb is a Claude Code plugin — it requires the Claude Code CLI to be installed and accessible in PATH.

**Expected output**:
```
✓ PASS: Claude Code CLI found: 1.x.x
```

**Fix if FAIL**:
```bash
npm install -g @anthropic-ai/claude-code
# Verify:
claude --version
```

---

## Check 2: Python 3.11+ + venv + core deps

**What it checks**: Python version ≥ 3.11, venv at `~/.venvs/tacit-kb`, core modules importable (yaml, pathlib, json, re, hashlib, sqlite3)

**Why needed**: The tacit-kb backend runs in Python. PyYAML handles frontmatter, sqlite3 handles the vector cache.

**Expected output**:
```
✓ PASS: Python 3.11 + venv ~/.venvs/tacit-kb + (yaml, fastembed) OK
```

**Fix if FAIL**:
```bash
# Install Python 3.11+ (macOS):
brew install python@3.11

# Create venv and install deps:
python3 -m venv ~/.venvs/tacit-kb
source ~/.venvs/tacit-kb/bin/activate
pip install -r plugins/tacit-kb/requirements.txt
```

---

## Check 3: Obsidian CLI

**What it checks**: `command -v obsidian-cli` or `command -v obs` + version

**Why needed**: tacit-kb reads KB vault content via Obsidian CLI for vault operations (wikilink resolution, vault listing). This is a hard prerequisite — without it, KB read operations fall back to degraded mode.

**Expected output**:
```
✓ PASS: Obsidian CLI (obsidian-cli) found: 1.x.x
```

**Fix if FAIL**:
```bash
# Option 1: npm
npm install -g obsidian-cli

# Option 2: brew (Yakitrak tap)
brew tap Yakitrak/obs && brew install obs

# Option 3: build from source
git clone https://github.com/Yakitrak/obsidian-cli.git
cd obsidian-cli && go build -o obs . && mv obs /usr/local/bin/
```

---

## Check 4: Required CLI tools (jq, git)

**What it checks**: `command -v jq` + `command -v git`

**Why needed**:
- `jq`: Used by shell scripts to parse/update JSON (settings.json, manifest.json, KB config)
- `git`: Version control for tracking KB changes; also used by origin detection

**Expected output**:
```
  ✓ jq: jq-1.7.1
  ✓ git: git version 2.x.x
✓ PASS: jq + git all present
```

**Fix if FAIL**:
```bash
brew install jq git   # macOS
# or: apt install jq git  # Ubuntu/Debian
```

---

## Check 5: tacit-kb plugin installation

**What it checks**: `~/.claude/plugins/tacit-kb/` exists + `scripts/kb.py` present

**Why needed**: This verifies the core engine files are installed in the correct location for Claude Code to load the plugin.

**Expected output**:
```
✓ PASS: tacit-kb plugin installed at ~/.claude/plugins/tacit-kb
```

**Fix if FAIL**:
```bash
bash install.sh --force
# Verify:
ls ~/.claude/plugins/tacit-kb/scripts/kb.py
```

---

## Check 6 [OPTIONAL]: ZAI_API_KEY

**What it checks**: `[ -n "${ZAI_API_KEY:-}" ]`

**Why this is optional**: tacit-kb runs in **local-only mode** without the key (BM25 sparse search works, no cloud embedding or GLM compile). With the key, hybrid search (dense + sparse) and GLM-4 Flash compilation are enabled.

**Expected output**:
```
⚠ WARN: ZAI_API_KEY not set — cloud embedding-3 + GLM-4 disabled
  NOTE: Local-only mode works fine. To enable cloud: get key at bigmodel.cn → add 'export ZAI_API_KEY=...' to ~/.zshrc
```
or if set:
```
✓ PASS: ZAI_API_KEY present (cloud LLM enabled, key: ABCDEFGH...)
```

---

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | All required checks passed |
| N | N required checks failed (see specific FAIL messages for fixes) |

Note: Check 6 (ZAI_API_KEY) is `WARN` only — it does not increment the exit code.

---

## Running in CI

```bash
bash doctor.sh
exit_code=$?
if [ "$exit_code" -ne 0 ]; then
  echo "tacit-kb health check failed with $exit_code failures"
  exit 1
fi
```
