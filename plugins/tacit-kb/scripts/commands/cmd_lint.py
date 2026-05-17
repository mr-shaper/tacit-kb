"""kb lint — 知识库健康检查"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from core.linter import run_all_checks


def cmd_lint(args):
    kb = args.kb_dir
    deep = getattr(args, 'deep', False)
    results = run_all_checks(kb, fix=args.fix, domain_filter=args.domain, deep=deep)

    if not results:
        check_count = "13" if deep else "10"
        print(f"✅ 知识库健康，{check_count} 项检查全部通过")
        return

    # 按严重度分组
    fails = [r for r in results if r["severity"] == "FAIL"]
    warns = [r for r in results if r["severity"] == "WARN"]
    infos = [r for r in results if r["severity"] == "INFO"]

    fixed_count = sum(1 for r in results if r.get("fixed"))

    if fails:
        print(f"❌ FAIL ({len(fails)})")
        for r in fails:
            prefix = "  [修复]" if r.get("fixed") else "  "
            print(f"{prefix} #{r['check_id']}: {r['message']}")
        print()

    if warns:
        print(f"⚠️  WARN ({len(warns)})")
        for r in warns:
            print(f"  #{r['check_id']}: {r['message']}")
        print()

    if infos:
        print(f"ℹ️  INFO ({len(infos)})")
        for r in infos:
            print(f"  #{r['check_id']}: {r['message']}")
        print()

    total = len(results)
    print(f"总计: {total} 项发现 ({len(fails)} FAIL, {len(warns)} WARN, {len(infos)} INFO)")
    if fixed_count:
        print(f"已自动修复: {fixed_count} 项")
