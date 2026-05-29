#!/usr/bin/env bash
# sync-ops-self-check.sh
# G6: verify sync-ops sub-domain health
# Checks: (1) KB sync-ops/ dir exists (2) SOP MD frontmatter fields complete
#         (3) status state machine legal (4) sub_domain=sync-ops on all SOP MDs
# Usage: bash sync-ops-self-check.sh [--kb-dir <path>] [--verbose]

set -euo pipefail

# ── constants ─────────────────────────────────────────────────────────────────
ICLOUD_BASE="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
KB_MBP="$ICLOUD_BASE/knowledge-base"
KB_MINI="$ICLOUD_BASE/knowledge-base-secondary"

# ── hostname detect ───────────────────────────────────────────────────────────
# Configure SECONDARY_HOST in your env (e.g. ~/.zshrc) to identify the secondary host:
#   export SECONDARY_HOST="my-other-machine.local"
HOSTNAME="$(python3 -c 'import socket; print(socket.gethostname())')"
if [[ -n "${SECONDARY_HOST:-}" ]] && echo "$HOSTNAME" | grep -qi "$SECONDARY_HOST"; then
  PEER="secondary"
  KB_DIR_DEFAULT="$KB_MINI"
else
  PEER="primary"
  KB_DIR_DEFAULT="$KB_MBP"
fi

# ── args ──────────────────────────────────────────────────────────────────────
KB_DIR="$KB_DIR_DEFAULT"
VERBOSE=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --kb-dir)   KB_DIR="$2"; shift 2;;
    --verbose)  VERBOSE=true; shift;;
    *) shift;;
  esac
done

SYNC_OPS_DIR="$KB_DIR/raw/ai-systems/sync-ops"
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  sync-ops-self-check — G6                                    ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "  peer    : $PEER ($HOSTNAME)"
echo "  KB dir  : $KB_DIR"
echo "  sync-ops: $SYNC_OPS_DIR"
echo ""

PASS=0
WARN=0
FAIL=0

check_pass() { echo "  [PASS] $1"; ((PASS++)) || true; }
check_warn() { echo "  [WARN] $1"; ((WARN++)) || true; }
check_fail() { echo "  [FAIL] $1"; ((FAIL++)) || true; }

# ── Check 1: SKILL.md exists ─────────────────────────────────────────────────
echo "── Check 1: SKILL package integrity ────────────────────────────"
if [[ -f "$SKILL_DIR/SKILL.md" ]]; then
  check_pass "SKILL.md exists"
else
  check_fail "SKILL.md missing at $SKILL_DIR/SKILL.md"
fi

for script in sync-ops-query-pending.sh sync-ops-execute.sh sync-ops-ack.sh sync-ops-feedback.sh; do
  script_path="$SKILL_DIR/scripts/$script"
  if [[ -f "$script_path" ]]; then
    if [[ -x "$script_path" ]]; then
      check_pass "$script (+x)"
    else
      check_warn "$script exists but NOT executable — run: chmod +x $script_path"
    fi
  else
    check_fail "$script MISSING"
  fi
done

for ref in routes.md frontmatter-schema.md verify-checklist.md; do
  ref_path="$SKILL_DIR/references/$ref"
  if [[ -f "$ref_path" ]]; then
    check_pass "references/$ref exists"
  else
    check_fail "references/$ref MISSING"
  fi
done
echo ""

# ── Check 2: sync-ops/ KB sub-dir ────────────────────────────────────────────
echo "── Check 2: KB sync-ops/ sub-domain existence ──────────────────"
if [[ ! -d "$SYNC_OPS_DIR" ]]; then
  check_warn "sync-ops/ 子分区不存在: $SYNC_OPS_DIR"
  echo "         → P8-G (Task B/C) 还未 ship — 优雅退出 WARN (非 FAIL)"
  echo "         → SKILL 本身 OK, 等待 B/C ship 后重跑本检查"
  echo ""
  echo "── Summary (sync-ops KB subdir pending) ───────────────────────"
  echo "  PASS=$PASS  WARN=$WARN  FAIL=$FAIL"
  echo ""
  [[ $FAIL -eq 0 ]] && echo "  [RESULT] SKILL 结构 PASS (sync-ops KB 子分区待 ship)" && exit 0
  echo "  [RESULT] FAIL (见上方 FAIL 条目)"
  exit 1
fi

