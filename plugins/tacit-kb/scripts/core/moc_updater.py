"""KB Auto-MOC Updater (v4) — 机制性增量防孤岛工具

给每次 ingest / compile / extract 新建的 md 文件自动追加 wikilink 到对应 _MOC-*.md。
B/C/D 三个 hook 层 (cmd_ingest / compiler / pattern_extractor) 都调 auto_moc() 入口。

核心设计原则：
1. **idempotent**: 重复追加同一 slug 不产生重复
2. **fail-soft**: hook 失败打 warn 不阻塞主 pipeline
3. **无侵入**: 只 append MOC 文件末尾，不动 frontmatter（避免 dict reorder）
4. **feature flag**: KB_MOC_HOOK_ENABLED=0 可关；默认开启

Writeset: KB/{各域}/_MOC-*.md + KB/_MOC-INDEX.md (stem 冲突时)
"""

import os
from pathlib import Path
from typing import Optional
import datetime

# Import from cmd_helpers to avoid hardcoding PATTERN_TYPES
import sys as _sys
_sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import PATTERN_TYPES as _PATTERN_TYPES

SKILLS_SUBCATEGORIES = {"perspectives", "design", "writing", "office", "web", "image"}


def is_hook_enabled() -> bool:
    """Feature flag — 默认开启；设 KB_MOC_HOOK_ENABLED=0 关闭。"""
    return os.environ.get("KB_MOC_HOOK_ENABLED", "1") != "0"


def get_target_moc(kb_dir: Path, rel_path: str, frontmatter: dict) -> Optional[Path]:
    """Wave-β 决策树实现 — 给定新文件相对路径 + frontmatter，返回目标 _MOC-*.md。

    返回 None 表示边缘域（无对应 MOC），由 orphan-guard Stop hook 兜底。
    """
    parts = Path(rel_path).parts
    if not parts:
        return None

    # Layer 0: patterns/{type}/*.md
    if parts[0] == "patterns" and len(parts) >= 3:
        t = parts[1]
        moc = kb_dir / "patterns" / t / f"_MOC-{t}.md"
        if moc.exists():
            return moc
        # Auto-create MOC for known PATTERN_TYPES (e.g. workflows)
        if t in _PATTERN_TYPES:
            try:
                today = datetime.date.today().isoformat()
                moc.parent.mkdir(parents=True, exist_ok=True)
                lines = [
                    "---",
                    f"title: {t.capitalize()} MOC",
                    "type: moc",
                    f"tags: moc, patterns, {t}",
                    f"created: {today}",
                    "---",
                    "",
                    f"# {t.capitalize()} MOC",
                    "",
                    "",
                ]
                moc.write_text("\n".join(lines), encoding="utf-8")
                print(f"[KB-MOC] auto-created {moc.relative_to(kb_dir)}")
            except Exception as e:
                logger.warning(f"moc_updater get_target_moc auto-create failed: {moc}: {e}")
                print(f"[KB-MOC-WARN] failed to create {moc}: {e}")
                return None
            return moc
        return None

    # Layer 1: plans/*.md
    if parts[0] == "plans" and len(parts) >= 2:
        moc = kb_dir / "plans" / "_MOC-plans.md"
        return moc if moc.exists() else None

    # Layer 2: raw/{domain}/...
    if parts[0] == "raw" and len(parts) >= 3:
        domain = parts[1]
        # 项目子目录优先（深度 >= 4）
        if len(parts) >= 4:
            subproject = parts[2]
            for cand in [
                kb_dir / "raw" / domain / subproject / f"_MOC-{subproject}.md",
                kb_dir / "raw" / domain / subproject / "_MOC.md",
            ]:
                if cand.exists():
                    return cand
        # domain 级
        for cand in [
            kb_dir / "raw" / domain / "_MOC-raw.md",
            kb_dir / "raw" / domain / "_MOC.md",
        ]:
            if cand.exists():
                return cand
        return None

    # Layer 3: wiki/{domain}/{layer}/...
    if parts[0] == "wiki" and len(parts) >= 4:
        domain = parts[1]
        layer = parts[2]

        if layer == "concepts":
            moc = kb_dir / "wiki" / domain / "concepts" / "_MOC-concepts.md"
            return moc if moc.exists() else None

        if layer == "summaries":
            if domain == "skills":
                sub = frontmatter.get("subcategory", "") if frontmatter else ""
                target = f"_MOC-{sub}.md" if sub in SKILLS_SUBCATEGORIES else "_MOC-other.md"
                moc = kb_dir / "wiki" / "skills" / target
                return moc if moc.exists() else None

            if domain == "your-domain"  # configure: add your domain names:
                sub = frontmatter.get("subcategory", "") if frontmatter else ""
                if sub == "tt-cbt-2.0":
                    moc = kb_dir / "wiki" / "your-domain"  # configure: add your domain names / "_MOC-tt-cbt-2.0-wiki.md"
                    return moc if moc.exists() else None
                moc = kb_dir / "wiki" / "your-domain"  # configure: add your domain names / "_MOC-cainiao-ka-wiki.md"
                return moc if moc.exists() else None

            # 其他 domain summaries 边缘补建
            moc = kb_dir / "wiki" / domain / f"_MOC-{domain}-wiki.md"
            return moc if moc.exists() else None

    return None


