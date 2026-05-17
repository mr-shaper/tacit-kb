# Defense-in-Depth Engineering Laws

tacit-kb is built on a set of hard-won engineering principles (律, "laws") derived from real incidents. These are not guidelines — they are invariants that the codebase enforces.

---

## R17 — rm/mv KB Objects: Three-Layer Metadata Cache Sync

**Trigger**: Any `rm -rf *.bak-*` or `mv/rename` operation on KB vault files.

**Law**: After removing or renaming KB physical objects, sync three metadata cache layers:
1. Grep wikilinks + sed-clean stale references
2. Clean dead links in `_MOC-INDEX.md`
3. Clean `.obsidian/workspace.json` `lastOpenFiles` (delete entries for rm; update paths for mv)

**Blood example**: v9.1 hotfix — P9 passed 2 verify rounds, user screenshot caught 14 stale `lastOpenFiles` entries pointing to deleted `wiki.bak-pre-link-fix-*` directories.

**Script**: `bash ~/.claude/scripts/kb-bak-cleanup.sh <vault> <pattern>`

---

## R18 — Atomic Write for Structured Files

**Trigger**: Any script writing to `settings.json`, dotfiles, fragment files, or structured JSON/YAML.

**Law (6 sub-rules)**:
1. Write to `mktemp` intermediate file (not directly to target)
2. `trap 'rm -f "$TMPFILE"' EXIT INT TERM HUP` — 4-signal cleanup
3. `[ ! -s "$TMPFILE" ]` size check — detect silent write failures
4. Validate: `jq empty` / `bash -n` / `yaml.safe_load` TMPFILE
5. `os.replace(TMPFILE, target)` — POSIX atomic rename(2)
6. Audit all sibling scripts when fixing one

**Blood example**: mini P0 incident — `echo "$new_content" > "$target"` non-atomic write → partial write during signal → USER + codepilot `settings.json` both invalid (jq parse error). Restored from `.bak`.

**Not applicable to**: Single-value state files (single number, single hash) — wrong value only loses one value, doesn't corrupt structure.

---

## R20 — iCloud daemon stuck: killall bird fix

**Trigger**: `brctl status com.apple.CloudDocs` shows `client:needs-sync` persisting >30min + bird PID CPU >50% for >1h.

**Law**: `killall bird` → launchd auto-respawns → verify new PID + caught-up timestamp.

**Three-layer verify**: `brctl status` foreground check / PID respawn (kill -0 old PID should fail) / last-sync timestamp delta.

**Blood example**: bird PID CPU 80.5% for 4+ hours, `oob-sync-ack` stuck → `killall` → new PID at 2.6% → last-sync 00:20→17:25, unclean=0.

---

## R13 v3.5 — grep+tail Order Law

**Trigger**: Any "grep + tail" combination in SOP commands.

**Law**: ALWAYS `grep <pattern> ... | tail -N`, NEVER `tail -N ... | grep <pattern>`.

**Why**: In sparse log files (hook-trace, staging queues), the target pattern may not appear in the last N lines. Filtering before truncating guarantees the pattern is found if it exists anywhere.

**Blood example**: `tail -100 hook-trace.log | grep r18-pattern-detect` — hook fires infrequently, 100 lines contain 0 hook entries → false "hook not registered" diagnosis.

---

## R24 — rsync --checksum (not --update) for Cross-Peer Sync

**Trigger**: Any `rsync` command for cross-machine plugin sync.

**Law**: Always use `rsync --checksum` (content-based comparison), never `rsync --update` (mtime-based).

**Why**: iCloud mtime is unreliable across machines (upload order + local cache refresh creates mtime skew). mtime-based sync overwrites newer local fixes with older remote files.

**Blood example**: 4 patches ship on machine A. Machine B runs `rsync -a --update`, iCloud mtime makes old files look newer → 100% revert of 4 patches, undetected for 6+ hours.

---

## R25 — mtime Watcher for Critical Files

**Trigger**: Shipping a critical fix to a file that could be silently reverted by sync.

**Law**: After shipping critical patches, write md5 baseline + cron watcher. Alert on baseline mismatch.

**cron PATH note**: macOS cron PATH does not include `/sbin` (where BSD `md5` lives). Script must `export PATH=/usr/local/bin:/usr/bin:/bin:/sbin` at top, and crontab entry should include `PATH=` prefix.

---

## General Principles

### Evidence Before Assertions
Any PASS/DONE claim requires running the verification command and pasting the output. "It should work" is not evidence.

### Exhaust Everything
Security scans must run all patterns. If 12 patterns are specified, run all 12. Running 3 and calling it done violates R5 exhaust law.

### Atomic Operations
File operations that update structured data must be atomic. No partial writes. No "write directly to target."

### Sibling Audit
When a bug is found in one script, audit all sibling scripts for the same pattern. If `script-A.sh` has non-atomic write, `script-B.sh` and `script-C.sh` likely have it too.
