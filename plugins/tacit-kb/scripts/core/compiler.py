"""编译器 — raw → wiki 的核心转换逻辑"""

from pathlib import Path
import json

# 需要从上层 import
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import (
    KB_DIR, TEMPLATES_DIR, REFERENCES_DIR,
    read_frontmatter, write_frontmatter, slugify,
    now_iso, load_config, save_config, content_hash, list_entries
)


def prepare_compile(raw_path: Path, kb_dir: Path = KB_DIR, translate_to_cn: bool = False) -> str:
    """读取 raw 文件 + 域索引 + 编译 prompt 模板，组装编译指令

    Args:
        translate_to_cn: v4.5.0 — 对外文 raw 强制 100% 翻译中文后再存
            (llm-ingest 原则: raw/ 一律中文, LLM 翻译不压缩信息)

    输出到 stdout，Claude 读取后推理生成 summary + concepts JSON
    """
    raw_path = Path(raw_path)
    if not raw_path.is_absolute():
        raw_path = kb_dir / raw_path
    
    if not raw_path.exists():
        return f"❌ 文件不存在: {raw_path}"
    
    meta, content = read_frontmatter(raw_path)
    domain = meta.get("domain", "general")
    title = meta.get("title", raw_path.stem)
    
    # 读取编译 prompt 模板
    prompt_template_path = REFERENCES_DIR / "compilation-prompts.md"
    prompt_template = ""
    if prompt_template_path.exists():
        prompt_template = prompt_template_path.read_text(encoding="utf-8")
    
    # 读取域索引（空域跳过，省 tokens）
    domain_index = ""
    domain_index_path = kb_dir / "wiki" / domain / "_index.md"
    if domain_index_path.exists():
        idx_content = domain_index_path.read_text(encoding="utf-8").strip()
        if idx_content:
            domain_index = f"\n## 当前域索引 ({domain})\n\n{idx_content}\n"
    
    # 组装编译 prompt
    lines = []
    lines.append("# 编译任务")
    lines.append("")
    lines.append(prompt_template)
    lines.append("")
    if domain_index:
        lines.append(domain_index)
    lines.append(f"## 待编译原文: {title}")
    lines.append(f"域: {domain}")
    lines.append("")

    # v4.5.0: --translate-to-cn 注入翻译指令 (llm-ingest 原则 §3)
    if translate_to_cn:
        lines.append("> ⚠️  [translate-to-cn] 以下为外文原文。请先将全文 100% 翻译为中文")
        lines.append("> (不压缩、不摘要、保留原始信息量)，然后再基于中文译文完成编译。")
        lines.append("> 翻译后的中文全文须写入: TRANSLATED_RAW_CN: <中文全文>")
        lines.append("")

    lines.append(content)
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("请输出两段 JSON:")
    if translate_to_cn:
        lines.append("（若 --translate-to-cn: 先输出 TRANSLATED_RAW_CN: 块，再输出以下两段 JSON）")
    lines.append("")
    lines.append("SUMMARY_JSON:")
    lines.append('{"title":"...","domain":"' + domain + '","focal":"核心主张","subsidiary":["假设1","假设2"],"key_points":["要点1"],"links":["概念名"]}')
    lines.append("")
    lines.append("CONCEPTS_JSON:")
    lines.append('[{"name":"概念名","definition":"定义","context":"情境"}]')

    return "\n".join(lines)


