from pathlib import Path
import json
import fcntl
import re
import hashlib
import datetime
import math
import socket
import sys
from collections import defaultdict, Counter
from core import VERSION

try:
    import yaml
    _YAML_AVAILABLE = True
except ImportError:
    _YAML_AVAILABLE = False
    print("WARN: PyYAML not available — falling back to inline frontmatter parser (list fields with commas may be split incorrectly)", file=sys.stderr)

ICLOUD_BASE = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
# P0-1 hostname-aware KB_DIR: mini 真 hostname=$HOSTNAME_SECONDARY (含大写 Mac)
# 双写 detect 防 case 错位: "<HOSTNAME>" 精确 OR .lower() "<HOSTNAME>" 兜底
_hostname = socket.gethostname()
if "<HOSTNAME>" in _hostname or "<HOSTNAME>" in _hostname.lower():
    KB_DIR = ICLOUD_BASE / "knowledge-base-secondary"
else:
    KB_DIR = ICLOUD_BASE / "knowledge-base"
SKILL_DIR = Path(__file__).parent.parent.parent  # shelf/tacit-kb/
TEMPLATES_DIR = SKILL_DIR / "templates"
REFERENCES_DIR = SKILL_DIR / "references"
# Finding-4 fix: DOMAINS 仅作 fallback（config.json 为 SSOT）。
# 真实合法域以 load_config(kb).get("domains", DOMAINS) 为准。
# 此列表在 config.json 不可用时兜底，不独立维护，不做白名单判断。
DOMAINS = ["short-drama", "quant", "ai-systems", "content", "general", "skills", "your-domain"]  # configure: add your domain names
PATTERN_TYPES = ["decisions", "exemplars", "analogies", "evolution", "workflows", "procedures"]
PATTERN_TYPE_MAP = {"decision": "decisions", "exemplar": "exemplars", "analogy": "analogies", "evolution": "evolution", "workflow": "workflows", "procedure": "procedures"}

# skill-registry v2: skills 域子分类列表（13 类）
VALID_SUBCATEGORIES = [
    "perspectives", "meta", "office", "image", "video", "writing",
    "design", "drama", "feishu", "web", "ai-systems", "cainiao", "finance"
]


def now_iso() -> str:
    return datetime.date.today().isoformat()


