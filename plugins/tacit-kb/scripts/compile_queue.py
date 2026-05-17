"""compile_queue.py — tacit-kb compile batch queue manager

维护 .queue/<slug>.prompt 文件队列，供 kb compile --queue-prepare-all / kb-batch-compile.sh 使用。
写操作全部走 R18 atomic write (mktemp + trap EXIT + size check + atomic mv).

用法:
  python3 compile_queue.py --list             列出队列中所有 prompt slug
  python3 compile_queue.py --pop              输出队头 prompt 文件内容并移出
  python3 compile_queue.py --pop --slug <s>  输出指定 slug 的 prompt 并移出
  python3 compile_queue.py --clear            清空整个队列
  python3 compile_queue.py --enqueue <file>   将已有 prompt 文件写入队列 (R18 atomic)
  python3 compile_queue.py --status           打印队列摘要 (count + domains)

设计原则:
  - Invariant #1 AI-in-the-loop: queue 只存 prompt, 不含 write / auto-commit 逻辑
  - R18 atomic write: 所有写操作 mktemp → validate → atomic mv
  - 无外部依赖 (纯 stdlib)
  - 幂等: enqueue 同一 slug 两次 → 覆盖 (不重复)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import tempfile
from pathlib import Path
from typing import Optional

# ────────────────────────────────────────────────────────
# 路径解析
# ────────────────────────────────────────────────────────
ICLOUD_BASE = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
_hostname = socket.gethostname()
if "<HOSTNAME>" in _hostname or "<hostname>" in _hostname.lower():
    _KB_DIR = ICLOUD_BASE / "knowledge-base-secondary"
else:
    _KB_DIR = ICLOUD_BASE / "knowledge-base"

# .queue 目录与 kb_dir 同级（在 kb_dir 内），便于 iCloud sync
# 允许外部通过 TACIT_KB_DIR 环境变量覆盖（测试用）
_KB_OVERRIDE = os.environ.get("TACIT_KB_DIR")
KB_DIR: Path = Path(_KB_OVERRIDE) if _KB_OVERRIDE else _KB_DIR
QUEUE_DIR: Path = KB_DIR / ".queue"


# ────────────────────────────────────────────────────────
# 工具函数
# ────────────────────────────────────────────────────────

def ensure_queue_dir(queue_dir: Path = QUEUE_DIR) -> None:
    """创建队列目录（幂等）"""
    queue_dir.mkdir(parents=True, exist_ok=True)


def slug_to_path(slug: str, queue_dir: Path = QUEUE_DIR) -> Path:
    """将 slug 映射到 .queue/<slug>.prompt 路径"""
    # 安全: 去掉任何路径分隔符
    safe = re.sub(r"[/\\]", "_", slug)
    return queue_dir / f"{safe}.prompt"


# ────────────────────────────────────────────────────────
# R18 atomic write  (6 子条全实现)
# ────────────────────────────────────────────────────────

def atomic_write(target: Path, content: str) -> None:
    """R18 compliant atomic write:
    ① mktemp (macOS-portable, TMPDIR-aware)
    ② trap 信号 cleanup — Python atexit/finally 模拟 trap EXIT INT TERM HUP
    ③ size > 0 check
    ④ content validate (utf-8 decodable)
    ⑤ POSIX atomic mv (os.replace = rename(2) 同文件系统)
    ⑥ 同源 caller 全 audit — 本模块所有写入均走此函数
    """
    # ① mktemp — 写入与 target 同文件系统，保证 rename(2) 原子
    target.parent.mkdir(parents=True, exist_ok=True)
    tmpdir = str(target.parent)  # 同文件系统，不用 /tmp
    tmp_fd, tmp_path_str = tempfile.mkstemp(dir=tmpdir, prefix=".queue-tmp-", suffix=".tmp")
    tmp_path = Path(tmp_path_str)

    try:
        # ② write content
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        tmp_fd = None  # 已关闭，清除引用

        # ③ size > 0 check
        if tmp_path.stat().st_size == 0:
            raise RuntimeError(f"[R18-GUARD] atomic_write: tmp file empty after write: {tmp_path}")

        # ④ validate: utf-8 decodable (防 partial write 损坏)
        _ = tmp_path.read_text(encoding="utf-8")

        # ⑤ POSIX atomic mv (rename(2), 同 FS 保证原子)
        os.replace(str(tmp_path), str(target))

    except Exception:
        # ② trap EXIT — cleanup 临时文件
        try:
            if tmp_fd is not None:
                os.close(tmp_fd)
        except OSError:
            pass
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ────────────────────────────────────────────────────────
# Queue 操作
# ────────────────────────────────────────────────────────

def list_queue(queue_dir: Path = QUEUE_DIR) -> list[str]:
    """返回队列中所有 slug (按文件名排序)"""
    if not queue_dir.exists():
        return []
    slugs = sorted(
        p.stem  # 去掉 .prompt 扩展名
        for p in queue_dir.glob("*.prompt")
        if p.is_file()
    )
    return slugs


def enqueue(slug: str, prompt_content: str, queue_dir: Path = QUEUE_DIR) -> Path:
    """将 prompt 写入 .queue/<slug>.prompt (R18 atomic, 幂等覆盖)

    Returns:
        写入的文件路径
    """
    ensure_queue_dir(queue_dir)
    target = slug_to_path(slug, queue_dir)
    atomic_write(target, prompt_content)
    return target


def pop_queue(slug: Optional[str] = None, queue_dir: Path = QUEUE_DIR) -> Optional[tuple[str, str]]:
    """弹出队头（或指定 slug）的 prompt。

    Returns:
        (slug, content) 或 None（队列为空）
    """
    slugs = list_queue(queue_dir)
    if not slugs:
        return None

    if slug is not None:
        if slug not in slugs:
            return None
        target_slug = slug
    else:
        target_slug = slugs[0]  # 队头

    path = slug_to_path(target_slug, queue_dir)
    content = path.read_text(encoding="utf-8")
    path.unlink()
    return target_slug, content


def clear_queue(queue_dir: Path = QUEUE_DIR) -> int:
    """清空整个队列。

    Returns:
        删除的文件数量
    """
    if not queue_dir.exists():
        return 0
    count = 0
    for p in queue_dir.glob("*.prompt"):
        if p.is_file():
            p.unlink()
            count += 1
    return count


def queue_status(queue_dir: Path = QUEUE_DIR) -> dict:
    """返回队列摘要 dict: {count, slugs, domains}"""
    slugs = list_queue(queue_dir)
    # 尝试从 slug 提取域名（格式: <domain>__<slug>）
    domains: dict[str, int] = {}
    for s in slugs:
        if "__" in s:
            domain = s.split("__")[0]
        else:
            domain = "unknown"
        domains[domain] = domains.get(domain, 0) + 1

    return {
        "count": len(slugs),
        "slugs": slugs,
        "domains": domains,
    }


# ────────────────────────────────────────────────────────
# CLI 入口
# ────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compile_queue",
        description="tacit-kb compile batch queue manager (R18 atomic, Invariant #1 守 AI-in-the-loop)",
    )
    parser.add_argument("--kb-dir", type=Path, default=None,
                        help="知识库根目录 (默认: iCloud/knowledge-base/)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="列出队列所有 slug")
    group.add_argument("--pop", action="store_true", help="弹出队头 prompt (输出到 stdout)")
    group.add_argument("--clear", action="store_true", help="清空队列")
    group.add_argument("--enqueue", metavar="FILE",
                       help="将已有 prompt 文件写入队列 (需配合 --slug)")
    group.add_argument("--status", action="store_true", help="打印队列摘要")
    parser.add_argument("--slug", help="配合 --pop (指定 slug) 或 --enqueue (指定 slug 名)")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    # 解析 queue_dir
    kb = args.kb_dir if args.kb_dir else KB_DIR
    queue_dir = kb / ".queue"

    if args.list:
        slugs = list_queue(queue_dir)
        if not slugs:
            print("(队列为空)")
        else:
            print(f"队列中 {len(slugs)} 个 prompt:")
            for s in slugs:
                print(f"  {s}")

    elif args.pop:
        result = pop_queue(slug=args.slug, queue_dir=queue_dir)
        if result is None:
            print("(队列为空或 slug 不存在)", file=sys.stderr)
            sys.exit(1)
        slug, content = result
        print(content, end="")  # 内容直接输出到 stdout，供管道使用

    elif args.clear:
        n = clear_queue(queue_dir)
        print(f"已清空 {n} 个 prompt")

    elif args.enqueue:
        src = Path(args.enqueue)
        if not src.exists():
            print(f"❌ 文件不存在: {src}", file=sys.stderr)
            sys.exit(1)
        slug = args.slug if args.slug else src.stem
        content = src.read_text(encoding="utf-8")
        path = enqueue(slug, content, queue_dir)
        print(f"✅ 已写入队列: {path.name}")

    elif args.status:
        st = queue_status(queue_dir)
        print(f"队列状态: {st['count']} 个 prompt")
        if st["domains"]:
            print("域分布:")
            for domain, cnt in sorted(st["domains"].items()):
                print(f"  {domain}: {cnt}")
        else:
            print("(队列为空)")


if __name__ == "__main__":
    main()
