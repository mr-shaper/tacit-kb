"""上下文构建器 — Polanyi 内居式认知注入"""
import sys
import logging
from pathlib import Path
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import KB_DIR, list_entries, read_frontmatter


def build_identity(patterns_dir: Path) -> str:
    """从 decisions + exemplars 提炼认知倾向"""
    lines = ["# 认知身份", ""]
    lines.append("基于以下判断模式和范例，提炼 <user> 的认知倾向。")
    lines.append("输出格式: 3-5 条'你倾向于...'的判断习惯，不是特征描述。")
    lines.append("")

    # 收集 decisions
    dec_dir = patterns_dir / "decisions"
    if dec_dir.exists():
        entries = list_entries(dec_dir)
        if entries:
            lines.append("## 决策记录")
            for e in entries[:10]:
                m = e["meta"]
                lines.append(f"- [{m.get('title','')}] {m.get('domain','')} ({m.get('created','')})")
                body_preview = e["body"][:200] if e["body"] else ""
                if body_preview:
                    lines.append(f"  {body_preview}...")
            lines.append("")

    # 收集 exemplars
    ex_dir = patterns_dir / "exemplars"
    if ex_dir.exists():
        entries = list_entries(ex_dir)
        if entries:
            lines.append("## 品味范例")
            for e in entries[:10]:
                m = e["meta"]
                lines.append(f"- [{m.get('polarity','?')}] {m.get('title','')} ({m.get('domain','')})")
            lines.append("")

    return "\n".join(lines)


def build_taste(patterns_dir: Path) -> str:
    """从 exemplars 提炼审美标准"""
    lines = ["# 品味标准", ""]
    lines.append("基于以下正面/负面范例，提炼 <user> 的审美判断模式。")
    lines.append("输出格式: 3-5 条'好的X应该...'或'避免...'的标准。")
    lines.append("")

    ex_dir = patterns_dir / "exemplars"
    if ex_dir.exists():
        entries = list_entries(ex_dir)
        pos = [e for e in entries if e["meta"].get("polarity") == "positive"]
        neg = [e for e in entries if e["meta"].get("polarity") == "negative"]

        if pos:
            lines.append("## 正面范例 (好)")
            for e in pos[:5]:
                lines.append(f"- {e['meta'].get('title','')} — {e['body'][:150]}...")
            lines.append("")
        if neg:
            lines.append("## 负面范例 (差)")
            for e in neg[:5]:
                lines.append(f"- {e['meta'].get('title','')} — {e['body'][:150]}...")

    return "\n".join(lines)


def build_blindspots(lint_results: list) -> str:
    """从 lint 结果提取盲区"""
    lines = ["# 盲区和矛盾", ""]

    empty_domains  = [r["message"] for r in lint_results if r["check_id"] == 6]
    imbalanced     = [r["message"] for r in lint_results if r["check_id"] == 7]
    contradictions = [r["message"] for r in lint_results if r["check_id"] == 8]
    coverage_gaps  = [r["message"] for r in lint_results if r["check_id"] == 9]

    if empty_domains:
        lines.append("## 空白域")
        for m in empty_domains:
            lines.append(f"- {m}")
        lines.append("")

    if coverage_gaps:
        lines.append("## 知识覆盖空白")
        for m in coverage_gaps:
            lines.append(f"- {m}")
        lines.append("")

    if imbalanced:
        lines.append("## Pattern 不平衡")
        for m in imbalanced:
            lines.append(f"- {m}")
        lines.append("")

    if contradictions:
        lines.append("## 潜在矛盾")
        for m in contradictions:
            lines.append(f"- {m}")

    if not any([empty_domains, imbalanced, contradictions, coverage_gaps]):
        lines.append("暂无明显盲区。")

    return "\n".join(lines)


def _compress_line(text: str, max_len: int = 20) -> str:
    """按标点边界截断，不硬切"""
    if not isinstance(text, str):
        text = str(text)  # type-coerce: 防 list/dict/None 导致 TypeError (R7 fix)
    if len(text) <= max_len:
        return text
    for i in range(max_len, 0, -1):
        if text[i] in '，。、；！？,.:;!?':
            return text[:i+1]
    return text[:max_len] + "…"


