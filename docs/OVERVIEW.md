# tacit-kb Overview

## What is tacit-kb?

tacit-kb is a **knowledge compilation engine** for Claude Code users who want to build a personal knowledge base that compounds over time.

Most AI workflows suffer from "session amnesia" — each conversation starts fresh, with no memory of past decisions, lessons, or expertise. tacit-kb solves this by:

1. **Capturing** knowledge from AI conversations and documents
2. **Structuring** it into atomized, searchable knowledge points
3. **Building** a queryable graph that gets richer with every ingest

---

## The Core Problem

When you use AI daily for knowledge work, you accumulate:
- Important decisions (why we chose X over Y)
- Hard-won lessons (what went wrong and why)
- Cognitive patterns (how you think about a domain)
- Taste examples (what good and bad looks like)

Without a system, these disappear. tacit-kb captures and structures them.

---

## How It Fits Into Your Workflow

```
AI Conversation / Documents
        ↓
  doc-sync (routing + fingerprint)
        ↓
  tacit-kb (atomize + embed + index)
        ↓
  Knowledge Graph (queryable, growing)
        ↓
  kb.py query → Claude context injection
        ↓
  Better AI responses (informed by your history)
```

---

## Three Pillars

### 1. SKILLS Package
Five entities: tacit-kb plugin (core engine) + doc-sync skill (ingestion) + sync-ops skill (sync) + compound-selfcheck-plugin (automation) + utility scripts. For deep multi-source research, see the complementary [argus](https://github.com/$USER/argus) project.

### 2. DOCTOR
Health check CLI (`bash doctor.sh`) — verifies all 5 required components with specific fix instructions. Think `brew doctor` for your AI knowledge stack.

### 3. Onboarding
One-command setup (`bash bootstrap.sh`) — 10 steps from clone to working KB. Handles all prerequisites including the mandatory Obsidian vault integration.

---

## Who Is This For?

- **Knowledge workers** who use Claude Code daily and want their AI to remember their expertise
- **Solo builders** who need to maintain context across many projects and sessions
- **Researchers** who ingest many documents and want semantic + keyword search across them
- **Anyone** who has ever thought "I know I figured this out before, but I can't find where"

---

## What tacit-kb Is NOT

- Not a general-purpose vector database (use Chroma/Qdrant for that)
- Not a document sync tool (it's a knowledge compilation tool)
- Not dependent on any cloud service (runs fully local, cloud LLM is optional enhancement)
- Not a replacement for Obsidian (it integrates with Obsidian as the vault reader)
