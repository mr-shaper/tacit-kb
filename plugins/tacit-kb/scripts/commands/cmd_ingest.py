"""kb ingest — 导入原始资料到知识库"""

import sys
import json
import subprocess
import yaml
from pathlib import Path
from commands.cmd_helpers import (
    KB_DIR, DOMAINS, slugify, read_frontmatter, write_frontmatter,
    now_iso, load_config, save_config, content_hash
)
from core.moc_updater import auto_moc  # v4: 增量防孤岛 hook

# <user> own orgs — used in detect_origin() path-3 git remote check
OWN_ORGS = []  # configure: add your GitHub usernames/orgs

# Canonical origin enum values (s10 sprint3 W2 spec)
ORIGIN_ENUMS = {"anthropic", "upstream-fork", "upstream-codex", "plugin-managed", "own", "unknown"}

# Codex mapping table path (P8-F W3 writes this; P8-E only queries)
_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_CODEX_MAPPING_PATH = _DATA_DIR / "codex-mapping.json"


def _load_codex_mapping() -> dict:
    """Load codex-mapping.json. Returns empty dict if file missing (fail-soft, R5 ⑦)."""
    try:
        if _CODEX_MAPPING_PATH.exists():
            return json.loads(_CODEX_MAPPING_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass  # fail-soft: bad JSON or IO error → skip to Path 1
    return {}


def _validate_origin(origin: str) -> str:
    """Validate origin enum; warn + fallback to 'unknown' if not in canonical set."""
    if origin not in ORIGIN_ENUMS:
        import logging
        logging.warning(
            f"detect_origin: non-canonical origin value '{origin}' returned; "
            f"falling back to 'unknown'. Canonical: {ORIGIN_ENUMS}"
        )
        return "unknown"
    return origin


def dedup_frontmatter_origin(raw_text: str) -> str:
    """接收原始 frontmatter raw text (含双 origin 字段), 返回 deduped raw text.

    实现: yaml.safe_load() 自动取最后 key 值实现 dedup → yaml.safe_dump() 重写干净 frontmatter.
    """
    parts = raw_text.split('---', 2)
    if len(parts) < 3:
        return raw_text  # 无 frontmatter, 不动
    _, fm_text, body = parts
    try:
        fm_dict = yaml.safe_load(fm_text)  # 自动 dedup: 重复 key 保留最后值
        if not isinstance(fm_dict, dict):
            return raw_text  # bad frontmatter, 不动
        deduped_fm = yaml.safe_dump(fm_dict, allow_unicode=True, sort_keys=False)
        return f"---\n{deduped_fm}---{body}"
    except yaml.YAMLError:
        return raw_text  # fail-soft: parse error → return original


def detect_origin(path, source_path) -> tuple:
    """Detect the origin of a file using 5-path fallback (Path 0 added in s10 W2).

    Returns (origin_enum, origin_url) where:
      origin_enum: one of ORIGIN_ENUMS
      origin_url:  URL string if upstream-fork/upstream-codex, else ""

    Fallback order (first hit wins):
      0. codex-mapping.json lookup by skill dir name (highest priority)
      1. frontmatter upstream:/origin:/fork_of: field in source file
      2. source_path contains path fragments:
         2a. marketplace/claude-skills → anthropic
         2b. /.agents/skills/ → upstream-codex (NEW)
         2c. /.claude/plugins/ → plugin-managed (NEW)
      3. git remote -v in parent dir — third-party remote → upstream-fork
      4. fallback → own
    """
    source_file = Path(source_path) if source_path else Path(path)

    # --- Path 0: codex-mapping.json lookup (highest priority, s10 W2 new) ---
    codex_map = _load_codex_mapping()
    if codex_map:
        # Key = parent directory name of source_path (e.g. "darwin-skill")
        mapping_key = source_file.parent.name
        if mapping_key in codex_map:
            entry = codex_map[mapping_key]
            if isinstance(entry, dict):
                origin_raw = entry.get("origin", "unknown")
                origin_url = entry.get("origin_url", "")
            else:
                # Simple string value
                origin_raw = str(entry)
                origin_url = ""
            return (_validate_origin(origin_raw), origin_url)

    # --- Path 1: frontmatter explicit value (pass-through, no enum validation for backward compat) ---
    try:
        fm_path = Path(path) if Path(path).exists() else source_file
        if fm_path.exists():
            meta, _ = read_frontmatter(fm_path)
            for key in ("upstream", "origin", "fork_of"):
                val = meta.get(key, "")
                if val and str(val).strip():
                    # Pass-through: frontmatter may contain legacy or canonical values
                    return (str(val).strip(), "")
    except Exception:
        pass  # fail-soft: bad frontmatter → fall through

    # --- Path 2: path fragment detection (enhanced in s10 W2) ---
    source_str = str(source_file)
    # 2a: marketplace / claude-skills
    if "plugins/cache/superpowers-marketplace/" in source_str or "marketplace/" in source_str or "claude-skills/" in source_str:
        return ("anthropic", "")
    # 2b: .agents/skills/ → upstream-codex (NEW)
    if "/.agents/skills/" in source_str:
        return ("upstream-codex", "")
    # 2c: /.claude/plugins/ → plugin-managed (NEW)
    if "/.claude/plugins/" in source_str:
        return ("plugin-managed", "")

    # --- Path 3: git remote -v in parent directory ---
    parent_dir = source_file.parent if source_file.is_file() else source_file
    try:
        result = subprocess.run(
            ["git", "remote", "-v"],
            cwd=str(parent_dir),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            # Parse first remote URL from output
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    remote_url = parts[1]
                    # Check if URL belongs to <user>'s own orgs
                    is_own = any(
                        f"/{org}/" in remote_url or f":{org}/" in remote_url or remote_url.rstrip("/").endswith(f"/{org}")
                        for org in OWN_ORGS
                    )
                    if not is_own:
                        return ("upstream-fork", remote_url)
                    else:
                        # Own org found — stop git path, return own
                        return ("own", "")
        # exit != 0 → non-git dir or git not found → fall through to path 4
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass  # git not installed or timeout → fail-soft, fall through

    # --- Path 4: fallback ---
    return ("own", "")


def _get_valid_domains(kb) -> list:
    """从 config.json 读取合法域列表，fallback 到 cmd_helpers.DOMAINS。"""
    return load_config(kb).get("domains", DOMAINS)


def cmd_ingest(args):
    """导入单个或批量文件到 raw/"""
    kb = args.kb_dir

    # Finding-3 fix: DOMAINS 白名单校验，防止拼错域名静默建目录
    valid_domains = _get_valid_domains(kb)
    if args.domain not in valid_domains:
        print(f"❌ 未知域: {args.domain}. 合法域: {valid_domains}", file=sys.stderr)
        sys.exit(1)

    if args.batch:
        _batch_ingest(kb, Path(args.batch), args.domain, args.tags, getattr(args, 'sub_domain', '') or '')
        return

    if not args.path:
        print("❌ 请指定文件路径或使用 --batch <dir>")
        return

    path = Path(args.path)
    if not path.exists():
        print(f"❌ 文件不存在: {path}")
        return

    suffix = path.suffix.lower()
    if suffix not in ('.md', '.txt'):
        print(f"⚠️  不支持的格式: {suffix}。请先转换为 .md 或 .txt 后再导入。")
        if suffix == '.pdf':
            print("   提示: PDF 可用 chrome-reader.py 或其他工具预处理为 .md")
        return

    title = args.title or path.stem
    domain = args.domain
    tags = [t.strip() for t in args.tags.split(',')] if args.tags else []
    slug = slugify(title)

    # 目标路径
    dest_dir = kb / "raw" / domain
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{slug}.md"

    if dest.exists():
        print(f"⚠️  文件已存在: {dest.name}，跳过（用不同标题重新导入或手动删除）")
        return

    # 读取原始内容
    original_content = path.read_text(encoding='utf-8')

    # 构建 frontmatter
    sub_domain = getattr(args, "sub_domain", None) or ""
    origin_val, origin_url_val = detect_origin(str(path), str(path.resolve()))
    meta = {
        "title": title,
        "domain": domain,
        "tags": tags if tags else [],
        "source_type": "file",
        "source_path": str(path.resolve()),
        "ingested": now_iso(),
        "compiled": False,
        "origin": origin_val,
    }
    if origin_url_val:
        meta["origin_url"] = origin_url_val
    if sub_domain:
        meta["sub_domain"] = sub_domain

    # 写入带 frontmatter 的文件
    write_frontmatter(dest, meta, original_content)

    # v4: auto-MOC hook — 新文件自动入对应 _MOC-*.md（fail-soft）
    auto_moc(kb, dest, meta)

    # 更新 config hash
    config = load_config(kb)
    config["compiled_hashes"][str(dest.relative_to(kb))] = content_hash(dest)
    save_config(config, kb)

    print(f"✅ 已导入: {title}")
    print(f"   域: {domain}")
    print(f"   路径: raw/{domain}/{slug}.md")
    if tags:
        print(f"   标签: {', '.join(tags)}")


def _batch_ingest(kb, batch_dir, domain, tags_str, sub_domain_batch=""):
    """批量导入目录下的 .md 和 .txt 文件"""
    if not batch_dir.exists() or not batch_dir.is_dir():
        print(f"❌ 目录不存在: {batch_dir}")
        return

    files = sorted(list(batch_dir.glob("*.md")) + list(batch_dir.glob("*.txt")))
    if not files:
        print(f"⚠️  目录中没有 .md 或 .txt 文件: {batch_dir}")
        return

    print(f"📦 批量导入 {len(files)} 个文件到 {domain} 域...")

    success = 0
    skip = 0
    for f in files:
        slug = slugify(f.stem)
        dest = kb / "raw" / domain / f"{slug}.md"
        if dest.exists():
            skip += 1
            continue

        tags = [t.strip() for t in tags_str.split(',')] if tags_str else []
        batch_origin, batch_origin_url = detect_origin(str(f), str(f.resolve()))
        meta = {
            "title": f.stem,
            "domain": domain,
            "tags": tags if tags else [],
            "source_type": "file",
            "source_path": str(f.resolve()),
            "ingested": now_iso(),
            "compiled": False,
            "origin": batch_origin,
        }
        if batch_origin_url:
            meta["origin_url"] = batch_origin_url
        if sub_domain_batch:
            meta["sub_domain"] = sub_domain_batch
        original_content = f.read_text(encoding='utf-8')
        write_frontmatter(dest, meta, original_content)
        auto_moc(kb, dest, meta)  # v4: auto-MOC hook (批量模式)
        success += 1

    # 更新 config hashes
    config = load_config(kb)
    for f in (kb / "raw" / domain).glob("*.md"):
        rel = str(f.relative_to(kb))
        if rel not in config["compiled_hashes"]:
            config["compiled_hashes"][rel] = content_hash(f)
    save_config(config, kb)

    print(f"✅ 完成: {success} 导入, {skip} 跳过（已存在）")