def detect_stem_conflict(kb_dir: Path, rel_path: str) -> bool:
    """检测新文件 stem 是否与全库其他 md 文件重名。"""
    new_stem = Path(rel_path).stem
    count = 0
    for p in kb_dir.rglob("*.md"):
        s = str(p)
        if ".obsidian" in s or ".context" in s:
            continue
        if p.stem == new_stem:
            count += 1
            if count > 1:
                return True
    return False


def append_to_moc(
    kb_dir: Path,
    rel_path: str,
    frontmatter: Optional[dict] = None,
) -> bool:
    """追加 wikilink 到对应 _MOC-*.md。返回是否真 append（false=幂等跳过或无 MOC）。

    - 幂等：若 MOC 已含该 slug/path 则 skip
    - stem 冲突：用完整路径 `[[rel/path|stem]]`；无冲突：`[[stem]]`
    - 失败：打 warn，返回 False
    """
    if not is_hook_enabled():
        return False
    if frontmatter is None:
        frontmatter = {}
    moc = get_target_moc(kb_dir, rel_path, frontmatter)
    if moc is None or not moc.exists():
        return False

    stem = Path(rel_path).stem

    # 2026-05-06 v9.2 加固 — 防 generic stem 误注入 MOC (R14 真血例双层防御)
    try:
        from commands.cmd_link import LAYER2_BLOCKLIST
        if stem in LAYER2_BLOCKLIST:
            import sys
            print(f"[KB-MOC-WARN] skip generic stem (in BLOCKLIST): {stem} ({rel_path})", file=sys.stderr)
            return False
    except ImportError:
        pass  # fail-soft: 若 cmd_link 不可导入，跳过 BLOCKLIST 检查

    rel_no_ext = rel_path[:-3] if rel_path.endswith(".md") else rel_path

    conflict = detect_stem_conflict(kb_dir, rel_path)
    if conflict:
        wikilink = f"- [[{rel_no_ext}|{stem}]]"
        check_str = rel_no_ext
    else:
        wikilink = f"- [[{stem}]]"
        check_str = f"[[{stem}]]"

    try:
        current = moc.read_text(encoding="utf-8")
        # 幂等：已存在就 skip（stem 冲突查完整路径；无冲突查 [[stem]]）
        if check_str in current:
            return False
        # Append（确保换行）
        if not current.endswith("\n"):
            current += "\n"
        with open(moc, "a", encoding="utf-8") as f:
            f.write(wikilink + "\n")
        return True
    except Exception as e:
        logger.warning(f"moc_updater append_to_moc failed for {rel_path}: {e}")
        print(f"[KB-MOC-WARN] append_to_moc failed for {rel_path}: {e}")
        return False


import re as _re_mocidx  # v4.1 helper 用


def _extract_wikilink_target(line: str) -> Optional[str]:
    """v4.1 Red Team 漏洞 1 加固：从 `- [[X]]` 或 `- [[X|Y]]` 提取 X（normalize 幂等比对基准）。

    无 wikilink 返回 None。
    """
    m = _re_mocidx.search(r"\[\[([^\]\|]+)(?:\|[^\]]*)?\]\]", line)
    return m.group(1).strip() if m else None


