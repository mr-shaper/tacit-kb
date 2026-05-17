"""kb wakeup — 生成认知内居注入"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from core.context_builder import build_identity, build_taste, build_blindspots, build_wakeup
from core.linter import run_all_checks


def cmd_wakeup(args):
    kb = args.kb_dir
    context_dir = kb / ".context"
    patterns_dir = kb / "patterns"

    if args.rebuild:
        print("重建 .context/ ...")
        context_dir.mkdir(parents=True, exist_ok=True)

        # Build identity prompt
        identity_content = build_identity(patterns_dir)
        (context_dir / "identity.md").write_text(identity_content, encoding="utf-8")

        # Build taste prompt
        taste_content = build_taste(patterns_dir)
        (context_dir / "taste.md").write_text(taste_content, encoding="utf-8")

        # Build blindspots
        lint_results = run_all_checks(kb, fix=False)
        bs_content = build_blindspots(lint_results)
        (context_dir / "blindspots.md").write_text(bs_content, encoding="utf-8")

        # Clear wakeup cache to force rebuild
        cache = context_dir / "wakeup-cache.md"
        if cache.exists():
            cache.write_text("", encoding="utf-8")

        print("✅ .context/ 重建完成 (identity + taste + blindspots)")
        print("   注意: identity.md 和 taste.md 需要 Claude 填充后 wakeup 才有实质内容")
        print()

    # Generate wakeup
    wakeup_text = build_wakeup(context_dir, kb, max_tokens=args.tokens)

    if wakeup_text.strip():
        print(wakeup_text)
    else:
        print("📭 Wakeup 内容为空。请先:")
        print("   1. kb extract --type decision/exemplar 积累一些 patterns")
        print("   2. kb wakeup --rebuild 生成 .context/ 文件")
        print("   3. 让 Claude 填充 identity.md 和 taste.md")

    # v4.4: 集成 _compile_rate_alert — SessionStart 编译率告警
    try:
        # 从 kb.py 导入 hook 函数
        import importlib.util
        kb_script = Path(__file__).parent.parent / "kb.py"
        sys.path.insert(0, str(kb_script.parent))
        # 动态 import 避免循环引用
        spec = importlib.util.spec_from_file_location("_kb_main", kb_script)
        _kb_main = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_kb_main)

        # 快速扫 raw / wiki 算 stats（复用 cmd_status 的逻辑）
        from commands.cmd_helpers import DOMAINS, read_frontmatter, load_config
        DOMAIN_LIST = load_config(kb).get("domains", DOMAINS)
        total_raw = total_wiki = 0
        domain_stats = []
        for d in DOMAIN_LIST:
            raw_dir = kb / "raw" / d
            wiki_sum_dir = kb / "wiki" / d / "summaries"
            raw_c = 0
            if raw_dir.exists():
                for rf in raw_dir.glob("*.md"):
                    rm, _ = read_frontmatter(rf)
                    if rm.get("type") != "moc":
                        raw_c += 1
            wiki_c = 0
            if wiki_sum_dir.exists():
                seen = set()
                for wf in wiki_sum_dir.glob("*.md"):
                    wm, _ = read_frontmatter(wf)
                    src = wm.get("source", "")
                    if src and src not in seen:
                        seen.add(src)
                        wiki_c += 1
            total_raw += raw_c
            total_wiki += wiki_c
            domain_stats.append((d, raw_c, wiki_c))

        _kb_main._compile_rate_alert(total_raw, total_wiki, domain_stats)
    except Exception:
        # fail-soft: alert 失败不影响 wakeup 主功能
        pass

    # D3: sub_domain="sync-ops" 优先注入 pending 列表 (fail-soft)
    sub_domain_inject = getattr(args, "sub_domain", None) or "sync-ops"
    try:
        raw_dir = kb / "raw" / "ai-systems" / "sync-ops"
        if raw_dir.exists():
            from commands.cmd_helpers import read_frontmatter
            pending = []
            for md in sorted(raw_dir.glob("*.md")):
                if md.name.startswith("_"):
                    continue
                meta, _ = read_frontmatter(md)
                if meta.get("sub_domain", "") == sub_domain_inject and meta.get("status", "") == "pending":
                    target = meta.get("target_peer", "")
                    pending.append(f"  - [{meta.get('direction', '?')}] {md.name} (target: {target})")
            if pending:
                print()
                print(f"--- sync-ops pending ({len(pending)} SOP):")
                for p in pending[:5]:
                    print(p)
    except Exception:
        pass
