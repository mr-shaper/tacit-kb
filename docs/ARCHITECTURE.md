# Architecture

tacit-kb is organized as a three-layer system: routing, backend, and hook. These layers coordinate through a defined pipeline.

---

## High-Level Topology

```
User / Claude Code Session
        |
        | (1) Write/Edit large file
        v
[compound-selfcheck-plugin]   ← PostToolUse hook
        |
        | (2) Remind: run kb-ingest-compile.sh
        v
[doc-sync skill]              ← Routing layer
        |
        | (3) Fingerprint → Route → kb-ingest-compile.sh
        v
[tacit-kb plugin]             ← Backend layer
        |
        | (4) Atomize → Embed → Index → Compile
        v
[KB vault / sqlite cache]     ← Knowledge store
        |
        | (5) kb.py query / wakeup
        v
Claude Code session context   ← Knowledge injection
```

---

## Plugin Structure

### tacit-kb (`plugins/tacit-kb/`)

```
plugins/tacit-kb/
├── SKILL.md                    # Skill metadata + trigger conditions
├── scripts/
│   ├── kb.py                   # Main CLI (query / ingest / extract / wakeup / status)
│   ├── embedder.py             # Hybrid search: cloud embedding-3 + local BM25
│   ├── compile_queue.py        # Queue manager for batch compilation (R18 atomic)
│   ├── commands/               # CLI command implementations
│   │   ├── cmd_query.py        # Semantic + keyword hybrid query
│   │   ├── cmd_ingest.py       # Document ingestion + sha256 dedup
│   │   ├── cmd_compile.py      # LLM-driven knowledge point atomization
│   │   ├── cmd_extract.py      # Pattern extraction (decision/exemplar/analogy/evolution)
│   │   ├── cmd_wakeup.py       # Session context injection
│   │   └── ...
│   └── core/                   # Core utilities
│       ├── compiler.py         # LLM compilation pipeline
│       ├── context_builder.py  # Wakeup context assembly
│       ├── indexer.py          # Metadata index + BM25 index management
│       ├── bitemporal.py       # Temporal versioning for knowledge points
│       └── ...
├── data/
│   └── codex-mapping.json      # Upstream skill origin mapping
├── references/
│   ├── compilation-prompts.md  # LLM prompts for knowledge atomization
│   └── domain-taxonomy.md      # Domain classification guide
├── templates/                  # Pattern type templates (decision/exemplar/analogy/evolution)
└── tests/                      # Unit tests (pytest)
```

### compound-selfcheck-plugin (`plugins/compound-selfcheck-plugin/`)

```
plugins/compound-selfcheck-plugin/
├── plugin.json                 # Plugin manifest
├── README.md
├── _user-settings-fragment.json  # Hook registration template
└── hooks/
    ├── hooks.json              # Hook configuration
    └── post-tool-compound-check.sh  # Main hook script
```

---

## Skill Structure

### doc-sync (`skills/doc-sync/`)

```
skills/doc-sync/
├── SKILL.md
├── scripts/
│   ├── kb-ingest-compile.sh    # Main ingestion entry (ALWAYS use this)
│   ├── docsyn-state.sh         # Fingerprint + state management
│   ├── kb-audit.sh             # KB health audit
│   └── compound-selfcheck.sh   # Three-law verification
└── references/
    ├── routes.md               # Change type routing table (v3 SSOT)
    └── tiers.md                # Fallback tier table (exotic cases)
```

### sync-ops (`skills/sync-ops/`)

```
skills/sync-ops/
├── SKILL.md
├── scripts/
│   ├── sync-ops-query-pending.sh  # Check inbox for pending SOPs
│   ├── sync-ops-execute.sh         # Apply pending SOPs
│   ├── sync-ops-ack.sh             # Acknowledge completed sync
│   ├── sync-ops-feedback.sh        # Post-sync feedback
│   └── sync-ops-self-check.sh      # Health check for sync state
└── references/
    ├── routes.md               # SOP routing by type
    └── verify-checklist.md     # Post-sync verification steps
```

