"""tests/test_wakeup_invalidate.py — wakeup cache 失效 + R18 atomic write 单元测试

P8-E1 sprint 11 DONE 验证:
  DONE #1: ingest 后 wakeup-cache.md 被 rm → wakeup 重建 mtime 更新
  DONE #4 (partial): _atomic_write_md R18 6 子条 (mktemp + trap + size>0 + validate + atomic mv)
"""

import os
import sys
import time
import tempfile
from pathlib import Path

import pytest

# scripts/ 加入 sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.context_builder import (
    _atomic_write_md,
    build_wakeup,
)


# ────────────────────────────────────────────────────────
# Fixtures
# ────────────────────────────────────────────────────────

@pytest.fixture
def tmp_kb(tmp_path):
    """最小可用 KB 骨架: .context/ + patterns/decisions/ + patterns/exemplars/"""
    kb = tmp_path / "knowledge-base"
    (kb / ".context").mkdir(parents=True)
    (kb / "patterns" / "decisions").mkdir(parents=True)
    (kb / "patterns" / "exemplars").mkdir(parents=True)
    (kb / "patterns" / "evolution").mkdir(parents=True)
    return kb


# ────────────────────────────────────────────────────────
# Test 1: wakeup-cache.md 被 rm 后 build_wakeup 重建
# ────────────────────────────────────────────────────────

def test_cache_invalidation_rebuild(tmp_kb):
    """DONE #1: wakeup-cache.md 删除后 build_wakeup 重建并更新 mtime"""
    context_dir = tmp_kb / ".context"
    cache_path = context_dir / "wakeup-cache.md"

    # 先跑一次 wakeup 建立 cache
    build_wakeup(context_dir, tmp_kb)
    assert cache_path.exists(), "第一次 wakeup 应建立 cache"
    mtime1 = cache_path.stat().st_mtime

    # 模拟 kb-ingest-compile.sh 末尾 rm -f cache
    cache_path.unlink()
    assert not cache_path.exists(), "rm 后 cache 应不存在"

    # 等 1s 保证 mtime 不同
    time.sleep(1.05)

    # 第二次 wakeup 应重建 cache
    build_wakeup(context_dir, tmp_kb)
    assert cache_path.exists(), "rm 后再次 wakeup 应重建 cache"
    mtime2 = cache_path.stat().st_mtime
    assert mtime2 > mtime1, f"重建后 mtime ({mtime2}) 应 > 删除前 mtime ({mtime1})"


# ────────────────────────────────────────────────────────
# Test 2: R18 _atomic_write_md — 正常路径
# ────────────────────────────────────────────────────────

def test_atomic_write_md_normal(tmp_path):
    """DONE #4: R18 正常路径 — 写入后文件存在且内容正确, 无残留 tmpfile"""
    target = tmp_path / "identity.md"
    content = "# <user> 认知身份\n\n- 你倾向于用第一性原理分解问题\n- 你倾向于 Compound 长期投资\n"
    _atomic_write_md(target, content)
    assert target.exists(), "atomic write 后 target 应存在"
    assert target.read_text(encoding="utf-8") == content

    # 无残留临时文件
    tmp_files = list(tmp_path.glob(".identity-taste-tmp-*.tmp"))
    assert len(tmp_files) == 0, f"不应有残留临时文件: {tmp_files}"


# ────────────────────────────────────────────────────────
# Test 3: R18 _atomic_write_md — empty content 防御
# ────────────────────────────────────────────────────────

def test_atomic_write_md_empty_guard(tmp_path):
    """DONE #4: R18 size>0 守卫 — 空字符串写入应抛 RuntimeError"""
    target = tmp_path / "taste.md"
    with pytest.raises(RuntimeError, match="R18-GUARD"):
        _atomic_write_md(target, "")
    assert not target.exists(), "空内容不应创建 target"
    tmp_files = list(tmp_path.glob(".identity-taste-tmp-*.tmp"))
    assert len(tmp_files) == 0, f"不应有残留临时文件: {tmp_files}"


# ────────────────────────────────────────────────────────
# Test 4: wakeup 72h cache 有效期内不重建
# ────────────────────────────────────────────────────────

def test_cache_72h_freshness(tmp_kb):
    """DONE #1 关联: 72h 内 cache 仍有效, build_wakeup 返回 cache 内容"""
    context_dir = tmp_kb / ".context"
    cache_path = context_dir / "wakeup-cache.md"

    # 手动写一个带有效内容的 cache
    fake_content = "## 你现在带着的认知模型\n\n- 你倾向于第一性原理\n"
    cache_path.write_text(fake_content, encoding="utf-8")
    # mtime 就是刚刚 (< 72h)
    result = build_wakeup(context_dir, tmp_kb)
    # build_wakeup 读 cache 后 strip()，与写入内容 strip() 比较
    assert result.strip() == fake_content.strip(), "72h 内 cache 应直接返回"


# ────────────────────────────────────────────────────────
# Test 5: _atomic_write_md 父目录自动创建
# ────────────────────────────────────────────────────────

def test_atomic_write_md_creates_parent(tmp_path):
    """R18 + Invariant #7: 父目录不存在时应自动创建"""
    nested = tmp_path / "deep" / "context" / "identity.md"
    content = "# 认知\n\n- 你倾向于...\n"
    _atomic_write_md(nested, content)
    assert nested.exists(), "父目录应被自动创建, 文件应存在"
    assert nested.read_text(encoding="utf-8") == content


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
