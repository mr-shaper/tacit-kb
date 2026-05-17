# Doc Sync — Ingest Guide (v3)

> 摄取类操作（qa_archive / raw 入库）的执行流程细节。
> 由 SKILL.md Step 5 在 change_type=qa_archive 或 ingest 触发词时引用。

---

## §1 触发词识别

以下任意词触发 ingest 路由（不区分大小写）：

| 触发词 | 语义 |
|--------|------|
| 摄取 | 将材料摄取到知识库 |
| ingest | 英文同义 |
| 加入知识库 | 明确入库意图 |
| 存档 | 当前对话/材料存档 |
| Q&A 归档 | 问答内容专项归档 |
| 把对话加入知识库 | Q&A 场景完整触发词 |

触发后 → 推断 `change_type = qa_archive` → 查 [[routes.md]] `qa_archive` 行执行。

---

## §2 哈希算法

文件名哈希：`SHA256(前 4KB + size) → 16 位 hex`

```bash
# Wave6 M2 修 (RF1 M5): 删伪代码示例, 直接引用脚本
# 算法 (Wave6 B2 升级): SHA256(前 4096 字节 + size字符串 + 末尾 32 字节) → 取前 16 hex
# 末尾 32 字节是 Wave6 B2 修 Foxtrot v7 假设破 A 实证的"前缀+size 同碰撞"防御

bash ~/.claude/skills/shelf/doc-sync/scripts/sha256-inc-hash.sh <file>            # stdout: 16 hex
bash ~/.claude/skills/shelf/doc-sync/scripts/sha256-inc-hash.sh --check <file>    # new|changed|unchanged
bash ~/.claude/skills/shelf/doc-sync/scripts/sha256-inc-hash.sh --update <file>   # 更新 index
```

**Python 参考实现** (Wave7 修 P8-QA 误判 #3 — size 必为 str.encode() 而非 int.to_bytes()):

```python
import hashlib
def content_hash_inc(filepath):
    data = open(filepath, 'rb').read()
    first4k = data[:4096]
    size = str(len(data)).encode()  # 注意: str().encode(), 不是 int.to_bytes()
    last32 = data[-32:]
    combined = first4k + size + last32
    return hashlib.sha256(combined).hexdigest()[:16]
```

**实证幂等** (跑同一文件 2 次, hash 必相等; 改 1 byte 后 hash 必不同; 前4KB+size 同但末尾不同的两文件 hash 必不同 — Foxtrot v7 假设破 A 防御已实证 PASS).

**语义隔离**: doc-sync hash = 摄取侧 scan 权威（new/changed/done 三分类）；tacit-kb `compiled_hashes` = 编译侧权威；两套各管各，不互相覆盖。

---

## §3 raw/ frontmatter 规范

所有摄取文件必须包含以下 frontmatter 字段：

```yaml
---
title: "对话摘要或材料标题"
confidence: 0.8          # 浮点 0-1，默认 0.8
last_ingested: "2026-04-23"
sources:
  - "session/{date}"     # Q&A 来源标注
stale: false             # 默认 false，30d 后 session-start-scan 置 true
domain: "general"        # 对应 tacit-kb domain 分区
tags: ["docsyn-auto", "qa_archive"]
compiled: false
---
```

---

## §4 Q&A 归档执行流程

1. **整理对话** → 提取核心问答，去除闲聊，保留决策/洞察/踩坑
2. **生成文件名** → 调 `sha256-inc-hash.sh` 计算 16 位 hex → `raw/notes/{hash}.md`
3. **写 raw 文件** → 含完整 frontmatter + 整理后的对话内容（中文为主）
4. **更新 wiki/concepts/** → 找对应概念页面追加来源引用（`[[raw/notes/{hash}|来源]]`）；不存在对应概念则新建
5. **追加 wiki/log.md** → `ingest | {ISO-date} | {hash} | qa_archive | {title-summary}`
6. **调 kb-ingest-compile.sh** → 完成 compile 阶段，更新 wiki/index.md

---

## §5 wikilink 规范（Obsidian 兼容）

- 所有 wiki 内部链接使用 `[[Note]]` 格式，**禁用** `[text](relative-path)` 内链
- 同名页面用 `[[path/stem|stem]]` 消歧义
- 外部 URL 可用标准 `[text](https://...)` 格式

---

## §6 矛盾处理规则

- 新摄取内容与已有 wiki 页面矛盾 → **不覆盖**，追加 `⚠️ 矛盾注记`，降低 confidence 至 0.5
- 重复 hash 碰撞 → 追加 `-v2` 后缀（同前缀 4KB 不同后段时）
- ingest 失败 → 保留 raw/ 原文，log.md 写入错误行，下次断点续跑

---

## §7 非摄取场景禁止触发

以下 change_type 不进入 ingest 流程：
- `bug_fix` → 只写 SELFCHANGELOG
- `arch_upgrade` / `new_skill` → 走标准 KB 喂料（kb-ingest-compile.sh），非 qa_archive 流