---

## Data Flow: Ingestion

```
Document (path)
    ↓
kb-ingest-compile.sh
    ├── docsyn-state.sh fingerprint (SHA-256)
    │   └── Skip if unchanged (idempotent)
    ├── routes.md routing (change_type detection)
    └── kb.py ingest
        ├── Read document
        ├── LLM: atomize to 15-20 knowledge points
        ├── Embed: cloud embedding-3 (if ZAI_API_KEY) + BM25 local
        ├── Store: sqlite vector cache + frontmatter index
        └── Compile: patterns/decisions/ if extraction requested
```

---

## Dual-Host Sync Architecture

```
$HOSTNAME_PRIMARY                          $HOSTNAME_SECONDARY
~/.claude/                                 ~/.claude/
  plugins/tacit-kb/           sync         plugins/tacit-kb/
  skills/shelf/          ←─────────→       skills/shelf/
  scripts/                config-sync       scripts/
                          (iCloud)
        ↓                                        ↓
config-export.sh                           config-export.sh
    (push)                                     (push)
        ↓                                        ↓
staging/$HOSTNAME_PRIMARY/ ←─ iCloud ─→ staging/$HOSTNAME_SECONDARY/
        ↑                                        ↑
config-import.sh (pull)               config-import.sh (pull)
```

Each machine pushes to its own staging directory and pulls from the other's — true bidirectional peer sync, not source/receiver.


---

## PlantUML Diagrams

_Detailed architecture diagrams (PlantUML source):_

### polanyi-double-layer

```plantuml
@startuml polanyi-double-layer
!theme plain
title KB v5.0 — Polanyi 双层结构 (focal vs subsidiary)

package "raw/<domain>/ (subsidiary 附属意识)" as raw {
    [原始 MD] as rawmd
    [.history/ 旧版 archive] as history
}

package "wiki/<domain>/ (focal 焦点意识)" as wiki {
    [concepts/*.md] as concepts
    [exemplars/*.md] as exemplars
}

package "patterns/ (高阶 pattern)" as patterns {
    [decisions/*.md] as decisions
    [analogies/*.md] as analogies
    [evolutions/*.md] as evolutions
    [exemplars/*.md] as patexemplars
}

rawmd --> concepts : "Compile (GLM-4.7)"
rawmd --> exemplars : "Compile (GLM-4.7)"
rawmd --> history : "hash diff mv"
concepts --> decisions : "Extract (pattern 提炼)"
exemplars --> patexemplars : "Extract"
concepts <-down-> exemplars : "wikilink (cmd_link 自动)"

note right of raw
  Invariant #2: raw 不删除
  R17 三层 metadata cache 同步
end note

note right of wiki
  Compile rate >=99%
  GLM-4.7 走 CODING PLAN
end note

@enduml
```

### 10-capabilities-dataflow

```plantuml
@startuml 10-capabilities-dataflow
!theme plain
title KB v5.0 — 10 核心能力数据流

actor the-user as harrison
component "cmd_ingest.py\n(sha256 hash dedup)" as ingest
component "cmd_compile.py + compile_queue.py +\nkb-batch-compile.sh (GLM-4.7)" as compile
component "cmd_query.py + embedder.py\n(BM25 + embedding-3 hybrid)" as query
component "cmd_wakeup.py +\ncontext_builder.py (GLM-4.7)" as wakeup
component "cmd_moc_sync.py +\nmoc_updater.py v4.2" as moc
component "cmd_extract.py\n(pattern 提炼)" as extract
component "cmd_link.py" as link
component "cmd_status.py" as status

database "raw/<domain>/" as raw
database "wiki/<domain>/" as wiki
database "patterns/" as patterns
database "sqlite cache\n(1594 entries)" as cache
database ".context/\n(identity.md + taste.md)" as context

harrison --> ingest : "MD 文件"
ingest --> raw : "写 + R17 三层 cache sync"
raw --> compile : "未编译 list"
compile --> wiki : "GLM 蒸馏 summary + concepts"
wiki --> link : "cmd_link 自动注入"
wiki --> moc : "MOC sync 233 entries"
wiki --> extract : "pattern 提炼"
extract --> patterns : "decisions/exemplars/analogies/evolutions"
harrison --> query : "kb query [--hybrid]"
query --> cache : "hash 命中 free / miss API"
query --> wiki : "BM25 sparse 本地 + dense 云端"
patterns --> wakeup : "identity/taste 输入"
wakeup --> context : "GLM 蒸馏 + R18 atomic write"
context --> harrison : "session 内居"

@enduml
```

