#!/usr/bin/env bash
# kb-ingest-compile.sh — tacit-kb raw+wiki 喂料管道
# DP-3 KB 集成（不自动 extract，严格 R1）
# v3: T3 frontmatter 注入 + T8 retry hint + T12 moc-sync fatal + T13 stem 冲突检查

set -u
KB_CLI="python3 $HOME/.claude/plugins/tacit-kb/scripts/kb.py"
STATE_SH="$HOME/.claude/skills/shelf/doc-sync/scripts/docsyn-state.sh"
SHA_HASH="$HOME/.claude/skills/shelf/doc-sync/scripts/sha256-inc-hash.sh"
SCRIPT_NAME=$(basename "$0")

usage() {
  cat <<EOF
Usage:
  # 单文件模式
  $SCRIPT_NAME {filepath} {domain} [--hint {decision|exemplar|analogy|evolution}]

  # 批量模式（从 docsyn-state 读本 session touched 文件）
  $SCRIPT_NAME --batch {project} {domain} [--hint {type}]

Examples:
  $SCRIPT_NAME ~/iCloud/AI/Claude/06-调研报告/coe-g2g.md ai-systems --hint exemplar
  $SCRIPT_NAME --batch docsyn-upgrade ai-systems --hint decision
EOF
  exit 1
}

