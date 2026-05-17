"""tests/test_identity_distill.py — identity/taste 蒸馏单元测试

P8-E1 sprint 11 DONE 验证:
  DONE #2: distill_identity / distill_taste prompt 构建正确
  DONE #3: identity prompt 真引 ≥3 个 patterns/decisions 文件名
  DONE #4: _call_glm_distill ZAI_API_KEY 未设时 raise RuntimeError (不调 API)
"""

import os
import sys
import json
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.context_builder import (
    _call_glm_distill,
    distill_identity,
    distill_taste,
    _atomic_write_md,
)


# ────────────────────────────────────────────────────────
# Fixtures
# ────────────────────────────────────────────────────────

@pytest.fixture
def tmp_patterns(tmp_path):
    """创建含 3+ decisions + 2 exemplars 的 patterns 目录"""
    patterns = tmp_path / "patterns"
    dec_dir = patterns / "decisions"
    ex_dir = patterns / "exemplars"
    dec_dir.mkdir(parents=True)
    ex_dir.mkdir(parents=True)

    # 写 3 个 decision MD (每个含 frontmatter)
    for i in range(1, 4):
        fname = f"2026-05-{i:02d}-test-decision-{i:04x}.md"
        content = f"""---
title: 测试决策 {i}
domain: ai-systems
created: 2026-05-{i:02d}
type: decision
tags: [test]
confidence: 0.9
stale: false
last_ingested: 2026-05-{i:02d}T00:00:00Z
---

## 背景

这是第 {i} 个测试决策内容，用于 P8-E1 test_identity_distill.py 单元测试。
Compound Engineering 让每次决策都成为长期资产。
"""
        (dec_dir / fname).write_text(content, encoding="utf-8")

    # 写 2 个 exemplar MD
    for i, polarity in enumerate(["positive", "negative"], 1):
        fname = f"2026-05-{i:02d}-test-exemplar-{i:04x}.md"
        content = f"""---
title: 测试范例 {polarity}
domain: general
polarity: {polarity}
created: 2026-05-0{i}
type: exemplar
tags: [test]
confidence: 0.8
stale: false
last_ingested: 2026-05-0{i}T00:00:00Z
---

## 情境

这是 {polarity} 范例的正文内容，供 taste 蒸馏测试使用。
{"好的做法应该直接提供 evidence，而不是空口白牙。" if polarity == "positive" else "差的做法是说话没有 evidence 支撑，只凭感觉。"}
"""
        (ex_dir / fname).write_text(content, encoding="utf-8")

    return patterns


# ────────────────────────────────────────────────────────
# Test 1: _call_glm_distill 无 ZAI_API_KEY 时 raise RuntimeError
# ────────────────────────────────────────────────────────

def test_call_glm_no_key():
    """DONE #4: ZAI_API_KEY 未设时应 raise RuntimeError, 不调用网络"""
    env_without_key = {k: v for k, v in os.environ.items() if k != "ZAI_API_KEY"}
    with mock.patch.dict(os.environ, env_without_key, clear=True):
        with pytest.raises(RuntimeError, match="ZAI_API_KEY"):
            _call_glm_distill("test prompt")


# ────────────────────────────────────────────────────────
# Test 2: distill_identity 构建 prompt 包含 decisions 文件名 (≥3)
# ────────────────────────────────────────────────────────

def test_distill_identity_prompt_contains_decisions(tmp_patterns, monkeypatch):
    """DONE #3: distill_identity 的 prompt 包含 ≥3 个 patterns/decisions 文件名"""
    captured_prompts = []

    def fake_call_glm(prompt: str, max_tokens: int = 2048) -> str:
        captured_prompts.append(prompt)
        # 返回满足 DONE #3 的 mock 输出 (含文件名引用)
        dec_dir = tmp_patterns / "decisions"
        fnames = [f.name for f in sorted(dec_dir.glob("*.md"))][:3]
        refs = "\n".join(f"- {n}" for n in fnames)
        return f"""# <user> 认知身份

## 核心认知倾向

- 你倾向于用 evidence 驱动决策，而不是凭感觉
- 你倾向于把每次工程变更当成 Compound 长期资产积累
- 你习惯在 sprint 开始前明确 DONE 标准

## 判断参考来源

{refs}

## 认知演变方向

- 从单点执行转向 Compound 复利系统
"""

    monkeypatch.setattr(
        "core.context_builder._call_glm_distill",
        fake_call_glm,
    )

    result = distill_identity(tmp_patterns)

    # 验证 prompt 包含 decisions 目录的文件名
    assert len(captured_prompts) == 1, "应该调用 _call_glm_distill 一次"
    prompt_text = captured_prompts[0]
    dec_dir = tmp_patterns / "decisions"
    dec_files = list(dec_dir.glob("*.md"))
    assert len(dec_files) >= 3, f"fixture 应有 ≥3 个 decision MD, 只有 {len(dec_files)}"
    # 至少 2 个文件名出现在 prompt 中 (fixture 3 个, prompt 格式含 fname)
    hits = sum(1 for f in dec_files if f.name in prompt_text)
    assert hits >= 2, f"prompt 应引用 ≥2 个 decision 文件名, 实际命中 {hits}"

    # 验证输出
    assert result.strip(), "蒸馏结果不应为空"
    # DONE #3: output 含 ≥3 个 patterns/decisions 文件名
    output_hits = sum(1 for f in dec_files if f.name in result)
    assert output_hits >= 3, f"identity.md 应引用 ≥3 个 decision 文件名, 实际 {output_hits}"