def write_compile_result(domain: str, summary_json: str, concepts_json: str,
                         raw_slug: str, kb_dir: Path = KB_DIR) -> list:
    """写入编译结果到 wiki/
    
    Args:
        domain: 域名
        summary_json: summary JSON 字符串
        concepts_json: concepts JSON array 字符串
        raw_slug: raw 文件的 slug（不含扩展名）
        kb_dir: 知识库根目录
    
    Returns:
        创建的文件路径列表
    """
    summary = json.loads(summary_json)
    concepts = json.loads(concepts_json)
    created_files = []
    date = now_iso()

    # R13 律防御: normalize raw_slug 去除双前缀 / 双扩展名（历史 95 条血例）
    # 1. 去掉任意 "raw/<domain>/" 前缀（防双前缀，如 raw/ai-systems/raw/ai-systems/...）
    _prefix = f"raw/{domain}/"
    while raw_slug.startswith(_prefix):
        raw_slug = raw_slug[len(_prefix):]
    # 2. 去掉 .md 扩展名（防双扩展名，如 ...md.md）
    while raw_slug.endswith(".md"):
        raw_slug = raw_slug[:-3]
    # 3. 严格断言：normalize 后不应再含路径前缀或扩展名
    if f"raw/{domain}/" in raw_slug:
        raise ValueError(
            f"[R13-GUARD] raw_slug 含非法双前缀，normalize 失败: {raw_slug!r}"
        )
    if raw_slug.endswith(".md"):
        raise ValueError(
            f"[R13-GUARD] raw_slug 含非法双扩展名，normalize 失败: {raw_slug!r}"
        )

    # A3: 构建 concept 白名单（已落盘 + 本次新增 concept slug）
    # 防御 AI compile 把动词/虚词当 concept 写入 links 字段（如「换」→ hash 103512c6 幽灵链）
    concept_dir_path = kb_dir / "wiki" / domain / "concepts"
    concept_index = set()
    if concept_dir_path.exists():
        concept_index = {f.stem for f in concept_dir_path.glob("*.md")}
    for c in concepts:
        c_name = c.get("name", "")
        if c_name:
            concept_index.add(slugify(c_name))

    # A3: 过滤 links 白名单
    raw_links = summary.get("links", [])
    if isinstance(raw_links, str):
        raw_links = [x.strip() for x in raw_links.split(",") if x.strip()]
    valid_links = [lk for lk in raw_links if slugify(lk) in concept_index]
    skipped_links = [lk for lk in raw_links if slugify(lk) not in concept_index]
    if skipped_links:
        print(f"[KB-WARN] links 白名单 skip: {skipped_links}")
    summary["links"] = valid_links  # 回写，供 body 关键概念段复用（L131-133）

    # A3: 校验 tags / aliases（Obsidian 原生字段）
    raw_tags = summary.get("tags", [])
    raw_aliases = summary.get("aliases", [])
    if not isinstance(raw_tags, list):
        raw_tags = []
    if not isinstance(raw_aliases, list):
        raw_aliases = []
    raw_tags = raw_tags[:8]         # 最多 8 项
    raw_aliases = raw_aliases[:10]

    # 1. 写入 summary 到 wiki/{domain}/summaries/{slug}.md
    slug = slugify(summary.get("title", raw_slug))
    summary_dir = kb_dir / "wiki" / domain / "summaries"
    summary_dir.mkdir(parents=True, exist_ok=True)
    summary_path = summary_dir / f"{slug}.md"
    
    # 从 raw 文件读取 subcategory（skill-registry v2）
    raw_meta_for_subcat = {}
    _raw_path = kb_dir / "raw" / domain / f"{raw_slug}.md"
    if _raw_path.exists():
        raw_meta_for_subcat, _ = read_frontmatter(_raw_path)

    summary_meta = {
        "title": summary.get("title", raw_slug),
        "type": "summary",
        "domain": domain,
        "source": f"raw/{domain}/{raw_slug}.md",
        "created": date,
        "updated": date,
        "focal": summary.get("focal", ""),
        "subsidiary": summary.get("subsidiary", []),
        "links": valid_links,
        "tags": raw_tags,
        "aliases": raw_aliases,
    }
    # 透传 subcategory（若 raw 有则写入 wiki summary）
    if raw_meta_for_subcat.get("subcategory"):
        summary_meta["subcategory"] = raw_meta_for_subcat["subcategory"]
    
    # 构建 body
    body_lines = []
    body_lines.append(f"## 焦点意识")
    body_lines.append("")
    body_lines.append(summary.get("focal", ""))
    body_lines.append("")
    body_lines.append(f"## 附属意识")
    body_lines.append("")
    for sub in summary.get("subsidiary", []):
        body_lines.append(f"- {sub}")
    body_lines.append("")
    body_lines.append("## 关键概念")
    body_lines.append("")
    for link in summary.get("links", []):
        concept_slug = slugify(link)
        body_lines.append(f"- [[{concept_slug}|{link}]]")
    body_lines.append("")
    if summary.get("key_points"):
        body_lines.append("## 要点")
        body_lines.append("")
        for kp in summary["key_points"]:
            body_lines.append(f"- {kp}")
    
    # Finding-2 修法 (2026-05-03 v9.2): summary force-recompile 时保留原 created
    if summary_path.exists():
        try:
            existing_meta, _ = read_frontmatter(summary_path)
            if existing_meta.get("created"):
                summary_meta["created"] = existing_meta["created"]
            # updated 字段始终更新到当前 (date)
            summary_meta["updated"] = date
        except Exception:
            pass  # fail-soft, 用 default created (date)

    write_frontmatter(summary_path, summary_meta, "\n".join(body_lines))
    created_files.append(summary_path)
    # v4: auto-MOC hook — summary 自动入 wiki/{domain}/_MOC-{subcat}.md
    from core.moc_updater import auto_moc
    auto_moc(kb_dir, summary_path, summary_meta)
    
    # 2. 写入 concepts
    concept_dir = kb_dir / "wiki" / domain / "concepts"
    concept_dir.mkdir(parents=True, exist_ok=True)
    
    for concept in concepts:
        c_name = concept.get("name", "unnamed")
        c_slug = slugify(c_name)
        c_path = concept_dir / f"{c_slug}.md"
        
        if c_path.exists():
            # 合并更新：追加 source，不新建
            existing_meta, existing_body = read_frontmatter(c_path)
            sources = existing_meta.get("sources", [])
            if isinstance(sources, str):
                sources = [sources]
            new_source = summary.get("title", raw_slug)
            if new_source not in sources:
                sources.append(new_source)
            existing_meta["sources"] = sources
            existing_meta["updated"] = date
            mentions = existing_meta.get("mentions", 0)
            if isinstance(mentions, str):
                mentions = int(mentions)
            existing_meta["mentions"] = mentions + 1
            write_frontmatter(c_path, existing_meta, existing_body)
        else:
            c_meta = {
                "title": c_name,
                "type": "concept",
                "domain": domain,
                "sources": [summary.get("title", raw_slug)],
                "created": date,
                "updated": date,
                "mentions": 1
            }
            c_body = f"## 定义\n\n{concept.get('definition', '')}\n\n## 上下文\n\n{concept.get('context', '')}"
            write_frontmatter(c_path, c_meta, c_body)
            # v4: auto-MOC hook — 仅新建 concept 分支追加（merge 分支不追加）
            auto_moc(kb_dir, c_path, c_meta)

        created_files.append(c_path)
    
    # 3. 更新 raw 文件 frontmatter: compiled=true + compiled_date
    raw_path = kb_dir / "raw" / domain / f"{raw_slug}.md"
    if raw_path.exists():
        raw_meta, raw_body = read_frontmatter(raw_path)
        raw_meta["compiled"] = True
        raw_meta["compiled_date"] = date
        write_frontmatter(raw_path, raw_meta, raw_body)
    
    # 4. 更新 content hash
    config = load_config(kb_dir)
    if raw_path.exists():
        rel = str(raw_path.relative_to(kb_dir))
        config["compiled_hashes"][rel] = content_hash(raw_path)
    config["last_compiled"] = date
    save_config(config, kb_dir)
    
    # v1.1: 展示已有 focal，让 CTO 自然发现矛盾
    _show_domain_context(domain, summary.get("title", ""), kb_dir)

    return created_files


