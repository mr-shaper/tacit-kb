#!/usr/bin/env python3
"""
embedder.py — Hybrid search: 智谱 embedding-3 dense (云端 API) + fastembed BM25 sparse (本地)
========================================================================================
Sprint 11 P8-D1 CEO override (2026-05-13):
  - 原 round-1: bge-m3 本地 model → 7.1GB wired memory 卡死 → pkill 止血 (CEO override 律 #1)
  - round-2: 改云端智谱 embedding-3 API (1024-dim) — 绝不下载本地 neural model

Design:
  - Dense:  智谱 embedding-3 API (1024-dim cosine), endpoint /api/paas/v4/embeddings
            key: ZAI_EMBED_API_KEY env var (BigModel main 按量 key, source ~/.config/tacit-kb/env.sh)
            batch: ≤64 items per request, 0-concurrency serial
            sqlite cache: ~/.cache/tacit-kb-embeddings.db (hash→vector, 防重复调用)
            retry: 指数退避 2s/4s/8s, max 3 retry on 429/5xx
            budget cap: 单次 ingest 超 ¥10 暂停 + warn
  - Sparse: fastembed Qdrant/bm25 (统计算法, 本地, ~10MB, 无 neural model 下载)
            disable_stemmer=True 防 Python 3.14 arm64 SnowballStemmer segfault
  - Hybrid: max(bm25_score, dense_score * alpha), default alpha=0.7
  - Chunking: body text split to ≤500 token chunks; doc score = max over chunks

Invariant #7 守: caller passes docs from wiki/ + patterns/ only (not raw/).
Lazy-load: models loaded on first call; __init__ does no network I/O.

Usage from cmd_query.py:
    from embedder import EmbedderSession
    session = EmbedderSession()
    session.build_index(docs)  # docs: [{title, text, body, ...}]
    results = session.hybrid_search(query, top_n=10, alpha=0.7)
    # returns [(doc_idx, score), ...]

Module-level convenience:
    from embedder import embed
    vectors = embed(["text1", "text2"])  # list of 1024-dim lists

Rate limit 防御 6 子条 (CEO override 钦定):
    1. batch endpoint: input array ≤64 items per req
    2. 0 concurrency 串行
    3. 指数退避: 429/5xx → sleep 2s/4s/8s, max 3 retry
    4. sqlite cache: hash→vector, 增量调用防重复
    5. budget cap: 单次 ingest 超 ¥10 暂停 + log warn
    6. eval 限 50 query

Cache:
    ~/.cache/tacit-kb-embeddings.db (SQLite, not in iCloud KB)
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ─── Constants ───────────────────────────────────────────────────────────────

# Zhipu embedding-3 API
_EMBED_ENDPOINT = "https://open.bigmodel.cn/api/paas/v4/embeddings"
_EMBED_MODEL = "embedding-3"
_EMBED_DIMENSIONS = 1024

# Rate limit & budget
_BATCH_SIZE = 64           # max items per API request
_SERIAL_SLEEP = 1.0        # sleep between batches (seconds) → ~60 RPM
_RETRY_MAX = 3             # max retries on 429/5xx
_RETRY_BASE_SLEEP = 2.0    # base sleep for exponential backoff

# Budget cap: ¥10 per ingest session
# embedding-3 pricing: ¥0.0005 per 1000 tokens (BigModel 2026 pricing)
# Conservative: 20 tokens/chunk avg → ¥0.00001/chunk → 1M chunks ≈ ¥10
# We track tokens from API usage field and halt if projected cost > cap
_BUDGET_CAP_YUAN = 10.0
_PRICE_PER_1K_TOKENS = 0.0005  # ¥/1000 tokens (embedding-3)

# SQLite cache
_CACHE_PATH = Path.home() / ".cache" / "tacit-kb-embeddings.db"

# Chunk size: ~500 tokens ≈ 350 words
_CHUNK_WORDS = 350
_MIN_BODY_CHUNK_CHARS = 100

# Default hybrid alpha (dense weight)
DEFAULT_ALPHA = 0.7

# FastEmbed sparse model
_FASTEMBED_CACHE = str(Path.home() / ".cache" / "fastembed")
_SPARSE_MODEL = "Qdrant/bm25"


# ─── SQLite embedding cache ───────────────────────────────────────────────────

class _EmbedCache:
    """Persistent SQLite cache: sha256(text) → embedding vector (JSON-stored).

    Thread-safe for single-process use (no WAL needed for our serial pattern).
    Cache lives at ~/.cache/tacit-kb-embeddings.db — not in iCloud KB.
    """

    def __init__(self, path: Path = _CACHE_PATH):
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path))
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS embeddings "
            "(hash TEXT PRIMARY KEY, model TEXT, dims INTEGER, vector TEXT, ts INTEGER)"
        )
        self._conn.commit()

    def _key(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def get(self, text: str) -> Optional[List[float]]:
        key = self._key(text)
        row = self._conn.execute(
            "SELECT vector FROM embeddings WHERE hash=? AND model=? AND dims=?",
            (key, _EMBED_MODEL, _EMBED_DIMENSIONS),
        ).fetchone()
        if row:
            try:
                return json.loads(row[0])
            except Exception:
                return None
        return None

    def get_batch(self, texts: List[str]) -> Dict[int, List[float]]:
        """Return {idx: vector} for all cached texts. Misses are absent."""
        hits: Dict[int, List[float]] = {}
        for i, t in enumerate(texts):
            v = self.get(t)
            if v is not None:
                hits[i] = v
        return hits

    def set(self, text: str, vector: List[float]) -> None:
        key = self._key(text)
        self._conn.execute(
            "INSERT OR REPLACE INTO embeddings (hash, model, dims, vector, ts) "
            "VALUES (?, ?, ?, ?, ?)",
            (key, _EMBED_MODEL, _EMBED_DIMENSIONS, json.dumps(vector), int(time.time())),
        )
        self._conn.commit()

    def set_batch(self, texts: List[str], vectors: List[List[float]]) -> None:
        ts = int(time.time())
        rows = [
            (self._key(t), _EMBED_MODEL, _EMBED_DIMENSIONS, json.dumps(v), ts)
            for t, v in zip(texts, vectors)
        ]
        self._conn.executemany(
            "INSERT OR REPLACE INTO embeddings (hash, model, dims, vector, ts) VALUES (?,?,?,?,?)",
            rows,
        )
        self._conn.commit()

    def size(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0]

    def close(self) -> None:
        self._conn.close()


# ─── Zhipu embedding-3 API client ────────────────────────────────────────────

def _get_api_key() -> str:
    """Load ZAI_EMBED_API_KEY from environment.

    ZAI_EMBED_API_KEY must point to your BigModel main (按量) API key — NOT the
    GLM Coding Plan key (ZAI_CODING_API_KEY).  embedding-3 is billed from the
    BigModel main account; using a Coding Plan key will trigger HTTP 1113
    (insufficient balance) because Coding Plan does not include embeddings.

    Callers must ensure `source ~/.config/tacit-kb/env.sh` (or equivalent)
    before running in a subprocess, as snapshot environments do not inherit
    shell exports automatically (律 #5 — zsh snapshot 不 inherit).
    """
    key = os.environ.get("ZAI_EMBED_API_KEY", "")
    if not key:
        raise RuntimeError(
            "ZAI_EMBED_API_KEY not set.\n"
            "Run: source ~/.config/tacit-kb/env.sh\n"
            "Verify: echo $ZAI_EMBED_API_KEY\n"
            "See README §Quick-Start for layered env.sh setup."
        )
    return key


def _api_embed_batch(texts: List[str], key: str) -> Tuple[List[List[float]], int]:
    """Call Zhipu embedding-3 API for a batch of texts (≤64 items).

    Returns (list_of_vectors, total_tokens_used).
    Raises RuntimeError on unrecoverable errors after retry.

    Rate limit defence:
        - Exponential backoff on 429 / 5xx: 2s → 4s → 8s, max 3 retries
        - Each vector is 1024-dim float list
    """
    import urllib.request
    import urllib.error

    if not texts:
        return [], 0

    payload = json.dumps({
        "model": _EMBED_MODEL,
        "input": texts,
        "dimensions": _EMBED_DIMENSIONS,
    }).encode("utf-8")

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }

    sleep_s = _RETRY_BASE_SLEEP
    last_err: Exception = RuntimeError("unknown")

    for attempt in range(_RETRY_MAX + 1):
        try:
            req = urllib.request.Request(
                _EMBED_ENDPOINT,
                data=payload,
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))

            # Parse response
            data_list = body.get("data", [])
            if not data_list:
                raise RuntimeError(f"embedding-3 returned empty data: {body}")
            # Sort by index (API guarantees order but be safe)
            data_list.sort(key=lambda x: x.get("index", 0))
            vectors = [item["embedding"] for item in data_list]
            tokens = body.get("usage", {}).get("total_tokens", len(texts) * 10)
            return vectors, tokens

        except urllib.error.HTTPError as e:
            status = e.code
            body_bytes = e.read()
            last_err = RuntimeError(f"HTTP {status}: {body_bytes[:200]}")
            if status in (429, 500, 502, 503, 504) and attempt < _RETRY_MAX:
                print(
                    f"[embedder] HTTP {status}, retry {attempt+1}/{_RETRY_MAX} "
                    f"after {sleep_s:.0f}s",
                    file=sys.stderr,
                )
                time.sleep(sleep_s)
                sleep_s *= 2
                continue
            raise last_err from e

        except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
            last_err = e
            if attempt < _RETRY_MAX:
                print(
                    f"[embedder] network error ({e}), retry {attempt+1}/{_RETRY_MAX} "
                    f"after {sleep_s:.0f}s",
                    file=sys.stderr,
                )
                time.sleep(sleep_s)
                sleep_s *= 2
                continue
            raise RuntimeError(f"embedding-3 API failed after {_RETRY_MAX} retries: {e}") from e

    raise last_err


def embed(
    texts: List[str],
    cache: Optional[_EmbedCache] = None,
    budget_tracker: Optional[Dict] = None,
) -> List[List[float]]:
    """Embed a list of texts using Zhipu embedding-3 API.

    Features:
        - SQLite cache: avoids re-calling API for already-embedded texts
        - Batch endpoint: ≤64 items per request
        - 0 concurrency: serial batches with 1s sleep between
        - Budget cap: halts if projected cost > ¥10

    Args:
        texts: list of strings to embed
        cache: optional _EmbedCache instance (creates ephemeral cache if None)
        budget_tracker: mutable dict with 'tokens' key for budget tracking
                       across multiple embed() calls (shared state for session)

    Returns:
        list of 1024-dim float vectors, same length as input
    """
    if not texts:
        return []

    key = _get_api_key()
    _cache = cache if cache is not None else _EmbedCache()
    if budget_tracker is None:
        budget_tracker = {"tokens": 0}

    results: List[Optional[List[float]]] = [None] * len(texts)

    # Check cache first
    cache_hits = _cache.get_batch(texts)
    for idx, vec in cache_hits.items():
        results[idx] = vec

    # Collect miss indices
    miss_indices = [i for i in range(len(texts)) if results[i] is None]
    if not miss_indices:
        return [results[i] for i in range(len(texts))]  # type: ignore[return-value]

    miss_texts = [texts[i] for i in miss_indices]

    # Process in batches of ≤64 (serial, 0-concurrency)
    for batch_start in range(0, len(miss_texts), _BATCH_SIZE):
        batch_texts = miss_texts[batch_start: batch_start + _BATCH_SIZE]
        batch_orig_indices = miss_indices[batch_start: batch_start + _BATCH_SIZE]

        # Budget cap check
        tokens_so_far = budget_tracker["tokens"]
        cost_so_far = tokens_so_far / 1000.0 * _PRICE_PER_1K_TOKENS
        if cost_so_far > _BUDGET_CAP_YUAN:
            print(
                f"[embedder] BUDGET CAP ¥{_BUDGET_CAP_YUAN} exceeded "
                f"(used ~¥{cost_so_far:.4f}). Halting API calls.",
                file=sys.stderr,
            )
            # Fill remaining with zero vectors (safe fallback)
            for i in range(batch_start, len(miss_texts)):
                orig_i = miss_indices[i]
                results[orig_i] = [0.0] * _EMBED_DIMENSIONS
            break

        # API call
        vectors, tokens_used = _api_embed_batch(batch_texts, key)
        budget_tracker["tokens"] += tokens_used

        # Store results and cache
        _cache.set_batch(batch_texts, vectors)
        for local_i, (orig_i, vec) in enumerate(zip(batch_orig_indices, vectors)):
            results[orig_i] = vec

        # Rate limit: 1s sleep between batches (not after last batch)
        if batch_start + _BATCH_SIZE < len(miss_texts):
            time.sleep(_SERIAL_SLEEP)

    # Final check: fill any still-None with zero (shouldn't happen in normal flow)
    for i in range(len(results)):
        if results[i] is None:
            results[i] = [0.0] * _EMBED_DIMENSIONS

    return results  # type: ignore[return-value]


# ─── Chunking ────────────────────────────────────────────────────────────────

def _chunk_text(text: str, max_words: int = _CHUNK_WORDS) -> List[str]:
    """Split text into word-count-bounded chunks (≤max_words words each).

    Tries to split on paragraph boundaries first, falls back to word count.
    Returns at least one chunk (even for empty text).
    """
    if not text or not text.strip():
        return [""]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return [text.strip()]

    chunks: List[str] = []
    current_words: List[str] = []
    current_count = 0

    for para in paragraphs:
        words = para.split()
        if len(words) > max_words:
            if current_words:
                chunks.append(" ".join(current_words))
                current_words = []
                current_count = 0
            for i in range(0, len(words), max_words):
                chunks.append(" ".join(words[i: i + max_words]))
        else:
            if current_count + len(words) > max_words and current_words:
                chunks.append(" ".join(current_words))
                current_words = []
                current_count = 0
            current_words.extend(words)
            current_count += len(words)

    if current_words:
        chunks.append(" ".join(current_words))

    return chunks if chunks else [""]


# ─── Sparse BM25 encoder (local, no neural model download) ───────────────────

class SparseEncoder:
    """Lazy-loading wrapper around fastembed Qdrant/bm25 sparse embeddings.

    fastembed BM25 is a statistical algorithm (~10MB local, no neural model download).
    Uses disable_stemmer=True to avoid SnowballStemmer segfault on Python 3.14 arm64.
    """

    def __init__(self):
        self._encoder = None

    def _load(self):
        if self._encoder is not None:
            return
        try:
            from fastembed.sparse.bm25 import Bm25
        except ImportError as e:
            raise ImportError(
                "fastembed not found. "
                "Run: ~/.venvs/tacit-kb/bin/pip install fastembed==0.8.0"
            ) from e
        self._encoder = Bm25(
            model_name=_SPARSE_MODEL,
            cache_dir=_FASTEMBED_CACHE,
            disable_stemmer=True,
            language="english",
        )

    def embed_batch(self, texts: List[str]) -> List[dict]:
        """Encode texts → list of {indices: list[int], values: list[float]}."""
        self._load()
        results = []
        try:
            for r in self._encoder.embed(texts):
                results.append({
                    "indices": [int(i) for i in r.indices],
                    "values": [float(v) for v in r.values],
                })
        except Exception as exc:
            print(f"[embedder] sparse embed error: {exc}", file=sys.stderr)
            results = [{} for _ in texts]
        return results

    @staticmethod
    def dot(sv1: dict, sv2: dict) -> float:
        """Dot product of two sparse vectors (dict form)."""
        if not sv1 or not sv2:
            return 0.0
        small, large = (sv1, sv2) if len(sv1["indices"]) <= len(sv2["indices"]) else (sv2, sv1)
        large_map = dict(zip(large["indices"], large["values"]))
        return sum(
            v * large_map[i]
            for i, v in zip(small["indices"], small["values"])
            if i in large_map
        )


# ─── EmbedderSession ─────────────────────────────────────────────────────────

class EmbedderSession:
    """Index-time + query-time hybrid search session.

    Typical lifecycle:
        session = EmbedderSession()
        session.build_index(docs)         # index wiki + patterns docs
        results = session.hybrid_search(query, top_n=10)
        # results: [(doc_idx, hybrid_score), ...]

    Dense encoding uses Zhipu embedding-3 API (cloud, 1024-dim).
    Sparse encoding uses fastembed BM25 (local, statistical, no model download).
    SQLite cache at ~/.cache/tacit-kb-embeddings.db prevents redundant API calls.

    The session is stateful per query run (no persistent on-disk index beyond cache).
    """

    def __init__(self, alpha: float = DEFAULT_ALPHA):
        self.alpha = alpha
        self._sparse = SparseEncoder()
        self._cache = _EmbedCache()
        self._budget: Dict = {"tokens": 0}

        # Index storage (populated by build_index)
        self._docs: List[dict] = []
        self._doc_chunks: List[List[str]] = []
        self._chunk_dense: Optional[List[List[float]]] = None  # list of 1024-dim vecs
        self._chunk_sparse: List[dict] = []
        self._chunk_to_doc: List[int] = []

    # ── Index building ────────────────────────────────────────────────────────

    def build_index(self, docs: List[dict]) -> None:
        """Build hybrid index from docs.

        Each doc dict should have:
            text: str  — frontmatter searchable text (title + focal + tags)
            body: str  — full markdown body (may be empty string)

        Invariant #7: caller is responsible for not passing raw/ content.
        """
        self._docs = docs
        self._doc_chunks = []
        all_chunk_texts: List[str] = []
        self._chunk_to_doc = []

        t0 = time.time()

        for doc_idx, doc in enumerate(docs):
            full_text = f"{doc.get('text', '')} {doc.get('body', '')}".strip()
            if len(full_text) < _MIN_BODY_CHUNK_CHARS:
                chunks = [full_text or doc.get("title", "")]
            else:
                chunks = _chunk_text(full_text)
            self._doc_chunks.append(chunks)
            for chunk in chunks:
                all_chunk_texts.append(chunk)
                self._chunk_to_doc.append(doc_idx)

        total_chunks = len(all_chunk_texts)
        if total_chunks == 0:
            self._chunk_dense = []
            self._chunk_sparse = []
            return

        # Check cache hit rate before calling API
        cache_hits = self._cache.get_batch(all_chunk_texts)
        n_misses = total_chunks - len(cache_hits)
        if n_misses > 0:
            estimated_tokens = n_misses * 20  # ~20 tokens/chunk avg
            estimated_cost = estimated_tokens / 1000.0 * _PRICE_PER_1K_TOKENS
            print(
                f"[embedder] {total_chunks} chunks, {len(cache_hits)} cache hits, "
                f"{n_misses} API calls needed (~¥{estimated_cost:.4f})",
                file=sys.stderr,
            )

        # Dense encode all chunks (uses cache + API for misses)
        self._chunk_dense = embed(
            all_chunk_texts,
            cache=self._cache,
            budget_tracker=self._budget,
        )

        # Sparse encode all chunks (local BM25, no API)
        self._chunk_sparse = self._sparse.embed_batch(all_chunk_texts)

        elapsed = time.time() - t0
        tokens_used = self._budget["tokens"]
        cost = tokens_used / 1000.0 * _PRICE_PER_1K_TOKENS
        if elapsed > 1 or tokens_used > 0:
            print(
                f"[embedder] index built: {len(docs)} docs → {total_chunks} chunks "
                f"in {elapsed:.1f}s | API tokens={tokens_used} (~¥{cost:.4f})",
                file=sys.stderr,
            )

    # ── Query ─────────────────────────────────────────────────────────────────

    def hybrid_search(
        self,
        query: str,
        top_n: int = 10,
        alpha: Optional[float] = None,
    ) -> List[Tuple[int, float]]:
        """Hybrid search: max(bm25_score, dense_score * alpha) per chunk,
        then per-doc score = max over its chunks.

        Args:
            query: search string (supports CJK + EN)
            top_n: number of results to return
            alpha: dense weight override (default: self.alpha)

        Returns:
            [(doc_idx, hybrid_score), ...] sorted descending, len ≤ top_n
            Only returns docs with score > 0.
        """
        if alpha is None:
            alpha = self.alpha

        if not self._docs or not self._chunk_dense:
            return []

        total_chunks = len(self._chunk_to_doc)
        if total_chunks == 0:
            return []

        # Encode query (dense via API + sparse local)
        q_dense_list = embed([query], cache=self._cache, budget_tracker=self._budget)
        q_dense = q_dense_list[0]  # 1024-dim list

        q_sparse_list = self._sparse.embed_batch([query])
        q_sparse = q_sparse_list[0] if q_sparse_list else {}

        # Dense similarities (cosine = dot product for L2-normalized vectors)
        q_norm_dense = math.sqrt(sum(v * v for v in q_dense)) or 1.0
        dense_sims: List[float] = []
        for chunk_vec in self._chunk_dense:
            chunk_norm = math.sqrt(sum(v * v for v in chunk_vec)) or 1.0
            dot = sum(a * b for a, b in zip(q_dense, chunk_vec))
            cosine = dot / (q_norm_dense * chunk_norm)
            dense_sims.append(cosine)

        # BM25 sparse query norm
        q_norm_bm25 = math.sqrt(sum(v * v for v in q_sparse.get("values", [1.0]))) or 1.0

        # Per-chunk hybrid score = max(bm25_norm, dense_sim * alpha)
        chunk_scores: List[float] = []
        for ci in range(total_chunks):
            bm25_raw = SparseEncoder.dot(q_sparse, self._chunk_sparse[ci])
            bm25_norm = bm25_raw / q_norm_bm25 if q_norm_bm25 > 0 else 0.0
            dense_scaled = dense_sims[ci] * alpha
            chunk_scores.append(max(bm25_norm, dense_scaled))

        # Per-doc score = max over its chunks
        n_docs = len(self._docs)
        doc_scores: List[float] = [0.0] * n_docs
        for ci, doc_idx in enumerate(self._chunk_to_doc):
            if chunk_scores[ci] > doc_scores[doc_idx]:
                doc_scores[doc_idx] = chunk_scores[ci]

        # Rank and return top_n
        ranked = sorted(range(n_docs), key=lambda i: doc_scores[i], reverse=True)
        return [
            (i, doc_scores[i])
            for i in ranked[:top_n]
            if doc_scores[i] > 0
        ]


# ─── Module-level convenience function ───────────────────────────────────────

def hybrid_search(
    docs: List[dict],
    query: str,
    top_n: int = 10,
    alpha: float = DEFAULT_ALPHA,
) -> List[Tuple[int, float]]:
    """One-shot hybrid search: build index + query.

    Convenience wrapper for DONE verification:
        from embedder import hybrid_search
        results = hybrid_search(docs, query, top_n=10)
    """
    session = EmbedderSession(alpha=alpha)
    session.build_index(docs)
    return session.hybrid_search(query, top_n=top_n, alpha=alpha)


# ─── CLI self-test ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="embedder.py self-test (Zhipu embedding-3 API)")
    parser.add_argument("query", nargs="?", default="hybrid search knowledge base")
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--embed-only", action="store_true", help="Only test embed() API call")
    args_cli = parser.parse_args()

    if args_cli.embed_only:
        print("Testing embed() with Zhipu embedding-3 API...")
        vecs = embed(["test hello"])
        print(f"dim={len(vecs[0])}")
        print(f"first 3 values: {vecs[0][:3]}")
        print("embed() OK")
        sys.exit(0)

    test_docs = [
        {
            "title": "Hybrid Search Architecture",
            "text": "hybrid search BM25 dense sparse embedding knowledge base",
            "body": "This document covers hybrid search combining BM25 sparse and dense embeddings. "
                    "The approach uses fastembed for sparse and Zhipu embedding-3 for dense. "
                    "SQLite cache prevents redundant API calls.",
            "domain": "ai-systems",
            "type": "concept",
        },
        {
            "title": "BM25 Tokenization",
            "text": "BM25 tokenizer bigram CJK english information retrieval",
            "body": "BM25 term frequency inverse document frequency tokenization approach for information retrieval.",
            "domain": "ai-systems",
            "type": "concept",
        },
        {
            "title": "Knowledge Base Compile",
            "text": "compile ingest wiki patterns kb pipeline",
            "body": "KB compile pipeline processes raw documents into wiki summaries and concept files.",
            "domain": "ai-systems",
            "type": "summary",
        },
        {
            "title": "PUA Bar Raiser",
            "text": "PUA 3.75 baseline performance evidence sprint",
            "body": "P8 协议要求 evidence 对齐。三条红线不可踩。自评必须真实。",
            "domain": "general",
            "type": "decision",
        },
        {
            "title": "iCloud Sync Architecture",
            "text": "iCloud sync double machine MBP mini peer",
            "body": "双机同步架构：MBP + Mac mini 通过 iCloud staging 双向同步。R17/R18 律。",
            "domain": "ai-systems",
            "type": "summary",
        },
    ]

    print(f"Query: '{args_cli.query}'  alpha={args_cli.alpha}  top={args_cli.top}")
    print()

    t0 = time.time()
    session = EmbedderSession(alpha=args_cli.alpha)
    session.build_index(test_docs)
    results = session.hybrid_search(args_cli.query, top_n=args_cli.top)
    elapsed = time.time() - t0

    if not results:
        print("No results (score > 0)")
    else:
        for rank, (idx, score) in enumerate(results, 1):
            doc = test_docs[idx]
            print(f"  #{rank}  [{doc['domain']}/{doc['type']}] {doc['title']}")
            print(f"       hybrid score: {score:.4f}")
            print()

    print(f"Total time: {elapsed:.2f}s")
    cache = _EmbedCache()
    print(f"Cache size: {cache.size()} entries")
    print("embedder.py self-test OK")
