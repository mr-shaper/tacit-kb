#!/usr/bin/env python3
"""tacit-kb — Polanyi 默会知识本地知识库 CLI"""

import sys
import os
import argparse
from pathlib import Path

# 让 commands/ 和 core/ 可导入
sys.path.insert(0, str(Path(__file__).parent))

from core import VERSION
from commands.cmd_helpers import KB_DIR, DOMAINS, PATTERN_TYPES, PATTERN_TYPE_MAP


def cmd_init(args):
    """初始化知识库目录结构"""
    from commands.cmd_helpers import load_config, save_config, now_iso
    kb = args.kb_dir
    # 创建所有子目录
    for domain in DOMAINS:
        (kb / "raw" / domain).mkdir(parents=True, exist_ok=True)
        (kb / "wiki" / domain / "summaries").mkdir(parents=True, exist_ok=True)
        (kb / "wiki" / domain / "concepts").mkdir(parents=True, exist_ok=True)
    for pt in PATTERN_TYPES:
        (kb / "patterns" / pt).mkdir(parents=True, exist_ok=True)
    (kb / ".context").mkdir(parents=True, exist_ok=True)
    
    # 初始化 config
    config_path = kb / "config.json"
    if not config_path.exists():
        config = {
            "version": VERSION,
            "domains": list(DOMAINS),
            "created": now_iso(),
            "last_compiled": None,
            "compiled_hashes": {},
            "stats": {}
        }
        save_config(config, kb)
        print(f"✅ 知识库已初始化: {kb}")
    else:
        print(f"ℹ️  知识库已存在: {kb}")
    
    # 创建空索引文件
    for f in ["wiki/_index.md", "patterns/_index.md"]:
        p = kb / f
        if not p.exists():
            p.write_text("", encoding="utf-8")
    for domain in DOMAINS:
        p = kb / "wiki" / domain / "_index.md"
        if not p.exists():
            p.write_text("", encoding="utf-8")
    
    # 创建空 .context 文件
    for f in ["identity.md", "taste.md", "blindspots.md", "wakeup-cache.md"]:
        p = kb / ".context" / f
        if not p.exists():
            p.write_text("", encoding="utf-8")
    
    print(f"📁 目录结构就绪 ({len(DOMAINS)} 域, {len(PATTERN_TYPES)} pattern 类型)")


DOMAIN_ICONS = {
    "short-drama": "🎬 短剧工坊",
    "quant": "📈 量化实验室",
    "ai-systems": "🤖 AI系统书房",
    "content": "✍️ 内容创作室",
    "general": "📦 通用储藏室",
}



def _compile_rate_alert(total_raw: int, total_wiki: int, domain_stats: list):
    """v4.3 pipeline hook: 编译率监控，低于阈值时触发 SessionStart 告警。
    
    阈值:
    - 总编译率 < 90%: WARNING
    - 总编译率 < 80%: CRITICAL
    - 任意域编译率 < 80% (且 raw ≥ 3): WARNING
    
    触发条件: kb status 调用时自动检查，用于 SessionStart 自愈提示。
    """
    alerts = []
    
    # 总体告警
    if total_raw > 0:
        total_rate = total_wiki / total_raw * 100
        if total_rate < 80:
            alerts.append(f"🚨 [CRITICAL] 总编译率 {total_rate:.0f}% < 80%! 立即运行: kb compile --all")
        elif total_rate < 90:
            alerts.append(f"⚠️  [WARNING] 总编译率 {total_rate:.0f}% < 90%，建议运行: kb compile --all")
    
    # 域级告警 (raw ≥ 3 才有意义)
    for domain, raw_c, wiki_c in domain_stats:
        if raw_c >= 3:
            rate = wiki_c / raw_c * 100
            if rate < 80:
                alerts.append(f"⚠️  [DOMAIN-WARN] {domain} 编译率 {rate:.0f}% < 80% ({wiki_c}/{raw_c})")
    
    if alerts:
        print()
        print("─" * 50)
        for a in alerts:
            print(f"  {a}")
        print("  💡 SessionStart hook: 编译率异常已检测，请运行 kb compile --all 补全")


