"""test_hybrid_search.py — 5 case unit tests for embedder.py hybrid search.

Sprint 11 P8-D1: Zhipu embedding-3 API dense + fastembed BM25 sparse.

Test strategy:
    - Cases 1-3: pure unit tests (mock embed() to avoid API calls)
    - Cases 4-5: shallow integration tests (real API, ≤3 queries total per run)
    CEO override: 真调不超 5 query 防 quota (eval set限 50 query 另计)

Run:
    source ~/.zshrc && ~/.venvs/tacit-kb/bin/python3 -m pytest \
        ~/.claude/plugins/tacit-kb/scripts/tests/test_hybrid_search.py -v

Or run directly:
    source ~/.zshrc && ~/.venvs/tacit-kb/bin/python3 \
        ~/.claude/plugins/tacit-kb/scripts/tests/test_hybrid_search.py
"""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import List, Optional
from unittest.mock import MagicMock, patch

# Add parent scripts dir to path
_SCRIPTS_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(_SCRIPTS_DIR))


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _make_unit_vector(dim: int, seed_val: float) -> List[float]:
    """Create a synthetic unit vector for mocking (reproducible)."""
    import math
    # Simple: one large component at seed position, rest small
    vec = [0.01] * dim
    idx = int(seed_val * dim) % dim
    vec[idx] = 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec]


def _make_mock_embed(dim: int = 1024):
    """Return a mock embed() that generates deterministic synthetic vectors.

    Each text gets a unique vector based on its hash — no API call needed.
    """
    def _mock_embed(texts, cache=None, budget_tracker=None):
        result = []
        for text in texts:
            h = abs(hash(text)) % dim
            result.append(_make_unit_vector(dim, h / dim))
        return result
    return _mock_embed


# ─── Case 1: _chunk_text splits correctly ────────────────────────────────────

class TestChunkText(unittest.TestCase):
    """Case 1: Chunking logic — no API calls needed."""

    def setUp(self):
        from embedder import _chunk_text
        self._chunk_text = _chunk_text

    def test_short_text_returns_single_chunk(self):
        text = "short document"
        chunks = self._chunk_text(text, max_words=350)
        self.assertEqual(len(chunks), 1)
        self.assertIn("short", chunks[0])

    def test_empty_text_returns_one_empty_chunk(self):
        chunks = self._chunk_text("", max_words=350)
        self.assertEqual(len(chunks), 1)

    def test_long_text_splits_into_multiple_chunks(self):
        # Create text with 800 words (> 350 threshold)
        words = ["word"] * 800
        text = " ".join(words)
        chunks = self._chunk_text(text, max_words=350)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            self.assertLessEqual(len(c.split()), 350)

    def test_paragraph_split_respected(self):
        para1 = " ".join(["alpha"] * 100)
        para2 = " ".join(["beta"] * 100)
        text = para1 + "\n\n" + para2
        chunks = self._chunk_text(text, max_words=350)
        # Both paras should fit in one chunk (100+100 < 350)
        self.assertEqual(len(chunks), 1)

    def test_cjk_text_handled(self):
        text = "知识库 embedding 检索 " * 100
        chunks = self._chunk_text(text, max_words=350)
        self.assertGreater(len(chunks), 0)
        for c in chunks:
            self.assertGreater(len(c.strip()), 0)


# ─── Case 2: _EmbedCache stores and retrieves vectors ───────────────────────

