#!/bin/bash
# doc-sync-check.sh — Stop hook: 检测本次会话是否修改了关键配置文件但未更新文档
# v2: 扩大检测范围 + 子文档检测 + iCloud 备份同步检测
# 如果检测到，提醒 CTO 执行 /doc-sync

ICLOUD="$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI"

# 关键配置文件列表（修改这些文件意味着工程变更）
CONFIG_FILES=(
  "$HOME/.openclaw/openclaw.json"
  "$HOME/.openclaw/workspace/SOUL.md"
  "$HOME/.openclaw/workspace/AGENTS.md"
  "$HOME/.openclaw/workspace/TOOLS.md"
  "$HOME/.openclaw/workspace/SKILL_ROUTER.md"
  "$HOME/.openclaw/workspace/IDENTITY.md"
  "$HOME/.openclaw/workspace/USER.md"
  "$HOME/.openclaw/workspace/MEMORY.md"
  "$HOME/.openclaw/workspace/HEARTBEAT.md"
  "$HOME/.openclaw/cron/jobs.json"
  "$HOME/.claude/CLAUDE.md"
  "$HOME/.claude/settings.json"
  "$HOME/.claude/skills/shelf/doc-sync/SKILL.md"
)

# Tier 1 文档文件（每次工程变更都必须更新）
TIER1_DOCS=(
  "$ICLOUD/Claude/DOC_GUIDE.md"
  "$ICLOUD/clawdbot-setup/DOC_GUIDE.md"
  "$ICLOUD/OPENCLAW_SELFCHANGELOG.md"
  "$ICLOUD/Claude/04-AI系统/README.md"
)

# iCloud 备份映射（平行数组，兼容 bash 3.2）
BACKUP_SRC=(
  "$HOME/.openclaw/openclaw.json"
  "$HOME/.openclaw/cron/jobs.json"
  "$HOME/.claude/settings.json"
  "$HOME/.claude/skills/shelf/doc-sync/SKILL.md"
)
BACKUP_DST=(
  "$ICLOUD/Claude/Skills_MCP_BK/openclaw.json"
  "$ICLOUD/Claude/Skills_MCP_BK/cron/jobs.json"
  "$ICLOUD/Claude/Claude Skills/settings.json"
  "$ICLOUD/Claude/Claude Skills/doc-sync/SKILL.md"
)

# 获取 15 分钟前的时间戳（粗略匹配本次会话）
if [[ "$(uname)" == "Darwin" ]]; then
  THRESHOLD=$(date -v-15M +%s)
else
  THRESHOLD=$(date -d '15 minutes ago' +%s)
fi

# 检测是否有配置文件在本次会话期间被修改
MODIFIED=()
for f in "${CONFIG_FILES[@]}"; do
  if [[ -f "$f" ]]; then
    MOD=$(stat -f %m "$f" 2>/dev/null || stat -c %Y "$f" 2>/dev/null)
    if [[ "$MOD" -gt "$THRESHOLD" ]]; then
      MODIFIED+=("$(basename "$f")")
    fi
  fi
done

# 如果没有配置文件被修改，静默退出
if [[ ${#MODIFIED[@]} -eq 0 ]]; then
  exit 0
fi

# 检测 Tier 1 文档是否全部更新
STALE_DOCS=()
for doc in "${TIER1_DOCS[@]}"; do
  if [[ -f "$doc" ]]; then
    DOC_MOD=$(stat -f %m "$doc" 2>/dev/null || stat -c %Y "$doc" 2>/dev/null)
    if [[ "$DOC_MOD" -lt "$THRESHOLD" ]]; then
      STALE_DOCS+=("$(basename "$doc")")
    fi
  else
    STALE_DOCS+=("$(basename "$doc") [不存在]")
  fi
done

# 检测 iCloud 备份是否同步
STALE_BACKUPS=()
for i in "${!BACKUP_SRC[@]}"; do
  src="${BACKUP_SRC[$i]}"
  dst="${BACKUP_DST[$i]}"
  if [[ -f "$src" ]]; then
    SRC_MOD=$(stat -f %m "$src" 2>/dev/null || stat -c %Y "$src" 2>/dev/null)
    if [[ "$SRC_MOD" -gt "$THRESHOLD" ]]; then
      # 源文件被修改了，检查备份是否也更新
      if [[ -f "$dst" ]]; then
        DST_MOD=$(stat -f %m "$dst" 2>/dev/null || stat -c %Y "$dst" 2>/dev/null)
        if [[ "$DST_MOD" -lt "$SRC_MOD" ]]; then
          STALE_BACKUPS+=("$(basename "$src")")
        fi
      else
        STALE_BACKUPS+=("$(basename "$src") [备份不存在]")
      fi
    fi
  fi
done

# 检测 iCloud 注册目录是否存在
REGISTERED_DIRS=("01-内容生产" "02-菜鸟KA" "03-FINANCE" "04-AI系统" "05-技能库" "06-调研报告" "记忆库")
MISSING_DIRS=()
for d in "${REGISTERED_DIRS[@]}"; do
  if [[ ! -d "$ICLOUD/Claude/$d" ]]; then
    MISSING_DIRS+=("$d")
  fi
done

# 输出结果
OUTPUT=""

if [[ ${#STALE_DOCS[@]} -gt 0 ]]; then
  DOCS_LIST=$(IFS=', '; echo "${STALE_DOCS[*]}")
  MODIFIED_LIST=$(IFS=', '; echo "${MODIFIED[*]}")
  OUTPUT+="⚠️ 配置变更 ($MODIFIED_LIST) 但文档未同步: $DOCS_LIST"
fi

if [[ ${#STALE_BACKUPS[@]} -gt 0 ]]; then
  BACKUPS_LIST=$(IFS=', '; echo "${STALE_BACKUPS[*]}")
  [[ -n "$OUTPUT" ]] && OUTPUT+=$'\n'
  OUTPUT+="⚠️ iCloud 备份未同步: $BACKUPS_LIST"
fi

if [[ ${#MISSING_DIRS[@]} -gt 0 ]]; then
  MISSING_LIST=$(IFS=', '; echo "${MISSING_DIRS[*]}")
  [[ -n "$OUTPUT" ]] && OUTPUT+=$'\n'
  OUTPUT+="⚠️ iCloud 注册目录缺失: $MISSING_LIST"
fi

if [[ -n "$OUTPUT" ]]; then
  echo "$OUTPUT"
  echo "请执行 /doc-sync"
fi
