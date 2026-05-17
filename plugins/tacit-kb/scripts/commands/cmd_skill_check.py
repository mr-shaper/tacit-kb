"""skill-check — upstream 版本追踪 + 魔改保护升级"""

import base64
import json
import subprocess
import shutil
import datetime
from pathlib import Path

SHELF_DIR = Path.home() / ".claude" / "skills" / "shelf"
BACKUP_DIR = Path.home() / ".claude" / "skills" / "backups"
BACKUP_EXCLUDES = {'.git', 'node_modules', '__pycache__', 'venv', '.venv'}
MIN_DISK_MB = 500


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------

def _extract_path(f) -> str:
    """兼容 modified_files 旧格式（str）和新格式（dict with 'path' key）"""
    if isinstance(f, dict):
        return f.get("path", str(f))
    return str(f)


def _find_upstream_skills() -> list:
    """扫描所有有 .upstream.json 的 skill"""
    results = []
    if not SHELF_DIR.exists():
        return results
    for skill_dir in sorted(SHELF_DIR.iterdir()):
        upstream_file = skill_dir / ".upstream.json"
        if upstream_file.exists():
            try:
                data = json.loads(upstream_file.read_text(encoding="utf-8"))
                data["_skill_name"] = skill_dir.name
                data["_skill_dir"] = skill_dir
                data["_upstream_file"] = upstream_file
                results.append(data)
            except (json.JSONDecodeError, OSError):
                pass
    return results


