---
title: 'Example: Cloud vs Local Embedding Decision'
type: decision
domain: ai-systems
date: 2026-01-15
confidence: 0.95
---

# Decision: Cloud API vs Local ML Model for Embeddings

This document is a synthetic example of a `decision` pattern entry. Real entries record actual architectural decisions with their full context and evidence.

## Context

Building a hybrid search system for a personal knowledge base with ~1500 documents. Need embedding capability for dense vector search. Two main options:

- **Option A**: Run a local ML model (bge-m3, ~1.3GB)
- **Option B**: Use cloud embedding API (cloud embedding-3, API call per batch)

## Options Considered

### Option A: Local Model
- Pros: No API cost, no network dependency, privacy-preserving
- Cons: 7.1GB wired memory on a 16GB machine (44% of total RAM), blocks other work, ~30s load time per session

### Option B: Cloud API
- Pros: Minimal local resource usage, fast, high-quality embeddings
- Cons: API cost (~¥0.01/1000 tokens), requires network, requires API key

## Decision

**Option B (Cloud API)** — CEO override after real-world test showed Option A consumed 7.1GB wired memory and caused system sluggishness requiring `pkill` to recover.

## Evidence

- Local model test: wired memory 7.1GB → system unresponsive → pkill required
- Cloud API test: 1594 chunks embedded at ¥0.244 total cost (~$0.03) in ~45s
- Recall@10 improvement: 31.6% (above the 30% target threshold)
- No measurable latency impact for query operations (100ms vs 95ms local)

## Subsequent Actions

- Deleted `~/.cache/huggingface/` (15GB released)
- Added `ZAI_API_KEY` to `~/.zshrc` for persistent access
- Documented the "no local ML model" rule as a system invariant

## Transferable Pattern

When a resource constraint (RAM, CPU) creates unacceptable degradation in real use, a cloud alternative should be evaluated on actual cost + real test performance — not just theoretical comparisons.
