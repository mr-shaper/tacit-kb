"""tests/test_compile_queue.py — compile_queue.py 单元测试

覆盖:
  - R18 atomic write 正常路径
  - R18 atomic write 空内容防御 (size > 0 check)
  - enqueue / list / pop / clear 完整队列生命周期
  - pop 幂等: pop 不存在 slug 返回 None
  - queue_status 域统计
  - slug → path 安全转义 (路径分隔符去除)
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

# 将 scripts/ 加入 sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

import compile_queue as cq


# ────────────────────────────────────────────────────────
# Fixtures
# ────────────────────────────────────────────────────────

@pytest.fixture
def tmp_queue(tmp_path):
    """返回一个临时 .queue/ 目录"""
    q = tmp_path / ".queue"
    q.mkdir()
    return q


@pytest.fixture
def tmp_kb(tmp_path):
    """返回一个临时 KB 目录（含 .queue/）"""
    kb = tmp_path / "knowledge-base"
    kb.mkdir()
    (kb / ".queue").mkdir()
    return kb


# ────────────────────────────────────────────────────────
# Test 1: R18 atomic_write — 正常路径
# ────────────────────────────────────────────────────────

def test_atomic_write_normal(tmp_path):
    """R18: 正常路径 — 写入后内容可读，文件在 target 路径"""
    target = tmp_path / "test.txt"
    content = "hello R18 atomic write\n中文测试"
    cq.atomic_write(target, content)
    assert target.exists(), "atomic write 后 target 应存在"
    assert target.read_text(encoding="utf-8") == content
    # 无残留临时文件
    tmp_files = list(tmp_path.glob(".queue-tmp-*.tmp"))
    assert len(tmp_files) == 0, f"不应有残留临时文件: {tmp_files}"


# ────────────────────────────────────────────────────────
# Test 2: R18 atomic_write — size > 0 防御
# ────────────────────────────────────────────────────────

def test_atomic_write_empty_content(tmp_path):
    """R18: 空字符串写入应抛出 RuntimeError (size > 0 守卫)"""
    target = tmp_path / "empty.txt"
    with pytest.raises(RuntimeError, match="R18-GUARD"):
        cq.atomic_write(target, "")
    # target 不应被创建
    assert not target.exists(), "空写入不应创建 target"
    # 无残留临时文件
    tmp_files = list(tmp_path.glob(".queue-tmp-*.tmp"))
    assert len(tmp_files) == 0, f"不应有残留临时文件: {tmp_files}"


# ────────────────────────────────────────────────────────
# Test 3: enqueue / list / pop 完整生命周期
# ────────────────────────────────────────────────────────

def test_enqueue_list_pop(tmp_queue):
    """完整队列生命周期: enqueue → list → pop"""
    content_a = "prompt for ai-systems__doc-a"
    content_b = "prompt for ai-systems__doc-b"

    # enqueue 两个
    cq.enqueue("ai-systems__doc-a", content_a, tmp_queue)
    cq.enqueue("ai-systems__doc-b", content_b, tmp_queue)

    # list 返回 2 个，按文件名排序
    slugs = cq.list_queue(tmp_queue)
    assert len(slugs) == 2
    assert "ai-systems__doc-a" in slugs
    assert "ai-systems__doc-b" in slugs

    # pop 队头
    result = cq.pop_queue(queue_dir=tmp_queue)
    assert result is not None
    slug, content = result
    assert content in (content_a, content_b)

    # pop 后 list 减 1
    slugs_after = cq.list_queue(tmp_queue)
    assert len(slugs_after) == 1


# ────────────────────────────────────────────────────────
# Test 4: pop 不存在 slug 返回 None
# ────────────────────────────────────────────────────────

def test_pop_nonexistent_slug(tmp_queue):
    """pop 不存在的 slug 应返回 None，不抛异常"""
    cq.enqueue("domain__real-slug", "content", tmp_queue)
    result = cq.pop_queue(slug="domain__ghost-slug", queue_dir=tmp_queue)
    assert result is None, "不存在的 slug 应返回 None"
    # 原始 slug 不受影响
    assert len(cq.list_queue(tmp_queue)) == 1


# ────────────────────────────────────────────────────────
# Test 5: clear 清空队列
# ────────────────────────────────────────────────────────

def test_clear_queue(tmp_queue):
    """clear 后队列为空"""
    cq.enqueue("d__s1", "p1", tmp_queue)
    cq.enqueue("d__s2", "p2", tmp_queue)
    cq.enqueue("d__s3", "p3", tmp_queue)

    n = cq.clear_queue(tmp_queue)
    assert n == 3, f"clear 应返回删除数量 3, got {n}"
    assert cq.list_queue(tmp_queue) == [], "clear 后队列应为空"


# ────────────────────────────────────────────────────────
# Test 6: queue_status 域统计
# ────────────────────────────────────────────────────────

def test_queue_status(tmp_queue):
    """queue_status 应正确统计各域数量"""
    cq.enqueue("ai-systems__doc-1", "p1", tmp_queue)
    cq.enqueue("ai-systems__doc-2", "p2", tmp_queue)
    cq.enqueue("general__note-1", "p3", tmp_queue)

    st = cq.queue_status(tmp_queue)
    assert st["count"] == 3
    assert st["domains"].get("ai-systems") == 2
    assert st["domains"].get("general") == 1


# ────────────────────────────────────────────────────────
# Test 7: slug_to_path 安全转义
# ────────────────────────────────────────────────────────

def test_slug_to_path_safety(tmp_queue):
    """slug 中的 / 和 \\ 应被替换为 _ 防路径注入"""
    path = cq.slug_to_path("ai-systems/../../evil", tmp_queue)
    assert "/" not in path.name, f"路径名不应含 /: {path.name}"
    assert "\\" not in path.name, f"路径名不应含 \\\\: {path.name}"


# ────────────────────────────────────────────────────────
# Test 8: enqueue 幂等覆盖
# ────────────────────────────────────────────────────────

def test_enqueue_idempotent_overwrite(tmp_queue):
    """同一 slug enqueue 两次 → 内容覆盖，队列仍只有 1 个"""
    cq.enqueue("dom__slug", "first content", tmp_queue)
    cq.enqueue("dom__slug", "second content", tmp_queue)

    slugs = cq.list_queue(tmp_queue)
    assert len(slugs) == 1, "幂等覆盖后队列应只有 1 个"

    result = cq.pop_queue(queue_dir=tmp_queue)
    assert result is not None
    _, content = result
    assert content == "second content", "应读到最新内容"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
