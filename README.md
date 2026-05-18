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
| Optional: Zhipu BigModel API key | — | `ZAI_API_KEY` env var |

### One-command setup

```bash
git clone https://github.com/<your-github-username>/tacit-kb.git
cd tacit-kb
bash bootstrap.sh
```

This runs 10 steps: precheck → Claude Code → Obsidian → Obsidian CLI → Python venv → deps → install → ZAI_API_KEY → doctor → welcome guide.

### Verify installation

```bash
bash doctor.sh
```

Expected: 5/5 PASS (or 4 PASS + 1 WARN if `ZAI_API_KEY` not set).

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
