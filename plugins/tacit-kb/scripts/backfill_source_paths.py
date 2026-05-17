#!/usr/bin/env python3
"""
R13 律修法 backfill script (2026-05-06)
=====================================
修复 wiki summaries 中 malformed source 字段 (double prefix + .md.md 问题)

背景: 历史 compile pipeline bug 导致 source 路径如:
  raw/ai-systems/raw/ai-systems/FILENAME.md.md
  raw/ai-systems//full/abs/path/FILENAME.md.md
正确路径应为:
  raw/ai-systems/FILENAME.md (flat)
  raw/ai-systems/SUBDIR/FILENAME.md (subdir)

修法: 提取 basename + find 递归搜索 raw/ 目录定位真实文件, 更新 wiki frontmatter.
"""

import sys
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from commands.cmd_helpers import read_frontmatter, write_frontmatter, KB_DIR


def backfill_source_paths(kb_dir: Path = KB_DIR, domain: str = "ai-systems", dry_run: bool = True):
    """修复 orphan wiki summaries 的 source 字段"""
    wiki_sum_dir = kb_dir / "wiki" / domain / "summaries"
    raw_dir = kb_dir / "raw" / domain

    if not wiki_sum_dir.exists():
        print(f"❌ wiki summaries 目录不存在: {wiki_sum_dir}")
        return

    # Build search index: basename → [relative path from kb_dir]
    raw_index = {}
    for f in raw_dir.rglob("*.md"):
        name = f.name
        if name not in raw_index:
            raw_index[name] = []
        raw_index[name].append(str(f.relative_to(kb_dir)))

    fixed = 0
    skipped_valid = 0
    skipped_no_source = 0
    unfixable = []

    for wiki_file in sorted(wiki_sum_dir.glob("*.md")):
        meta, body = read_frontmatter(wiki_file)
        source = meta.get("source", "")

        if not source:
            skipped_no_source += 1
            continue

        # Check if source already valid
        if (kb_dir / source).exists():
            skipped_valid += 1
            continue

        # Extract basename from malformed path, strip .md.md → .md
        basename = Path(source).name
        if basename.endswith(".md.md"):
            basename = basename[:-3]  # strip one .md

        # Search in index
        candidates = raw_index.get(basename, [])

        if not candidates:
            unfixable.append((wiki_file.name, source, basename))
            continue

        # Pick best candidate (prefer flat raw/domain/ over subdir)
        best = None
        for c in candidates:
            if not Path(c).name.startswith("_"):
                if best is None:
                    best = c
                # Prefer flat (fewer path components)
                elif c.count("/") < best.count("/"):
                    best = c

        if best is None:
            unfixable.append((wiki_file.name, source, basename))
            continue

        old_source = source
        new_source = best

        if dry_run:
            print(f"  [DRY-RUN] FIX: {wiki_file.name}")
            print(f"    old: {old_source}")
            print(f"    new: {new_source}")
        else:
            meta["source"] = new_source
            write_frontmatter(wiki_file, meta, body)
            print(f"  ✅ FIXED: {wiki_file.name}")
            print(f"    {old_source} → {new_source}")

        fixed += 1

    print(f"\n{'[DRY-RUN] ' if dry_run else ''}结果:")
    print(f"  ✅ 修复: {fixed}")
    print(f"  ⏭️  有效 (跳过): {skipped_valid}")
    print(f"  ⏭️  无 source (跳过): {skipped_no_source}")
    print(f"  ❌ 无法修复: {len(unfixable)}")
    for name, source, basename in unfixable:
        print(f"    {name}: {source} (basename: {basename})")

    return fixed, unfixable


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="R13 律修法: 修复 orphan wiki summary source 路径")
    parser.add_argument("--domain", default="ai-systems", help="域名 (默认: ai-systems)")
    parser.add_argument("--write", action="store_true", help="实际写入 (不加此参数则 dry-run)")
    parser.add_argument("--kb-dir", type=Path, default=KB_DIR, help="KB 根目录")
    args = parser.parse_args()

    dry_run = not args.write
    mode = "DRY-RUN" if dry_run else "WRITE"
    print(f"R13 律修法 backfill script — {mode} mode")
    print(f"KB: {args.kb_dir}")
    print(f"Domain: {args.domain}")
    print("=" * 60)

    backfill_source_paths(kb_dir=args.kb_dir, domain=args.domain, dry_run=dry_run)
