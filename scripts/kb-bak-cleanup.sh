#!/usr/bin/env bash
# kb-bak-cleanup.sh — R17 律物理化第 2 抓手
# 清理 KB 备份目录在 _MOC-INDEX.md / workspace.json lastOpenFiles 中的残留 wikilink/路径
# Usage: bash kb-bak-cleanup.sh <vault_path> <pattern>
# Example: bash kb-bak-cleanup.sh "$HOME/knowledge-base" "wiki.bak-pre-link-fix-1778112000"
#
# Author: P8-B · R17 律 · v1.0 · 2026-05-07
#
# NOTE on grep -c: grep exits 1 when 0 matches; use `; true` not `|| echo 0`
# to avoid double-value capture "0\n0" in command substitution.
# NOTE on arithmetic: use var=$((var+1)) not ((var++)) under set -e (0 is falsy).

set -euo pipefail

# ──────────────────────────────────────────────────────
# HELP
# ──────────────────────────────────────────────────────
usage() {
  cat <<'EOF'
USAGE
  bash kb-bak-cleanup.sh <vault_path> <pattern>
  bash kb-bak-cleanup.sh --self-test
  bash kb-bak-cleanup.sh --help | -h

ARGS
  vault_path   绝对路径指向 KB vault 根目录 (e.g. $HOME/knowledge-base)
  pattern      备份目录名 pattern (e.g. wiki.bak-pre-link-fix-1778112000)

5-STEP CLEANUP FLOW
  Step 1  dry-run report   扫描 _MOC-INDEX.md / workspace.json / 全 *.md 中的 pattern 残留数量
  Step 2  file-level cp    对命中文件做 file-level backup (.bak-r17-<ts>), 不整目录 cp
  Step 3  sed 清除         _MOC-INDEX.md 中含 pattern 的行 (BSD sed -i "")
  Step 4  python filter    workspace.json lastOpenFiles 中含 pattern 的路径
  Step 5  verify           再扫一次, 确认残留 = 0, 否则 exit 1

MODES
  --help / -h   本说明
  --self-test   跑 ≥3 单测 (临时目录), 全 PASS exit 0 + "ALL TESTS PASS"

NOTES
  - 不 rm -rf; 只清 metadata cache 引用, 不删物理目录
  - 脚本顶部会 check Obsidian 进程; 建议 Cmd+Q 后再跑
  - backup 文件: <original>.bak-r17-<unix_ts>
EOF
}

# ──────────────────────────────────────────────────────
# OBSIDIAN PROCESS CHECK
# ──────────────────────────────────────────────────────
obsidian_check() {
  if pgrep -lf "Obsidian" > /dev/null 2>&1; then
    echo "⚠️  WARN: Obsidian app 在跑. 修 workspace.json 后 Obsidian 退出会盖回."
    echo "建议先 Cmd+Q Obsidian 再 retry. 继续? [y/N]"
    read -r ans
    [ "$ans" = "y" ] || exit 2
  fi
}

# ──────────────────────────────────────────────────────
# HELPER: grep count that is always 0 when no match (never double-value)
# grep exits 1 on 0 matches; `; true` neutralises exit code inside $()
# ──────────────────────────────────────────────────────
grep_count() {
  # Usage: grep_count <pattern> <file>
  grep -c "$1" "$2" 2>/dev/null; true
}