def _show_domain_context(domain: str, new_title: str, kb_dir: Path):
    """编译后展示同域已有 focal，让 CTO 自然发现矛盾或关联"""
    sum_dir = kb_dir / "wiki" / domain / "summaries"
    if not sum_dir.exists():
        return
    existing = list_entries(sum_dir)
    existing = [e for e in existing if e["meta"].get("title") != new_title]
    if not existing:
        return
    print(f"\n📋 {domain} 域已有 {len(existing)} 篇编译:")
    for e in existing[:5]:
        focal = e["meta"].get("focal", "")
        if len(focal) > 50:
            focal = focal[:47] + "..."
        print(f"   · {e['meta'].get('title','')} — {focal}")


def list_uncompiled(kb_dir: Path = KB_DIR) -> list:
    """列出所有未编译或内容已变化的 raw 文件"""
    config = load_config(kb_dir)
    hashes = config.get("compiled_hashes", {})
    result = []
    
    raw_dir = kb_dir / "raw"
    if not raw_dir.exists():
        return result
    
    for domain_dir in sorted(raw_dir.iterdir()):
        if not domain_dir.is_dir():
            continue
        # v4.4+: rglob 递归扫子目录 raw（与 cmd_status 对齐）
        for f in sorted(domain_dir.rglob("*.md")):
            meta, _ = read_frontmatter(f)
            if meta.get("type") == "moc":
                continue  # v4.4: MOC 索引文件不是 raw 内容，不应列入待编译
            rel = str(f.relative_to(kb_dir))
            current_hash = content_hash(f)
            stored_hash = hashes.get(rel, "")
            
            # 未编译 OR hash 变化
            if not meta.get("compiled", False) or current_hash != stored_hash:
                result.append({
                    "path": f,
                    "relative": rel,
                    "domain": meta.get("domain", domain_dir.name),
                    "title": meta.get("title", f.stem),
                    "reason": "未编译" if not meta.get("compiled", False) else "内容已变化"
                })
    
    return result
