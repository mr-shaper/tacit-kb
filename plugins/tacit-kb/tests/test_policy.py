"""TDD tests for Policy engine — tacit-kb W2.

Phase 1: rule-based read/write/forget decision engine.
Phase 2 (留 v2): LLM decision + dedup + integration with kb.py query.
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "scripts"))

import pytest
from core.policy import Policy, PolicyDecision


def test_read_returns_top_k_by_relevance():
    p = Policy()
    decision = p.read(query="test", domain="ai-systems", top_k=5)
    assert isinstance(decision, PolicyDecision)
    assert decision.action == "read"
    assert len(decision.results) <= 5


def test_read_top_k_bounded():
    p = Policy()
    d = p.read(query="test", top_k=100)
    assert len(d.results) <= 100


def test_read_respects_stale_filter():
    p = Policy()
    d = p.read(query="test", filter_stale=True)
    assert all(not r.get("stale", False) for r in d.results)


def test_write_decides_based_on_hint_decision():
    p = Policy()
    d = p.write(content="content here", domain="general", hint="decision")
    assert d.action == "write"
    assert d.compound_check == True
    assert d.target == "patterns"


def test_write_decides_based_on_hint_qa_archive():
    p = Policy()
    d = p.write(content="content", domain="general", hint="qa_archive")
    assert d.target == "raw_only"


def test_write_unknown_domain_skip():
    p = Policy()
    d = p.write(content="x", domain="unknown_domain", hint="decision")
    assert d.action == "skip"


def test_write_unknown_hint_skip():
    p = Policy()
    d = p.write(content="x", domain="general", hint="bogus_hint")
    assert d.action == "skip"


def test_forget_returns_skip_when_no_evidence():
    p = Policy()
    d = p.forget(slug="something", evidence_supersedes=None)
    assert d.action == "skip"


def test_forget_with_evidence():
    p = Policy()
    d = p.forget(slug="old-pattern", evidence_supersedes="new-pattern")
    assert d.action == "forget"


def test_decision_is_dataclass():
    p = Policy()
    d = p.read(query="x")
    assert hasattr(d, "action")
    assert hasattr(d, "compound_check")


def test_compound_three_laws_enforced_on_write():
    p = Policy()
    d = p.write(content="x", domain="ai-systems", hint="decision")
    assert d.compound_check == True
