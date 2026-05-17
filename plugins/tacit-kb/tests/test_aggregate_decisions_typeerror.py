"""
TDD test: R7 TypeError fix — _compress_line must handle non-str input.

Reproduce: _aggregate_decisions entries where meta["title"] is a list
causes TypeError in _compress_line (list + str concatenation).
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from core.context_builder import _aggregate_decisions, _compress_line


def test_compress_line_handles_list():
    """_compress_line must coerce list to str, not raise TypeError."""
    result = _compress_line(["nested", "list"], 15)
    assert isinstance(result, str), f"Expected str, got {type(result)}"


def test_compress_line_handles_none():
    """_compress_line must coerce None to str."""
    result = _compress_line(None, 15)
    assert isinstance(result, str), f"Expected str, got {type(result)}"


def test_compress_line_handles_normal_str():
    """_compress_line still works correctly for normal str input."""
    result = _compress_line("正常字符串标题", 5)
    assert isinstance(result, str)
    assert len(result) <= 6 + 1  # max_len + optional ellipsis


def test_aggregate_decisions_handles_list_titles():
    """Reproduce R7: TypeError when title field contains list instead of str."""
    entries = [
        {"meta": {"domain": "ai-systems", "title": ["nested", "list"], "score": 0.9}},
        {"meta": {"domain": "ai-systems", "title": ["another", "list"], "score": 0.85}},
        {"meta": {"domain": "ai-systems", "title": ["third", "entry"], "score": 0.80}},
    ]
    # Should not raise TypeError — must return list of str
    result = _aggregate_decisions(entries)
    assert isinstance(result, list), f"Expected list, got {type(result)}"
    assert len(result) > 0
    for item in result:
        assert isinstance(item, str), f"Result items must be str, got {type(item)}: {item}"


def test_aggregate_decisions_handles_mixed_titles():
    """Mixed str and list titles in same domain — no TypeError."""
    entries = [
        {"meta": {"domain": "general", "title": "normal title", "score": 0.9}},
        {"meta": {"domain": "general", "title": ["list", "title"], "score": 0.8}},
        {"meta": {"domain": "general", "title": None, "score": 0.7}},
    ]
    result = _aggregate_decisions(entries)
    assert isinstance(result, list)
    for item in result:
        assert isinstance(item, str)


def test_aggregate_decisions_normal_case_unaffected():
    """Regression guard: normal str titles still work after fix."""
    entries = [
        {"meta": {"domain": "skills", "title": "决策：选 argus v1.1", "score": 0.9}},
        {"meta": {"domain": "skills", "title": "决策：走 doc-sync 主入口", "score": 0.85}},
        {"meta": {"domain": "skills", "title": "决策：禁止裸 kb.py", "score": 0.80}},
    ]
    result = _aggregate_decisions(entries)
    assert isinstance(result, list)
    assert len(result) == 1  # 3 entries in same domain → aggregated to 1
    assert "skills" in result[0]
    assert "3 个判断" in result[0]
