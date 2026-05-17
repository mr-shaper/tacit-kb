"""kb moc-sync — 全库扫孤岛 + 自动补 MOC + 处理 stem 冲突 (v4)

用法：
  kb moc-sync           扫 + 补 + 报告
  kb moc-sync --dry-run 只报告不改
  kb moc-sync --force   语义 alias（默认行为）

全局锁：`/tmp/kb-moc-sync.lock`（fcntl.LOCK_EX）
  - 2 进程并发调用时第二个阻塞直到第一个完成
  - 避免 _MOC-*.md 并发 torn write
"""

import os
import re
import sys
import fcntl
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import KB_DIR, read_frontmatter
from core.moc_updater import auto_moc, is_hook_enabled, register_moc_to_index


LOCK_FILE = "/tmp/kb-moc-sync.lock"
_WIKILINK_RE = re.compile(r"\[\[([^\]\|#]+?)(?:[\|#][^\]]*)?\]\]")


def _scan_orphans(kb: Path) -> list:
    """Path-based 孤岛扫描（与 HOW-IT-WORKS.md v3 约定一致）。"""
    all_md = [
        p for p in kb.rglob("*.md")
        if ".obsidian" not in str(p) and ".context" not in str(p)
    ]
    stem_map = defaultdict(list)
    for p in all_md:
        stem_map[p.stem].append(p)

    incoming = defaultdict(int)
    outgoing = {}
    for md in all_md:
        try:
            body = md.read_text(encoding="utf-8")
        except Exception:
            continue
        targets = _WIKILINK_RE.findall(body)
        outgoing[md] = len(targets)
        for t in targets:
            t = t.strip()
            if t.endswith(".md"):
                t = t[:-3]
            if "/" in t:
                # path form — 精确匹配
                for p in all_md:
                    rel = str(p.relative_to(kb))
                    if rel.endswith(".md"):
                        rel = rel[:-3]
                    if rel.endswith(t) or rel == t:
                        incoming[p] += 1
                        break
            else:
                cands = stem_map.get(t, [])
                if len(cands) == 1:
                    incoming[cands[0]] += 1
                elif len(cands) > 1:
                    shortest = min(cands, key=lambda x: len(str(x.relative_to(kb))))
                    incoming[shortest] += 1

    # v4.1 feature flag: KB_MOC_V41_ENABLED=0 退化到 v4 行为（skip 所有 _MOC*）
    v41_enabled = os.environ.get("KB_MOC_V41_ENABLED", "1") != "0"

    orphans = []
    for md in all_md:
        if outgoing.get(md, 0) == 0 and incoming.get(md, 0) == 0:
            # v4.1: _MOC-INDEX.md 是根 sentinel，永远允许孤（它是唯一的根索引，不应该被别的文件反向引用）
            if md.name == "_MOC-INDEX.md":
                continue
            # v4 行为：flag 关时，skip 所有 _MOC*
            if not v41_enabled and md.name.startswith("_MOC"):
                continue
            # v4.1 空 body MOC 特判：_MOC-* 只要 incoming > 0 就不算孤（但 body 可为空）
            # 注：此分支在 if 外层已过滤 incoming == 0，所以这里只在 flag 开启时"额外宽松"无意义；
            # 真正的价值在 flag 开时把之前 skip 的 _MOC-* 重新纳入孤岛检测
            orphans.append(md)
    return orphans


def cmd_moc_sync(args):
    """命令入口：获取全局锁后执行 moc-sync。"""
    kb: Path = args.kb_dir
    dry_run = getattr(args, "dry_run", False)

    if not is_hook_enabled() and not dry_run:
        print("⚠️  KB_MOC_HOOK_ENABLED=0 — 已禁用；kb moc-sync 仅扫描，不写入")
        dry_run = True

    with open(LOCK_FILE, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX)
        except Exception as e:
            print(f"❌ 获取全局锁失败: {e}")
            return
        try:
            _do_moc_sync(kb, dry_run)
        finally:
            try:
                fcntl.flock(lf, fcntl.LOCK_UN)
            except Exception:
                pass


def _do_moc_sync(kb: Path, dry_run: bool):
    orphans = _scan_orphans(kb)
    print(f"📊 全库孤岛: {len(orphans)}")

    if not orphans:
        print("✅ 无孤岛，无需同步")
        return

    mode = "[dry-run]" if dry_run else "[write]"
    fixed = 0
    skipped = 0
    for p in orphans:
        rel = str(p.relative_to(kb))
        try:
            meta, _ = read_frontmatter(p)
        except Exception:
            meta = {}

        if dry_run:
            print(f"  {mode} 会补 MOC: {rel}")
            continue

        try:
            # v4.1 A3: _MOC-* 文件走 register_moc_to_index（自注册到 _MOC-INDEX），
            # 而非 auto_moc（避免把 MOC 追加到"上级 MOC"的死循环 — 没有上级 MOC）。
            # 幂等保证：_append_line_to_index_section normalize 比对，重复 sync 安全。
            if p.name.startswith("_MOC-") and p.name != "_MOC-INDEX.md":
                registered = register_moc_to_index(kb, p)
                if registered:
                    fixed += 1
                    print(f"  ✅ {rel} (registered to _MOC-INDEX)")
                else:
                    # 已注册或 flag 禁 → 视为 skip 但不算错
                    skipped += 1
                    print(f"  ⏭️  {rel} (already in _MOC-INDEX or flag disabled)")
            else:
                # 普通内容文件走原有 auto_moc
                auto_moc(kb, p, meta)
                fixed += 1
                print(f"  ✅ {rel}")
        except Exception as e:
            skipped += 1
            print(f"  ⚠️  跳过 {rel}: {e}")

    print(f"\n{mode} 📊 孤岛 {len(orphans)} / 已补 {fixed} / 跳过 {skipped}")

    # 写入后再扫一次看剩余
    if not dry_run:
        remaining = _scan_orphans(kb)
        print(f"📊 写入后剩余孤岛: {len(remaining)}")
        if remaining:
            for p in remaining[:5]:
                print(f"  残留: {p.relative_to(kb)}")
            if len(remaining) > 5:
                print(f"  ... +{len(remaining) - 5} more")