inject_frontmatter() {
  # T3: 向目标 raw 文件注入 confidence/stale/last_ingested 字段（若缺失）
  # v9.4 NEW: 也注入 origin 字段（若缺失），调用 cmd_ingest.detect_origin() 兜底
  local file="$1"
  local source_path="${2:-$1}"  # optional: original source path for detect_origin
  local iso_now
  iso_now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  # 读取现有 frontmatter 判断字段是否存在
  local has_confidence has_stale has_ingested has_origin
  has_confidence=$(awk '/^---/{c++; if(c==2)exit} /^confidence:/{print "yes"}' "$file" 2>/dev/null || echo "")
  has_stale=$(awk '/^---/{c++; if(c==2)exit} /^stale:/{print "yes"}' "$file" 2>/dev/null || echo "")
  has_ingested=$(awk '/^---/{c++; if(c==2)exit} /^last_ingested:/{print "yes"}' "$file" 2>/dev/null || echo "")
  has_origin=$(awk '/^---/{c++; if(c==2)exit} /^origin:/{print "yes"}' "$file" 2>/dev/null || echo "")

  local inject_lines=""
  [[ -z "$has_confidence" ]] && inject_lines="${inject_lines}confidence: 0.8\n"
  [[ -z "$has_stale" ]]      && inject_lines="${inject_lines}stale: false\n"
  [[ -z "$has_ingested" ]]   && inject_lines="${inject_lines}last_ingested: ${iso_now}\n"

  # v9.4: inject origin if missing (cmd_ingest.py path-1 handles it as primary;
  # this is a shell-level fallback for raw files written outside cmd_ingest main path)
  if [[ -z "$has_origin" ]]; then
    local _cmd_dir
    _cmd_dir="$HOME/.claude/plugins/tacit-kb/scripts"
    local origin_val
    origin_val=$(python3 -c "
import sys; sys.path.insert(0, '$_cmd_dir')
from commands.cmd_ingest import detect_origin
val, url = detect_origin('$source_path', '$source_path')
out = val
if url:
    print('origin: ' + out)
    print('origin_url: ' + url)
else:
    print('origin: ' + out)
" 2>/dev/null || echo "origin: own")
    # origin_val may contain one or two YAML lines
    inject_lines="${inject_lines}${origin_val}\n"
  fi

  if [[ -n "$inject_lines" ]]; then
    # 在 closing --- 前插入缺失字段（sed: 找到第二个 --- 前最后一个字段行后插入）
    local tmpfile
    tmpfile=$(mktemp /tmp/kb-fm-inject.XXXXXX)
    awk -v inject="$inject_lines" '
      /^---/ { count++; if(count==2){ printf "%s", inject } }
      { print }
    ' "$file" > "$tmpfile" && mv "$tmpfile" "$file"
    echo "[KB-FM] frontmatter injected ($(printf '%s' "$inject_lines" | grep -c ':') fields): $file"
  fi
}

check_stem_conflict() {
  # T13: stem 冲突 pre-write check — 检查 KB vault 中是否已存在同名 stem
  local file="$1" domain="$2"
  local stem
  stem=$(basename "$file" .md)
  # Wave6 B1 修: 旧 import scripts.config.Config 永久 ImportError (tacit-kb 真结构是 commands/cmd_helpers, 无 scripts.config)
  # 改用 <user> knowledge-base 真路径 (CLAUDE.md 明示 SSOT) + tacit-kb config.json fallback
  local vault_root
  vault_root="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude/knowledge-base"
  if [[ ! -d "$vault_root" ]]; then
    # Fallback: 找 tacit-kb config.json
    local cfg
    cfg=$(find "$HOME/.claude/plugins/tacit-kb" -name "config.json" -maxdepth 5 2>/dev/null | head -1)
    if [[ -n "$cfg" ]]; then
      vault_root=$(python3 -c "import json; print(json.load(open('$cfg')).get('vault_root',''))" 2>/dev/null || echo "")
    fi
  fi
  if [[ -z "$vault_root" || ! -d "$vault_root" ]]; then
    echo "[KB-WARN] stem check skipped: vault_root not resolvable (tried iCloud knowledge-base + tacit-kb config.json)" >&2
    return 0
  fi
  local conflicts
  conflicts=$(find "$vault_root" -name "${stem}.md" -not -path "$file" 2>/dev/null | head -3)
  if [[ -n "$conflicts" ]]; then
    echo "[KB-WARN] T13 stem 冲突: stem='${stem}' 已存在以下路径，建议改名或用 path/stem 格式:" >&2
    echo "$conflicts" >&2
    # 仅 WARN，不阻断（允许 CTO 决策是否继续）
  fi
}

ingest_one() {
  local file="$1" domain="$2" hint="${3:-}"
  [[ ! -f "$file" ]] && { echo "[KB-ERROR] $file: not a file" >&2; return 1; }

  # T13: stem 冲突检查（pre-write）
  check_stem_conflict "$file" "$domain"

  # H3 (Wave6 修, Foxtrot v7 G3 + RF1 M3): 调 compound-selfcheck.sh 三铁律自查
  # 修复"compound-selfcheck.sh 孤立死代码"问题 (此前无任何调用者, 三铁律自查零运行时覆盖)
  local _csc_dir
  _csc_dir="$(dirname "${BASH_SOURCE[0]}")"
  if [[ -x "$_csc_dir/compound-selfcheck.sh" ]]; then
    bash "$_csc_dir/compound-selfcheck.sh" "$file" "$domain" 2>&1 | sed 's/^/[compound-selfcheck] /' >&2 || true
  fi

  # T3: frontmatter 注入（confidence/stale/last_ingested + v9.4 origin）
  inject_frontmatter "$file" "$file"

  # 1. ingest → raw (v4.3: kb.py argparser — path is positional, --tags is plural)
  export KB_INGEST_COMPILE_CHAIN=1  # Hook bypass for kb-ingest-gate-plugin
  if $KB_CLI ingest "$file" --domain "$domain" --tags "docsyn-auto" 2>&1; then
    echo "[KB-OK] ingested: $file → domain: $domain"
    # 更新 doc-sync 侧 sha256 index
    [[ -x "$SHA_HASH" ]] && bash "$SHA_HASH" --update "$file" >/dev/null 2>&1 || true
  else
    echo "[KB-ERROR] ingest failed: $file" >&2
    # T8: retry hint
    echo "[KB-RETRY-HINT] 失败排查: (1) kb.py ingest \"$file\" --domain \"$domain\" --tags docsyn-auto 手动重跑; (2) 检查 domain 是否在 tacit-kb config 白名单; (3) 检查文件 frontmatter 格式 (需 --- ... ---)" >&2
    return 1
  fi

  # 2. compile → wiki (v4.3: hint 式而非自动，因 compile 是 AI-in-the-loop)
  # 2a. auto-MOC 同步（T12: 升 fatal, 去 || warn 软依赖）
  if ! $KB_CLI moc-sync --force 2>&1 | tail -3; then
    echo "[FATAL] moc-sync failed — KB MOC 不一致，终止后续流程" >&2
    exit 1
  fi

  # 2b. 打印 hint 让主 AI 在 session 内主动编译（compile 需要 LLM prepare→write，脚本无法自动）
  local uncompiled_count
  uncompiled_count=$(KB_COMPILE_CHECK=1 $KB_CLI compile --all 2>&1 | head -1 | grep -oE '[0-9]+' | head -1)
  if [[ -n "$uncompiled_count" && "$uncompiled_count" -gt 0 ]]; then
    echo "[KB-COMPILE-HINT] $uncompiled_count 个 raw 未编译 (含刚 ingest 的 $(basename "$file"))"
    echo "[KB-COMPILE-HINT] Run: bash kb-compile-sweep.sh (unified entry: --dry-run to preview, --ratify for ratify list)"
  else
    echo "[KB-OK] 无未编译 raw (此 domain 已全部编译)"
  fi

  # 3. hint（仅打印，不触发 write——尊重 R1 CTO 实时 extract 铁律）
  if [[ -n "$hint" ]]; then
    echo "[KB-HINT] 建议 CTO 手动运行: kb.py extract --type $hint --domain $domain --write"
  fi
}

auto_push_staging() {
  # Optional: trigger config-export.sh after ingest to push KB changes to staging.
  # In multi-host sync-ops setups this ensures the remote host picks up new KB entries.
  # fail-soft: if config-export.sh not found or fails → WARN only, do not abort.
  local export_sh="$HOME/.claude/scripts/config-export.sh"
  if [[ ! -x "$export_sh" ]]; then
    echo "[KB-PUSH-WARN] config-export.sh not found or not executable, skipping auto-push staging"
    return 0
  fi
  echo "[KB-PUSH] auto push staging (config-export.sh)"
  if "$export_sh" 2>&1 | tail -3; then
    echo "[KB-PUSH] staging push OK"
  else
    echo "[KB-PUSH-WARN] config-export.sh failed. Run manually: ~/.claude/scripts/config-export.sh"
  fi
}

main() {
  [[ $# -lt 2 ]] && usage

  if [[ "$1" == "--batch" ]]; then
    shift
    [[ $# -lt 2 ]] && usage
    local project="$1" domain="$2"
    shift 2
    local hint=""
    [[ "${1:-}" == "--hint" && -n "${2:-}" ]] && hint="$2"

    # 从 docsyn-state 获取 touched 文件
    local files=$("$STATE_SH" status "$project" 2>/dev/null | tail -n +2)
    [[ -z "$files" ]] && { echo "[KB-BATCH] no touched files for $project"; exit 0; }

    local count=0
    while IFS= read -r f; do
      [[ -z "$f" ]] && continue
      ingest_one "$f" "$domain" "$hint" || true  # 失败继续不 abort
      count=$((count + 1))
    done <<< "$files"
    echo "[KB-BATCH] processed $count files"
  else
    # 单文件模式
    local file="$1" domain="$2"
    shift 2
    local hint=""
    [[ "${1:-}" == "--hint" && -n "${2:-}" ]] && hint="$2"
    ingest_one "$file" "$domain" "$hint"
  fi

  # P8-E1 sprint 11: ingest 后强制 wakeup cache 失效 (下次 wakeup 重建内居)
  local _cache_dir
  _cache_dir="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI/Claude/knowledge-base/.context"
  rm -f "${_cache_dir}/wakeup-cache.md"

  # 末尾自动 push staging (R11 律物理化, v9.3 ship)
  auto_push_staging
}

main "$@"