def cmd_status(args):
    """显示知识库状态"""
    from commands.cmd_helpers import load_config, list_entries, read_frontmatter
    kb = args.kb_dir
    config = load_config(kb)

    if not kb.exists():
        print("❌ 知识库未初始化，请先运行 kb init")
        sys.exit(1)

    print(f"🏛️ tacit-kb v{VERSION} | 你的认知宫殿")
    print("═" * 50)

    total_raw = total_wiki = total_concepts = total_patterns = 0
    domain_stats = []  # v4.3: [(domain, raw_count, wiki_count)]
    domains = config.get("domains", DOMAINS)

    for domain in domains:
        raw_dir = kb / "raw" / domain
        wiki_sum_dir = kb / "wiki" / domain / "summaries"
        wiki_con_dir = kb / "wiki" / domain / "concepts"

        # v4.3: 排除 type:moc 文件（索引文件不计入编译分母）
        # v4.4+: rglob 递归扫 raw 子目录（如 cainiao-ka/tt-cbt-2.0/）
        if raw_dir.exists():
            raw_count = 0
            for _rf in raw_dir.rglob("*.md"):
                _rm, _ = read_frontmatter(_rf)
                if _rm.get("type") != "moc":
                    raw_count += 1
        else:
            raw_count = 0
        wiki_count = 0
        if wiki_sum_dir.exists():
            seen_sources = set()  # v4.4: source 字段去重
            for wf in wiki_sum_dir.glob("*.md"):
                wmeta, _ = read_frontmatter(wf)
                source = wmeta.get("source", "")
                if not source:
                    continue  # v4.4: 手写 wiki（无 source 字段）不计入编译分子
                if source in seen_sources:
                    continue  # v4.4: 重复编译的 wiki 去重
                # v4.4+: source 存在性验证 — 指向不存在 raw 的 wiki 是孤儿，不计入分子
                if not (kb / source).exists():
                    continue
                seen_sources.add(source)
                wiki_count += 1
        concept_count = len(list(wiki_con_dir.glob("*.md"))) if wiki_con_dir.exists() else 0

        pattern_count = 0
        for pt in PATTERN_TYPES:
            pt_dir = kb / "patterns" / pt
            if pt_dir.exists():
                for p in pt_dir.glob("*.md"):
                    if p.name.startswith("_"):
                        continue
                    meta, _ = read_frontmatter(p)
                    if meta.get("domain") == domain:
                        pattern_count += 1

        icon = DOMAIN_ICONS.get(domain, f"📁 {domain}")

        if raw_count == 0 and wiki_count == 0:
            print(f"  {icon:20s} 空")
        else:
            parts = []
            if raw_count > 0:
                parts.append(f"{raw_count}本原始")
            if wiki_count > 0:
                parts.append(f"→ {wiki_count}篇编译 + {concept_count}个概念")
            if pattern_count > 0:
                parts.append(f"| {pattern_count}个判断模式")
            if raw_count > 0 and wiki_count > 0:
                coverage = f"{wiki_count/raw_count*100:.0f}%"
                parts.append(f"| {coverage}")
            print(f"  {icon}  {' '.join(parts)}")

        total_raw += raw_count
        total_wiki += wiki_count
        total_concepts += concept_count
        total_patterns += pattern_count
        domain_stats.append((domain, raw_count, wiki_count))  # v4.3

    # 认知内居状态
    print("─" * 50)
    context_dir = kb / ".context"
    ctx_status = []
    for f in ["identity.md", "taste.md", "blindspots.md"]:
        p = context_dir / f
        label = f.replace(".md", "")
        if p.exists():
            content = p.read_text(encoding="utf-8").strip()
            if content and not content.startswith("#"):
                ctx_status.append(f"{label} ✅")
            else:
                ctx_status.append(f"{label} ⬜")
        else:
            ctx_status.append(f"{label} ⬜")
    print(f"  🧠 认知内居: {' · '.join(ctx_status)}")

    total_coverage = f"{total_wiki/total_raw*100:.0f}%" if total_raw > 0 else "—"
    print(f"  📊 总计: {total_raw}本原始 → {total_wiki}篇编译 + {total_concepts}概念 + {total_patterns}模式 | {total_coverage}")

    last = config.get("last_compiled")
    if last:
        print(f"  🕐 最近编译: {last}")

    # v4.3: pipeline hook — 编译率监控告警（SessionStart 自愈触发）
    _compile_rate_alert(total_raw, total_wiki, domain_stats)


