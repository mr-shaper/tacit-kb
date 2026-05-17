# Distillation and Iteration

Knowledge distillation is the process of extracting the essential, reusable insight from raw experience. tacit-kb is built around a structured distillation model.

---

## The Distillation Loop

```
Raw experience (conversation, document, incident)
        ↓
  Ingest (kb-ingest-compile.sh)
        ↓
  Atomize (15-20 knowledge points per document)
        ↓
  Classify (decision / exemplar / analogy / evolution / concept)
        ↓
  Store (vault + sqlite index)
        ↓
  Wakeup (inject into next session)
        ↓
  Informed action
        ↓
  New raw experience → loop continues
```

---

## Pattern Types

### Decision
A judgment call with context, options considered, and rationale.

```yaml
---
type: decision
domain: ai-systems
date: 2026-MM-DD
confidence: 0.9
---
# Decision: [Title]

## Context
[Why this decision was needed]

## Options Considered
- Option A: ...
- Option B: ...

## Decision
[What was chosen and why]

## Evidence
[What proves this was right/wrong]
```

### Exemplar
A concrete example demonstrating what good (or bad) looks like.

```yaml
---
type: exemplar
domain: general
quality: positive  # or: negative
---
# Exemplar: [Title]

## The Example
[Concrete case]

## Why It's [Good/Bad]
[Analysis]

## Transferable Pattern
[What to apply elsewhere]
```

### Analogy
A cross-domain mapping that illuminates one domain through another.

### Evolution
How thinking has changed over time on a topic.

---

## The Iteration Principle

tacit-kb tracks knowledge evolution through the `evolution` pattern type. When your understanding of a concept changes, don't delete the old knowledge — record the evolution:

```
v1: "Always cache API responses"
v2: "Cache API responses when TTL > request latency"
v3: "Cache API responses when TTL > request latency AND invalidation complexity is manageable"
```

This history of how thinking evolves is itself valuable tacit knowledge.

---

## Sprint-Level Distillation

At the end of each work sprint:

1. **Retrospective** → `kb-ingest-compile.sh retrospective.md ai-systems --hint decision`
2. **Patterns** → Extract decisions, exemplars, analogies from the sprint
3. **Update 4 root MDs** (OVERVIEW, HOW-IT-WORKS, ARCHITECTURE, Distillation-and-Iteration)

The "4 root MD update" rule exists because these documents are the authoritative human-readable summary of the system. Each sprint should update them to reflect the current state, not version 1.0 forever.

---

## Quality Gates

Before an ingested document is considered "fully distilled":

| Gate | Check | Tool |
|------|-------|------|
| Atomization | ≥ 15 knowledge points extracted | `kb.py status` |
| Coverage | ≥ 1 pattern extracted (decision/exemplar/etc.) | `ls patterns/` |
| Indexing | Query returns document in top-5 for relevant terms | `kb.py query` |
| Compound check | Three-law selfcheck passed | `[COMPOUND-PASS]` in output |
