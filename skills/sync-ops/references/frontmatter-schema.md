# sync-ops frontmatter-schema.md — 专属字段定义详解

> Version: v1.0 | 2026-05-05
> 所有 sync-ops SOP MD 必须包含完整 frontmatter (缺字段 = self-check WARN)

## 完整 Schema

```yaml
---
type: sync-ops-sop
domain: ai-systems
sub_domain: sync-ops
author_peer: mbp
target_peer: [mini]
direction: mbp-to-mini
target_runtime: [claude]
status: pending
auto_execute: false
prerequisite: ""
acked_by: []
created: 2026-05-05
---
```

---

## 字段逐一说明

### `type` (必填)

```yaml
type: sync-ops-sop
```

- **固定值**: `sync-ops-sop`
- **用途**: kb.py query 过滤 sync-ops 类型 MD, 区别于其他 SOP 类型
- **禁止**: 不写 / 写 `sop` / 写 `sync`

---

### `domain` (必填)

```yaml
domain: ai-systems
```

- **固定值**: `ai-systems`
- **用途**: 对齐 KB domain 分类 (6 domain 之一)
- **禁止**: 不写 / 写其他 domain

---

### `sub_domain` (必填, NEW kb.py 支持)

```yaml
sub_domain: sync-ops
```

- **固定值**: `sync-ops`
- **用途**: kb.py `--sub-domain sync-ops` filter 依赖此字段. 无此字段 = query 时不命中
- **重要**: Task D kb.py cmd_query.py 加了 `--sub-domain` filter, 依赖此字段
- **禁止**: 不写 / 写其他子分区名

---

### `author_peer` (必填)

```yaml
author_peer: mbp    # 或 mini
```

- **含义**: 哪个 peer 写了这个 SOP
- **值域**: `mbp` | `mini`
- **命名**: 对齐 "双 host peer" 真意 (不用 author_machine / author_host 旧词)
- **自动**: sync-ops-feedback.sh 从 hostname 自动填写

---

### `target_peer` (必填)

```yaml
target_peer: [mini]         # 单机
target_peer: [mbp, mini]    # 双机  (等同 both)
target_peer: [both]         # 双机简写
```

- **含义**: 哪个 peer 应该执行/消费此 SOP
- **值域**: `[mbp]` | `[mini]` | `[both]` | `[mbp, mini]`
- **用途**: sync-ops-query-pending.sh 按本机 peer 过滤; sync-ops-execute.sh 防错机执行
- **示例**: B5 manifest 双机均要 → `[both]`; C7 mini-cron → `[mini]`

---

### `direction` (必填)

```yaml
direction: mbp-to-mini    # MBP 推送给 mini
direction: mini-to-mbp    # mini 推送给 MBP
direction: bidir          # 双向同步
```

- **含义**: sync 数据流方向
- **值域**: `mbp-to-mini` | `mini-to-mbp` | `bidir`
- **与 target_peer 的关系**:
  - `mbp-to-mini` → target_peer 通常是 `[mini]`
  - `mini-to-mbp` → target_peer 通常是 `[mbp]`
  - `bidir` → target_peer 通常是 `[both]`
- **禁止**: 不写 / 写 `MBP→mini` (非机器可解析)

---

### `target_runtime` (选填)

```yaml
target_runtime: [claude]
target_runtime: [claude, claude-roy]
```

- **含义**: 哪个 Claude runtime 应执行 (claude / claude-roy / both)
- **默认**: 省略时 = `[claude]`
- **背景**: L35 dual-runtime 配置分离律 (claude vs claude-roy)

---

### `status` (必填)

```yaml
status: pending       # 待执行
status: in_progress   # 执行中 (sync-ops-execute.sh 自动设)
status: done          # 已完成 (sync-ops-ack.sh 自动设)
```

- **状态机**: `pending` → `in_progress` → `done`
- **单向**: done 后不回退 (redo = 新建 SOP MD)
- **自动**: execute.sh 设 in_progress; ack.sh 设 done
- **禁止**: 写其他值 (self-check FAIL)

---

### `auto_execute` (必填)

```yaml
auto_execute: false    # 必须 <user> 说 "go" 才执行 (默认)
auto_execute: true     # 低风险操作, AI 可自行执行 (selfcheck / 只读)
```

- **含义**: 是否允许 AI 跳过 Step 4 confirm 直接执行
- **默认**: `false` (任何有副作用的 SOP 必须 false)
- **true 场景**: selfcheck-routine / 只读 query / status report
- **禁止**: 把有副作用的 SOP 设 true (违背锁死执行通道原则)

---

### `prerequisite` (选填)

```yaml
prerequisite: ""                          # 无前置
prerequisite: 5-step-mini-sync-sop        # 依赖的 SOP slug
```

- **含义**: 本 SOP 执行前必须先完成的前置 SOP
- **用途**: sync-ops-execute.sh 检查前置是否 done
- **格式**: SOP MD 文件名去掉 `.md` 后缀 (或自定义 slug)

---

### `acked_by` (必填, 初始为 [])

```yaml
acked_by: []              # 初始
acked_by: [mbp]           # MBP 已 ack
acked_by: [mini]          # mini 已 ack
acked_by: [mbp, mini]     # 双机均 ack
```

- **含义**: 哪些 peer 已 ack 此 SOP
- **自动**: sync-ops-ack.sh append
- **不重复**: ack.sh 检查已有 peer 不重复添加
- **完成条件**: target_peer 全部 ack = 双机闭环

---

### `created` (必填)

```yaml
created: 2026-05-05
```

- **格式**: `YYYY-MM-DD`
- **自动**: sync-ops-feedback.sh 自动写 `$(date '+%Y-%m-%d')`

---

## 最小有效 frontmatter (示例)

```yaml
---
type: sync-ops-sop
domain: ai-systems
sub_domain: sync-ops
author_peer: mbp
target_peer: [mini]
direction: mbp-to-mini
status: pending
auto_execute: false
acked_by: []
created: 2026-05-05
---
```

`target_runtime` + `prerequisite` 可省略 (有默认). 其余 8 字段必填.