# 占位函数（后续 Step 实现）
def cmd_not_implemented(args):
    print(f"⚠️  命令 '{args.command}' 尚未实现")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        prog="kb",
        description="tacit-kb — Polanyi 默会知识本地知识库"
    )
    parser.add_argument("--version", action="version", version=f"tacit-kb v{VERSION}")
    parser.add_argument("--kb-dir", type=Path, default=KB_DIR,
                        help="知识库根目录 (默认: iCloud)")
    
    subparsers = parser.add_subparsers(dest="command", help="子命令")
    
    # init
    subparsers.add_parser("init", help="初始化知识库目录结构")
    
    # ingest
    p_ingest = subparsers.add_parser("ingest", help="导入原始资料")
    p_ingest.add_argument("path", nargs="?", help="文件路径")
    p_ingest.add_argument("--batch", help="批量导入目录")
    p_ingest.add_argument("--domain", "-d", default="general", help="域 (默认: general)")
    p_ingest.add_argument("--tags", "-t", default="", help="标签 (逗号分隔)")
    p_ingest.add_argument("--title", help="标题 (默认: 文件名)")
    p_ingest.add_argument("--sub-domain", help="子域标签 (透传进 frontmatter, e.g. sync-ops)")
    
    # compile
    p_compile = subparsers.add_parser("compile", help="编译 raw → wiki")
    p_compile.add_argument("--prepare", help="输出编译 prompt")
    p_compile.add_argument("--write", action="store_true", help="写入编译结果")
    p_compile.add_argument("--all", action="store_true", help="列出未编译文件 (incremental, 默认跳过已编译)")
    p_compile.add_argument("--force-recompile", action="store_true", help="配合 --all 使用，列出所有 raw 文件（包括已编译）")
    p_compile.add_argument("--domain", "-d", help="域")
    p_compile.add_argument("--summary", help="summary JSON")
    p_compile.add_argument("--concepts", help="concepts JSON array")
    p_compile.add_argument("--source", help="raw 文件 slug")
    p_compile.add_argument("--translate-to-cn", action="store_true",
                           help="对外文 raw 内容强制翻译为中文后存入 raw/（llm-ingest 原则 §3）")

    # archive-query
    p_aq = subparsers.add_parser("archive-query", help="将 Q&A 对归档为 wiki 页面 (llm-ingest §查询答案归档原则)")
    p_aq.add_argument("question", help="原始查询问题")
    p_aq.add_argument("--answer-wiki", required=True,
                      help="答案 Markdown 文件路径 (内容将成为 wiki 页面 body)")
    p_aq.add_argument("--domain", "-d", default="general",
                      help="目标域 (默认: general)")
    p_aq.add_argument("--title", help="wiki 页面标题 (默认: 由问题自动生成)")

    # reindex
    p_reindex = subparsers.add_parser("reindex", help="重建索引")
    p_reindex.add_argument("--domain", "-d", help="只重建指定域")
    
    # query
    p_query = subparsers.add_parser("query", help="查询知识库")
    p_query.add_argument("keyword", help="查询关键词")
    p_query.add_argument("--domain", "-d", help="限定域")
    p_query.add_argument("--top", type=int, default=5, help="返回条数 (默认: 5)")
    p_query.add_argument("--subcategory", "-s", help="限定子分类 (仅 skills 域有效，13 类)")
    p_query.add_argument("--sub-domain", help="限定 sub_domain 字段 (e.g. sync-ops)")
    
    # extract
    p_extract = subparsers.add_parser("extract", help="提取默会知识模式")
    p_extract.add_argument("--type", "-t", choices=list(PATTERN_TYPE_MAP.keys()),
                           help="模式类型")
    p_extract.add_argument("--domain", "-d", default="general", help="域")
    p_extract.add_argument("--context", help="对话上下文摘要")
    p_extract.add_argument("--write", action="store_true", help="写入提取结果")
    p_extract.add_argument("--data", help="提取结果 JSON")
    
    # link
    p_link = subparsers.add_parser("link", help="自动注入 Obsidian [[wikilinks]]")
    p_link.add_argument("--domain", "-d", help="限定域")
    p_link.add_argument("--dry-run", action="store_true", help="仅预览，不写入")

    # lint
    p_lint = subparsers.add_parser("lint", help="知识库健康检查")
    p_lint.add_argument("--fix", action="store_true", help="自动修复")
    p_lint.add_argument("--deep", action="store_true", help="深度检查 (focal/tags/搜索可达性)")
    p_lint.add_argument("--domain", "-d", help="限定域")
    
    # status
    subparsers.add_parser("status", help="显示知识库状态")
    
    # wakeup
    p_wakeup = subparsers.add_parser("wakeup", help="生成认知内居注入")
    p_wakeup.add_argument("--tokens", type=int, default=300, help="token 预算 (默认: 300)")
    p_wakeup.add_argument("--rebuild", action="store_true", help="强制重建 .context/")

    # skill-check
    p_skill_check = subparsers.add_parser("skill-check", help="检查 upstream skill 版本")
    p_skill_check.add_argument("name", nargs="?", help="skill 名称 (省略=全部)")
    p_skill_check.add_argument("--upgrade", action="store_true", help="升级到最新版本")
    p_skill_check.add_argument("--force", action="store_true", help="强制升级（跳过魔改确认）")
    p_skill_check.add_argument("--quiet", "-q", action="store_true", help="静默模式（仅输出有更新的）")
    p_skill_check.add_argument("--rollback", nargs="?", const="list", metavar="TIMESTAMP", help="回滚到指定备份")
    p_skill_check.add_argument("--diff", action="store_true", help="显示 upstream 变更文件列表")
    p_skill_check.add_argument("--show-changelog", action="store_true", help="显示 upstream 更新日志")
    p_skill_check.add_argument("--dry-run", action="store_true", help="只显示会做什么，不实际执行")
    p_skill_check.add_argument("--check-official", action="store_true", help="快照对比追踪 Anthropic 官方 skill (pdf/docx/xlsx/pptx)")
    p_skill_check.add_argument("--update-snapshot", action="store_true", help="更新官方 skill 快照（与 --check-official 配合使用）")

    # skill-routes
    p_skill_routes = subparsers.add_parser("skill-routes", help="管理 skill 路由缓存")
    p_skill_routes.add_argument("--rebuild", action="store_true", help="重建 Top-10 路由缓存")
    p_skill_routes.add_argument("--show", action="store_true", help="显示当前缓存")

    # moc-sync (v4)
    p_moc_sync = subparsers.add_parser("moc-sync", help="全库扫孤岛 + 自动补 MOC")
    p_moc_sync.add_argument("--dry-run", action="store_true", help="仅报告不改")
    p_moc_sync.add_argument("--force", action="store_true", help="语义 alias（默认行为）")

    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(0)
    
    # 确保 kb_dir 属性存在
    if not hasattr(args, 'kb_dir'):
        args.kb_dir = KB_DIR

    # stdin guard: 非 tty 场景(管道/后台)重定向 stdin 到 /dev/null，防止隐式 read(fd0) 永久阻塞
    if not sys.stdin.isatty():
        sys.stdin = open(os.devnull)
    
    from commands.cmd_archive_query import cmd_archive_query as _cmd_archive_query
    from commands.cmd_ingest import cmd_ingest as _cmd_ingest
    from commands.cmd_extract import cmd_extract as _cmd_extract
    from commands.cmd_compile import cmd_compile as _cmd_compile
    from commands.cmd_query import cmd_query as _cmd_query
    from commands.cmd_lint import cmd_lint as _cmd_lint
    from commands.cmd_link import cmd_link as _cmd_link
    from commands.cmd_wakeup import cmd_wakeup as _cmd_wakeup
    from commands.cmd_skill_check import cmd_skill_check as _cmd_skill_check
    from commands.cmd_skill_routes import cmd_skill_routes as _cmd_skill_routes
    from commands.cmd_moc_sync import cmd_moc_sync as _cmd_moc_sync  # v4

    def _cmd_reindex(args):
        from core.indexer import rebuild_domain_index, rebuild_all
        kb = args.kb_dir
        if args.domain:
            rebuild_domain_index(args.domain, kb)
            print(f"✅ 域 {args.domain} 索引已重建")
        else:
            rebuild_all(kb)
            print("✅ 所有索引已重建")

    commands = {
        "init":     cmd_init,
        "ingest":   _cmd_ingest,
        "compile":  _cmd_compile,
        "reindex":  _cmd_reindex,
        "query":    _cmd_query,
        "extract":  _cmd_extract,
        "link":     _cmd_link,
        "lint":     _cmd_lint,
        "status":   cmd_status,
        "wakeup":   _cmd_wakeup,
        "skill-check":  _cmd_skill_check,
        "skill-routes": _cmd_skill_routes,
        "moc-sync": _cmd_moc_sync,  # v4
        "archive-query": _cmd_archive_query,  # v4.5.0
    }
    
    cmd_func = commands.get(args.command)
    if cmd_func:
        cmd_func(args)
    else:
        print(f"❌ 未知命令: {args.command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