### ingest-sop

```plantuml
@startuml ingest-sop
!theme plain
title kb ingest <path> 5-step SOP

start
:input: MD file path;
:Step 1: sha256(body) -> new_hash;

if (raw/<domain>/<slug>.md 存在?) then (yes)
    :compute old_hash;
    if (hash same?) then (yes)
        :skip (静默 OK);
        stop
    else (no)
        :Step 2: mv 旧 -> .history/<slug>-<ts>.md;
        note right: Invariant #2: 不 rm raw
    endif
endif

:Step 3: 写新 raw + frontmatter inject (R18 atomic);
:Step 4: R17 三层 metadata cache 同步;

fork
    :wikilink: grep + sed 清死链
fork again
    :_MOC-INDEX.md: 死链清
fork again
    :.obsidian/workspace.json: lastOpenFiles 清
end fork

:Step 5: auto_push_staging (R11 律);
note right: config-export.sh push
:[COMPOUND-PASS] 三铁律 verify;

stop

@enduml
```

### compile-pipeline

```plantuml
@startuml compile-pipeline
!theme plain
title compile pipeline — prepare -> queue -> batch -> ratify -> write

start
:Phase 1 prepare;
:cmd_compile --queue-prepare-all [--domain X];

while (未编译 raw 文件?) is (yes)
    :读 raw MD body;
    :生成 ADD-only borrow prompt (mem0 V3 风);
    :写 .queue/<slug>.prompt (R18 atomic);
endwhile (no)

:Phase 2 batch (人工/AI 触发);
:kb-batch-compile.sh --limit N [--domain X];

repeat
    :pop queue head;
    :curl GLM-4.7 (CODING PLAN endpoint);
    note right: /api/coding/paas/v4
    :write .queue/ratify/<slug>.json;

    :Phase 3 ratify (Invariant #1 AI-in-the-loop);
    if (人工 / AI 审 summary + concepts?) then (PASS)
        :Phase 4 write;
        :cmd_compile --write --source X --summary X --concepts X;
        note right: R18 atomic write
        :Phase 5 link;
        :cmd_link 自动注入 wikilink;
    else (REJECT)
        :discard + log;
    endif
repeat while (queue 非空?)

stop

@enduml
```

### query-hybrid-flow

```plantuml
@startuml query-hybrid-flow
!theme plain
title kb query "<keyword>" --hybrid 流程

start
:input: keyword + alpha=0.7;

if (--hybrid flag?) then (yes)
    :EmbedderSession.build_index(docs);
    note right: 读 wiki/ + patterns/ chunked
    :EmbedderSession.hybrid_search(keyword);
    :BM25 sparse score (fastembed 本地);

    while (chunk in docs) is (next)
        if (hash 在 sqlite cache?) then (yes)
            :读 vec (free);
        else (no)
            :embedder.py 调智谱 embedding-3 API;
            :写 sqlite cache;
        endif
        :compute dense_score;
        :hybrid_score = max(bm25, dense*alpha);
    endwhile

    :rank top_n;
else (no, BM25 default)
    :纯 BM25 frontmatter 关键词匹配;
endif

:return results;
stop

@enduml
```

### wakeup-rebuild