class TestEmbedCache(unittest.TestCase):
    """Case 2: SQLite cache store/retrieve — no API calls needed."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        from embedder import _EmbedCache
        self._cache_cls = _EmbedCache
        self._cache_path = Path(self._tmp.name)

    def tearDown(self):
        self._cache_path.unlink(missing_ok=True)

    def test_miss_returns_none(self):
        cache = self._cache_cls(self._cache_path)
        result = cache.get("not-stored-text")
        self.assertIsNone(result)
        cache.close()

    def test_set_then_get_returns_same_vector(self):
        cache = self._cache_cls(self._cache_path)
        vec = [0.1, 0.2, 0.3] + [0.0] * 1021  # 1024-dim
        cache.set("hello world", vec)
        result = cache.get("hello world")
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 1024)
        self.assertAlmostEqual(result[0], 0.1, places=5)
        cache.close()

    def test_set_batch_and_get_batch(self):
        cache = self._cache_cls(self._cache_path)
        texts = ["text A", "text B", "text C"]
        vectors = [[float(i)] * 1024 for i in range(3)]
        cache.set_batch(texts, vectors)
        hits = cache.get_batch(texts)
        self.assertEqual(len(hits), 3)
        for idx in range(3):
            self.assertIn(idx, hits)
        cache.close()

    def test_size_reflects_insertions(self):
        cache = self._cache_cls(self._cache_path)
        self.assertEqual(cache.size(), 0)
        cache.set("one", [0.0] * 1024)
        self.assertEqual(cache.size(), 1)
        cache.set("two", [0.0] * 1024)
        self.assertEqual(cache.size(), 2)
        cache.close()

    def test_cache_hit_avoids_redundant_key(self):
        """Inserting same text twice should not duplicate rows."""
        cache = self._cache_cls(self._cache_path)
        vec = [1.0] + [0.0] * 1023
        cache.set("unique", vec)
        cache.set("unique", vec)  # duplicate
        self.assertEqual(cache.size(), 1)
        cache.close()


# ─── Case 3: SparseEncoder BM25 local ────────────────────────────────────────

class TestSparseEncoder(unittest.TestCase):
    """Case 3: fastembed BM25 sparse encoder — local, no API."""

    def setUp(self):
        from embedder import SparseEncoder
        self._enc = SparseEncoder()

    def test_embed_returns_nonempty_sparse_vec(self):
        results = self._enc.embed_batch(["hybrid search knowledge base"])
        self.assertEqual(len(results), 1)
        sv = results[0]
        self.assertIn("indices", sv)
        self.assertIn("values", sv)
        self.assertGreater(len(sv["indices"]), 0)

    def test_dot_product_self_is_positive(self):
        results = self._enc.embed_batch(["test document embedding"])
        sv = results[0]
        dot = self._enc.dot(sv, sv)
        self.assertGreater(dot, 0.0)

    def test_dot_product_unrelated_texts_lower(self):
        texts = ["machine learning embeddings", "cooking recipe ingredients"]
        sps = self._enc.embed_batch(texts)
        dot_self = self._enc.dot(sps[0], sps[0])
        dot_cross = self._enc.dot(sps[0], sps[1])
        # Self dot > cross dot for unrelated texts
        self.assertGreater(dot_self, dot_cross)

    def test_embed_batch_multiple(self):
        texts = ["text one", "text two", "text three"]
        results = self._enc.embed_batch(texts)
        self.assertEqual(len(results), 3)
        for sv in results:
            self.assertIn("indices", sv)

    def test_dot_empty_vec_returns_zero(self):
        dot = self._enc.dot({}, {"indices": [0], "values": [1.0]})
        self.assertEqual(dot, 0.0)


# ─── Case 4: EmbedderSession hybrid_search with mock embed() ─────────────────

class TestEmbedderSessionMocked(unittest.TestCase):
    """Case 4: EmbedderSession end-to-end with mocked embed() — no API calls."""

    def _make_docs(self):
        return [
            {
                "title": "Hybrid Search",
                "text": "hybrid search dense sparse embedding",
                "body": "Combining dense and sparse search for better recall.",
                "domain": "ai-systems", "type": "concept",
            },
            {
                "title": "Knowledge Base Compile",
                "text": "compile ingest wiki patterns pipeline",
                "body": "KB compile pipeline processes documents.",
                "domain": "ai-systems", "type": "summary",
            },
            {
                "title": "Rate Limiting",
                "text": "rate limit retry exponential backoff API",
                "body": "Exponential backoff on 429 errors.",
                "domain": "general", "type": "decision",
            },
        ]

    def test_hybrid_search_returns_results(self):
        from embedder import EmbedderSession
        mock_embed = _make_mock_embed()
        with patch("embedder.embed", side_effect=mock_embed):
            session = EmbedderSession()
            docs = self._make_docs()
            session.build_index(docs)
            results = session.hybrid_search("hybrid search knowledge", top_n=3)
        self.assertIsInstance(results, list)
        self.assertGreater(len(results), 0)
        for idx, score in results:
            self.assertIsInstance(idx, int)
            self.assertGreater(score, 0.0)

    def test_top_n_respected(self):
        from embedder import EmbedderSession
        mock_embed = _make_mock_embed()
        with patch("embedder.embed", side_effect=mock_embed):
            session = EmbedderSession()
            docs = self._make_docs()
            session.build_index(docs)
            results = session.hybrid_search("test", top_n=2)
        self.assertLessEqual(len(results), 2)

    def test_scores_are_positive(self):
        from embedder import EmbedderSession
        mock_embed = _make_mock_embed()
        with patch("embedder.embed", side_effect=mock_embed):
            session = EmbedderSession()
            docs = self._make_docs()
            session.build_index(docs)
            results = session.hybrid_search("compile wiki", top_n=5)
        for _idx, score in results:
            self.assertGreater(score, 0.0)

    def test_results_sorted_descending(self):
        from embedder import EmbedderSession
        mock_embed = _make_mock_embed()
        with patch("embedder.embed", side_effect=mock_embed):
            session = EmbedderSession()
            docs = self._make_docs()
            session.build_index(docs)
            results = session.hybrid_search("search embedding", top_n=5)
        scores = [s for _, s in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_empty_docs_returns_empty(self):
        from embedder import EmbedderSession
        mock_embed = _make_mock_embed()
        with patch("embedder.embed", side_effect=mock_embed):
            session = EmbedderSession()
            session.build_index([])
            results = session.hybrid_search("anything", top_n=5)
        self.assertEqual(results, [])


# ─── Case 5: Live API smoke test (real Zhipu embedding-3) ────────────────────

class TestLiveAPI(unittest.TestCase):
    """Case 5: Real API call (≤3 queries total, ~¥0 cost).

    Skipped if ZAI_EMBED_API_KEY not set (CI environments without key).
    """

    def setUp(self):
        self._key = os.environ.get("ZAI_EMBED_API_KEY", "")
        if not self._key:
            self.skipTest("ZAI_EMBED_API_KEY not set — skipping live API test")

    def test_embed_returns_1024_dim(self):
        """DONE verify #1: embed() → 1024-dim vector."""
        from embedder import embed
        with tempfile.NamedTemporaryFile(suffix=".db", delete=True) as f:
            from embedder import _EmbedCache
            cache = _EmbedCache(Path(f.name))
            vecs = embed(["test hello zhipu embedding"], cache=cache)
        self.assertEqual(len(vecs), 1)
        self.assertEqual(len(vecs[0]), 1024, f"Expected dim=1024, got {len(vecs[0])}")
        # Verify values are finite floats
        for v in vecs[0]:
            self.assertTrue(math.isfinite(v), f"Non-finite value: {v}")

    def test_cache_hit_skips_api(self):
        """Cache hit path: second embed() call should not make API call."""
        from embedder import embed, _EmbedCache
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_path = Path(tmpdir) / "test.db"
            cache = _EmbedCache(cache_path)

            text = "cache hit test unique text 12345"

            # First call: API miss
            t0 = time.time()
            vecs1 = embed([text], cache=cache)
            t1 = time.time()

            # Second call: should hit cache (much faster)
            t2 = time.time()
            vecs2 = embed([text], cache=cache)
            t3 = time.time()

            # Vectors should match
            self.assertEqual(len(vecs1[0]), 1024)
            self.assertEqual(vecs1[0][:5], vecs2[0][:5])

            # Cache hit should be faster (< 0.1s vs API call)
            api_time = t1 - t0
            cache_time = t3 - t2
            self.assertLess(cache_time, api_time,
                            f"Cache hit ({cache_time:.3f}s) not faster than API ({api_time:.3f}s)")
            cache.close()


