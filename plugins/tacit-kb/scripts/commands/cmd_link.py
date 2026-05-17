"""kb link — 自动注入 Obsidian [[wikilinks]] 交叉引用

双层匹配策略:
  Layer 1: frontmatter links 字段（AI 语义判断，100% 置信）
  Layer 2: 文本匹配（标题精确 + 短形式，stopwords 防护）
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from commands.cmd_helpers import (
    KB_DIR, DOMAINS, PATTERN_TYPES,
    read_frontmatter, write_frontmatter, load_config, slugify
)

# 英文泛用词黑名单 — 避免噪音链接（P10 + Feynman 建议）
_EN_STOPWORDS = {
    "agent", "model", "system", "state", "level", "design", "pattern",
    "workflow", "loop", "code", "plan", "raw", "wiki", "skill", "tools",
    "data", "output", "input", "type", "query", "index", "source",
}

# Layer 2 黑名单：中文常见动词/虚词/占位符（POC v3 新增，防贪心短语误注入）
# Layer 1 白名单（_resolve_links_field）防幽灵 slug；Layer 2 黑名单防正文贪心匹配误伤
# 两者各自防御独立攻击面，维护时勿删其一
LAYER2_BLOCKLIST = {
    # 原 9 词
    "换", "直接", "其他", "无对应", "各专属",
    "专业工具", "若有", "无", "需用户自行访问",
    # 2026-05-06 R14 hotfix — <user> catch 1021 处错位 wikilink, 扩 ~80 通用中文短词
    # 通用动词
    "测试", "设计", "修法", "行为", "方法", "分析", "思考", "操作", "检查", "执行",
    "处理", "管理", "控制", "维护", "支持", "实现", "激活", "触发", "使用",
    # 通用名词
    "概念", "问题", "工具", "状态", "流程", "逻辑", "底层", "系统", "方案", "场景",
    "内容", "结构", "信息", "数据", "配置", "部署", "监控", "报告", "文档", "文件",
    "目录", "路径", "名称", "标识", "类型", "输入", "输出", "参数", "结果", "证据",
    "来源", "时间", "日期", "版本", "环境", "框架", "机制", "协议", "接口", "服务",
    "模块", "组件", "规则", "原则", "决策", "计划", "任务", "过程", "原因", "结论",
    "观点", "方向", "目标", "重点", "部分", "整体", "单元", "指标", "维度", "属性",
    "字段", "变量", "常量", "函数", "行业",
    # PUA/sprint 专用通用词 (本项目高频误匹)
    "真活体", "严判",
    # 2026-05-03 Phase3.B — 补全通用动词/技术词/项目词 (~39词，双重防御加固)
    # 通用动词/过程词
    "自动", "自动化", "验证", "强制", "缺失", "循环", "扩展", "驱动",
    "编排", "分类", "探测", "统一", "重启", "迁移",
    # 通用技术名词
    "路由", "安全", "战略", "语义", "模式", "独立", "架构", "风险",
    "三层", "本地", "漏洞", "公式", "工作流", "生产力", "认证", "信号",
    "矩阵", "交付物", "对称", "时点",
    # 项目/sprint 通用短词 (≤3字，非 specific concept)
    "子树", "危险", "急修", "早期版", "双层",
    # Finding-5 单源化 (2026-05-03): 原 _LAYER1_REJECT 独有 6 词并入，_LAYER1_REJECT = LAYER2_BLOCKLIST
    "进行", "无关", "其他工具", "直接工程讨论", "换普通分析", "直接撰写无需此",
}


def _build_concept_index(kb_dir: Path, domains: list) -> dict:
    """构建 concept 名 → slug 映射表（含短形式匹配 + stopwords 过滤）"""
    index = {}  # {match_text_lower: (slug, display_title, match_text_original, domain)}
    cjk_re = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]+")
    en_re = re.compile(r"[A-Za-z][A-Za-z0-9\s\-']+[A-Za-z0-9]")

    for domain in domains:
        con_dir = kb_dir / "wiki" / domain / "concepts"
        if not con_dir.exists():
            continue
        for f in con_dir.glob("*.md"):
            meta, _ = read_frontmatter(f)
            title = meta.get("title", "")
            if not title or len(title) < 3:
                continue
            slug = f.stem

            # 完整标题（always indexed, match_text = title itself）
            index[title.lower()] = (slug, title, title, domain)

            # 英文部分: ≥8 字符 + 不在 stopwords 中
            en_parts = en_re.findall(title)
            for part in en_parts:
                part = part.strip()
                if len(part) >= 8 and part.lower() not in _EN_STOPWORDS:
                    index[part.lower()] = (slug, title, part, domain)

            # 中文部分: ≥4 字 (2026-05-06 R14 hotfix — 原 ≥2 致 1021 处错位匹配, 抬高门槛防贪心)
            cjk_parts = cjk_re.findall(title)
            for part in cjk_parts:
                if len(part) >= 4:
                    index[part] = (slug, title, part, domain)

    return index


def _is_plausible_slug(slug: str) -> bool:
    """C1 辅助：判断 slug 是否看起来像合法的 skill/concept slug（非 hash/乱码）。

    合法：[a-z0-9-]+，长度 ≥ 3，不是 8 位纯 hex（slugify 对中文的降级产物），含至少一个字母。
    这样 `naval-perspective`、`content-creator` 这类真实 skill 即使 concept 文件暂缺，
    也能进入 resolved（Obsidian 标红等待 concept 补齐，符合"空洞链接"的建设性用法）。
    """
    if len(slug) < 3:
        return False
    if not re.match(r"^[a-z0-9-]+$", slug):
        return False
    if re.match(r"^[0-9a-f]{8}$", slug):  # slugify 中文降级产物
        return False
    if not re.search(r"[a-z]", slug):  # 排除纯数字 slug
        return False
    return True


# Layer 1 拒绝清单：单一真源 — Finding-5 修 (2026-05-03)
# 原独有 6 词已并入 LAYER2_BLOCKLIST，此处直接引用，杜绝双源维护漂移
_LAYER1_REJECT = LAYER2_BLOCKLIST  # Finding-5 修: 单一真源


def _resolve_links_field(meta: dict, concept_index: dict) -> list:
    """Layer 1: 从 frontmatter links 字段解析语义链接 → [(slug, display_name)]

    C1 三层过滤（取代原版盲 slugify 注入）：
      1. 命中 concept_index → 强链接
      2. link_name 在 _LAYER1_REJECT 里 → skip（动词/虚词类幽灵）
      3. slugify 后 _is_plausible_slug → 保留（类别 C：合法但 concept 暂缺，等补齐）
      4. 否则 skip（hash/乱码类幽灵）

    防御：AI compile 把「换」当 concept 写入产生 `[[103512c6|换]]` 死链。
    """
    links = meta.get("links", [])
    if isinstance(links, str):
        links = [links]
    known_slugs = {slug for slug, _title, _match, _domain in concept_index.values()}
    resolved = []
    for link_name in links:
        name = link_name.strip() if isinstance(link_name, str) else ""
        if not name:
            continue
        # 1. 精确命中 concept_index（title/短形式）
        key = name.lower()
        if key in concept_index:
            slug, title, _match, _domain = concept_index[key]
            resolved.append((slug, link_name))
            continue
        # 2. 明确拒绝清单
        if name in _LAYER1_REJECT:
            print(f"[KB-WARN] Layer1 reject blocklist: '{link_name}'")
            continue
        # 3. slugify 后判
        slug = slugify(name)
        if slug in known_slugs:
            resolved.append((slug, link_name))
        elif _is_plausible_slug(slug):
            # 类别 C：合法 slug 格式但 concept 暂缺 → 保留等补齐
            resolved.append((slug, link_name))
        else:
            print(f"[KB-WARN] Layer1 skip non-plausible: '{link_name}' → '{slug}'")
    return resolved


def _inject_wikilinks(text: str, concept_index: dict, own_slug: str,
                       layer1_links: list = None) -> tuple:
    """在文本中注入 [[wikilinks]]，返回 (new_text, link_count)

    Layer 1: layer1_links（语义链接，100% 注入）
    Layer 2: concept_index 文本匹配（stopwords 过滤）
    """
    linked = set()
    count = 0
    lines = text.split("\n")
    new_lines = []

    # Layer 1: 语义链接（从 links 字段来，高置信度）
    l1_slugs = set()
    if layer1_links:
        for slug, display in layer1_links:
            l1_slugs.add(slug)

    for line in lines:
        if line.startswith("#") or not line.strip():
            new_lines.append(line)
            continue

        new_line = line

        # Layer 1: links 字段的精确注入
        for slug, display in (layer1_links or []):
            if slug == own_slug or slug in linked:
                continue
            if f"[[{slug}" in new_line:
                linked.add(slug)
                continue
            # 在文本中找到 display name → 替换为 wikilink
            pattern = re.compile(re.escape(display), re.IGNORECASE)
            match = pattern.search(new_line)
            if match:
                start = match.start()
                before = new_line[:start]
                if "[[" in before and "]]" not in before[before.rfind("[["):]:
                    continue
                replacement = f"[[{slug}|{match.group()}]]"
                new_line = new_line[:start] + replacement + new_line[match.end():]
                linked.add(slug)
                count += 1

        # Layer 2: 文本匹配（concept_index，stopwords 已过滤）
        for title_lower, (slug, title, match_text, domain) in concept_index.items():
            # C2: 黑名单 — 常见动词/虚词/占位符不触发贪心匹配
            if match_text.strip() in LAYER2_BLOCKLIST:
                continue
            # Finding-6 修 (2026-05-03): 统一用 slug 去重，防 L1 已注入被 L2 重复注入
            if slug == own_slug or slug in linked:
                continue
            if f"[[{slug}" in new_line:
                linked.add(slug)
                continue

            # 用 match_text（短形式原始大小写）做匹配，不是完整 title
            pattern = re.compile(re.escape(match_text), re.IGNORECASE)
            match = pattern.search(new_line)
            if match:
                start = match.start()
                before = new_line[:start]
                if "[[" in before and "]]" not in before[before.rfind("[["):]:
                    continue
                replacement = f"[[{slug}|{match.group()}]]"
                new_line = new_line[:start] + replacement + new_line[match.end():]
                linked.add(slug)
                count += 1

        new_lines.append(new_line)

    return "\n".join(new_lines), count


def cmd_link(args):
    """自动注入 Obsidian [[wikilinks]]"""
    kb = args.kb_dir
    config = load_config(kb)
    domains = [args.domain] if args.domain else config.get("domains", DOMAINS)
    dry_run = args.dry_run

    concept_index = _build_concept_index(kb, domains)
    print(f"📚 已索引 {len(concept_index)} 个匹配项（concepts × 短形式）")

    if not concept_index:
        print("📭 无 concepts，跳过")
        return

    total_files = 0
    total_links = 0

    # 扫描 wiki 文件
    for domain in domains:
        for subdir in ["summaries", "concepts"]:
            d = kb / "wiki" / domain / subdir
            if not d.exists():
                continue
            for f in d.glob("*.md"):
                if f.name.startswith("_"):
                    continue
                meta, body = read_frontmatter(f)
                own_slug = f.stem

                # Layer 1: links 字段
                l1_links = _resolve_links_field(meta, concept_index)

                new_body, link_count = _inject_wikilinks(
                    body, concept_index, own_slug, layer1_links=l1_links)

                if link_count > 0:
                    total_files += 1
                    total_links += link_count
                    if dry_run:
                        print(f"  [dry-run] {f.name}: +{link_count} links")
                    else:
                        _write_body_only(f, new_body)
                        print(f"  ✅ {f.name}: +{link_count} links")

    # 扫描 patterns
    for pt in PATTERN_TYPES:
        pt_dir = kb / "patterns" / pt
        if not pt_dir.exists():
            continue
        for f in pt_dir.glob("*.md"):
            if f.name.startswith("_"):
                continue
            meta, body = read_frontmatter(f)
            file_domain = meta.get("domain", meta.get("source_domain", ""))
            if args.domain and file_domain not in domains:
                continue
            own_slug = f.stem
            l1_links = _resolve_links_field(meta, concept_index)
            new_body, link_count = _inject_wikilinks(
                body, concept_index, own_slug, layer1_links=l1_links)
            if link_count > 0:
                total_files += 1
                total_links += link_count
                if dry_run:
                    print(f"  [dry-run] {pt}/{f.name}: +{link_count} links")
                else:
                    write_frontmatter(f, meta, new_body)
                    print(f"  ✅ {pt}/{f.name}: +{link_count} links")

    mode = "[dry-run] " if dry_run else ""
    print(f"\n{mode}📊 总计: {total_files} 文件, {total_links} 个 wikilinks 注入")


def _write_body_only(path: Path, new_body: str):
    """B2: 只替换 body，保留 frontmatter 字节不变。

    理由：原 `write_frontmatter(f, meta, new_body)` 会重序 frontmatter dict
    （Python dict 插入顺序），即使内容不变也可能导致行顺序变化。
    link 本应只注入 body wikilink，不应触动 frontmatter — 分离职责避免无意义的 diff。
    """
    raw = path.read_text(encoding="utf-8")
    # 找 frontmatter 结束位置（第二个 --- 行）
    m = re.match(r"^(---\n.*?\n---\n)", raw, re.DOTALL)
    if m:
        path.write_text(m.group(1) + "\n" + new_body, encoding="utf-8")
    else:
        # 降级：无 frontmatter 的文件，直接覆盖
        path.write_text(new_body, encoding="utf-8")
