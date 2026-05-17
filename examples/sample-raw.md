---
title: 'Example: API Rate Limiting Decision'
type: raw
domain: ai-systems
date: 2026-01-15
status: ingested
---

# API Rate Limiting Decision

This document is a synthetic example of a raw KB entry. Real entries capture decisions, lessons, and architectural choices from actual work.

## Context

When building a multi-source research tool, we needed to decide how to handle API rate limits across 7 different providers, each with different limits and throttling behavior.

## Key Findings

1. Perplexity Pro allows approximately 3 concurrent requests before triggering rate limiting
2. XHS (Xiaohongshu) API requires strictly serial requests — any parallelism triggers IP-level blocks
3. NLM (PubMed) source addition must be serial with 1.5s sleep between calls
4. Different providers have different error signatures for rate limiting (429 vs connection reset vs timeout)

## Decision

Use a semaphore-based concurrency control with per-provider limits:
- Perplexity: `Semaphore(3)` — max 3 concurrent
- XHS: `Semaphore(1)` — strictly serial
- NLM: `Semaphore(1)` + `sleep(1.5)` between calls
- Others: `Semaphore(5)` — default

## Lessons Learned

- Rate limit errors are often silent (connection reset) rather than explicit (HTTP 429)
- Provider documentation often understates actual limits
- Test with real API calls, not synthetic benchmarks
- Semaphore limit should be ≤ 60% of the stated limit for safety margin

## References

- See `docs/LAWS.md` for the exhaust-everything principle that led to thorough testing
