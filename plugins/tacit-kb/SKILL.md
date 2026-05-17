---
name: tacit-kb
description: 'Use when <user> asks about knowledge base, KB, tacit knowledge, "记住这个",
  "提取模式", "编译知识", "知识库状态", or wants to capture judgment patterns, taste exemplars,
  or cognitive evolution from a conversation.

  '
---

# tacit-kb v1.2 — Polanyi 默会知识库

> "We know more than we can tell." 不只存文档，捕获判断模式和认知轨迹。

## 三层架构

- **Layer 1 (显性)**: raw/ → wiki/ — LLM 编译，提取焦点/附属意识
- **Layer 2 (模式)**: patterns/ — 决策承诺、品味范例、跨域类比、认知演变
- **Layer 3 (内居)**: .context/ → wakeup — 让 Claude 从 <user> 的认知模式出发思考

## CLI

```
KB="python3 ~/.claude/plugins/tacit-kb/scripts/kb.py"
```

| 命令 | 用途 |
|------|------|
| `$KB init` | 初始化知识库目录 |
| `$KB ingest <file> --domain D --title "标题"` | 导入原始资料 |
| `$KB compile --prepare <raw-file>` | 输出编译 prompt |
| `$KB compile --write --domain D --summary '{...}' --concepts '[...]' --source <slug>` | 写入编译结果 |
| `$KB compile --all` | 列出未编译文件 |
| `$KB query "关键词" [--domain D]` | BM25 检索 (输出 top-5 匹配) |
| `$KB extract --type decision\|exemplar\|analogy\|evolution --domain D` | 输出提取模板 |
| `$KB extract --write --type T --data '{...}'` | 写入 pattern |
| `$KB lint [--fix]` | 10 项健康检查 |
| `$KB status` | 域统计 + 编译覆盖率 |
| `$KB wakeup [--tokens N] [--rebuild]` | 生成认知内居注入 (72h cache, SessionStart auto-run) |
| `$KB reindex` | 重建所有索引 |

## doc-sync 主入口律 (强制, 跨 session 永久)

**任何 KB ingest 唯一入口**:
```bash
bash ~/.claude/skills/shelf/doc-sync/scripts/kb-ingest-compile.sh <path> <domain> [--hint <decision|exemplar|analogy|evolution>]
```

**禁止**:
- ❌ 裸 `kb.py ingest <path>` — 跳过 compound-selfcheck 三铁律 + 跳过 frontmatter 注入 + 跳过 compile-hint = Compound 失效
- ❌ 裸 `kb.py extract --write` 不走 doc-sync routing 层 (无 fingerprint / 无 routes.md 路由 / 无 audit)

详见: `~/.claude/workflows/kb-ingestion-sop.md`

## Compound 三铁律真触发判定法 (anti-pattern)

- ❌ AI 嘴里说 "Compound 机会 / 我帮你 extract / 沉淀模板" = **0 价值表演**
- ✅ 真触发证据 (三选一):
  1. `.harness/hook-trace.log` 含 `[COMPOUND-CHECK]` entry
  2. `patterns/decisions/` 有新文件 (ls -lt 验)
  3. `kb.py query` 命中新摄入内容

见 AI 念 Compound 词不查证 → 追问 "调了 kb.py 没? trace 在哪? patterns 新文件呢?"

## Wakeup 协议

`$KB wakeup` → stdout → CTO 读取后带着这个认知模型思考。
不是"关于 <user> 的信息"，而是让 Claude **内居**于 <user> 的判断模式。
SessionStart 自动跑 (72h cache, 检最近 7 天 patterns 更新).

## 编译率健康检查

**阈值**: 编译率 ≥80% 正常; <80% = CRITICAL alert.
**当前状态**: 76% CRITICAL (s48 揭).
**检查命令**: `$KB compile --all` 列出未编译文件数; `$KB status` 看域统计 + coverage.

## 编译工作流 (CTO 编排)

<user> 说"编译这篇"时：
1. `$KB compile --prepare <raw-file>` → 读 prompt
2. CTO 读 prompt → 推理生成 SUMMARY_JSON + CONCEPTS_JSON
3. `$KB compile --write --domain D --summary '...' --concepts '...' --source <slug>`
4. 自动 reindex + 更新 coverage

## 提取工作流 (CTO 主动)

CTO 在以下时机**主动建议**提取 pattern：
- <user> 做了一个判断/决策 → `extract --type decision`
- <user> 表达了品味偏好（好/坏） → `extract --type exemplar`
- <user> 用了跨域类比 → `extract --type analogy`
- <user> 改变了认知 → `extract --type evolution`

流程: extract → CTO 填充模板 → extract --write

## 元规则 R12–R14 (s48 ship, 跨 plugin 通用)

- **R12 hook PCT gate 三条**: (1) 真活体测真值 (hook-trace.log grep 实数); (2) threshold 留 buffer (≥20% 余量, 勿卡死线); (3) fresh terminal verify (非 session 内缓存数)
- **R13 SOP 期望值 vs sync mechanism 对齐**: 声明 "N hooks firing" 前必对比 SOP 预期值与实测值, 差异 >10% = 调查再断言, 防假 FAIL
- **R14 hook gate FIRE/SKIP 对称写 trace**: PreToolUse/Stop hook 必同时写 `[FIRE]` 和 `[SKIP]` 两路径到 trace, 防 grep 0-hit 误判为"hook 未触发"

详见: `~/.claude/workflows/kb-ingestion-sop.md` + `HARNESS_BIBLE.md` §R 元规则节

## OSS cross-apply 模式 (alpha.4/5/6 family)

runtime sprint fix → cross-apply → dev repo OSS ship → community 同步受益:
- **alpha.4** (s47): Context-aware handoff (75/75 test pass)
- **alpha.5** (s48): PCT gate threshold 70→50 (1 LOC fix + 75/75)
- **alpha.6** (s48): TD-3 FIRE trace symmetric (R14 第 3 条落地)

OSS cross-apply 模式铁律: runtime 先真活体, 通过后 cross-apply 到 dev repo, 不反向.

详见: [references/compilation-prompts.md](references/compilation-prompts.md)
