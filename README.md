# tacit-kb — Compound Engineering KB for Claude Code

> Turn your AI conversations into a compounding knowledge graph. tacit-kb is a knowledge compilation engine for Claude Code — ingest documents, extract patterns, distill decisions, and build a personal knowledge base that gets smarter over time.

[![CI](https://github.com/mr-shaper/tacit-kb/actions/workflows/ci.yml/badge.svg)](https://github.com/mr-shaper/tacit-kb/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Release](https://img.shields.io/github/v/release/mr-shaper/tacit-kb?include_prereleases)](https://github.com/mr-shaper/tacit-kb/releases)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-2.x+-blueviolet)](https://github.com/anthropics/claude-code)

---

## What is tacit-kb?

tacit-kb implements the **Compound Engineering** principle: each piece of knowledge you capture is structured, connected, and searchable — creating exponential returns over time.

**Three layers:**
1. **Routing layer** (`doc-sync` skill) — fingerprint-based ingestion pipeline with change routing
2. **Backend layer** (`tacit-kb` plugin) — knowledge compilation: atomize → embed → index → query
3. **Hook layer** (`compound-selfcheck-plugin`) — automated reminder to ingest after every significant write

---

## Quick Start

### Prerequisites

| Requirement | Version | Install |
|------------|---------|---------|
| Claude Code CLI | ≥ 1.0 | `npm install -g @anthropic-ai/claude-code` |
| Python runtime | ≥ 3.11 (venv at `~/.venvs/tacit-kb/`) | `brew install python@3.11` |
| Obsidian + obsidian-cli | any | `npm install -g obsidian-cli` |
| jq | ≥ 1.6 | `brew install jq` |
| Cloud mode: Zhipu BigModel API keys | — | `ZAI_EMBED_API_KEY` + `ZAI_CODING_API_KEY` (required for cloud embedding + LLM compile; see §Quick-Start below) |

### One-command setup

```bash
git clone https://github.com/<your-github-username>/tacit-kb.git
cd tacit-kb
bash bootstrap.sh
```

This runs 10 steps: precheck → Claude Code → Obsidian → Obsidian CLI → Python venv → deps → install → ZAI key setup → doctor → welcome guide.

### Verify installation

```bash
bash doctor.sh
```

Expected: 6/6 PASS in cloud mode (or 4 PASS + 2 WARN if ZAI keys not set — local-only BM25 mode).

### Quick-Start: ZAI API Key Setup (required for cloud mode)

tacit-kb uses **two separate API keys** for cloud features (sprint-14 split, prevents billing bleed between embedding and LLM usage):

| Env var | Purpose | Endpoint | Where to get |
|---------|---------|----------|-------------|
| `ZAI_EMBED_API_KEY` | embedding-3 dense vectors | `/api/paas/v4` (BigModel main 按量) | [bigmodel.cn](https://bigmodel.cn) |
| `ZAI_CODING_API_KEY` | GLM-4.7 LLM compile | `/api/coding/paas/v4` (Coding Plan) | [bigmodel.cn](https://bigmodel.cn) |

**Important**: These two keys use **different billing endpoints** — using the wrong key triggers HTTP 1113 (insufficient balance). Do NOT use a single `ZAI_API_KEY` for both purposes.

**Recommended setup (layered env.sh, perm 600):**

```bash
# Create secure env file
mkdir -p ~/.config/tacit-kb
cat > ~/.config/tacit-kb/env.sh << 'EOF'
export ZAI_EMBED_API_KEY="<your-bigmodel-main-key>"
export ZAI_CODING_API_KEY="<your-coding-plan-key>"
EOF
chmod 600 ~/.config/tacit-kb/env.sh

# Source from your shell profile
echo '[ -f "$HOME/.config/tacit-kb/env.sh" ] && source "$HOME/.config/tacit-kb/env.sh"' >> ~/.zshrc
source ~/.config/tacit-kb/env.sh

# Verify
echo "EMBED: ${ZAI_EMBED_API_KEY:0:8}..."
echo "CODING: ${ZAI_CODING_API_KEY:0:8}..."
```

Without these keys, tacit-kb runs in **local-only mode** (BM25 sparse search works, cloud embedding-3 + GLM-4.7 compile disabled).

---

## Usage

### Ingest a document

```bash
bash ~/.claude/scripts/kb-ingest-compile.sh /path/to/doc.md ai-systems
# Runs: fingerprint → route → ingest → compile → verify
```

### Query your KB

```bash
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py query "hybrid search embedding" --domain ai-systems --top 5
```

### Extract a decision pattern

```bash
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py extract --type decision --write
# Extracts tacit knowledge from recent conversation → patterns/decisions/
```

### Check KB status

```bash
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status
```

---

## Architecture

```
tacit-kb/
├── plugins/
│   ├── tacit-kb/               # Core engine (kb.py CLI + embedder + BM25)
│   └── compound-selfcheck-plugin/  # Auto-remind hook after large writes
├── skills/
│   ├── doc-sync/               # Ingestion pipeline (fingerprint → route → compile)
│   └── sync-ops/               # Dual-host KB sync operations
├── scripts/
│   ├── kb-ingest-compile.sh    # Single-file ingestion (main entry)
│   ├── kb-batch-compile.sh     # Batch ingestion pipeline
│   └── kb-bak-cleanup.sh       # Backup file + metadata cache cleanup
├── bootstrap.sh                # One-shot installer
├── doctor.sh                   # Health check script
└── install.sh                  # Low-level file installer
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full topology diagram.

---

## The Three Pillars

### 1. Knowledge Package (SKILLS)
Five entities working together: tacit-kb plugin (compilation engine) + doc-sync skill (ingestion pipeline) + sync-ops skill (dual-host sync) + compound-selfcheck-plugin (auto-remind hook) + utility scripts. For deep multi-source research, see the complementary [argus](https://github.com/$USER/argus) project.

### 2. DOCTOR
`bash doctor.sh` — checks all 5 required components with fix instructions for each failure. Run after install and periodically to catch drift.

### 3. Onboarding
`bash bootstrap.sh` — 10-step installer for new machines. Handles all prerequisites including the mandatory Obsidian + obsidian-cli setup.

---

## Documentation

| Doc | Description |
|-----|-------------|
| [docs/OVERVIEW.md](docs/OVERVIEW.md) | What is tacit-kb? One-page pitch |
| [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) | 3-layer architecture walkthrough |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Plugin + skill topology |
| [docs/ONBOARDING.md](docs/ONBOARDING.md) | First-time setup guide |
| [docs/DOCTOR.md](docs/DOCTOR.md) | doctor.sh check explanations |
| [docs/COMPOUND-ENGINEERING.md](docs/COMPOUND-ENGINEERING.md) | The philosophy behind tacit-kb |
| [docs/LAWS.md](docs/LAWS.md) | Defense-in-depth engineering rules |
| [docs/SKILLS.md](docs/SKILLS.md) | Skill discovery + routing guide |
| [README.zh-CN.md](README.zh-CN.md) | 中文文档 |

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run `bash doctor.sh` before submitting PRs.

## License

MIT — see [LICENSE](LICENSE).
