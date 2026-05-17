"""skill-routes — 管理 Top-10 skill 路由缓存"""

from pathlib import Path
from .cmd_helpers import KB_DIR, read_frontmatter, VALID_SUBCATEGORIES


def cmd_skill_routes(args):
    """管理 skill 路由缓存"""
    kb = args.kb_dir
    cache_path = kb / ".context" / "skill-routes-cache.md"

    if args.show:
        if cache_path.exists():
            print(cache_path.read_text(encoding="utf-8").strip())
        else:
            print("❌ 缓存不存在。用 --rebuild 生成")
        return

    if args.rebuild:
        _rebuild_cache(kb, cache_path)
        return

    # 默认 --show
    if cache_path.exists():
        print(cache_path.read_text(encoding="utf-8").strip())
    else:
        print("ℹ️  用 --rebuild 生成路由缓存，或 --show 查看")


def _rebuild_cache(kb: Path, cache_path: Path):
    """从 wiki summaries 重建 skill 路由缓存，按 subcategory 分组"""
    summaries_dir = kb / "wiki" / "skills" / "summaries"
    if not summaries_dir.exists():
        print("❌ 无 skills wiki summaries，请先 compile")
        return

    # 读取所有 wiki summaries，按 subcategory 分组
    from collections import defaultdict
    grouped = defaultdict(list)
    ungrouped = []

    for f in sorted(summaries_dir.glob("*.md")):
        if f.name.startswith("_"):
            continue
        meta, _ = read_frontmatter(f)
        title = meta.get("title", f.stem)
        subcat = meta.get("subcategory", "")
        # 压缩格式: strip skill- / skill: 前缀，再去掉 -perspective 后缀，控制 token 预算
        entry = title
        for prefix in ("skill:", "skill-"):
            if entry.startswith(prefix):
                entry = entry[len(prefix):]
                break
        # perspectives 类: 去掉 -perspective 冗余后缀（保留 x-mastery-mentor 原名）
        if entry.endswith("-perspective"):
            entry = entry[:-len("-perspective")]
        if subcat and subcat in VALID_SUBCATEGORIES:
            grouped[subcat].append(entry)
        else:
            ungrouped.append(entry)

    if not grouped and not ungrouped:
        print("⚠️  wiki summaries 为空，请先 compile")
        return

    # 组装分组 cache，token 预算 ≤ 250
    # 格式: subcat>skill1,skill2; subcat2>skill3,...
    segments = []
    for subcat in VALID_SUBCATEGORIES:
        if subcat in grouped:
            entries = grouped[subcat]
            segments.append(f"{subcat}>" + ",".join(entries))
    if ungrouped:
        segments.append("other>" + ",".join(ungrouped))

    cache_content = ";".join(segments)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(cache_content + "\n", encoding="utf-8")

    total = sum(len(v) for v in grouped.values()) + len(ungrouped)
    token_est = len(cache_content) // 4  # 粗估
    print(f"✅ 路由缓存已重建（subcategory 分组）: {total} 个 skill")
    print(f"   分组数: {len(grouped)} 类 + {len(ungrouped)} 个未分组")
    print(f"   token 估算: ~{token_est} tok")
    print(f"   路径: {cache_path}")
