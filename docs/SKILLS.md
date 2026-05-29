# Skills Guide

tacit-kb ships with four skills for Claude Code. Skills are invocable via the `Skill` tool or the `/skill-name` CLI prefix.

---

## doc-sync (Knowledge Sync + Ingestion)

**Primary entry point for all KB ingestion.**

```bash
# Ingest a document (main entry — always use this, never call kb.py directly)
bash ~/.claude/scripts/kb-ingest-compile.sh <path> <domain> [--hint decision|exemplar|analogy|evolution]

# Check ingestion state (fingerprint + last ingest timestamp)
bash ~/.claude/skills/shelf/doc-sync/scripts/docsyn-state.sh

# Audit KB health
bash ~/.claude/skills/shelf/doc-sync/scripts/kb-audit.sh
```

**Six change types** (routed automatically from file content analysis):
- `bug_fix` — post-mortem + RCA documents
- `arch_upgrade` — system architecture changes
- `new_skill` — new tool/skill documentation
- `research` — competitive analysis, trend research
- `methodology` — frameworks, best practices
- `qa_archive` — Q&A conversation archives

**Why never call `kb.py` directly**: Direct calls skip the fingerprint check, compound three-law selfcheck, frontmatter injection, and routing audit. Use `kb-ingest-compile.sh` as the single entry point.

---

## sync-ops (Dual-Host Sync Operations)

**For synchronizing knowledge base between two machines.**

```bash
# Check pending sync operations (this machine's inbox)
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-query-pending.sh

# Execute sync (apply pending SOPs)
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-execute.sh

# Acknowledge completed sync
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-ack.sh

# Self-check sync health
bash ~/.claude/skills/shelf/sync-ops/scripts/sync-ops-self-check.sh
```

**6-step workflow**: query-pending → Read pending SOP → propose plan → user "go" → execute → ack + optional feedback.

**Explicit trigger required**: Don't auto-run sync. Propose to user first, wait for explicit confirmation before executing.

---

## compound-selfcheck (Automated Ingestion Reminder)

**Runs automatically as a Claude Code hook.** No manual invocation needed.

**Fires on**: PostToolUse Write|Edit|MultiEdit|NotebookEdit where output is >100 LOC or >5000 bytes.

**Output** (stderr, 21-line reminder):
```
[COMPOUND-CHECK] Large write detected (N LOC). Compound three laws:
  (a) 摄取即结构化 — run kb-ingest-compile.sh immediately
  (b) Compound > one-shot — this write is KB upstream
  (c) KB is content production upstream — don't skip ingestion
```

**Configuration**: The hook is registered in Claude Code's `settings.json` via `_user-settings-fragment.json`. Run `bash ~/.claude/scripts/merge-user-settings-fragments.sh` to apply after installation.

---

---

## Compile Pipeline

The **Compile Pipeline** converts raw KB entries into distilled wiki patterns via LLM. It is designed with an AI-in-the-loop invariant: LLM results are staged for human/AI ratify before being written to the KB.

### Entry points

| Script | Purpose |
|--------|---------|
| `kb-compile-sweep.sh` | Scan all raw KB entries, enqueue uncompiled ones into `.queue/`, then invoke `kb-batch-compile.sh` |
| `kb-batch-compile.sh` | Read `.queue/`, call LLM per slug, stage results in `.queue/ratify/`, display ratify preview |
| `kb-ratify-nudge.sh` | List and nudge pending ratify items; print next-step command for each |

### Usage

```bash
# Step 1: populate queue from raw KB entries
bash ~/.claude/scripts/kb-compile-sweep.sh --dry-run    # preview
bash ~/.claude/scripts/kb-compile-sweep.sh              # enqueue all uncompiled

# Step 2: call LLM + stage ratify JSON
bash ~/.claude/scripts/kb-batch-compile.sh --limit 5    # process 5 at a time

# Step 3: review and approve
bash ~/.claude/scripts/kb-batch-compile.sh --list-ratify
bash ~/.claude/scripts/kb-batch-compile.sh --do-ratify <domain>__<slug>

# (Optional) see nudge summary
bash ~/.claude/scripts/kb-ratify-nudge.sh
```

### Invariant #1 — AI-in-the-loop

The pipeline never auto-writes to the KB. All LLM outputs are staged in `.queue/ratify/<slug>.json` until explicitly ratified via `--do-ratify`. This preserves human/AI oversight of every knowledge write.

---

## Skill Discovery

```bash
# List installed skills
ls ~/.claude/skills/shelf/

# Read a skill's documentation
cat ~/.claude/skills/shelf/doc-sync/SKILL.md

# Query KB for skill routing help
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py query "which skill to use for X" --domain skills --top 3
```