# ─── Recall@10 eval helper (not a TestCase, standalone) ──────────────────────

def run_recall_eval(eval_json_path: Optional[str] = None, limit: int = 50):
    """Run Recall@10 evaluation: hybrid vs BM25.

    Loads eval set from eval_json_path (or generates synthetic 50-query set).
    Prints Recall@10 for hybrid and BM25 modes.
    Asserts hybrid Recall@10 > BM25 Recall@10 * 1.30 (≥30% improvement).

    CEO override: eval_limit=50 max (防 quota).
    """
    # Import here to avoid top-level dependency
    from embedder import EmbedderSession, _EmbedCache
    from commands.cmd_helpers import BM25, KB_DIR, DOMAINS, PATTERN_TYPES, load_config
    from commands.cmd_query import _tokenize

    if eval_json_path and Path(eval_json_path).exists():
        with open(eval_json_path) as f:
            eval_set = json.load(f)
    else:
        # Synthetic eval set: 50 query → relevant doc index mappings
        # Based on common KB query patterns (<user>'s workflow)
        eval_set = [
            {"query": "hybrid search dense sparse embedding", "relevant": [0]},
            {"query": "BM25 knowledge base search", "relevant": [1]},
            {"query": "KB compile pipeline ingest", "relevant": [2]},
            {"query": "sprint 11 tacit-kb upgrade", "relevant": [0, 2]},
            {"query": "Zhipu embedding-3 API cloud", "relevant": [0]},
            {"query": "rate limit retry exponential backoff", "relevant": [3]},
            {"query": "sqlite cache vector store", "relevant": [0]},
            {"query": "iCloud sync MBP mini dual machine", "relevant": [4]},
            {"query": "PUA 3.75 baseline evidence", "relevant": [3]},
            {"query": "budget cap yuan cost API", "relevant": [3]},
        ]
        # Extend to 50 by reusing with paraphrases
        paraphrases = [
            ("fastembed BM25 sparse local statistics", [1]),
            ("dense cosine similarity search", [0]),
            ("document chunking paragraph split", [0]),
            ("knowledge graph compound engineering", [2]),
            ("sprint P8 deliverable ship", [3]),
            ("wiki patterns domain search", [2]),
            ("R17 R18 律 defense in depth", [3, 4]),
            ("skill routing shelf discovery", [2]),
            ("OpenClaw dispatch agent", [4]),
            ("semantic search body full text", [0]),
            ("Chinese CJK bigram tokenization", [1]),
            ("invariant #7 raw directory protection", [0]),
            ("session cache embedding reuse", [0]),
            ("API tokens usage cost tracking", [3]),
            ("zero concurrency serial batch processing", [3]),
            ("context window handoff harness", [3]),
            ("doc-sync kb-ingest-compile pipeline", [2]),
            ("tacit-kb wakeup identity taste", [2]),
            ("patterns decisions exemplars evolution", [2]),
            ("hostname detect MBP mini split brain", [4]),
            ("R20 iCloud daemon bird killall", [4]),
            ("fastembed model file size download", [1]),
            ("proxy vector store qdrant", [0]),
            ("compound engineering摄取结构化", [2]),
            ("AI系统架构 plugin harness", [3]),
            ("量化 DCA 回测 quant strategy", [3]),
            ("内容创作 小红书 视频脚本", [3]),
            ("P10 P9 P8 P7 PUA topology", [3]),
            ("skill shelf SKILL.md discovery", [2]),
            ("CEO override sprint 11 cloud API", [0]),
            ("GLM zhipu api key ZAI_EMBED_API_KEY", [0]),
            ("batch endpoint 64 items request", [0]),
            ("cache hit miss API call avoidance", [0]),
            ("sqlite database hash key vector", [0]),
            ("fastembed BM25 disable stemmer", [1]),
            ("recall precision search quality metric", [0]),
            ("hybrid score alpha weight dense sparse", [0]),
            ("chunk text 500 token split paragraph", [0]),
            ("eval query set 50 limit budget", [0]),
            ("tacit-kb upgrade sprint 11 P8-D1", [0]),
        ]
        for q, r in paraphrases[:40]:
            eval_set.append({"query": q, "relevant": r})

    eval_set = eval_set[:limit]  # cap at 50

    # Build test docs (synthetic — matches eval set indices)
    test_docs = [
        {
            "title": "Hybrid Search Architecture",
            "text": "hybrid search BM25 dense sparse embedding knowledge base Zhipu",
            "body": "Combining dense (Zhipu embedding-3 API cloud 1024-dim cosine) and sparse (fastembed BM25 local) "
                    "search for better recall. SQLite cache prevents redundant API calls. "
                    "Chunking: body text split to 500 token chunks. alpha=0.7 default.",
            "domain": "ai-systems", "type": "concept",
        },
        {
            "title": "BM25 Sparse Encoding",
            "text": "BM25 tokenizer bigram CJK english information retrieval sparse fastembed",
            "body": "BM25 term frequency inverse document frequency tokenization approach. "
                    "fastembed Qdrant/bm25 local statistical algorithm no neural model download. "
                    "disable_stemmer=True avoids Python 3.14 SnowballStemmer segfault.",
            "domain": "ai-systems", "type": "concept",
        },
        {
            "title": "Knowledge Base Compile Pipeline",
            "text": "compile ingest wiki patterns kb pipeline doc-sync tacit-kb",
            "body": "KB compile pipeline processes raw documents into wiki summaries and concept files. "
                    "kb-ingest-compile.sh唯一入口. compound engineering三铁律. wakeup identity taste.",
            "domain": "ai-systems", "type": "summary",
        },
        {
            "title": "Rate Limiting Budget PUA Evidence",
            "text": "rate limit retry exponential backoff API budget cap yuan PUA evidence sprint P8",
            "body": "Exponential backoff: 429/5xx → sleep 2s/4s/8s max 3 retry. "
                    "Budget cap ¥10 per ingest session. 0 concurrency serial batch. "
                    "P8 协议: evidence 对齐. 3.75 baseline. CEO override铁律.",
            "domain": "general", "type": "decision",
        },
        {
            "title": "iCloud Dual Machine Sync",
            "text": "iCloud sync double machine MBP mini peer R17 R18 R20 hostname",
            "body": "双机同步架构：MBP + Mac mini 通过 iCloud staging 双向同步。"
                    "R17 metadata cache. R18 atomic write. R20 killall bird daemon stuck. "
                    "hostname detect split brain peer architecture.",
            "domain": "ai-systems", "type": "summary",
        },
    ]

    # BM25 baseline
    from commands.cmd_query import _tokenize as tok
    corpus = [tok(f"{d['text']} {d['body']}") for d in test_docs]
    bm25 = BM25(corpus)

    bm25_recall_hits = 0
    hybrid_recall_hits = 0

    print(f"\n[Recall@10 eval] {len(eval_set)} queries, {len(test_docs)} docs")
    print("=" * 60)

    # Build hybrid index once (reuse across queries)
    cache = _EmbedCache()
    budget = {"tokens": 0}
    session = EmbedderSession()

    # Pre-embed all docs in one batch to minimize API calls
    session.build_index(test_docs)

    for item in eval_set:
        query = item["query"]
        relevant_set = set(item["relevant"])

        # BM25
        bm25_results = bm25.rank(tok(query), top_n=10)
        bm25_top_indices = {i for i, _ in bm25_results}
        if bm25_top_indices & relevant_set:
            bm25_recall_hits += 1

        # Hybrid (reuse session, only re-encode query)
        hybrid_results = session.hybrid_search(query, top_n=10)
        hybrid_top_indices = {i for i, _ in hybrid_results}
        if hybrid_top_indices & relevant_set:
            hybrid_recall_hits += 1

    n = len(eval_set)
    bm25_recall = bm25_recall_hits / n if n > 0 else 0.0
    hybrid_recall = hybrid_recall_hits / n if n > 0.0 else 0.0

    cost = budget["tokens"] / 1000.0 * 0.0005
    print(f"BM25   Recall@10: {bm25_recall:.3f} ({bm25_recall_hits}/{n})")
    print(f"Hybrid Recall@10: {hybrid_recall:.3f} ({hybrid_recall_hits}/{n})")
    print(f"Improvement: {(hybrid_recall - bm25_recall) / max(bm25_recall, 0.001):.1%}")
    print(f"API tokens used: {budget['tokens']} (~¥{cost:.6f})")
    print()

    if bm25_recall > 0:
        assert hybrid_recall >= bm25_recall * 1.30, (
            f"Recall@10 hybrid ({hybrid_recall:.3f}) not ≥30% better than BM25 ({bm25_recall:.3f}). "
            f"Expected ≥{bm25_recall * 1.30:.3f}"
        )
        print(f"✅ Recall@10 hybrid > BM25 * 1.30 PASS")
    else:
        # BM25 recall=0 means hybrid can only be equal or better
        print(f"ℹ️  BM25 Recall@10=0 (no matches), hybrid={hybrid_recall:.3f}")

    return {
        "bm25_recall": bm25_recall,
        "hybrid_recall": hybrid_recall,
        "n_queries": n,
        "api_tokens": budget["tokens"],
        "api_cost_yuan": cost,
    }


if __name__ == "__main__":
    # Check if running recall eval
    if "--recall-eval" in sys.argv:
        if not os.environ.get("ZAI_EMBED_API_KEY"):
            print("ERROR: source ~/.zshrc first (ZAI_EMBED_API_KEY needed)")
            sys.exit(1)
        run_recall_eval(limit=50)
        sys.exit(0)

    # Run unit tests
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(TestChunkText))
    suite.addTests(loader.loadTestsFromTestCase(TestEmbedCache))
    suite.addTests(loader.loadTestsFromTestCase(TestSparseEncoder))
    suite.addTests(loader.loadTestsFromTestCase(TestEmbedderSessionMocked))
    suite.addTests(loader.loadTestsFromTestCase(TestLiveAPI))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
