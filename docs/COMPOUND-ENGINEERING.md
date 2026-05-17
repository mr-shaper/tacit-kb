# Compound Engineering

> "Others use AI for one-shot generation. We use AI to build long-term assets that grow stronger with use."

Compound Engineering is the design philosophy behind tacit-kb. It applies the principle of compound interest to knowledge work: each unit of effort invested in structuring knowledge pays dividends in perpetuity.

---

## The Problem with One-Shot AI

Most AI workflows look like this:
```
Question → AI Response → Done
```

The response is consumed, then forgotten. The next question starts from scratch. There is no accumulation.

---

## The Compound Alternative

```
Question → AI Response → Ingest → KB grows
                                   ↓
                              Next question informed by past decisions
                                   ↓
                              Better response + more ingestion
                                   ↓
                              KB grows further → ...
```

Each cycle compounds. The KB becomes a living representation of accumulated expertise.

---

## Three Laws

### Law 1: 摄取即结构化 (Ingest = Structurize)

Every document ingested must be atomized into 15-20 discrete knowledge points. Not paragraphs. Not chunks. Atomic facts that can be recombined.

**Why**: A 50-page document contains approximately 200 atomic facts. Without atomization, you retrieve the document. With atomization, you retrieve the specific fact.

### Law 2: Compound > One-Shot

Every piece of work should compound into something larger:
- Work logs → weekly reports → quarterly review → portfolio
- Single decisions → decision patterns → cognitive model
- Bug fixes → lessons → engineering principles

**Why**: One-shot generation is local optimization. Compounding is global optimization over time.

### Law 3: KB Is Upstream

The knowledge base is not a destination — it is a source. KB content feeds:
- Content production (posts, reports, documentation)
- AI context injection (wakeup, query-augmented responses)
- Future decisions (pattern matching against past decisions)

**Why**: If the KB only receives but never produces, it's a graveyard. The KB must be upstream of output.

---

## In Practice

tacit-kb enforces these laws through automation:

**Law 1** — `kb.py ingest` atomizes via LLM prompt that requires exactly 15-20 knowledge points per document.

**Law 2** — The `compound-selfcheck-plugin` fires after every large write (>100 LOC or >5000 bytes) to remind the user to ingest.

**Law 3** — `kb.py query` and `kb.py wakeup` make the KB an active input to every session, not just an archive.

---

## Measuring Compound Returns

Key metrics that show compounding is working:

| Metric | Healthy | Warning |
|--------|---------|---------|
| KB domain coverage | Growing | Stagnant for >2 weeks |
| Wakeup patterns retrieved | >3 per session | 0 per session |
| Query hit rate | >80% | <50% |
| New decisions extracted per sprint | ≥3 | 0 |

---

## Anti-Patterns

- **The Archive Fallacy**: Ingesting without ever querying. The KB is a write-only system.
- **The Chunk Problem**: Ingesting whole documents without atomization. Retrieval returns 10-page documents instead of specific facts.
- **The Vanity Ingestion**: Ingesting content that has no future query value (e.g., raw transcripts without signal extraction).
- **The Solo Compile**: Running `kb.py compile` without routing through `kb-ingest-compile.sh`. Bypasses the three-law selfcheck gate.