```plantuml
@startuml wakeup-rebuild
!theme plain
title kb wakeup [--rebuild] 流程

start
:input: optional --rebuild flag;

if (--rebuild?) then (yes)
    :read patterns/decisions/ + patterns/exemplars/;
    :build distill_identity prompt;
    :curl GLM-4.7 (CODING PLAN endpoint);
    note right: /api/coding/paas/v4
    :_atomic_write_md identity.md (R18 6 子条);

    :build distill_taste prompt;
    :curl GLM-4.7 (CODING PLAN endpoint);
    :_atomic_write_md taste.md;

    :重生 .context/wakeup-cache.md;
else (default 72h cache)
    if (cache file 存在 + mtime < 72h?) then (yes)
        :读 cached identity + taste + blindspots;
    else (no, cache expired)
        :fallback build_identity/taste (prompt 模板);
    endif
endif

:inject 进 SessionStart context (附属意识 + 焦点意识);
stop

note right
  Invariant #1 AI-in-the-loop:
  default 不调 LLM (防 SessionStart 慢)
  --rebuild flag 才触发
end note

@enduml
```

### 5-layer-defense

```plantuml
@startuml 5-layer-defense
!theme plain
title KB v5.0 — 5 Layer 防御架构

skinparam rectangle {
    BackgroundColor<<L1>> LightBlue
    BackgroundColor<<L2>> LightGreen
    BackgroundColor<<L3>> LightYellow
    BackgroundColor<<L4>> LightCoral
    BackgroundColor<<L5>> Plum
}

rectangle "L1 律 (文字)" <<L1>> {
    [USER CLAUDE.md +R10-R20 触发词路由]
}

rectangle "L2 KB Compound (knowledge)" <<L2>> {
    [doc-sync 主入口]
    [kb-ingest-compile.sh]
    [[COMPOUND-PASS] 三铁律]
}

rectangle "L3 Script (atomic)" <<L3>> {
    [R18 6 子条 mktemp+trap+atomic mv]
    [kb-bak-cleanup.sh / config-export.sh]
}

rectangle "L4 Hook (gate)" <<L4>> {
    [PreToolUse: R11 watcher / R17 rm-bak]
    [PostToolUse: compound-selfcheck]
}

rectangle "L5 Origin (provenance)" <<L5>> {
    [.upstream.json 16 entries]
    [origin: own / plugin-managed / upstream]
}

[USER CLAUDE.md +R10-R20 触发词路由] --> [doc-sync 主入口] : "触发 ingest"
[doc-sync 主入口] --> [R18 6 子条 mktemp+trap+atomic mv] : "调用 atomic write"
[R18 6 子条 mktemp+trap+atomic mv] --> [PreToolUse: R11 watcher / R17 rm-bak] : "hook 拦截"
[PreToolUse: R11 watcher / R17 rm-bak] --> [.upstream.json 16 entries] : "provenance 检查"

note right of L1
  防御深度: 任一层失效, 后续层兜底
end note

@enduml
```

### dual-host-peer

```plantuml
@startuml dual-host-peer
!theme plain
title KB v5.0 — 双机对等架构 (R19 v2 不对称)

node "MBP (<HOSTNAME>)" as mbp {
    folder "knowledge-base/" as mbpkb
    folder "~/.claude/" as mbpclaude
    folder "~/.codex/" as mbpcodex
    note bottom of mbpcodex : MBP-only\n(R19 v2 不对称)
}

node "iCloud (公共云)" as icloud {
    folder "config-sync/staging/\n<HOSTNAME>.local/" as mbpstaging
    folder "config-sync/staging/\n<HOSTNAME>.local/" as ministaging
    folder "knowledge-base{,-mini}/\nraw/.../sync-ops/" as syncops
}

node "mini (<HOSTNAME>)" as mini {
    folder "knowledge-base-secondary/" as minikb
    folder "~/.claude/" as miniclaude
    folder ".claude-to-im bridge" as mini2im
    folder "HERMES + Plutus" as minihp
    note bottom of mini2im : mini-only\n(R19 v2 不对称)
    note bottom of minihp : mini-only\n(R19 v2)
}

mbpclaude --> mbpstaging : "config-export.sh push"
ministaging --> miniclaude : "config-import.sh apply"
miniclaude --> ministaging : "config-export.sh push"
mbpstaging --> mbpclaude : "config-import.sh apply"

mbpkb <--> syncops : "outbox/inbox SOP\n(sync-ops 6-step)"
minikb <--> syncops : "outbox/inbox SOP"

mbpkb -- icloud : "iCloud auto sync"
minikb -- icloud : "iCloud auto sync"

@enduml
```