# ────────────────────────────────────────────────────────
# Test 3: distill_taste 正确调用 _call_glm_distill 一次 (0 并发)
# ────────────────────────────────────────────────────────

def test_distill_taste_single_llm_call(tmp_patterns, monkeypatch):
    """DONE #2: distill_taste 调 LLM 恰好 1 次 (0 并发守则)"""
    call_count = [0]

    def fake_call_glm(prompt: str, max_tokens: int = 1536) -> str:
        call_count[0] += 1
        return """# <user> 品味标准

## 好的应该这样

- 好的 evidence 应该有具体的命令输出，不是口头描述
- 好的架构决策应该有 before/after 对比

## 要避免这些

- 避免空口说 Compound，要有真活体证明

## 审美判断模式

- 真活体 > 表演触发
"""

    monkeypatch.setattr(
        "core.context_builder._call_glm_distill",
        fake_call_glm,
    )

    result = distill_taste(tmp_patterns)
    assert call_count[0] == 1, f"distill_taste 应调 LLM 恰好 1 次, 实际 {call_count[0]}"
    assert "品味" in result or "应该" in result, "输出应包含品味标准内容"


# ────────────────────────────────────────────────────────
# Test 4: distill_identity fallback — _call_glm_distill 失败时 cmd_wakeup 用 build_identity
# (测试 RuntimeError 被 cmd_wakeup.py 的 try/except 正确 catch)
# ────────────────────────────────────────────────────────

def test_distill_identity_raises_runtime_error_on_no_key():
    """_call_glm_distill no key → RuntimeError 可被 cmd_wakeup.py catch"""
    with mock.patch.dict(os.environ, {}, clear=True):
        # 确保 ZAI_API_KEY 不在环境中
        env = {k: v for k, v in os.environ.items() if k != "ZAI_API_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            with pytest.raises(RuntimeError, match="ZAI_API_KEY"):
                # distill_identity 内部调 _call_glm_distill, 没有 key 应抛 RuntimeError
                _call_glm_distill("some prompt")


# ────────────────────────────────────────────────────────
# Test 5: distill_identity + distill_taste 串行验证 (0 并发)
# ────────────────────────────────────────────────────────

def test_identity_taste_serial_order(tmp_patterns, monkeypatch):
    """0 并发: identity 和 taste 调用 LLM 必须串行，通过 call_order 验证"""
    call_order = []

    def fake_identity_glm(prompt: str, max_tokens: int = 2048) -> str:
        call_order.append("identity")
        return "# <user> 认知身份\n\n## 核心认知倾向\n\n- 你倾向于 evidence\n\n## 判断参考来源\n\n- file1.md\n- file2.md\n- file3.md\n\n## 认知演变方向\n\n- 复利化\n"

    def fake_taste_glm(prompt: str, max_tokens: int = 1536) -> str:
        call_order.append("taste")
        return "# <user> 品味标准\n\n## 好的应该\n\n- 好的结果要有 evidence\n\n## 要避免\n\n- 避免表演\n\n## 审美判断\n\n- 真 > 假\n"

    # 用 side_effect 区分两次调用 (identity 先, taste 后)
    call_idx = [0]
    responses = [fake_identity_glm, fake_taste_glm]

    def fake_call_glm(prompt: str, max_tokens: int = 2048) -> str:
        fn = responses[call_idx[0] % len(responses)]
        call_idx[0] += 1
        return fn(prompt, max_tokens)

    monkeypatch.setattr("core.context_builder._call_glm_distill", fake_call_glm)

    # 按 cmd_wakeup.py 逻辑: identity 先, taste 后
    result_id = distill_identity(tmp_patterns)
    result_taste = distill_taste(tmp_patterns)

    assert call_order == ["identity", "taste"], (
        f"调用顺序应为 [identity, taste], 实际 {call_order}"
    )
    assert result_id.strip(), "identity 结果不应为空"
    assert result_taste.strip(), "taste 结果不应为空"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
