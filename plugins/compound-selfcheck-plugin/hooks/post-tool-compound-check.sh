#!/usr/bin/env bash
# post-tool-compound-check.sh
# compound-selfcheck-plugin v0.1.1 (rev J D4: LOC + BYTES 双阈值)
# PostToolUse: 若 Write/Edit LOC>100 OR BYTES>5000 → stderr 打印 Compound 三铁律 reminder
# 否则 silent (exit 0)
# 禁止 Edit 任何用户文件 — 只读 tool input (stdin JSON)

set -euo pipefail

# --- 读 PostToolUse JSON 输入 (harness 通过 stdin 注入) ---
INPUT=$(cat)

# --- 计算写入 LOC + BYTES (rev J D4 双阈值, 堵"5KB 单行文件"盲区) ---
METRICS=$(printf '%s' "$INPUT" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    ti = data.get('tool_input', {})
    content = (
        ti.get('content') or
        ti.get('new_string') or
        ' '.join(e.get('new_string','') for e in ti.get('edits', []))
    ) or ''
    file_path = ti.get('file_path', ti.get('path', 'UNKNOWN'))
    tool_name = data.get('tool_name', 'UNKNOWN')
    print(f'{len(content.splitlines())} {len(content.encode(\"utf-8\"))} {file_path} {tool_name}')
except Exception:
    print('0 0 UNKNOWN UNKNOWN')
" 2>/dev/null || echo "0 0 UNKNOWN UNKNOWN")

LOC=$(echo "$METRICS" | awk '{print $1}')
BYTES=$(echo "$METRICS" | awk '{print $2}')
FILE_PATH=$(echo "$METRICS" | awk '{print $3}')
TOOL_NAME=$(echo "$METRICS" | awk '{print $4}')

# --- 双阈值门槛: LOC>100 OR BYTES>5000 (任一达标即触发) ---
if [ "${LOC:-0}" -le 100 ] && [ "${BYTES:-0}" -le 5000 ]; then
    exit 0
fi

# --- Q15 fire trace (s44 backlog 4g, Compound 真触发可查证) ---
TRACE_LOG="${HOME}/.claude/logs/q15-fire-trace.log"
mkdir -p "$(dirname "$TRACE_LOG")"
echo "[Q15-FIRE] $(date -u +%FT%TZ) write_path=${FILE_PATH:-UNKNOWN} loc=${LOC:-?} bytes=${BYTES:-?} tool=${TOOL_NAME:-?}" >> "$TRACE_LOG"
# --- END Q15 fire trace ---

# --- >100 LOC: 打印三铁律 reminder 到 stderr ---
cat >&2 <<'REMINDER'
╔══════════════════════════════════════════════════════════════╗
║  [COMPOUND-CHECK] 大动作检测 (>100 LOC) — Compound 三铁律    ║
╠══════════════════════════════════════════════════════════════╣
║                                                              ║
║  铁律 1 — 摄取即结构化 (原子性原则)                           ║
║    □ 本次写入是否已拆成 15-20 个原子知识点?                   ║
║    □ 禁止把大段 raw 直接塞库 — 死资产警告                     ║
║    □ 行动: kb.py compile / kb.py ingest --domain X           ║
║                                                              ║
║  铁律 2 — Compound > one-shot (长期资产思维)                  ║
║    □ 本次 AI 操作是否沉淀为可重用资产?                        ║
║    □ 有无写入 decisions/ exemplars/ analogies/ evolutions?   ║
║    □ 行动: kb.py extract --type decision --write              ║
║                                                              ║
║  铁律 3 — 知识库是内容生产的上游 (不是下游仓库)               ║
║    □ 本次产出会归档到 raw/ wiki/ patterns 哪层?               ║
║    □ 6 个月后还能复用吗? 还是一次性内容?                      ║
║    □ 行动: doc-sync / docsyn / 文档同步 触发归档              ║
║                                                              ║
║  任一 No → 当前操作是气候调节, 不是 Compound                  ║
╚══════════════════════════════════════════════════════════════╝
REMINDER

# NL3 (b) — 写 hook-trace.log entry (审计 + Compound 真触发 vs 表演判定)
HARNESS_DIR=""
[ -f "$PWD/.harness/hook-trace.log" ] && HARNESS_DIR="$PWD/.harness"
[ -z "$HARNESS_DIR" ] && [ -f "$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude/04-AI系统/architecture/harness-engineering/.harness/hook-trace.log" ] && \
  HARNESS_DIR="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude/04-AI系统/architecture/harness-engineering/.harness"
if [ -n "$HARNESS_DIR" ]; then
  echo "[$(date -Iseconds)] [COMPOUND-CHECK] tool=${TOOL_NAME:-unknown} loc=${LOC:-0} bytes=${BYTES:-0}" >> "$HARNESS_DIR/hook-trace.log"
fi

# --- LAYER 2: wiki/ MD wikilink alias 通用词 audit (R14 盲区修补) ---
# 仅在写入路径含 "wiki/" 时激活
if printf '%s' "${FILE_PATH:-}" | grep -q 'wiki/'; then
    CONTENT_WL=$(printf '%s' "$INPUT" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    ti = data.get('tool_input', {})
    content = (
        ti.get('content') or
        ti.get('new_string') or
        ' '.join(e.get('new_string','') for e in ti.get('edits', []))
    ) or ''
    print(content)
except Exception:
    print('')
" 2>/dev/null || true)

    # BLOCKLIST: 20 高频通用词 — alias ≤3 字且命中 → 贪心匹配疑似
    BLOCKLIST="测试|设计|概念|修法|行为|方法|问题|工具|状态|分析|真活体|严判|自动|模式|验证|独立|强制|路由|缺失|循环"

    WIKILINK_HIT=$(printf '%s' "${CONTENT_WL}" | python3 -c "
import sys, re
content = sys.stdin.read()
blocklist = sys.argv[1].split('|')
# Pattern: [[slug|alias]] where alias is ≤3 Chinese chars
pattern = r'\[\[[^\]|]+\|([^\]]{1,3})\]\]'
hits = []
for m in re.finditer(pattern, content):
    alias = m.group(1)
    if alias in blocklist:
        hits.append(alias)
print('|'.join(hits) if hits else '')
" "${BLOCKLIST}" 2>/dev/null || true)

    if [ -n "${WIKILINK_HIT}" ]; then
        printf '[COMPOUND-WIKILINK-WARN] 检测到 wikilink alias 通用词疑似贪心匹配 (命中: %s) — 跑 lint --deep 检查\n' "${WIKILINK_HIT}" >&2
    fi
fi

exit 0
