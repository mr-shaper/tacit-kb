"""kb compile — 编译 raw → wiki"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from core.compiler import prepare_compile, write_compile_result, list_uncompiled
from core.indexer import rebuild_domain_index, rebuild_master_index
from commands.cmd_helpers import read_frontmatter


def cmd_compile(args):
    """编译命令入口"""
    kb = args.kb_dir

    if args.all:
        force = getattr(args, "force_recompile", False)

        if force:
            # --force-recompile: 扫 raw/ 所有 .md，不看 compiled 字段
            raw_dir = kb / "raw"
            items = []
            if raw_dir.exists():
                for domain_dir in sorted(raw_dir.iterdir()):
                    if not domain_dir.is_dir():
                        continue
                    for f in sorted(domain_dir.glob("*.md")):
                        meta, _ = read_frontmatter(f)
                        rel = str(f.relative_to(kb))
                        items.append({
                            "path": f,
                            "relative": rel,
                            "domain": meta.get("domain", domain_dir.name),
                            "title": meta.get("title", f.stem),
                            "compiled": meta.get("compiled", False),
                        })
            if not items:
                print("✅ raw/ 目录为空，没有可编译文件")
                return

            # KB_COMPILE_CHECK=1: 摘要模式
            if os.environ.get("KB_COMPILE_CHECK") == "1":
                from collections import Counter
                dist = Counter(it["domain"] for it in items)
                print(f"[CHECK] --force-recompile: {len(items)} 个 raw 文件 (含已编译)")
                for domain, cnt in sorted(dist.items()):
                    print(f"  {domain}: {cnt}")
                return

            print(f"📋 --force-recompile: {len(items)} 个 raw 文件 (含已编译):\n")
            for item in items:
                flag = "✅已编译" if item["compiled"] else "⬜未编译"
                print(f"  [{item['domain']}] {item['title']} — {flag}")
                print(f"    {item['relative']}")
            return

        # 默认 incremental 模式: 只列未编译 / hash 变化
        uncompiled = list_uncompiled(kb)

        # 幂等安全网: 按 relative 字段 dedup（防止同一文件被列两次）
        seen = set()
        deduped = []
        for item in uncompiled:
            key = item["relative"]
            if key not in seen:
                seen.add(key)
                deduped.append(item)

        if not deduped:
            print("✅ 所有 raw 文件已编译")
            return

        # KB_COMPILE_CHECK=1: 只打印摘要，供脚本集成
        if os.environ.get("KB_COMPILE_CHECK") == "1":
            from collections import Counter
            dist = Counter(it["domain"] for it in deduped)
            print(f"[CHECK] {len(deduped)} 个文件待编译")
            for domain, cnt in sorted(dist.items()):
                print(f"  {domain}: {cnt}")
            return

        print(f"📋 {len(deduped)} 个文件待编译:\n")
        for item in deduped:
            print(f"  [{item['domain']}] {item['title']} — {item['reason']}")
            print(f"    {item['relative']}")
        return

    if args.prepare:
        # 输出编译 prompt
        translate = getattr(args, "translate_to_cn", False)
        prompt = prepare_compile(args.prepare, kb, translate_to_cn=translate)
        print(prompt)
        return

    if args.write:
        # 写入编译结果
        if not args.domain or not args.summary or not args.concepts or not args.source:
            print("❌ --write 需要: --domain D --summary '{...}' --concepts '[...]' --source <slug>")
            return

        try:
            # 验证 JSON 格式
            json.loads(args.summary)
            json.loads(args.concepts)
        except json.JSONDecodeError as e:
            print(f"❌ JSON 解析失败: {e}")
            return

        files = write_compile_result(args.domain, args.summary, args.concepts, args.source, kb)

        # 重建索引
        rebuild_domain_index(args.domain, kb)
        rebuild_master_index(kb)

        print(f"✅ 编译完成，生成 {len(files)} 个文件:")
        for f in files:
            print(f"   {f.name}")

        # v1.2.2: 编译后提示 decision extract
        print(f"\n💡 建议: 如有决策值得沉淀，运行:")
        print(f"   kb extract --type decision --domain {args.domain} --write --data '{{...}}'")

        # v1.2.1: 编译后自动注入 wikilinks
        from commands.cmd_link import cmd_link
        from types import SimpleNamespace
        link_args = SimpleNamespace(kb_dir=kb, domain=args.domain, dry_run=False)
        print("\n🔗 自动注入 wikilinks...")
        cmd_link(link_args)
        return

    print("❌ 请指定 --prepare <file> 或 --write 或 --all")
