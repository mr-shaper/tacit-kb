# Doc Sync — Compound 三铁律自查清单

> 每次 doc-sync 执行前用此清单快速自验，防止 one-shot 产出沉没。
> 由 SKILL.md Step 5 在 KB 喂料阶段引用。

---

## 三铁律定义

| # | 铁律 | 口诀 |
|---|------|------|
| 1 | 摄取即结构化 | 原子性 15-20 知识点，拒绝大块 dump |
| 2 | Compound > one-shot | 每次产出都是长期资产，不是用完即弃 |
| 3 | 知识库是内容生产上游 | 先入库再发布，结构先于形式 |

---

## 执行前自查（doc-sync 触发时逐项检查）

### 铁律 1 — 摄取即结构化

- [ ] 本次 session 的核心产出（决策/洞察/方法论）是否已拆分为 ≤20 个原子知识点？
- [ ] raw 文件是否包含完整 frontmatter（title / confidence / last_ingested / sources / stale）？
- [ ] wiki/concepts/ 下每个概念页面是否为单一原子（≤500字，单一主题）？
- [ ] 若有矛盾内容，是否加了 `⚠️ 矛盾注记` 而非直接覆盖？

### 铁律 2 — Compound > one-shot

- [ ] 本次产出是否会被后续 session 引用（而非只用一次）？
- [ ] wiki/log.md 是否追加了本次 ingest 记录（`ingest | {date} | {hash} | {type}`）？
- [ ] wiki/index.md（MOC）是否更新了对应条目？
- [ ] 若是工作日志/决策，是否已触发路由到记忆库（决策日志.md / 教训复盘.md）？

### 铁律 3 — 知识库是内容生产上游

- [ ] 若本次产出将发布（小红书/推文/文章），是否先入库再安排发布？
- [ ] output_hint 是否正确读取并打印？（`[OUTPUT-HINT] content` 场景不漏触发）
- [ ] 调研报告类内容是否归档到 06-调研报告/ 并同步飞书 Wiki？

---

## 反场景守卫（以下情况静默跳过）

| 场景 | 正确行为 |
|------|---------|
| `change_type = bug_fix` | 不触发任何输出 skill 提示，不打印 `[OUTPUT-HINT]` |
| `change_type = qa_archive` | output_hint = none，静默归档，不路由到 drawio/ljg/content |
| 纯代码 session，无结构化产出 | 检测到 change_type=bug_fix → 仅 SELFCHANGELOG，退出 |

---

## KB 喂料完成标志

全部满足时视为本次 doc-sync KB 喂料阶段完成：

```
✅ raw/ 文件已写入（含 frontmatter）
✅ wiki/log.md 已追加 ingest 记录
✅ wiki/index.md 已更新
✅ kb-ingest-compile.sh 调用成功（含 compile 阶段）
✅ kb-audit.sh 无 patterns 漏写告警（或已打印 [KB-HINT] 供 CTO 手动 extract）
```
