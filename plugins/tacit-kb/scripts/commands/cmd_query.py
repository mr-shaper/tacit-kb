"""kb query — BM25 预过滤查询"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import KB_DIR, DOMAINS, BM25, read_frontmatter, load_config, VALID_SUBCATEGORIES


# 中文高频停用词（单字级），出现在几乎所有文本中，无区分度
_CJK_STOPWORDS = set("的了是在不有和人这中大为上个国我以要他时来用们生到作地于出会"
                     "可就也能对着事其里所去行最过家学对等把好还多没那这些怎么如已经")

def _tokenize(text: str) -> list:
    """分词：英文整词，CJK 纯 bigram（跳过停用单字），平衡精度与召回"""
    text = text.lower()
    tokens = []
    parts = re.split(r"[^a-z0-9\u4e00-\u9fff\u3400-\u4dbf]+", text)
    for part in parts:
        if not part:
            continue
        cjk_chars = re.findall(r"[\u4e00-\u9fff\u3400-\u4dbf]", part)
        en_part = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]+", " ", part).strip()
        # 英文部分作为整体 token
        if en_part:
            for t in en_part.split():
                if len(t) >= 2:  # 跳过单字母
                    tokens.append(t)
        # CJK: 只做 bigram（不做 unigram，避免单字噪音）
        if cjk_chars:
            cjk_str = "".join(cjk_chars)
            if len(cjk_str) == 1:
                # 单字：只保留非停用词
                if cjk_str not in _CJK_STOPWORDS:
                    tokens.append(cjk_str)
            else:
                for i in range(len(cjk_str) - 1):
                    bg = cjk_str[i:i+2]
                    # 跳过两个字都是停用词的 bigram
                    if bg[0] in _CJK_STOPWORDS and bg[1] in _CJK_STOPWORDS:
                        continue
                    tokens.append(bg)
    return tokens


def cmd_query(args):
    """BM25 预过滤查询"""
    kb = args.kb_dir
    keyword = args.keyword
    top_n = args.top
    config = load_config(kb)
    domains = [args.domain] if args.domain else config.get("domains", DOMAINS)
    
    # 收集所有 wiki 条目的 frontmatter
    docs = []  # [{path, title, domain, focal, text_for_bm25}]
    
    for domain in domains:
        for subdir in ["summaries", "concepts"]:
            d = kb / "wiki" / domain / subdir
            if not d.exists():
                continue
            for f in sorted(d.glob("*.md")):
                if f.name.startswith("_"):
                    continue
                meta, body = read_frontmatter(f)
                title = meta.get("title", f.stem)
                focal = meta.get("focal", "")
                tags = meta.get("tags", [])
                if isinstance(tags, str):
                    tags = [tags]
                # 合并可搜索文本
                searchable = f"{title} {focal} {chr(32).join(tags)}"
                subcategory = meta.get("subcategory", "")
                docs.append({
                    "path": f,
                    "title": title,
                    "domain": domain,
                    "type": meta.get("type", "?"),
                    "focal": focal,
                    "subcategory": subcategory,
                    "sub_domain": meta.get("sub_domain", ""),
                    "text": searchable
                })
    
    # subcategory 过滤（--subcategory 参数，不传时行为与 v1 一致）
    subcategory_filter = getattr(args, "subcategory", None)
    if subcategory_filter:
        if subcategory_filter not in VALID_SUBCATEGORIES:
            print(f"❌ 无效 subcategory: {subcategory_filter}")
            print(f"   合法值: {', '.join(VALID_SUBCATEGORIES)}")
            return
        docs = [d for d in docs if d.get("subcategory") == subcategory_filter]

    # sub_domain 过滤（--sub-domain 参数，frontmatter 字段 match）
    sub_domain_filter = getattr(args, "sub_domain", None)
    if sub_domain_filter:
        docs = [d for d in docs if d.get("sub_domain", "") == sub_domain_filter]

    # === patterns 扫描（decisions / exemplars / analogies / evolution）===
    from commands.cmd_helpers import PATTERN_TYPES
    for ptype in PATTERN_TYPES:
        pdir = kb / "patterns" / ptype
        if not pdir.exists():
            continue
        for f in sorted(pdir.glob("*.md")):
            if f.name.startswith("_"):
                continue
            meta, body = read_frontmatter(f)
            title = meta.get("title", f.stem)
            # patterns 用 context 字段（decisions）或 focal（其他）
            focal = meta.get("context", meta.get("focal", ""))
            tags = meta.get("tags", [])
            if isinstance(tags, str):
                tags = [tags]
            searchable = f"{title} {focal} {chr(32).join(tags)}"
            domain = meta.get("domain", meta.get("source_domain", "general"))
            # 尊重 --domain 过滤
            if args.domain and domain not in domains:
                continue
            docs.append({
                "path": f,
                "title": title,
                "domain": domain,
                "type": meta.get("type", ptype),
                "focal": focal,
                "subcategory": "",
                "text": searchable
            })

    if not docs:
        if subcategory_filter:
            print(f"📭 subcategory='{subcategory_filter}' 下无编译内容，请先 compile")
        else:
            print("📭 知识库为空，请先 ingest + compile")
        return
    
    # BM25 评分
    corpus = [_tokenize(d["text"]) for d in docs]
    query_terms = _tokenize(keyword)
    
    bm25 = BM25(corpus)
    results = bm25.rank(query_terms, top_n)
    
    if not results:
        print(f"🔍 未找到匹配: '{keyword}'")
        print(f"   提示: 尝试不同关键词，或用 Claude 查询扩展")
        return
    
    print(f"🔍 查询: '{keyword}' (top {len(results)})\n")
    for idx, score in results:
        d = docs[idx]
        rel_path = d["path"].relative_to(kb)
        focal_preview = d["focal"][:60] + "..." if len(d["focal"]) > 60 else d["focal"]
        print(f"  [{d['domain']}/{d['type']}] {d['title']} (score: {score:.2f})")
        if focal_preview:
            print(f"    焦点: {focal_preview}")
        print(f"    路径: {rel_path}")
        print()
