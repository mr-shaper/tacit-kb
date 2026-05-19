"""索引器 — 维护 _index.md 文件"""

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import KB_DIR, DOMAINS, PATTERN_TYPES, read_frontmatter, list_entries, load_config


def rebuild_domain_index(domain: str, kb_dir: Path = KB_DIR):
    """重建 wiki/{domain}/_index.md"""
    wiki_dir = kb_dir / "wiki" / domain
    index_path = wiki_dir / "_index.md"
    
    lines = [f"# {domain} 域索引", ""]
    
    # Summaries
    sum_dir = wiki_dir / "summaries"
    summaries = list_entries(sum_dir, type_filter="summary") if sum_dir.exists() else []
    lines.append(f"## Summaries ({len(summaries)})")
    lines.append("")
    for e in summaries:
        m = e["meta"]
        focal = m.get("focal", "")
        if len(focal) > 60:
            focal = focal[:57] + "..."
        lines.append(f"- [{m.get('title','?')}](summaries/{e['path'].name}) — {focal} ({m.get('created','?')})")
    lines.append("")
    
    # Concepts
    con_dir = wiki_dir / "concepts"
    concepts = list_entries(con_dir, type_filter="concept") if con_dir.exists() else []
    lines.append(f"## Concepts ({len(concepts)})")
    lines.append("")
    for e in concepts:
        m = e["meta"]
        mentions = m.get("mentions", 0)
        lines.append(f"- [{m.get('title','?')}](concepts/{e['path'].name}) — mentions: {mentions} ({m.get('updated','?')})")
    lines.append("")
    
    index_path.write_text("\n".join(lines), encoding="utf-8")


def rebuild_master_index(kb_dir: Path = KB_DIR):
    """重建 wiki/_index.md — 只放统计摘要（省 tokens）"""
    config = load_config(kb_dir)
    domains = config.get("domains", DOMAINS)
    
    lines = ["# Knowledge Base Index", ""]
    lines.append("| Domain | Summaries | Concepts | Last Updated |")
    lines.append("|--------|-----------|----------|-------------|")
    
    for domain in domains:
        wiki_dir = kb_dir / "wiki" / domain
        sum_count = len(list((wiki_dir / "summaries").glob("*.md"))) if (wiki_dir / "summaries").exists() else 0
        con_count = len(list((wiki_dir / "concepts").glob("*.md"))) if (wiki_dir / "concepts").exists() else 0
        
        # Find latest update date
        latest = "—"
        for subdir in ["summaries", "concepts"]:
            d = wiki_dir / subdir
            if d.exists():
                for f in d.glob("*.md"):
                    m, _ = read_frontmatter(f)
                    u = m.get("updated", m.get("created", ""))
                    # sprint 17 fix: coerce to str 防 datetime.date vs str 类型 mismatch
                    if str(u) > str(latest):
                        latest = str(u)
        
        if sum_count + con_count > 0:
            lines.append(f"| {domain} | {sum_count} | {con_count} | {latest} |")
    
    lines.append("")
    lines.append(f"Last compiled: {config.get('last_compiled', '—')}")
    
    (kb_dir / "wiki" / "_index.md").write_text("\n".join(lines), encoding="utf-8")


def rebuild_pattern_index(kb_dir: Path = KB_DIR):
    """重建 patterns/_index.md"""
    lines = ["# Pattern Index", ""]
    
    for type_plural in PATTERN_TYPES:
        type_dir = kb_dir / "patterns" / type_plural
        entries = list_entries(type_dir) if type_dir.exists() else []
        lines.append(f"## {type_plural.title()} ({len(entries)})")
        lines.append("")
        for e in entries:
            m = e["meta"]
            domain = m.get("domain", m.get("source_domain", "?"))
            lines.append(f"- [{m.get('title', '?')}]({type_plural}/{e['path'].name}) — {domain} ({m.get('created', '?')})")
        lines.append("")
    
    (kb_dir / "patterns" / "_index.md").write_text("\n".join(lines), encoding="utf-8")


def rebuild_all(kb_dir: Path = KB_DIR):
    """重建所有索引"""
    config = load_config(kb_dir)
    domains = config.get("domains", DOMAINS)
    for domain in domains:
        rebuild_domain_index(domain, kb_dir)
    rebuild_master_index(kb_dir)
    rebuild_pattern_index(kb_dir)