def _append_line_to_index_section(
    moc_index: Path, section: str, new_line: str, target_path_no_ext: str
) -> bool:
    """v4.1 公共 helper：幂等地将 new_line 追加到 moc_index 指定 section 段末。

    **幂等 check**（Red Team 漏洞 1 加固）：扫现有 section 内每行，提取 wikilink target，
    normalize 后与 target_path_no_ext 比对；任何格式的已存在行（`[[X]]` or `[[X|Y]]`）都视为存在。

    Red Team 漏洞 1: 行数 > 200 告警。
    """
    if not moc_index.exists():
        return False
    try:
        current = moc_index.read_text(encoding="utf-8")

        # 找 section 边界
        if section not in current:
            # section 不存在 → 在文件末尾新建
            if not current.endswith("\n"):
                current += "\n"
            current += f"\n{section}\n\n{new_line}\n"
            moc_index.write_text(current, encoding="utf-8")
            return True

        idx = current.index(section)
        next_sec = current.find("\n## ", idx + len(section))
        section_end = next_sec if next_sec != -1 else len(current)
        section_body = current[idx:section_end]

        # 幂等 check: normalize 后比对
        for line in section_body.splitlines():
            existing_target = _extract_wikilink_target(line)
            if existing_target and existing_target == target_path_no_ext:
                return False  # 已登记（不管原始格式如何）

        # Red Team 漏洞 1 加固：行数告警
        total_lines = len(current.splitlines())
        if total_lines > 200:
            print(f"[KB-MOC-WARN] _MOC-INDEX.md 超过 200 行 ({total_lines})，可能有幂等失控 bug")

        # 插入
        new_content = current[:section_end].rstrip() + f"\n{new_line}\n" + current[section_end:]
        moc_index.write_text(new_content, encoding="utf-8")
        return True
    except Exception as e:
        logger.warning(f"moc_updater _append_line_to_index_section failed: {e}")
        print(f"[KB-MOC-WARN] _append_line_to_index_section failed: {e}")
        return False


def update_moc_index_on_conflict(kb_dir: Path, rel_path: str) -> bool:
    """若新文件 stem 与现有冲突，在 _MOC-INDEX.md "同名 stem 冲突孤岛" 段补完整路径 wikilink。

    v4.1 重构：用公共 helper _append_line_to_index_section，幂等 check normalize 化。
    """
    if not is_hook_enabled():
        return False
    if not detect_stem_conflict(kb_dir, rel_path):
        return False

    moc_index = kb_dir / "_MOC-INDEX.md"
    if not moc_index.exists():
        return False

    stem = Path(rel_path).stem
    rel_no_ext = rel_path[:-3] if rel_path.endswith(".md") else rel_path
    new_line = f"- [[{rel_no_ext}|{stem}]]"
    return _append_line_to_index_section(
        moc_index,
        section="## 同名 stem 冲突孤岛",
        new_line=new_line,
        target_path_no_ext=rel_no_ext,
    )


def register_moc_to_index(kb_dir: Path, new_moc_path: Path) -> bool:
    """v4.1 新函数：将新 _MOC-*.md 自动注册到 _MOC-INDEX.md "所有分类 MOC" 段。

    - 幂等（_append_line_to_index_section 保证）
    - Feature flag `KB_MOC_V41_ENABLED=0` 可禁用
    - 不动 _MOC-INDEX.md 自身（sentinel 永不自注册）
    """
    if not is_hook_enabled():
        return False
    if os.environ.get("KB_MOC_V41_ENABLED", "1") == "0":
        return False

    stem = new_moc_path.stem
    if not stem.startswith("_MOC-"):
        return False
    if new_moc_path.name == "_MOC-INDEX.md":
        return False  # sentinel 自己不注册

    moc_index = kb_dir / "_MOC-INDEX.md"
    if not moc_index.exists():
        return False
    try:
        rel_no_ext = str(new_moc_path.relative_to(kb_dir))
        if rel_no_ext.endswith(".md"):
            rel_no_ext = rel_no_ext[:-3]
    except ValueError as e:
        logger.warning(f"moc_updater register_moc_to_index relative_to failed: {e}")
        return False

    new_line = f"- [[{rel_no_ext}|{rel_no_ext}.md]]"
    return _append_line_to_index_section(
        moc_index,
        section="## 所有分类 MOC",
        new_line=new_line,
        target_path_no_ext=rel_no_ext,
    )


def auto_moc(kb_dir: Path, abs_or_rel_path, frontmatter: Optional[dict] = None) -> None:
    """Hook 入口 — 给一个新写入的文件自动 append MOC + 处理 stem 冲突。

    B/C/D 三层 hook (cmd_ingest / compiler / pattern_extractor) 都调此函数。
    **总是 fail-soft，绝不抛异常破坏主 pipeline**。
    """
    if not is_hook_enabled():
        return
    try:
        p = Path(abs_or_rel_path)
        if p.is_absolute():
            try:
                rel_path = str(p.relative_to(kb_dir))
            except ValueError as e:
                logger.warning(f"moc_updater auto_moc path not in KB: {abs_or_rel_path}: {e}")
                return  # 不在 KB 下
        else:
            rel_path = str(p)
        append_to_moc(kb_dir, rel_path, frontmatter)
        update_moc_index_on_conflict(kb_dir, rel_path)
    except Exception as e:
        logger.warning(f"moc_updater auto_moc error for {abs_or_rel_path}: {e}")
        print(f"[KB-MOC-WARN] auto_moc error for {abs_or_rel_path}: {e}")
