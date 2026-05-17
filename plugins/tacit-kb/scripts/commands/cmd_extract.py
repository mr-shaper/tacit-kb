"""kb extract — 提取默会知识模式"""

import json
import sys
from pathlib import Path

# 需要从上层 import
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.pattern_extractor import prepare_extraction, write_pattern


def cmd_extract(args):
    """提取或写入 pattern"""
    kb = args.kb_dir

    if args.write:
        # 写入模式
        if not args.type:
            print("❌ --write 需要指定 --type")
            return
        if not args.data:
            print("❌ --write 需要指定 --data (JSON)")
            return

        try:
            data = json.loads(args.data)
        except json.JSONDecodeError as e:
            print(f"❌ JSON 解析失败: {e}")
            return

        # v4.2 质量闸门：拒绝空壳写入（根因修复 — body 空 / title 缺 / title=untitled）
        title = (data.get("title") or "").strip()
        body = (data.get("body") or "").strip()
        if not title:
            print("❌ 拒绝写入：title 为空。空壳会污染 KB 查询结果。")
            return
        if title.lower() == "untitled":
            print("❌ 拒绝写入：title='untitled' 是占位符，必须提供实质性标题。")
            return
        if len(body) < 30:
            print(f"❌ 拒绝写入：body 长度 {len(body)} < 30 字符。只有 frontmatter 没 body 的文件就是空壳。")
            print(f"   当前 title: {title!r}")
            print(f"   当前 body:  {body!r}")
            return

        result_path = write_pattern(args.type, data, kb)
        print(f"✅ Pattern 已写入: {result_path.name}")
        print(f"   类型: {args.type}")
        print(f"   标题: {data.get('title', '?')}") 
        return

    # 准备模式：输出提取 prompt
    if not args.type:
        print("❌ 请指定 --type (decision|exemplar|analogy|evolution)")
        return

    prompt = prepare_extraction(
        args.type,
        args.domain,
        kb,
        context=args.context
    )
    print(prompt)
