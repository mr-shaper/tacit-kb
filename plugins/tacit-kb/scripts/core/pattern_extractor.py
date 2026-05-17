"""Pattern 提取器 — 从对话中提取默会知识模式"""

from pathlib import Path
from commands.cmd_helpers import (
    KB_DIR, TEMPLATES_DIR, PATTERN_TYPE_MAP,
    slugify, read_frontmatter, write_frontmatter,
    now_iso, list_entries
)
from core.moc_updater import auto_moc  # v4: 增量防孤岛 hook


def prepare_extraction(type_name: str, domain: str, kb_dir: Path = KB_DIR,
                       context: str = None) -> str:
    """读取模板，组装提取 prompt

    Args:
        type_name: decision/exemplar/analogy/evolution
        domain: 域名
        context: 可选的对话上下文摘要

    Returns:
        提取 prompt 字符串（输出到 stdout，Claude 读取后填充）
    """
    # 读取对应模板
    template_path = TEMPLATES_DIR / f"{type_name}.md"
    if not template_path.exists():
        return f"❌ 模板不存在: {template_path}"

    template_content = template_path.read_text(encoding="utf-8")

    # 读取已有 patterns 索引片段（避免重复）
    type_plural = PATTERN_TYPE_MAP.get(type_name, type_name)
    pattern_dir = kb_dir / "patterns" / type_plural
    existing_patterns = []
    if pattern_dir.exists():
        entries = list_entries(pattern_dir)
        for e in entries[:10]:  # 最多显示最近 10 条
            m = e["meta"]
            if m.get("domain") == domain or type_name in ("analogy",):
                existing_patterns.append(f"- {m.get('title', '(无标题)')} ({m.get('created', '?')})")

    # 组装 prompt
    lines = []
    lines.append(f"# 提取 {type_name} 模式 — {domain} 域")
    lines.append("")
    lines.append("## 模板")
    lines.append("")
    lines.append("请按以下模板填写内容。保留段落标题，替换 {{}} 占位符中的内容。")
    lines.append("")
    lines.append(template_content)
    lines.append("")

    if existing_patterns:
        lines.append("## 已有同类 Pattern（避免重复）")
        lines.append("")
        for p in existing_patterns:
            lines.append(p)
        lines.append("")

    if context:
        lines.append("## 对话上下文")
        lines.append("")
        lines.append(context)
        lines.append("")

    lines.append("## 指令")
    lines.append("")
    lines.append(f"请基于当前对话或你的认知，填充上述 {type_name} 模板。")
    lines.append("输出纯 JSON 格式，包含以下字段：")

    if type_name == "decision":
        lines.append('{"title": "决策标题", "domain": "域", "context": "情境简述", "body": "填充后的完整 markdown body（从 ## 情境 开始）"}')
    elif type_name == "exemplar":
        lines.append('{"title": "范例标题", "domain": "域", "polarity": "positive或negative", "body": "填充后的完整 markdown body（从 ## 范例 开始）"}')
    elif type_name == "analogy":
        lines.append('{"title": "类比标题", "source_domain": "域A", "target_domain": "域B", "body": "填充后的完整 markdown body（从 ## 类比映射 开始）"}')
    elif type_name == "evolution":
        lines.append('{"title": "演变标题", "domain": "域", "body": "填充后的完整 markdown body（从 ## 旧承诺 开始）"}')

    return "\n".join(lines)


def write_pattern(type_name: str, data: dict, kb_dir: Path = KB_DIR) -> Path:
    """将 Claude 填充的内容写入 patterns/ 目录

    Args:
        type_name: decision/exemplar/analogy/evolution
        data: Claude 返回的 JSON dict
        kb_dir: 知识库根目录

    Returns:
        写入的文件路径
    """
    # v4.2 防御层 2：即便 caller 绕过 cmd_extract，这里也拒绝空壳
    title = (data.get("title") or "").strip()
    body = (data.get("body") or "").strip()
    if not title or title.lower() == "untitled":
        raise ValueError(f"write_pattern 拒绝：title 无效 ({title!r})。空 title 或占位 'untitled' 都会产生空壳。")
    if len(body) < 30:
        raise ValueError(f"write_pattern 拒绝：body 长度 {len(body)} < 30 字符。只有 frontmatter 没 body 的文件是空壳。")

    type_plural = PATTERN_TYPE_MAP.get(type_name, type_name)
    slug = slugify(title)
    date = now_iso()

    dest_dir = kb_dir / "patterns" / type_plural
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{date}-{slug}.md"

    # 构建 frontmatter
    meta = {"title": title, "type": type_name, "created": date}

    if type_name == "decision":
        meta["domain"] = data.get("domain", "general")
        meta["context"] = data.get("context", "")
        if data.get("impact"):
            meta["impact"] = data["impact"]  # v1.2.2: 影响追踪
    elif type_name == "exemplar":
        meta["domain"] = data.get("domain", "general")
        meta["polarity"] = data.get("polarity", "positive")
    elif type_name == "analogy":
        meta["source_domain"] = data.get("source_domain", "general")
        meta["target_domain"] = data.get("target_domain", "general")
    elif type_name == "evolution":
        meta["domain"] = data.get("domain", "general")

    # body 已在函数开头校验并 strip，这里直接使用
    write_frontmatter(dest, meta, body)

    # v4: auto-MOC hook — 新 pattern 自动入 patterns/{type_plural}/_MOC-{type_plural}.md
    auto_moc(kb_dir, dest, meta)

    # 更新 patterns/_index.md
    _update_pattern_index(kb_dir)

    return dest


def _update_pattern_index(kb_dir: Path):
    """重建 patterns/_index.md"""
    index_path = kb_dir / "patterns" / "_index.md"
    lines = ["# Pattern Index", ""]

    for type_plural in ["decisions", "exemplars", "analogies", "evolution"]:
        type_dir = kb_dir / "patterns" / type_plural
        if not type_dir.exists():
            continue
        entries = list_entries(type_dir)
        lines.append(f"## {type_plural.title()} ({len(entries)})")
        lines.append("")
        for e in entries:
            m = e["meta"]
            domain = m.get("domain", m.get("source_domain", "?"))
            lines.append(f"- [{m.get('title', '?')}]({type_plural}/{e['path'].name}) — {domain} ({m.get('created', '?')})")
        lines.append("")

    index_path.write_text("\n".join(lines), encoding="utf-8")