def _gh_latest_commit(source: str, branch: str = "main") -> tuple:
    """用 GitHub API 获取最新 commit SHA + date。返回 (sha, date, error)"""
    # source 格式: "owner/repo"
    try:
        result = subprocess.run(
            ["gh", "api", f"repos/{source}/commits/{branch}",
             "--jq", '.sha + " " + .commit.committer.date'],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode != 0:
            return (None, None, result.stderr.strip())
        parts = result.stdout.strip().split(" ", 1)
        if len(parts) >= 1:
            return (parts[0], parts[1] if len(parts) > 1 else "", None)
        return (None, None, "unexpected output")
    except FileNotFoundError:
        return (None, None, "gh CLI not installed")
    except subprocess.TimeoutExpired:
        return (None, None, "timeout")


def _verify_branch(source: str, branch: str) -> str:
    """验证 branch 存在，不存在时尝试 main/master fallback。返回实际可用 branch 或 None"""
    for b in [branch, "main", "master"]:
        try:
            result = subprocess.run(
                ["gh", "api", f"repos/{source}/branches/{b}"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                return b
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
    return None


# ---------------------------------------------------------------------------
# T4: 备份系统
# ---------------------------------------------------------------------------

def _do_backup(skill_info: dict) -> Path:
    """备份 skill 到 ~/.claude/skills/backups/{name}/{timestamp}/

    Pre-flight 检查磁盘空间（>= 500MB）。
    返回 backup_dir Path，失败时返回 None。
    """
    name = skill_info["_skill_name"]
    skill_dir = skill_info["_skill_dir"]
    upstream_file = skill_info["_upstream_file"]

    # Pre-flight: 磁盘空间检查
    usage = shutil.disk_usage(str(Path.home()))
    free_mb = usage.free / (1024 * 1024)
    if free_mb < MIN_DISK_MB:
        print(f"❌ 磁盘空间不足（剩余 {free_mb:.0f}MB，需要 {MIN_DISK_MB}MB）")
        return None

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = BACKUP_DIR / name / timestamp
    backup_dir.mkdir(parents=True, exist_ok=True)

    try:
        shutil.copytree(
            skill_dir, backup_dir,
            ignore=shutil.ignore_patterns(*BACKUP_EXCLUDES),
            dirs_exist_ok=True
        )
        # 同时备份 .upstream.json（copytree 不含隐藏文件时确保包含）
        if upstream_file.exists():
            shutil.copy2(upstream_file, backup_dir / ".upstream.json")
    except (shutil.Error, OSError) as e:
        print(f"❌ 备份失败: {e}")
        return None

    print(f"  📋 备份完成: {backup_dir}")
    print(f"  💡 回滚命令: $KB skill-check {name} --rollback {timestamp}")
    return backup_dir


# ---------------------------------------------------------------------------
# T5: --rollback 命令
# ---------------------------------------------------------------------------

def _do_rollback(skill_name: str, timestamp: str = None):
    """回滚 skill 到指定备份。timestamp=None 时列出所有备份。"""
    backup_root = BACKUP_DIR / skill_name

    if timestamp is None or timestamp == "list":
        # 列出所有备份（倒序 = 最新在前）
        if not backup_root.exists():
            print(f"ℹ️  {skill_name} 没有任何备份")
            return
        backups = sorted(
            [d for d in backup_root.iterdir() if d.is_dir()],
            key=lambda d: d.name,
            reverse=True
        )
        if not backups:
            print(f"ℹ️  {skill_name} 没有任何备份")
            return
        print(f"📦 {skill_name} 的备份列表（最新在前）:")
        for b in backups:
            print(f"  {b.name}  →  $KB skill-check {skill_name} --rollback {b.name}")
        return

    # 恢复到指定 timestamp
    backup_path = backup_root / timestamp
    if not backup_path.exists():
        print(f"❌ 备份不存在: {backup_path}")
        return

    skill_dir = SHELF_DIR / skill_name
    print(f"🔄 正在回滚 {skill_name} → {timestamp} ...")

    try:
        if skill_dir.exists():
            shutil.rmtree(skill_dir)
        shutil.copytree(backup_path, skill_dir)

        # 恢复 .upstream.json（如果备份中有）
        upstream_backup = backup_path / ".upstream.json"
        if upstream_backup.exists():
            shutil.copy2(upstream_backup, skill_dir / ".upstream.json")

        print(f"✅ {skill_name} 已回滚到备份 {timestamp}")
    except (shutil.Error, OSError) as e:
        print(f"❌ 回滚失败: {e}")


# ---------------------------------------------------------------------------
# T6: --diff 和 --show-changelog
# ---------------------------------------------------------------------------

def _show_diff(skill_info: dict):
    """显示 upstream 相对于已安装版本的变更文件列表。"""
    name = skill_info["_skill_name"]
    source = skill_info.get("source", "")
    branch = skill_info.get("branch", "main")
    installed = skill_info.get("installed_commit", "baseline-unknown")

    if not source or source == "unknown":
        print(f"❌ {name} 的 source 未知，无法获取 diff")
        return

    # Pre-flight: 验证 branch
    actual_branch = _verify_branch(source, branch)
    if not actual_branch:
        print(f"❌ 无法访问 {source}，分支 {branch} 不存在且 fallback 失败")
        return
    if actual_branch != branch:
        print(f"  ⚠️  branch '{branch}' 不存在，使用 '{actual_branch}'")
        branch = actual_branch

    try:
        if installed and installed != "baseline-unknown":
            # 有已安装 commit，比较差异文件
            result = subprocess.run(
                ["gh", "api", f"repos/{source}/compare/{installed}...{branch}",
                 "--jq", '.files[] | .filename + " " + .status'],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0 and result.stdout.strip():
                print(f"📂 {name} 变更文件（{installed[:8]}...{branch}）:")
                for line in result.stdout.strip().splitlines():
                    print(f"  {line}")
            elif result.returncode == 0:
                print(f"✅ {name} 没有文件变更")
            else:
                print(f"⚠️  无法获取 diff: {result.stderr.strip()}")
        else:
            # baseline-unknown，显示最近 10 条 commit
            print(f"⚠️  {name} 安装版本未知（baseline-unknown），显示最近 10 条 commit:")
            result = subprocess.run(
                ["gh", "api", f"repos/{source}/commits",
                 "--jq", '.[0:10] | .[] | .sha[0:8] + " " + .commit.message',
                 "-f", "per_page=10"],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0 and result.stdout.strip():
                for line in result.stdout.strip().splitlines():
                    print(f"  {line}")
            else:
                print(f"  无法获取 commit 列表: {result.stderr.strip()}")
    except FileNotFoundError:
        print("❌ gh CLI 未安装")
    except subprocess.TimeoutExpired:
        print("❌ GitHub API 请求超时")


def _show_changelog(skill_info: dict):
    """显示 upstream 的更新日志（CHANGELOG.md / CHANGES.md / releases / recent commits）。"""
    name = skill_info["_skill_name"]
    source = skill_info.get("source", "")
    branch = skill_info.get("branch", "main")

    if not source or source == "unknown":
        print(f"❌ {name} 的 source 未知，无法获取 changelog")
        return

    # Pre-flight: 验证 branch
    actual_branch = _verify_branch(source, branch)
    if not actual_branch:
        print(f"❌ 无法访问 {source}")
        return
    if actual_branch != branch:
        branch = actual_branch

    def _try_file(filename: str) -> bool:
        """尝试从 repo 获取指定文件内容，返回是否成功"""
        try:
            result = subprocess.run(
                ["gh", "api", f"repos/{source}/contents/{filename}",
                 "--jq", ".content"],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0 and result.stdout.strip():
                raw = result.stdout.strip().strip('"').replace("\\n", "\n")
                try:
                    decoded = base64.b64decode(raw).decode("utf-8", errors="replace")
                except Exception:
                    decoded = raw
                lines = decoded.splitlines()[:50]
                print(f"📋 {name} {filename} (前 50 行):")
                for line in lines:
                    print(f"  {line}")
                return True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        return False

    # 依次尝试 CHANGELOG.md → CHANGES.md → releases → recent commits
    if _try_file("CHANGELOG.md"):
        return
    if _try_file("CHANGES.md"):
        return

    # 尝试 latest release
    try:
        result = subprocess.run(
            ["gh", "api", f"repos/{source}/releases/latest", "--jq", ".body"],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0 and result.stdout.strip() not in ("", "null"):
            print(f"🚀 {name} 最新 Release 说明:")
            for line in result.stdout.strip().splitlines():
                print(f"  {line}")
            return
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # fallback: 最近 5 条 commit
    print(f"ℹ️  {name} 没有 CHANGELOG/Release，显示最近 5 条 commit:")
    try:
        result = subprocess.run(
            ["gh", "api", f"repos/{source}/commits",
             "--jq", '.[0:5] | .[] | .sha[0:8] + " " + .commit.message',
             "-f", "per_page=5"],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0:
            for line in result.stdout.strip().splitlines():
                print(f"  {line}")
        else:
            print(f"  无法获取: {result.stderr.strip()}")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        print("  gh CLI 不可用或超时")


# ---------------------------------------------------------------------------
# T4: 升级（重构备份逻辑 + T7: 魔改拒绝）
# ---------------------------------------------------------------------------

def _do_upgrade(skill_info: dict):
    """升级单个 skill（魔改保护 + 永久备份）"""
    name = skill_info["_skill_name"]
    source = skill_info.get("source", "")
    branch = skill_info.get("branch", "main")
    local_mod = skill_info.get("local_modifications", False)
    modified_files = skill_info.get("modified_files", [])
    skill_dir = skill_info["_skill_dir"]
    upstream_file = skill_info["_upstream_file"]

    if source == "unknown-fork":
        print(f"❌ {name} 的 upstream 来源未知，无法自动升级")
        return

    # 获取最新版本
    sha, date, err = _gh_latest_commit(source, branch)
    if err:
        print(f"❌ 无法连接 GitHub: {err}")
        return

    installed = skill_info.get("installed_commit", "")
    if sha and sha[:8] == installed[:8]:
        print(f"✅ {name} 已是最新版本 ({sha[:8]})")
        return

    print(f"📦 准备升级 {name}: {installed[:8] if installed else 'unknown'} → {sha[:8]}")

    # T7: 魔改拒绝逻辑（不再是"备份后等 --force"，直接拒绝）
    if local_mod and not skill_info.get("_force"):
        print(f"🛑 {name}: 检测到本地魔改，不支持自动升级")
        if modified_files:
            paths = ', '.join(_extract_path(f) for f in modified_files)
            print(f"   魔改文件: {paths}")
        added = skill_info.get("added_files", [])
        if added:
            added_paths = ', '.join(_extract_path(f) for f in added)
            print(f"   新增文件: {added_paths}")
        print(f"   请 case by case 手动处理")
        print(f"   💡 用 --diff 查看 upstream 变更，--show-changelog 查看更新日志")
        return

    # T4: 永久备份（替换原来的 /tmp 备份）
    backup_dir = _do_backup(skill_info)
    if backup_dir is None:
        print(f"❌ 备份失败，升级中止")
        return

    # 执行升级: clone → copy → cleanup
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        clone_cmd = ["git", "clone", "--depth", "1", "--branch", branch,
                     f"https://github.com/{source}.git", tmpdir]
        result = subprocess.run(clone_cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            print(f"❌ git clone 失败: {result.stderr.strip()}")
            return

        # 保留 .upstream.json
        upstream_backup = json.loads(upstream_file.read_text(encoding="utf-8"))

        # 复制新文件（排除 .git）
        for item in Path(tmpdir).iterdir():
            if item.name == ".git":
                continue
            dst = skill_dir / item.name
            if item.is_dir():
                if dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(item, dst)
            else:
                shutil.copy2(item, dst)

        # 更新 .upstream.json
        upstream_backup["installed_commit"] = sha
        upstream_backup["installed_date"] = datetime.date.today().isoformat()
        upstream_backup["last_checked"] = datetime.date.today().isoformat()
        if local_mod:
            upstream_backup["local_modifications"] = False
            upstream_backup["modified_files"] = []
            upstream_backup["notes"] = f"升级自 {installed[:8] if installed else 'unknown'}, 本地改动已备份"
        upstream_file.write_text(json.dumps(upstream_backup, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print(f"✅ {name} 已升级到 {sha[:8]}")
        print(f"📋 原版本备份在: {backup_dir}")


# ---------------------------------------------------------------------------
# Official Skill 快照追踪
# ---------------------------------------------------------------------------

OFFICIAL_SKILLS = ['pdf', 'docx', 'xlsx', 'pptx']
OFFICIAL_SNAPSHOT_DIR = Path.home() / '.claude' / 'skills' / 'backups' / 'official-snapshots'


def _check_official(args):
    """快照对比追踪 Anthropic 官方 skill（pdf/docx/xlsx/pptx）"""
    update_snapshot = getattr(args, 'update_snapshot', False)
    OFFICIAL_SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

    for name in OFFICIAL_SKILLS:
        current_file = SHELF_DIR / name / 'SKILL.md'
        snapshot_file = OFFICIAL_SNAPSHOT_DIR / name / 'SKILL.md'

        if not current_file.exists():
            print(f"  ⚠️  {name}: SKILL.md 不存在 ({current_file})")
            continue

        if update_snapshot:
            # 强制覆盖快照
            snapshot_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(current_file, snapshot_file)
            print(f"  📸 {name}: 快照已更新")
            continue

        if not snapshot_file.exists():
            # 首次运行，创建快照
            snapshot_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(current_file, snapshot_file)
            print(f"  📸 {name}: 首次快照已保存")
        else:
            # 对比当前与快照
            current_text = current_file.read_text(encoding='utf-8', errors='replace')
            snapshot_text = snapshot_file.read_text(encoding='utf-8', errors='replace')

            if current_text == snapshot_text:
                print(f"  ✅ {name}: 未变更")
            else:
                current_size = current_file.stat().st_size
                snapshot_size = snapshot_file.stat().st_size
                print(f"  ⚠️  {name}: SKILL.md 自上次快照以来已变更")
                print(f"      快照大小: {snapshot_size} bytes  当前大小: {current_size} bytes")
                # 找出第一行差异
                current_lines = current_text.splitlines()
                snapshot_lines = snapshot_text.splitlines()
                for i, (c_line, s_line) in enumerate(zip(current_lines, snapshot_lines), 1):
                    if c_line != s_line:
                        print(f"      首行差异 (第 {i} 行):")
                        print(f"        快照: {s_line[:80]}")
                        print(f"        当前: {c_line[:80]}")
                        break
                else:
                    # 行数不同但已有行相同
                    print(f"      行数变化: 快照 {len(snapshot_lines)} 行 → 当前 {len(current_lines)} 行")
                print(f"      💡 如需接受此变更: $KB skill-check --check-official --update-snapshot")

    if not update_snapshot:
        print()
        print("官方 skill 快照路径:", OFFICIAL_SNAPSHOT_DIR)


# ---------------------------------------------------------------------------
# 主命令入口
# ---------------------------------------------------------------------------

def cmd_skill_check(args):
    """检查 upstream skill 版本状态（含 --rollback / --diff / --show-changelog / --dry-run / --check-official）"""
    # --check-official 模式：优先处理，直接返回
    if getattr(args, 'check_official', False):
        _check_official(args)
        return

    # 读取新参数，兼容旧调用（getattr 防止 AttributeError）
    rollback = getattr(args, "rollback", None)
    show_diff = getattr(args, "diff", False)
    show_changelog = getattr(args, "show_changelog", False)
    dry_run = getattr(args, "dry_run", False)

    # T5: --rollback 模式
    if rollback is not None:
        if not args.name or args.name == "--all":
            print("❌ --rollback 需要指定 skill 名称")
            return
        _do_rollback(args.name, None if rollback == "list" else rollback)
        return

    skills = _find_upstream_skills()

    if not skills:
        print("ℹ️  没有找到任何有 .upstream.json 的 skill")
        return

    # 单个 skill 检查
    if args.name and args.name != "--all":
        skills = [s for s in skills if s["_skill_name"] == args.name]
        if not skills:
            print(f"❌ skill '{args.name}' 没有 .upstream.json")
            return

    # T6: --diff 模式
    if show_diff:
        if not args.name or args.name == "--all":
            print("❌ --diff 需要指定 skill 名称")
            return
        _show_diff(skills[0])
        return

    # T6: --show-changelog 模式
    if show_changelog:
        if not args.name or args.name == "--all":
            print("❌ --show-changelog 需要指定 skill 名称")
            return
        _show_changelog(skills[0])
        return

    # --upgrade 模式
    if args.upgrade:
        if not args.name or args.name == "--all":
            print("❌ --upgrade 需要指定 skill 名称")
            return
        if dry_run:
            s = skills[0]
            name = s["_skill_name"]
            source = s.get("source", "unknown")
            branch = s.get("branch", "main")
            local_mod = s.get("local_modifications", False)
            modified_files = s.get("modified_files", [])
            added_files = s.get("added_files", [])
            sha, date, err = _gh_latest_commit(source, branch)
            up_to_date = sha and sha[:8] == s.get("installed_commit", "")[:8]
            print(f"🔍 [DRY-RUN] 升级预览: {name}")
            print(f"  source: {source} ({branch})")
            print(f"  installed: {s.get('installed_commit', 'unknown')[:8]}")
            print(f"  latest: {sha[:8] if sha else '获取失败'}")
            if up_to_date:
                print(f"  ✅ 已是最新")
            elif local_mod:
                print(f"  🛑 有魔改，将拒绝升级")
                print(f"     魔改文件: {', '.join(f['path'] for f in modified_files)}")
                if added_files:
                    print(f"     新增文件: {', '.join(f['path'] for f in added_files)}")
            else:
                print(f"  📦 将执行升级 → {sha[:8] if sha else '?'}")
            print(f"  [DRY-RUN 不执行任何操作]")
            return
        skills[0]["_force"] = getattr(args, "force", False)
        _do_upgrade(skills[0])
        return

    # T7: --dry-run 模式（走完检查，只打印不执行写操作）
    if dry_run:
        print(f"🔍 [DRY-RUN] 检查 {len(skills)} 个 upstream skill...")
        print()
        for s in skills:
            name = s["_skill_name"]
            source = s.get("source", "unknown")
            branch = s.get("branch", "main")
            installed = s.get("installed_commit", "unknown")
            local_mod = s.get("local_modifications", False)
            modified_files = s.get("modified_files", [])

            sha, date, err = _gh_latest_commit(source, branch)
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = BACKUP_DIR / name / timestamp

            if err:
                print(f"  {name}: 检查失败 ({err})")
                continue

            up_to_date = sha and sha[:8] == installed[:8]
            mod_tag = " [魔改]" if local_mod else ""
            baseline_warn = " ⚠️ installed_commit=baseline-unknown，升级后无法精确 diff" if installed in ("baseline-unknown", "unknown", "") else ""

            if up_to_date:
                print(f"  {name}: ✅ 已是最新 ({sha[:8]}){mod_tag}")
            else:
                print(f"  {name}: ⚠️  有新版本 {sha[:8]} (当前: {installed[:8] if len(installed) >= 8 else installed}){mod_tag}")
                if local_mod:
                    paths = ', '.join(_extract_path(f) for f in modified_files)
                    print(f"    魔改文件: {paths}")
                    print(f"    [DRY-RUN] 将拒绝升级（魔改保护，需手动处理）")
                else:
                    print(f"    [DRY-RUN] 将备份到: {backup_path}")
                    print(f"    [DRY-RUN] 将从 github.com/{source} clone 并覆盖安装")
                if baseline_warn:
                    print(f"    {baseline_warn}")
        print()
        print("[DRY-RUN] 以上为预演，未执行任何写操作")
        return

    # 检查模式（原有逻辑不变）
    print(f"🔍 检查 {len(skills)} 个 upstream skill...")
    print()

    has_updates = False
    skipped_count = 0
    for s in skills:
        name = s["_skill_name"]
        source = s.get("source", "unknown")
        branch = s.get("branch", "main")
        installed = s.get("installed_commit", "unknown")[:8]
        local_mod = s.get("local_modifications", False)
        last_checked = s.get("last_checked", "never")

        # honor skip_skill_check flag (<user> 钦定本地不升级)
        if s.get("skip_skill_check", False):
            if not args.quiet:
                print(f"  🔒 SKIPPED (<user> 钦定本地不升级): {name}")
            skipped_count += 1
            continue

        if args.quiet:
            # quiet 模式只输出有更新的
            sha, date, err = _gh_latest_commit(source, branch)
            if err:
                continue
            if sha and not sha.startswith(installed.replace("unknown", "")):
                print(f"⚠️  {name}: {source} 有新版本 ({sha[:8]})")
                has_updates = True
            continue

        # 正常模式
        sha, date, err = _gh_latest_commit(source, branch)

        if err:
            status = f"🔴 检查失败: {err}"
        elif sha and sha[:8] == installed[:8]:
            status = "✅ 已是最新"
        elif sha:
            status = f"⚠️  有新版本: {sha[:8]} (当前: {installed})"
            has_updates = True
        else:
            status = "❓ 无法确定"

        mod_tag = " [魔改]" if local_mod else ""
        print(f"  {name:25s} {source:35s} {status}{mod_tag}")

        # 更新 last_checked
        upstream_file = s["_upstream_file"]
        try:
            data = json.loads(upstream_file.read_text(encoding="utf-8"))
            data["last_checked"] = datetime.date.today().isoformat()
            upstream_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (json.JSONDecodeError, OSError):
            pass

    if not args.quiet:
        print()
        stats_parts = []
        if has_updates:
            stats_parts.append("💡 有更新可用。用 `$KB skill-check <name> --upgrade` 升级（魔改 skill 直接拒绝，需手动处理）")
        else:
            stats_parts.append("✅ 所有 upstream skill 已是最新")
        if skipped_count:
            stats_parts.append(f"🔒 SKIPPED: {skipped_count}")
        print("  ".join(stats_parts))