def load_config(kb_dir=KB_DIR) -> dict:
    config_path = Path(kb_dir) / "config.json"
    if not config_path.exists():
        return {
            "version": "1.0.0",
            "domains": DOMAINS,
            "created": now_iso(),
            "compiled_hashes": {},
        }
    # B1: 读时加共享锁，防读到半写状态
    with open(config_path, encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_SH)
        try:
            return json.load(f)
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def save_config(config, kb_dir=KB_DIR):
    config_path = Path(kb_dir) / "config.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    # B1: 写时加独占锁，防 torn write（多进程 compile 并发时必需）
    with open(config_path, "w", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            json.dump(config, f, ensure_ascii=False, indent=2)
            f.flush()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def read_frontmatter(path: Path) -> tuple:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ({}, text)
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return ({}, text)

    fm_block = "\n".join(lines[1:end_idx])
    body_lines = lines[end_idx + 1:]
    if body_lines and body_lines[0].strip() == "":
        body_lines = body_lines[1:]
    body = "\n".join(body_lines)

    if _YAML_AVAILABLE:
        try:
            meta = yaml.safe_load(fm_block) or {}
            if not isinstance(meta, dict):
                meta = {}
            # Normalize yaml output to match old inline parser behavior:
            # 1. None scalars (empty "key: " values) → "" to prevent downstream TypeError
            # 2. list items: coerce non-str scalars (e.g. float 3.25, int) to str
            #    so callers can safely do str.join(tags) without TypeError.
            #    dict items in lists (e.g. source_urls) are left as-is.
            def _norm_val(v):
                if v is None:
                    return ""
                if isinstance(v, list):
                    return [str(item) if not isinstance(item, (dict, list)) else item for item in v]
                return v
            meta = {k: _norm_val(v) for k, v in meta.items()}
            return (meta, body)
        except yaml.YAMLError as exc:
            print(f"WARN: yaml.safe_load failed on {path}: {exc} — falling back to inline parser", file=sys.stderr)

    # Fallback inline parser (original logic, preserved for yaml-unavailable / parse-error cases)
    meta = {}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if val.lower() == "true":
            meta[key] = True
        elif val.lower() == "false":
            meta[key] = False
        elif "," in val:
            meta[key] = [v.strip() for v in val.split(",")]
        else:
            meta[key] = val
    return (meta, body)


def write_frontmatter(path: Path, meta: dict, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    if _YAML_AVAILABLE:
        # default_flow_style=None: scalars/strings use block style ("key: value"),
        # lists use flow style ("key: [item1, 'item, with comma']").
        # This correctly handles list items that contain commas — no CSV split pollution.
        fm_str = yaml.dump(
            meta,
            allow_unicode=True,
            default_flow_style=None,
            sort_keys=False,
        ).rstrip()
        path.write_text(f"---\n{fm_str}\n---\n\n{content}", encoding="utf-8")
        return

    # Fallback inline serializer (original logic, preserved for yaml-unavailable cases)
    lines = ["---"]
    for key, val in meta.items():
        if isinstance(val, bool):
            lines.append(key + ": " + ("true" if val else "false"))
        elif isinstance(val, list):
            lines.append(key + ": " + ", ".join(str(v) for v in val))
        else:
            lines.append(key + ": " + str(val))
    lines.append("---")
    lines.append("")
    lines.append(content)
    path.write_text("\n".join(lines), encoding="utf-8")


def slugify(title: str) -> str:
    cjk_pattern = re.compile(r"[一-鿿㐀-䶿]")
    has_cjk = bool(cjk_pattern.search(title))
    if not has_cjk:
        return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    ascii_part = re.sub(r"[\x80-\U0010ffff]", " ", title)
    ascii_slug = re.sub(r"[^a-z0-9]+", "-", ascii_part.lower()).strip("-")
    cjk_hash = hashlib.md5(title.encode("utf-8")).hexdigest()[:8]
    if ascii_slug:
        return ascii_slug + "-" + cjk_hash
    else:
        return cjk_hash


def list_entries(directory: Path, type_filter: str = None) -> list:
    directory = Path(directory)
    if not directory.exists():
        return []
    entries = []
    for p in directory.glob("*.md"):
        if p.name in ("_index.md", "_details.md"):
            continue
        meta, body = read_frontmatter(p)
        if type_filter is not None and meta.get("type") != type_filter:
            continue
        entries.append({"path": p, "meta": meta, "body": body})
    # Finding-11 修 (2026-05-06 v9.3): yaml.safe_load 把 `created: 2026-05-06`
    # 解析为 datetime.date 对象 (W-G1 yaml regression), 跟 str default '' mixed sort 报 TypeError.
    # 修法: sort key 强转 str(), 兼容 date object + str + None 三态.
    entries.sort(key=lambda x: str(x["meta"].get("created", "")), reverse=True)
    return entries


def content_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


class BM25:
    def __init__(self, corpus, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.N = len(corpus)
        if self.N == 0:
            self.avgdl = 0
            self.df = {}
            self.tf = []
            return
        self.avgdl = sum(len(d) for d in corpus) / self.N
        self.df = defaultdict(int)
        self.tf = []
        for doc in corpus:
            tf = Counter(doc)
            self.tf.append(tf)
            for term in tf:
                self.df[term] += 1

    def score(self, query_terms, doc_idx):
        if self.N == 0:
            return 0.0
        doc = self.tf[doc_idx]
        dl = sum(doc.values())
        s = 0.0
        for t in query_terms:
            if t not in doc:
                continue
            idf = math.log((self.N - self.df[t] + 0.5) / (self.df[t] + 0.5) + 1)
            tf_norm = (doc[t] * (self.k1 + 1)) / (doc[t] + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            s += idf * tf_norm
        return s

    def rank(self, query_terms, top_n=5):
        scores = [(i, self.score(query_terms, i)) for i in range(self.N)]
        scores.sort(key=lambda x: x[1], reverse=True)
        return [(i, s) for i, s in scores[:top_n] if s > 0]