### sync-ops-6step

```plantuml
@startuml sync-ops-6step
!theme plain
title sync-ops 6-step 双机协作 (MBP <-> mini)

actor "the-user-MBP" as hmbp
participant "MBP claude\n(P9)" as mbp
participant "iCloud\nstaging" as cloud
participant "mini claude" as mini
actor "the-user-mini" as hmini

== Step 1: 写 outbox SOP ==
hmbp -> mbp : "ratify mini sprint 11"
mbp -> mbp : "write SOP MD ->\nknowledge-base-secondary/raw/ai-systems/sync-ops/"
mbp -> cloud : "iCloud auto sync"

== Step 2: mini cron pull ==
cloud -> mini : "launchd cron pull staging"
mini -> mini : "config-import.sh apply"

== Step 3: query-pending ==
mini -> mini : "bash sync-ops-query-pending.sh"
mini -> mini : "read SOP MD frontmatter"

== Step 4: propose go ==
mini -> hmini : "propose the-user-mini 'go'?"
hmini -> mini : "go"

== Step 5: execute ==
mini -> mini : "bash sync-ops-execute.sh"
note right: SOP body 步骤逐个跑

== Step 6: ack + feedback ==
mini -> cloud : "ack: status pending->done + acked_by:[mini]"
mini -> cloud : "write feedback SOP ->\nknowledge-base/raw/ai-systems/sync-ops/"
cloud -> mbp : "iCloud auto sync"
mbp -> hmbp : "next session query-pending\n看 mini done + feedback"

@enduml
```

### sqlite-vector-cache

```plantuml
@startuml sqlite-vector-cache
!theme plain
title embedder.py sqlite vector cache (~/.cache/tacit-kb-embeddings.db)

class EmbedderSession {
    +alpha: float = 0.7
    +build_index(docs: List) -> None
    +hybrid_search(query, top_n) -> List
}

class SqliteCache {
    +hash: str <<PRIMARY KEY>>
    +vector: blob (1024 dim float32)
    +created_at: timestamp
}

class ZhipuEmbedding3 {
    +endpoint: "/api/paas/v4/embeddings"
    +model: "embedding-3"
    +dimensions: 1024
    +batch_size: 64
    +rate_limit: "0 并发串行"
}

class FastembedBM25 {
    +model: "Qdrant/bm25"
    +type: "sparse 统计算法"
    +size: "~100MB 本地"
    +allowed_local: true
}

EmbedderSession --> SqliteCache : "hash -> vec lookup"
EmbedderSession --> ZhipuEmbedding3 : "cache miss -> API"
EmbedderSession --> FastembedBM25 : "BM25 score"
SqliteCache <-- ZhipuEmbedding3 : "write new vec"

note right of EmbedderSession
  Recall@10 hybrid 31.6%
  > BM25 only baseline
end note

note bottom of SqliteCache
  1594 entries (sprint 11 closure)
  增量调用 free
end note

@enduml
```

### hybrid-search-algorithm

```plantuml
@startuml hybrid-search-algorithm
!theme plain
title hybrid_search(query, alpha=0.7) 算法流程

start
:input: query keyword;
:tokenize keyword;

fork
    :BM25 sparse score\n(fastembed 本地);
    note right: 关键词匹配, frontmatter+body
fork again
    :hash(chunk);
    if (sqlite cache 命中?) then (yes)
        :读 cache vec_score (free);
    else (no)
        :embedder.py 调智谱 embedding-3 API;
        note right: 1024-dim float32
        :写 sqlite cache;
        :compute dense_score = cosine(query_vec, doc_vec);
    endif
end fork

:hybrid_score = max(bm25_score, dense_score * alpha=0.7);
:rank top_n;
:return results;

stop

@enduml
```

