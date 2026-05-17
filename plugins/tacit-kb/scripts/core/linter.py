"""知识库健康检查"""
import re
import sys
from pathlib import Path
from datetime import date, timedelta

sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import (
    KB_DIR, DOMAINS, PATTERN_TYPES,
    read_frontmatter, list_entries, load_config
)
from commands.cmd_link import LAYER2_BLOCKLIST, _is_plausible_slug


def run_all_checks(kb_dir: Path = KB_DIR, fix: bool = False, domain_filter: str = None, deep: bool = False) -> list:
    """运行全部 10 项检查，返回 [{check_id, severity, message, file, fixed}]"""
    results = []
    config = load_config(kb_dir)
    domains = [domain_filter] if domain_filter else config.get("domains", DOMAINS)
    today = date.today()

    for domain in domains:
        # #1 孤儿 raw (>7天未编译) — WARN
        raw_dir = kb_dir / "raw" / domain
        if raw_dir.exists():
            for f in raw_dir.glob("*.md"):
                meta, _ = read_frontmatter(f)
                if not meta.get("compiled", False):
                    ingested = meta.get("ingested", "")
                    try:
                        ing_date = date.fromisoformat(ingested)
                        if (today - ing_date).days > 7:
                            results.append({"check_id": 1, "severity": "WARN",
                                "message": f"孤儿 raw: {f.name} (导入 {ingested}, >{(today-ing_date).days} 天未编译)",
                                "file": str(f), "fixed": False})
                    except (ValueError, TypeError):
                        pass

        # #2 断链 — FAIL (--fix: 删除死链)
        wiki_dir = kb_dir / "wiki" / domain
        for subdir in ["summaries", "concepts"]:
            d = wiki_dir / subdir
            if not d.exists():
                continue
            for f in d.glob("*.md"):
                meta, body = read_frontmatter(f)
                links = meta.get("links", [])
                if isinstance(links, str):
                    links = [links]
                dead_links = []
                for link in links:
                    from commands.cmd_helpers import slugify
                    link_slug = slugify(link)
                    link_path = wiki_dir / "concepts" / f"{link_slug}.md"
                    if not link_path.exists():
                        dead_links.append(link)
                if dead_links:
                    if fix:
                        meta["links"] = [l for l in links if l not in dead_links]
                        from commands.cmd_helpers import write_frontmatter
                        write_frontmatter(f, meta, body)
                        results.append({"check_id": 2, "severity": "FAIL",
                            "message": f"断链已修复: {f.name} (移除 {dead_links})",
                            "file": str(f), "fixed": True})
                    else:
                        results.append({"check_id": 2, "severity": "FAIL",
                            "message": f"断链: {f.name} → {dead_links}",
                            "file": str(f), "fixed": False})

        # #3 陈旧条目 (>90天未更新) — WARN
        for subdir in ["summaries", "concepts"]:
            d = wiki_dir / subdir
            if not d.exists():
                continue
            for f in d.glob("*.md"):
                meta, _ = read_frontmatter(f)
                updated = meta.get("updated", meta.get("created", ""))
                try:
                    upd_date = date.fromisoformat(updated)
                    if (today - upd_date).days > 90:
                        results.append({"check_id": 3, "severity": "WARN",
                            "message": f"陈旧: {f.name} (最后更新 {updated}, >{(today-upd_date).days} 天)",
                            "file": str(f), "fixed": False})
                except (ValueError, TypeError):
                    pass

    # #4 索引漂移 — WARN (--fix: 重建索引)
    for domain in domains:
        wiki_dir = kb_dir / "wiki" / domain
        index_path = wiki_dir / "_index.md"
        if not index_path.exists():
            continue
        index_content = index_path.read_text(encoding="utf-8")
        actual_files = set()
        for subdir in ["summaries", "concepts"]:
            d = wiki_dir / subdir
            if d.exists():
                for f in d.glob("*.md"):
                    actual_files.add(f.name)
        if actual_files and not index_content.strip():
            if fix:
                from core.indexer import rebuild_domain_index
                rebuild_domain_index(domain, kb_dir)
                results.append({"check_id": 4, "severity": "WARN",
                    "message": f"索引漂移已修复: {domain} (重建索引)",
                    "file": str(index_path), "fixed": True})
            else:
                results.append({"check_id": 4, "severity": "WARN",
                    "message": f"索引漂移: {domain} (有文件但索引为空)",
                    "file": str(index_path), "fixed": False})

    # #5 空概念 (0引用) — WARN
    for domain in domains:
        con_dir = kb_dir / "wiki" / domain / "concepts"
        if not con_dir.exists():
            continue
        for f in con_dir.glob("*.md"):
            meta, _ = read_frontmatter(f)
            mentions = meta.get("mentions", 0)
            if isinstance(mentions, str):
                try:
                    mentions = int(mentions)
                except ValueError:
                    mentions = 0
            if mentions == 0:
                results.append({"check_id": 5, "severity": "WARN",
                    "message": f"空概念 (0引用): {f.name}",
                    "file": str(f), "fixed": False})

    # #6 空域 — INFO
    for domain in domains:
        raw_count = len(list((kb_dir / "raw" / domain).glob("*.md"))) if (kb_dir / "raw" / domain).exists() else 0
        wiki_count = 0
        for sub in ["summaries", "concepts"]:
            d = kb_dir / "wiki" / domain / sub
            if d.exists():
                wiki_count += len(list(d.glob("*.md")))
        if raw_count == 0 and wiki_count == 0:
            results.append({"check_id": 6, "severity": "INFO",
                "message": f"空域: {domain}",
                "file": "", "fixed": False})

    # #7 Pattern 不平衡 — INFO
    for domain in domains:
        type_counts = {}
        for pt in PATTERN_TYPES:
            pt_dir = kb_dir / "patterns" / pt
            if not pt_dir.exists():
                type_counts[pt] = 0
                continue
            count = 0
            for f in pt_dir.glob("*.md"):
                if f.name.startswith("_"):
                    continue
                m, _ = read_frontmatter(f)
                if m.get("domain") == domain or m.get("source_domain") == domain:
                    count += 1
            type_counts[pt] = count
        has_some = any(v > 0 for v in type_counts.values())
        has_gaps = any(v == 0 for v in type_counts.values())
        if has_some and has_gaps:
            missing = [k for k, v in type_counts.items() if v == 0]
            results.append({"check_id": 7, "severity": "INFO",
                "message": f"Pattern 不平衡: {domain} 缺 {missing}",
                "file": "", "fixed": False})

    # #8 矛盾检测 (LLM辅助) — WARN
    # 不调 LLM，只输出最近 5 个 decisions 供 Claude 评估
    recent_decisions = []
    dec_dir = kb_dir / "patterns" / "decisions"
    if dec_dir.exists():
        entries = list_entries(dec_dir)
        for e in entries[:5]:
            m = e["meta"]
            recent_decisions.append(f"  - {m.get('title','')} ({m.get('domain','')}, {m.get('created','')})")
    if len(recent_decisions) >= 2:
        results.append({"check_id": 8, "severity": "WARN",
            "message": "矛盾检测: 请 Claude 评估以下决策是否存在矛盾:\n" + "\n".join(recent_decisions),
            "file": "", "fixed": False})

    # #9 覆盖空白 — INFO
    for domain in domains:
        has_wiki = False
        for sub in ["summaries", "concepts"]:
            d = kb_dir / "wiki" / domain / sub
            if d.exists() and list(d.glob("*.md")):
                has_wiki = True
        has_patterns = False
        for pt in PATTERN_TYPES:
            pt_dir = kb_dir / "patterns" / pt
            if pt_dir.exists():
                for f in pt_dir.glob("*.md"):
                    if f.name.startswith("_"):
                        continue
                    m, _ = read_frontmatter(f)
                    if m.get("domain") == domain:
                        has_patterns = True
                        break
            if has_patterns:
                break
        if has_wiki and not has_patterns:
            results.append({"check_id": 9, "severity": "INFO",
                "message": f"覆盖空白: {domain} 有 wiki 但无 patterns",
                "file": "", "fixed": False})

    # #10 Frontmatter 格式校验 — FAIL (--fix: 补缺失字段)
    required_fields = {
        "summary":   ["title", "type", "domain", "created"],
        "concept":   ["title", "type", "domain", "created"],
        "decision":  ["title", "type", "domain", "created"],
        "exemplar":  ["title", "type", "domain", "created"],
        "analogy":   ["title", "type", "created"],
        "evolution": ["title", "type", "domain", "created"],
    }

    for domain in domains:
        for subdir in ["summaries", "concepts"]:
            d = kb_dir / "wiki" / domain / subdir
            if not d.exists():
                continue
            for f in d.glob("*.md"):
                meta, body = read_frontmatter(f)
                entry_type = meta.get("type", "")
                req = required_fields.get(entry_type, ["title", "type", "created"])
                missing = [r for r in req if r not in meta or not meta[r]]
                if missing:
                    if fix:
                        from commands.cmd_helpers import write_frontmatter as wf, now_iso
                        for field in missing:
                            if field == "created":
                                meta[field] = now_iso()
                            elif field == "domain":
                                meta[field] = domain
                            elif field == "type":
                                meta[field] = "concept" if subdir == "concepts" else "summary"
                            else:
                                meta[field] = f.stem
                        wf(f, meta, body)
                        results.append({"check_id": 10, "severity": "FAIL",
                            "message": f"Frontmatter 已修复: {f.name} (补 {missing})",
                            "file": str(f), "fixed": True})
                    else:
                        results.append({"check_id": 10, "severity": "FAIL",
                            "message": f"Frontmatter 缺字段: {f.name} (缺 {missing})",
                            "file": str(f), "fixed": False})

    # 也检查 patterns
    for pt in PATTERN_TYPES:
        pt_dir = kb_dir / "patterns" / pt
        if not pt_dir.exists():
            continue
        for f in pt_dir.glob("*.md"):
            if f.name.startswith("_"):
                continue
            meta, body = read_frontmatter(f)
            entry_type = meta.get("type", "")
            req = required_fields.get(entry_type, ["title", "type", "created"])
            missing = [r for r in req if r not in meta or not meta[r]]
            if missing:
                results.append({"check_id": 10, "severity": "FAIL",
                    "message": f"Frontmatter 缺字段: {f.name} (缺 {missing})",
                    "file": str(f), "fixed": False})

    # === Deep checks (--deep flag) ===
    if deep:
        # #11 Concepts 缺 focal（BM25 搜索可达性）— WARN
        for domain in domains:
            con_dir = kb_dir / "wiki" / domain / "concepts"
            if not con_dir.exists():
                continue
            for f in con_dir.glob("*.md"):
                meta, _ = read_frontmatter(f)
                focal = meta.get("focal", "")
                if not focal or len(focal.strip()) < 10:
                    results.append({"check_id": 11, "severity": "WARN",
                        "message": f"缺 focal (BM25 不可搜): {f.name}",
                        "file": str(f), "fixed": False})

        # #12 Concepts 缺 tags — INFO
        for domain in domains:
            con_dir = kb_dir / "wiki" / domain / "concepts"
            if not con_dir.exists():
                continue
            for f in con_dir.glob("*.md"):
                meta, _ = read_frontmatter(f)
                tags = meta.get("tags", [])
                if not tags:
                    results.append({"check_id": 12, "severity": "INFO",
                        "message": f"缺 tags: {f.name}",
                        "file": str(f), "fixed": False})

        # #14 未链接 concepts（提到其他 concept 名但无 [[wikilink]]）— INFO
        all_concept_titles = {}  # {title_lower: slug}
        for domain in domains:
            con_dir = kb_dir / "wiki" / domain / "concepts"
            if not con_dir.exists():
                continue
            for f in con_dir.glob("*.md"):
                m, _ = read_frontmatter(f)
                t = m.get("title", "")
                if t and len(t) >= 8:
                    all_concept_titles[t.lower()] = f.stem

        for domain in domains:
            con_dir = kb_dir / "wiki" / domain / "concepts"
            if not con_dir.exists():
                continue
            for f in con_dir.glob("*.md"):
                m, body = read_frontmatter(f)
                own_slug = f.stem
                body_lower = body.lower()
                unlinked = []
                for title_lower, slug in all_concept_titles.items():
                    if slug == own_slug:
                        continue
                    if title_lower in body_lower and f"[[{slug}" not in body:
                        unlinked.append(title_lower[:30])
                if unlinked:
                    results.append({"check_id": 14, "severity": "INFO",
                        "message": f"未链接 concepts: {f.name} 提到 {unlinked[:3]} 但无 [[wikilink]]",
                        "file": str(f), "fixed": False})

        # #15 过期 decisions（>90天未复审）— INFO (--deep only)
        if deep:
            dec_dir = kb_dir / "patterns" / "decisions"
            if dec_dir.exists():
                for f in dec_dir.glob("*.md"):
                    if f.name.startswith("_"):
                        continue
                    meta, _ = read_frontmatter(f)
                    created = meta.get("created", "")
                    try:
                        created_date = date.fromisoformat(created[:10])
                        age_days = (today - created_date).days
                        if age_days > 90:
                            results.append({"check_id": 15, "severity": "INFO",
                                "message": f"过期 decision (>{age_days}天): {f.name} — 建议复审或标记 reviewed",
                                "file": str(f), "fixed": False})
                    except (ValueError, TypeError):
                        pass

        # #13 Patterns 缺 context/focal（query 升级后需要）— WARN
        for pt in PATTERN_TYPES:
            pt_dir = kb_dir / "patterns" / pt
            if not pt_dir.exists():
                continue
            for f in pt_dir.glob("*.md"):
                if f.name.startswith("_"):
                    continue
                meta, _ = read_frontmatter(f)
                focal = meta.get("context", meta.get("focal", ""))
                if isinstance(focal, list):
                    focal = " ".join(str(x) for x in focal)
                if not focal or len(str(focal).strip()) < 10:
                    results.append({"check_id": 13, "severity": "WARN",
                        "message": f"Pattern 缺 context/focal (BM25 不可搜): {f.name}",
                        "file": str(f), "fixed": False})

        # #16 Body orphan wikilink — FAIL/WARN
        # 扫 wiki/*/summaries/ + wiki/*/concepts/ 正文，提取 [[slug]] 和 [[slug|alias]] 中的 slug
        # slug 文件不存在且不 plausible → FAIL；不存在且 plausible → WARN
        _wikilink_re = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")
        for domain in domains:
            wiki_dir = kb_dir / "wiki" / domain
            for subdir in ["summaries", "concepts"]:
                d = wiki_dir / subdir
                if not d.exists():
                    continue
                for f in d.glob("*.md"):
                    _, body = read_frontmatter(f)
                    for m in _wikilink_re.finditer(body):
                        slug = m.group(1).strip()
                        # Check if the slug file exists anywhere in wiki domain
                        found = (
                            (wiki_dir / "concepts" / f"{slug}.md").exists() or
                            (wiki_dir / "summaries" / f"{slug}.md").exists()
                        )
                        if not found:
                            if _is_plausible_slug(slug):
                                results.append({"check_id": 16, "severity": "WARN",
                                    "message": f"Orphan wikilink (plausible, concept 暂缺): [[{slug}]] in {f.name}",
                                    "file": str(f), "fixed": False})
                            else:
                                results.append({"check_id": 16, "severity": "FAIL",
                                    "message": f"Orphan wikilink (not plausible): [[{slug}]] in {f.name}",
                                    "file": str(f), "fixed": False})

        # #17 Generic-alias detection — WARN
        # 扫 wiki 正文所有 [[slug|alias]]，alias in LAYER2_BLOCKLIST → WARN
        _wikilink_alias_re = re.compile(r"\[\[[^\]|]+\|([^\]]+)\]\]")
        for domain in domains:
            wiki_dir = kb_dir / "wiki" / domain
            for subdir in ["summaries", "concepts"]:
                d = wiki_dir / subdir
                if not d.exists():
                    continue
                for f in d.glob("*.md"):
                    _, body = read_frontmatter(f)
                    for m in _wikilink_alias_re.finditer(body):
                        alias = m.group(1).strip()
                        if alias in LAYER2_BLOCKLIST:
                            results.append({"check_id": 17, "severity": "WARN",
                                "message": f"wikilink alias 命中通用词黑名单: [[...{alias}]] in {f.name}",
                                "file": str(f), "fixed": False})

        # #18 BLOCKLIST integrity — INFO (--deep)
        # 扫 wiki/{domain}/concepts/ 所有文件，meta.title in LAYER2_BLOCKLIST → INFO
        for domain in domains:
            con_dir = kb_dir / "wiki" / domain / "concepts"
            if not con_dir.exists():
                continue
            for f in con_dir.glob("*.md"):
                meta, _ = read_frontmatter(f)
                title = meta.get("title", "").strip()
                if title in LAYER2_BLOCKLIST:
                    results.append({"check_id": 18, "severity": "INFO",
                        "message": f"concept title 命中 BLOCKLIST: '{title}' in {f.name}",
                        "file": str(f), "fixed": False})

    return results