def _aggregate_decisions(entries: list) -> list:
    """合并同域 ≥3 条决策，<3 条保持个体"""
    by_domain = {}
    for e in entries:
        d = e["meta"].get("domain", "general")
        if d not in by_domain:
            by_domain[d] = []
        by_domain[d].append(e)
    result = []
    for domain, group in by_domain.items():
        if len(group) >= 3:
            titles = [g["meta"].get("title", "") for g in group]
            result.append(f"[{domain}] {len(group)} 个判断: {', '.join(_compress_line(t, 15) for t in titles)}")
        else:
            for g in group:
                result.append(f"[{domain}] {g['meta'].get('title', '')}")
    return result


def build_wakeup(context_dir: Path, kb_dir: Path = KB_DIR, max_tokens: int = 300) -> str:
    """组装内居式 wakeup 注入

    缓存 72h 内直接返回，否则重新组装。
    输出不是'关于 <user> 的信息'，而是让 Claude '从 <user> 的认知模式出发思考'。
    """
    cache_path = context_dir / "wakeup-cache.md"

    # 检查缓存新鲜度 (72h)
    if cache_path.exists():
        content = cache_path.read_text(encoding="utf-8").strip()
        if content:
            try:
                stat = cache_path.stat()
                mtime = datetime.fromtimestamp(stat.st_mtime)
                if datetime.now() - mtime < timedelta(hours=72):
                    return content
            except (OSError, ValueError) as e:
                logger.warning(f"context_builder load failed: {path if 'path' in dir() else 'unknown'}: {e}")

    # 重新组装
    lines = []
    lines.append("## 你现在带着的认知模型")
    lines.append("")

    # Identity: 从 .context/identity.md 提取（如果已 rebuild）
    identity_path = context_dir / "identity.md"
    if identity_path.exists():
        id_content = identity_path.read_text(encoding="utf-8").strip()
        if id_content and not id_content.startswith("# 认知身份"):
            lines.append("你对问题的第一反应应该是:")
            for line in id_content.splitlines()[:3]:
                if line.strip().startswith("- "):
                    lines.append(line)
            lines.append("")

    # Taste: 从 .context/taste.md 提取
    taste_path = context_dir / "taste.md"
    if taste_path.exists():
        taste_content = taste_path.read_text(encoding="utf-8").strip()
        if taste_content and not taste_content.startswith("# 品味标准"):
            lines.append("你的审美标准:")
            for line in taste_content.splitlines()[:3]:
                if line.strip().startswith("- "):
                    lines.append(line)
            lines.append("")

    # 最近决策 (AAAK Aggregation: 同域≥3条合并)
    patterns_dir = kb_dir / "patterns"
    dec_dir = patterns_dir / "decisions"
    if dec_dir.exists():
        entries = list_entries(dec_dir)
        if entries:
            aggregated = _aggregate_decisions(entries[:6])
            lines.append("你最近做了这些承诺（作为附属意识参考）:")
            for a in aggregated:
                lines.append(f"- {a}")
            lines.append("")

    # 最近 2 个 evolution
    evo_dir = patterns_dir / "evolution"
    if evo_dir.exists():
        entries = list_entries(evo_dir)
        if entries:
            lines.append("你的认知正在这些方向上演变:")
            for e in entries[:2]:
                m = e["meta"]
                lines.append(f"- [{m.get('domain','')}] {m.get('title','')}")
            lines.append("")

    # Blindspots
    blindspots_path = context_dir / "blindspots.md"
    if blindspots_path.exists():
        bs_content = blindspots_path.read_text(encoding="utf-8").strip()
        if bs_content and "暂无" not in bs_content:
            lines.append("盲区提醒:")
            for line in bs_content.splitlines()[:3]:
                if line.strip().startswith("- "):
                    lines.append(line)

    # 按行截断到 max_tokens (保持完整行，不截半句)
    max_chars = int(max_tokens / 1.5)
    result_lines = []
    char_count = 0
    for line in lines:
        if char_count + len(line) > max_chars:
            break
        result_lines.append(line)
        char_count += len(line) + 1
    result = "\n".join(result_lines)

    # 写缓存
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(result, encoding="utf-8")

    return result