MD_COUNT=$(find "$SYNC_OPS_DIR" -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
check_pass "sync-ops/ 子分区存在 ($MD_COUNT MD files)"
echo ""

# ── Check 3: frontmatter field completeness ──────────────────────────────────
echo "── Check 3: frontmatter field completeness ──────────────────────"
REQUIRED_FIELDS="type domain sub_domain author_peer target_peer direction status acked_by created"

python3 - "$SYNC_OPS_DIR" "$REQUIRED_FIELDS" "$VERBOSE" << 'PYEOF'
import sys, re, os

sync_ops_dir = sys.argv[1]
required_fields = sys.argv[2].split()
verbose = sys.argv[3].lower() == 'true'

mds = sorted([
    os.path.join(sync_ops_dir, f)
    for f in os.listdir(sync_ops_dir)
    if f.endswith('.md') and not f.startswith('_')
])

total = len(mds)
complete = 0
incomplete_files = []

for md_path in mds:
    try:
        content = open(md_path).read()
        m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
        if not m:
            incomplete_files.append((md_path, ['no frontmatter']))
            continue
        fm = m.group(1)
        missing = [f for f in required_fields
                   if not re.search(rf'^{f}:\s*\S', fm, re.MULTILINE)]
        if missing:
            incomplete_files.append((md_path, missing))
        else:
            complete += 1
            if verbose:
                print(f"  [PASS] {os.path.basename(md_path)}")
    except Exception as e:
        incomplete_files.append((md_path, [f'read error: {e}']))

print(f"  frontmatter: {complete}/{total} complete")
for path, missing in incomplete_files:
    print(f"  [WARN] {os.path.basename(path)} missing: {missing}")
PYEOF
echo ""

# ── Check 4: status state machine ────────────────────────────────────────────
echo "── Check 4: status state machine legality ───────────────────────"
LEGAL_STATUSES="pending in_progress done"

python3 - "$SYNC_OPS_DIR" "$LEGAL_STATUSES" << 'PYEOF'
import sys, re, os

sync_ops_dir = sys.argv[1]
legal = set(sys.argv[2].split())

mds = sorted([
    os.path.join(sync_ops_dir, f)
    for f in os.listdir(sync_ops_dir)
    if f.endswith('.md') and not f.startswith('_')
])

status_counts = {}
illegal = []

for md_path in mds:
    try:
        content = open(md_path).read()
        m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
        if not m:
            continue
        sm = re.search(r'^status:\s*(\S+)', m.group(1), re.MULTILINE)
        if sm:
            status = sm.group(1).strip('"\'')
            status_counts[status] = status_counts.get(status, 0) + 1
            if status not in legal:
                illegal.append((os.path.basename(md_path), status))
    except:
        pass

print(f"  status distribution: {status_counts}")
for fname, status in illegal:
    print(f"  [FAIL] {fname} has illegal status='{status}'")
if not illegal:
    print(f"  [PASS] all statuses legal ({', '.join(legal)})")
PYEOF
echo ""

# ── Check 5: sub_domain=sync-ops on all SOP MDs ──────────────────────────────
echo "── Check 5: sub_domain=sync-ops coverage ────────────────────────"
python3 - "$SYNC_OPS_DIR" << 'PYEOF'
import sys, re, os

sync_ops_dir = sys.argv[1]
mds = sorted([
    os.path.join(sync_ops_dir, f)
    for f in os.listdir(sync_ops_dir)
    if f.endswith('.md') and not f.startswith('_')
])

ok = 0
missing_subdom = []
for md_path in mds:
    try:
        content = open(md_path).read()
        m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
        if not m:
            continue
        sm = re.search(r'^sub_domain:\s*(\S+)', m.group(1), re.MULTILINE)
        if sm and sm.group(1).strip('"\'') == 'sync-ops':
            ok += 1
        else:
            missing_subdom.append(os.path.basename(md_path))
    except:
        pass

print(f"  sub_domain=sync-ops: {ok}/{len(mds)} files")
for f in missing_subdom:
    print(f"  [WARN] {f} missing sub_domain=sync-ops")
if not missing_subdom:
    print(f"  [PASS] all SOP MDs have sub_domain=sync-ops")
PYEOF
echo ""

# ── Summary ───────────────────────────────────────────────────────────────────
echo "── Summary ──────────────────────────────────────────────────────"
echo "  PASS=$PASS  WARN=$WARN  FAIL=$FAIL"
echo ""
if [[ $FAIL -eq 0 ]] && [[ $WARN -eq 0 ]]; then
  echo "  [RESULT] sync-ops SKILL 健康 PASS"
  exit 0
elif [[ $FAIL -eq 0 ]]; then
  echo "  [RESULT] sync-ops SKILL PASS with WARNs (见上方)"
  exit 0
else
  echo "  [RESULT] FAIL — $FAIL 项需修复"
  exit 1
fi
