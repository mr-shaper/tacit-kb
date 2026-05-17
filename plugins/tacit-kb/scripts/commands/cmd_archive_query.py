"""kb archive-query — 将 Q&A 对归档为 wiki 页面 (v4.5.0)

llm-ingest 原则 §查询答案归档:
  - 路径: wiki/<domain>/concepts/<问题主题>.md
  - frontmatter sources.query: <原始问题>
  - log.md 追加: query | <问题摘要> → 已归档为 wiki/<页面路径>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import KB_DIR, DOMAINS, slugify, now_iso, write_frontmatter


def cmd_archive_query(args):
    """archive-query 命令入口: kb archive-query "问题" --answer-wiki <path> --domain X"""
    kb = args.kb_dir

    # ── 严格校验 (空壳闸门, v4.2 铁律) ──────────────────────────────────
    question = (args.question or "").strip()
    if not question:
        print("❌ [archive-query] question 不能为空")
        sys.exit(1)

    answer_wiki_path = Path(args.answer_wiki)
    if not answer_wiki_path.exists():
        print(f"❌ [archive-query] --answer-wiki 文件不存在: {answer_wiki_path}")
        sys.exit(1)

    domain = (args.domain or "general").strip()
    if domain not in DOMAINS:
        print(f"❌ [archive-query] 域 '{domain}' 无效，可选: {', '.join(DOMAINS)}")
        sys.exit(1)

    body = answer_wiki_path.read_text(encoding="utf-8").strip()
    if not body:
        print(f"❌ [archive-query] --answer-wiki 文件内容为空: {answer_wiki_path}")
        sys.exit(1)

    # ── 生成目标路径 ──────────────────────────────────────────────────────
    title = (getattr(args, "title", None) or "").strip() or _question_to_title(question)
    slug = slugify(title)
    concepts_dir = kb / "wiki" / domain / "concepts"
    concepts_dir.mkdir(parents=True, exist_ok=True)
    dest_path = concepts_dir / f"{slug}.md"

    date = now_iso()

    # ── 构建 frontmatter (含 sources.query 字段) ─────────────────────────
    # sources.query 作为独立 key 写入，兼容 write_frontmatter 的 str 序列化
    meta = {
        "title": title,
        "type": "concept",
        "domain": domain,
        "created": date,
        "updated": date,
        "sources.query": question,  # llm-ingest 原则: query 归档标记
        "confidence": "0.9",
    }
    write_frontmatter(dest_path, meta, body)

    # ── 追加 log.md ──────────────────────────────────────────────────────
    rel = str(dest_path.relative_to(kb))
    _append_log(kb, question, rel, date)

    print(f"✅ [archive-query] 已归档: {rel}")
    print(f"   来源问题: {question}")
    print(f"   域: {domain} | 标题: {title}")


# ── 内部工具 ──────────────────────────────────────────────────────────────

def _question_to_title(question: str) -> str:
    """将问题字符串转为简短标题 (截断 + 去问号)"""
    t = question.rstrip("？?").strip()
    return t[:60] if len(t) > 60 else t


def _append_log(kb: Path, question: str, rel_path: str, date: str):
    """向 wiki/log.md 追加归档记录"""
    log_path = kb / "wiki" / "log.md"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    summary = question[:50] + "..." if len(question) > 50 else question
    entry = f"\n## [{date}] query | {summary} → 已归档为 {rel_path}\n"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(entry)