# ──────────────────────────────────────────────────────
# STEP 1: DRY-RUN REPORT
# ──────────────────────────────────────────────────────
step1_dryrun() {
  local vault="$1" pattern="$2"
  echo "[DRY-RUN] Step 1/5: scanning for pattern='$pattern'..."

  local moc_count ws_count md_count phys_dir

  if [ -f "$vault/_MOC-INDEX.md" ]; then
    moc_count=$(grep_count "$pattern" "$vault/_MOC-INDEX.md")
  else
    moc_count=0
  fi

  if [ -f "$vault/.obsidian/workspace.json" ]; then
    ws_count=$(python3 -c "
import json, sys
try:
    d = json.load(open('$vault/.obsidian/workspace.json'))
    print(sum(1 for p in d.get('lastOpenFiles', []) if '$pattern' in p))
except Exception:
    print(0)
")
  else
    ws_count=0
  fi

  md_count=$(grep -rE "\[\[.*$pattern" "$vault" --include="*.md" 2>/dev/null | wc -l | tr -d ' ')

  if [ -d "$vault/$pattern" ]; then
    phys_dir="EXISTS"
  else
    phys_dir="absent"
  fi

  echo "  _MOC-INDEX.md wikilink hits : $moc_count"
  echo "  workspace.json lastOpenFiles hits : $ws_count"
  echo "  全 KB *.md [[$pattern...]] hits : $md_count"
  echo "  物理目录 $vault/$pattern : $phys_dir"
}

# ──────────────────────────────────────────────────────
# STEP 2: FILE-LEVEL BACKUP
# ──────────────────────────────────────────────────────
step2_backup() {
  local vault="$1" pattern="$2"
  echo "[BACKUP] Step 2/5: file-level cp for files containing pattern..."
  local ts
  ts=$(date +%s)
  local backed_up=()

  # Collect candidate paths that exist; grep -rl on missing paths is harmless with 2>/dev/null
  local search_targets=()
  [ -f "$vault/_MOC-INDEX.md" ] && search_targets+=("$vault/_MOC-INDEX.md")
  [ -d "$vault/patterns/decisions/" ] && search_targets+=("$vault/patterns/decisions/")
  [ -d "$vault/raw/" ] && search_targets+=("$vault/raw/")

  if [ "${#search_targets[@]}" -gt 0 ]; then
    while IFS= read -r f; do
      if [ -f "$f" ]; then
        cp "$f" "$f.bak-r17-$ts"
        backed_up+=("$f.bak-r17-$ts")
        echo "  backed up: $f.bak-r17-$ts"
      fi
    done < <(grep -rl "$pattern" "${search_targets[@]}" 2>/dev/null | sort -u)
  fi

  # workspace.json always gets backed up if it exists
  if [ -f "$vault/.obsidian/workspace.json" ]; then
    cp "$vault/.obsidian/workspace.json" "$vault/.obsidian/workspace.json.bak-r17-$ts"
    backed_up+=("$vault/.obsidian/workspace.json.bak-r17-$ts")
    echo "  backed up: $vault/.obsidian/workspace.json.bak-r17-$ts"
  fi

  echo "  Total backed up: ${#backed_up[@]}"
}

# ──────────────────────────────────────────────────────
# STEP 3: SED CLEAN _MOC-INDEX.md
# ──────────────────────────────────────────────────────
step3_sed_moc() {
  local vault="$1" pattern="$2"
  echo "[SED] Step 3/5: cleaning _MOC-INDEX.md..."

  if [ -f "$vault/_MOC-INDEX.md" ]; then
    local before after delta
    before=$(wc -l < "$vault/_MOC-INDEX.md" | tr -d ' ')
    # BSD sed (macOS) uses -i "" for in-place without backup suffix
    sed -i "" "/$pattern/d" "$vault/_MOC-INDEX.md"
    after=$(wc -l < "$vault/_MOC-INDEX.md" | tr -d ' ')
    delta=$((before - after))
    echo "  _MOC-INDEX.md: $before → $after lines (delta -$delta)"
  else
    echo "  _MOC-INDEX.md not found, skip."
  fi
}

# ──────────────────────────────────────────────────────
# STEP 4: PYTHON FILTER workspace.json lastOpenFiles
# ──────────────────────────────────────────────────────
step4_filter_workspace() {
  local vault="$1" pattern="$2"
  echo "[PYTHON] Step 4/5: filtering workspace.json lastOpenFiles..."

  if [ -f "$vault/.obsidian/workspace.json" ]; then
    python3 <<EOF
import json, sys
ws = "$vault/.obsidian/workspace.json"
pattern = "$pattern"
try:
    with open(ws) as f:
        d = json.load(f)
    before = len(d.get("lastOpenFiles", []))
    d["lastOpenFiles"] = [p for p in d.get("lastOpenFiles", []) if pattern not in p]
    after = len(d["lastOpenFiles"])
    with open(ws, "w") as f:
        json.dump(d, f, indent=2)
    print(f"  workspace.json lastOpenFiles: {before} -> {after} (delta -{before - after})")
except Exception as e:
    print(f"  ERROR: {e}", file=sys.stderr)
    sys.exit(1)
EOF
  else
    echo "  workspace.json not found, skip."
  fi
}

# ──────────────────────────────────────────────────────
# STEP 5: VERIFY
# ──────────────────────────────────────────────────────
step5_verify() {
  local vault="$1" pattern="$2"
  echo "[VERIFY] Step 5/5: post-cleanup scan..."

  local moc_after ws_after total

  if [ -f "$vault/_MOC-INDEX.md" ]; then
    moc_after=$(grep_count "$pattern" "$vault/_MOC-INDEX.md")
  else
    moc_after=0
  fi

  if [ -f "$vault/.obsidian/workspace.json" ]; then
    ws_after=$(python3 -c "
import json
try:
    d = json.load(open('$vault/.obsidian/workspace.json'))
    print(sum(1 for p in d.get('lastOpenFiles', []) if '$pattern' in p))
except Exception:
    print(0)
")
  else
    ws_after=0
  fi

  total=$((moc_after + ws_after))
  echo "  _MOC-INDEX.md: $moc_after / workspace.json: $ws_after / total: $total"

  if [ "$total" -eq 0 ]; then
    echo "[VERIFY] ALL CLEAR (0 残留)"
    return 0
  else
    echo "[VERIFY] FAIL (>0 残留, total=$total)"
    return 1
  fi
}

# ──────────────────────────────────────────────────────
# MAIN CLEANUP (5-step)
# ──────────────────────────────────────────────────────
run_cleanup() {
  local vault="$1" pattern="$2"

  if [ ! -d "$vault" ]; then
    echo "ERROR: vault directory not found: $vault" >&2
    exit 1
  fi
  if [ -z "$pattern" ]; then
    echo "ERROR: pattern cannot be empty" >&2
    exit 1
  fi

  obsidian_check

  step1_dryrun "$vault" "$pattern"
  echo ""
  step2_backup "$vault" "$pattern"
  echo ""
  step3_sed_moc "$vault" "$pattern"
  echo ""
  step4_filter_workspace "$vault" "$pattern"
  echo ""
  step5_verify "$vault" "$pattern"
  echo ""
  step6_strict_filter_workspace "$vault"
}

# ──────────────────────────────────────────────────────
# SELF-TEST (≥3 tests, all using temp dirs, cleaned up)
# ──────────────────────────────────────────────────────
run_self_test() {
  local pass=0 fail=0
  local failed_tests=()

  # ── Test 1: nonexistent pattern → 0 残留, exit 0 ──
  echo "=== Test 1: nonexistent pattern (no residuals in vault) ==="
  local tmp1
  tmp1=$(mktemp -d)
  mkdir -p "$tmp1/.obsidian"
  printf '# MOC\n[[some-file]]\n[[another]]\n' > "$tmp1/_MOC-INDEX.md"
  printf '{"lastOpenFiles":["notes/foo.md","notes/bar.md"]}' > "$tmp1/.obsidian/workspace.json"

  local t1_pattern="wiki.bak-test-nonexistent-$$"

  local t1_result=0
  (
    set -euo pipefail
    step1_dryrun "$tmp1" "$t1_pattern"
    step2_backup "$tmp1" "$t1_pattern"
    step3_sed_moc "$tmp1" "$t1_pattern"
    step4_filter_workspace "$tmp1" "$t1_pattern"
    step5_verify "$tmp1" "$t1_pattern"
  ) 2>&1 || t1_result=$?

  if [ "$t1_result" -eq 0 ]; then
    echo "Test 1 PASS: nonexistent pattern -> 0 residuals, exit 0"
    pass=$((pass + 1))
  else
    echo "Test 1 FAIL: expected exit 0, got $t1_result"
    failed_tests+=("Test 1")
    fail=$((fail + 1))
  fi
  rm -rf "$tmp1"
  echo ""

  # ── Test 2: real residuals in _MOC-INDEX + workspace.json ──
  echo "=== Test 2: 5 MOC lines + 3 workspace paths -> all cleared ==="
  local tmp2
  tmp2=$(mktemp -d)
  mkdir -p "$tmp2/.obsidian"
  local t2_pattern="wiki.bak-test-$$"

  {
    echo "# MOC"
    echo "[[good-file]]"
    echo "[[$t2_pattern/skills/a.md]]"
    echo "[[$t2_pattern/skills/b.md]]"
    echo "[[$t2_pattern/skills/c.md]]"
    echo "[[$t2_pattern/ai-systems/d.md]]"
    echo "[[$t2_pattern/general/e.md]]"
  } > "$tmp2/_MOC-INDEX.md"

  python3 -c "
import json
d = {'lastOpenFiles': [
  '$t2_pattern/skills/a.md',
  'good/path.md',
  '$t2_pattern/ai-systems/d.md',
  'other/clean.md',
  '$t2_pattern/general/e.md'
]}
open('$tmp2/.obsidian/workspace.json','w').write(json.dumps(d, indent=2))
"

  local moc_before ws_before
  moc_before=$(grep_count "$t2_pattern" "$tmp2/_MOC-INDEX.md")
  ws_before=$(python3 -c "import json; d=json.load(open('$tmp2/.obsidian/workspace.json')); print(sum(1 for p in d.get('lastOpenFiles',[]) if '$t2_pattern' in p))")
  echo "  Before: moc=$moc_before (expect 5), ws=$ws_before (expect 3)"

  local t2_result=0
  (
    set -euo pipefail
    step2_backup "$tmp2" "$t2_pattern"
    step3_sed_moc "$tmp2" "$t2_pattern"
    step4_filter_workspace "$tmp2" "$t2_pattern"
    step5_verify "$tmp2" "$t2_pattern"
  ) 2>&1 || t2_result=$?

  if [ "$t2_result" -eq 0 ] && [ "$moc_before" -eq 5 ] && [ "$ws_before" -eq 3 ]; then
    echo "Test 2 PASS: moc 5->0, ws 3->0, exit 0"
    pass=$((pass + 1))
  else
    echo "Test 2 FAIL: t2_result=$t2_result, moc_before=$moc_before, ws_before=$ws_before"
    failed_tests+=("Test 2")
    fail=$((fail + 1))
  fi
  rm -rf "$tmp2"
  echo ""

  # ── Test 3: multi-file + file-level backup assertion ──
  echo "=== Test 3: multi-file wikilinks + workspace + file-level backup verify ==="
  local tmp3
  tmp3=$(mktemp -d)
  mkdir -p "$tmp3/.obsidian" "$tmp3/patterns/decisions" "$tmp3/raw/ai-systems"
  local t3_pattern="wiki.bak-test3-$$"

  {
    echo "# MOC"
    echo "[[$t3_pattern/skills/x.md]]"
    echo "[[$t3_pattern/raw/y.md]]"
    echo "[[clean-file]]"
  } > "$tmp3/_MOC-INDEX.md"

  printf '# test\n[[ %s/decision.md ]]\nsome content\n' "$t3_pattern" > "$tmp3/patterns/decisions/test.md"
  printf '# raw\n[[ %s/arch.md ]]\nmore content\n' "$t3_pattern" > "$tmp3/raw/ai-systems/test.md"

  python3 -c "
import json
d = {'lastOpenFiles': [
  '$t3_pattern/skills/x.md',
  'clean/path.md',
  '$t3_pattern/raw/y.md',
  '$t3_pattern/decision.md',
  '$t3_pattern/arch.md',
  'another/clean.md'
]}
open('$tmp3/.obsidian/workspace.json','w').write(json.dumps(d, indent=2))
"

  local t3_result=0
  (
    set -euo pipefail
    step2_backup "$tmp3" "$t3_pattern"
    step3_sed_moc "$tmp3" "$t3_pattern"
    step4_filter_workspace "$tmp3" "$t3_pattern"
    step5_verify "$tmp3" "$t3_pattern"
  ) 2>&1 || t3_result=$?

  # Verify file-level backups (not directory cp)
  local bak_moc bak_decisions_test bak_ws bak_dir_count
  bak_moc=$(find "$tmp3" -maxdepth 1 -name "_MOC-INDEX.md.bak-r17-*" 2>/dev/null | wc -l | tr -d ' ')
  bak_decisions_test=$(find "$tmp3/patterns/decisions" -name "test.md.bak-r17-*" 2>/dev/null | wc -l | tr -d ' ')
  bak_ws=$(find "$tmp3/.obsidian" -name "workspace.json.bak-r17-*" 2>/dev/null | wc -l | tr -d ' ')
  bak_dir_count=$(find "$tmp3" -maxdepth 1 -type d -name "*.bak-r17-*" 2>/dev/null | wc -l | tr -d ' ')

  echo "  file-level backups: moc=$bak_moc, decisions/test=$bak_decisions_test, workspace=$bak_ws"
  echo "  directory-level backups (must be 0): $bak_dir_count"

  if [ "$t3_result" -eq 0 ] \
    && [ "$bak_moc" -ge 1 ] \
    && [ "$bak_decisions_test" -ge 1 ] \
    && [ "$bak_ws" -ge 1 ] \
    && [ "$bak_dir_count" -eq 0 ]; then
    echo "Test 3 PASS: multi-file cleanup + file-level backups confirmed"
    pass=$((pass + 1))
  else
    echo "Test 3 FAIL: t3_result=$t3_result, moc=$bak_moc, dec=$bak_decisions_test, ws=$bak_ws, dir_bak=$bak_dir_count"
    failed_tests+=("Test 3")
    fail=$((fail + 1))
  fi
  rm -rf "$tmp3"
  echo ""

  # ── Summary ──
  if [ "$fail" -eq 0 ]; then
    echo "ALL TESTS PASS ($pass/$((pass + fail)))"
    exit 0
  else
    for t in "${failed_tests[@]}"; do
      echo "FAIL: $t"
    done
    echo "$fail test(s) failed out of $((pass + fail))"
    exit 1
  fi
}

# ──────────────────────────────────────────────────────
# STEP 6: STRICT R17 FILTER — workspace.json lastOpenFiles
# (sprint 9 P8-Ghost-v2 incorporate: 排除所有含 .bak / wiki.bak / backup 的 path)
# R18 律: mktemp + trap + size check + json validate + atomic mv
# ──────────────────────────────────────────────────────
step6_strict_filter_workspace() {
  local vault="$1"
  echo "[STRICT-R17] Step 6: workspace.json strict R17 filter (all .bak/wiki.bak/backup)..."

  local WORKSPACE_JSON="$vault/.obsidian/workspace.json"
  if [ ! -f "$WORKSPACE_JSON" ]; then
    echo "  workspace.json not found, skip."
    return 0
  fi

  # R18 律: mktemp 写中间文件 (macOS-portable, 不用 -t flag)
  local TMPFILE
  TMPFILE=$(mktemp "${TMPDIR:-/tmp}/workspace-strict-XXXXXX")

  # R18 律 子条 ②: trap signal cleanup (4 signal cover)
  trap 'rm -f "$TMPFILE"' EXIT INT TERM HUP

  python3 -c "
import json, sys
with open('$WORKSPACE_JSON') as f:
    w = json.load(f)
lst = w.get('lastOpenFiles', [])
# Strict R17 filter: 排除所有含 .bak / wiki.bak / backup substring 的 path
filtered = [p for p in lst if not any(s in p for s in ['.bak', 'wiki.bak', 'backup'])]
w['lastOpenFiles'] = filtered
with open('$TMPFILE', 'w') as f:
    json.dump(w, f, indent=2, ensure_ascii=False)
print(f'workspace.json filtered: {len(lst)} -> {len(filtered)} (stale {len(lst)-len(filtered)} removed)', file=sys.stderr)
"

  # R18 律 子条 ③: size > 0 check
  if [ ! -s "$TMPFILE" ]; then
    echo "  [STRICT-R17] ERROR: TMPFILE empty after python3, skip atomic mv" >&2
    rm -f "$TMPFILE"
    return 1
  fi

  # R18 律 子条 ④: json validate TMPFILE
  if ! python3 -c "import json; json.load(open('$TMPFILE'))" 2>/dev/null; then
    echo "  [STRICT-R17] ERROR: TMPFILE is not valid JSON, skip atomic mv" >&2
    rm -f "$TMPFILE"
    return 1
  fi

  # R18 律 子条 ⑤: POSIX atomic mv TMPFILE → target (rename(2) 同文件系统真原子)
  mv "$TMPFILE" "$WORKSPACE_JSON"
  echo "  [STRICT-R17] workspace.json updated atomically (R18 atomic mv)" >&2
}

# ──────────────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────────────
case "${1:-}" in
  --help | -h)
    usage
    exit 0
    ;;
  --self-test)
    run_self_test
    ;;
  "")
    echo "ERROR: no arguments. Run with --help for usage." >&2
    exit 1
    ;;
  *)
    if [ $# -lt 2 ]; then
      echo "ERROR: requires <vault_path> and <pattern>. Run with --help for usage." >&2
      exit 1
    fi
    run_cleanup "$1" "$2"
    ;;
esac
