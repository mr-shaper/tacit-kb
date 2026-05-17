# How tacit-kb Works

tacit-kb operates through three coordinated layers: a routing layer that manages ingestion workflow, a backend layer that handles knowledge compilation and retrieval, and a hook layer that automates the capture loop.

---

## Layer 1: Routing (doc-sync skill)

The `doc-sync` skill is the entry point for all knowledge ingestion. It provides:

- **Fingerprinting**: SHA-256 hash of each document to detect changes and avoid re-ingesting unchanged content
- **Change routing**: Six change types (`bug_fix`, `arch_upgrade`, `new_skill`, `research`, `methodology`, `qa_archive`) each with different processing pipelines
- **Output hints**: Each route suggests downstream output skills (`drawio`, `ljg-card`, `content-creator`)

The main entry point:
```bash
bash ~/.claude/scripts/kb-ingest-compile.sh <path> <domain> [--hint decision|exemplar|analogy|evolution]
```

**Why this matters**: Routing prevents the "one-shot generation" antipattern. Every document is fingerprinted, classified, and processed according to its type — not just dumped into a flat file.

---

## Layer 2: Backend (tacit-kb plugin)

The `tacit-kb` plugin (`kb.py`) is the compilation engine. It handles:

### Ingestion Pipeline
1. **Atomize**: Break documents into 15-20 knowledge points (not paragraphs, not chunks)
2. **Embed**: Dense vector (cloud API) + BM25 sparse (local fastembed) hybrid search
3. **Index**: SQLite vector cache + frontmatter-based metadata index
4. **Validate**: Compound three-law selfcheck (摄取即结构化 / Compound > one-shot / KB is upstream)

### Pattern Extraction
Five pattern types extracted by the LLM:
- `decision` — judgment calls and architectural choices
- `exemplar` — taste examples (positive and negative)
- `analogy` — cross-domain mappings
- `evolution` — how thinking has changed over time
- `concept` — domain-specific definitions

### Retrieval
Hybrid search combining dense (semantic) + sparse (keyword) with reranking:
```bash
kb.py query "your question" --domain ai-systems --top 5
```

### Wakeup / Context Injection
```bash
kb.py wakeup  # injects recent decisions + cognitive patterns into session context
```

---

## Layer 3: Hook (compound-selfcheck-plugin)

The `compound-selfcheck-plugin` runs as a PostToolUse hook in Claude Code. After any Write/Edit/MultiEdit/NotebookEdit operation that produces >100 lines or >5000 bytes, it prints a 21-line reminder to stderr:

```
[COMPOUND-CHECK] Large write detected. Three laws:
  (a) 摄取即结构化 — ingest immediately, atomize
  (b) Compound > one-shot — this write is upstream of your KB
  (c) KB is content production upstream — run kb-ingest-compile.sh
```

This creates the **capture loop**: write → hook fires → reminder to ingest → ingest → KB grows.

---

## Dual-Host Architecture

$HOSTNAME_PRIMARY and $HOSTNAME_SECONDARY are true bidirectional peers, synced through iCloud staging.

Each machine:
1. **Develops**: pushes its own changes to staging via `config-export.sh`
2. **Syncs**: pulls the other machine's changes via `config-import.sh`

The `sync-ops` skill orchestrates this 6-step workflow:
```
query-pending → Read pending SOP → propose plan → go → execute → ack
```

---

## Compound Engineering: The Philosophy

> "别人用 AI 做 one-shot 生成，我们用 AI 生成越用越强的长期资产。"
> ("Others use AI for one-shot generation. We use AI to build long-term assets that grow stronger with use.")

Three laws:
1. **摄取即结构化** (Ingest = Structurize): Every ingestion atomizes to 15-20 knowledge points
2. **Compound > one-shot**: Work logs → weekly reports → portfolio — each step compounds
3. **KB is upstream**: The knowledge base feeds content production, not the reverse

This is why tacit-kb exists: to make the compounding happen automatically, not manually.
