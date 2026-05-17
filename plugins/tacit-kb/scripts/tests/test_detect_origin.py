"""Unit tests for detect_origin() — 5-path fallback function (Path 0 added s10 W2).

Run: python3 -m pytest tests/test_detect_origin.py -v
  or: cd ~/.claude/plugins/tacit-kb/scripts && python3 -m pytest tests/test_detect_origin.py -v
"""

import sys
import os
import json
import tempfile
import textwrap
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure the scripts dir is on path
sys.path.insert(0, str(Path(__file__).parent.parent))

from commands.cmd_ingest import detect_origin, OWN_ORGS, ORIGIN_ENUMS, dedup_frontmatter_origin


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_frontmatter_file(tmp_path, frontmatter_lines: list, body: str = "body content") -> Path:
    """Write a .md file with YAML frontmatter."""
    fm_block = "---\n" + "\n".join(frontmatter_lines) + "\n---\n" + body
    p = tmp_path / "test_skill.md"
    p.write_text(fm_block, encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Case 1: frontmatter explicit upstream: field → path-1 wins
# ---------------------------------------------------------------------------

def test_case1_frontmatter_upstream_field(tmp_path):
    """Source file frontmatter has 'upstream: foo/bar' → returns ('foo/bar', '')."""
    p = _write_frontmatter_file(tmp_path, ["upstream: foo/bar", "name: test-skill"])
    origin, url = detect_origin(str(p), str(p))
    assert origin == "foo/bar", f"Expected 'foo/bar', got '{origin}'"
    assert url == "", f"Expected empty url, got '{url}'"


# ---------------------------------------------------------------------------
# Case 2: source_path contains marketplace path fragment → path-2 wins
# (frontmatter has NO origin/upstream/fork_of field)
# ---------------------------------------------------------------------------

def test_case2_marketplace_path(tmp_path):
    """source_path contains 'plugins/cache/superpowers-marketplace/' → ('anthropic', '')."""
    # Write a plain file with no origin frontmatter
    p = tmp_path / "skill.md"
    p.write_text("---\nname: some-skill\n---\nbody", encoding="utf-8")
    # Use a fake source_path string that contains the marketplace fragment
    marketplace_path = str(tmp_path / "plugins/cache/superpowers-marketplace/some-skill/SKILL.md")
    origin, url = detect_origin(marketplace_path, marketplace_path)
    assert origin == "anthropic", f"Expected 'anthropic', got '{origin}'"
    assert url == "", f"Expected empty url, got '{url}'"


# ---------------------------------------------------------------------------
# Case 3: parent dir is git repo with third-party remote → ('upstream-fork', url)
# ---------------------------------------------------------------------------

def test_case3_git_remote_third_party(tmp_path):
    """Parent dir is git repo; remote URL belongs to third party → ('upstream-fork', url)."""
    p = tmp_path / "skill.md"
    p.write_text("---\nname: skill\n---\nbody", encoding="utf-8")

    third_party_url = "https://github.com/some-third-party/repo.git"
    git_output = f"origin\t{third_party_url} (fetch)\norigin\t{third_party_url} (push)\n"

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = git_output

    with patch("commands.cmd_ingest.subprocess.run", return_value=mock_result):
        origin, url = detect_origin(str(p), str(p))

    assert origin == "upstream-fork", f"Expected 'upstream-fork', got '{origin}'"
    assert url == third_party_url, f"Expected '{third_party_url}', got '{url}'"


# ---------------------------------------------------------------------------
# Case 4: non-git directory (git remote exits ≠ 0) → ('own', '')
# ---------------------------------------------------------------------------

def test_case4_non_git_dir_fallback(tmp_path):
    """Parent dir is NOT a git repo (exit code != 0) → fallback to ('own', '')."""
    p = tmp_path / "skill.md"
    p.write_text("---\nname: skill\n---\nbody", encoding="utf-8")

    mock_result = MagicMock()
    mock_result.returncode = 128  # git exits 128 when not in a git repo
    mock_result.stdout = ""

    with patch("commands.cmd_ingest.subprocess.run", return_value=mock_result):
        origin, url = detect_origin(str(p), str(p))

    assert origin == "own", f"Expected 'own', got '{origin}'"
    assert url == "", f"Expected empty url, got '{url}'"


# ---------------------------------------------------------------------------
# Bonus: own org remote → ('own', '') — path-3 hit but own org
# ---------------------------------------------------------------------------

def test_bonus_own_org_remote(tmp_path):
    """Remote URL belongs to OWN_ORGS → ('own', '')."""
    p = tmp_path / "skill.md"
    p.write_text("---\nname: skill\n---\nbody", encoding="utf-8")

    own_url = f"https://github.com/{OWN_ORGS[0]}/my-private-repo.git"
    git_output = f"origin\t{own_url} (fetch)\n"

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = git_output

    with patch("commands.cmd_ingest.subprocess.run", return_value=mock_result):
        origin, url = detect_origin(str(p), str(p))

    assert origin == "own", f"Expected 'own', got '{origin}'"
    assert url == "", f"Expected empty url, got '{url}'"


# ---------------------------------------------------------------------------
# Bonus: frontmatter origin: field (not upstream:) — still path-1
# ---------------------------------------------------------------------------

def test_bonus_frontmatter_origin_field(tmp_path):
    """Frontmatter has 'origin: anthropic' (explicit) → path-1 returns it as-is."""
    p = _write_frontmatter_file(tmp_path, ["origin: anthropic", "name: test"])
    origin, url = detect_origin(str(p), str(p))
    assert origin == "anthropic", f"Expected 'anthropic', got '{origin}'"
    assert url == ""


# ---------------------------------------------------------------------------
# Bonus: frontmatter path-1 overrides marketplace path (path-1 > path-2)
# ---------------------------------------------------------------------------

def test_bonus_frontmatter_overrides_marketplace(tmp_path):
    """Frontmatter upstream: wins even when source_path looks like marketplace."""
    p = tmp_path / "skill.md"
    p.write_text("---\nupstream: custom-source\n---\nbody", encoding="utf-8")
    fake_market = str(tmp_path / "plugins/cache/superpowers-marketplace/skill.md")
    # Write the frontmatter file at the given path (detect_origin reads from path arg)
    origin, url = detect_origin(str(p), fake_market)
    # path-1: reads from Path(path) = p, which has upstream: custom-source
    assert origin == "custom-source", f"Expected 'custom-source', got '{origin}'"
    assert url == ""


# ---------------------------------------------------------------------------
# Case 8: Path 0 codex-mapping.json hit → returns mapping value (highest priority)
# ---------------------------------------------------------------------------

def test_case8_path_0_mapping_hit(tmp_path):
    """Path 0: codex-mapping.json has 'darwin-skill' entry → returns mapping (origin, url)."""
    import commands.cmd_ingest as ci

    # Write mock codex-mapping.json to a tmp data dir
    mock_data_dir = tmp_path / "data"
    mock_data_dir.mkdir()
    mock_mapping = {
        "darwin-skill": {
            "origin": "upstream-codex",
            "origin_url": "https://github.com/alchaincyf/darwin-skill"
        }
    }
    mock_mapping_path = mock_data_dir / "codex-mapping.json"
    mock_mapping_path.write_text(json.dumps(mock_mapping), encoding="utf-8")

    # Source path: SKILL.md inside a darwin-skill directory
    skill_dir = tmp_path / "darwin-skill"
    skill_dir.mkdir()
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text("---\nname: darwin-skill\n---\nbody", encoding="utf-8")

    # Monkeypatch the _CODEX_MAPPING_PATH in the module
    original_path = ci._CODEX_MAPPING_PATH
    try:
        ci._CODEX_MAPPING_PATH = mock_mapping_path
        origin, url = detect_origin(str(skill_md), str(skill_md))
    finally:
        ci._CODEX_MAPPING_PATH = original_path

    assert origin == "upstream-codex", f"Expected 'upstream-codex', got '{origin}'"
    assert url == "https://github.com/alchaincyf/darwin-skill", f"Expected mapping URL, got '{url}'"


# ---------------------------------------------------------------------------
# Case 9: Path 2b — /.agents/skills/ path fragment → upstream-codex
# ---------------------------------------------------------------------------

def test_case9_path_2b_agents_skills(tmp_path):
    """source_path contains '/.agents/skills/' → ('upstream-codex', '')."""
    # Source path with .agents/skills/ fragment (no frontmatter origin, no codex mapping)
    agents_skill_path = "$HOME/.agents/skills/some-skill/SKILL.md"

    # Ensure codex mapping is empty (not found) so Path 0 is skipped
    import commands.cmd_ingest as ci
    original_path = ci._CODEX_MAPPING_PATH
    nonexistent_path = tmp_path / "nonexistent-codex-mapping.json"
    try:
        ci._CODEX_MAPPING_PATH = nonexistent_path
        origin, url = detect_origin(agents_skill_path, agents_skill_path)
    finally:
        ci._CODEX_MAPPING_PATH = original_path

    assert origin == "upstream-codex", f"Expected 'upstream-codex', got '{origin}'"
    assert url == "", f"Expected empty url, got '{url}'"


# ---------------------------------------------------------------------------
# Case 10: Path 2c — /.claude/plugins/ path fragment → plugin-managed
# ---------------------------------------------------------------------------

def test_case10_path_2c_plugins(tmp_path):
    """source_path contains '/.claude/plugins/' → ('plugin-managed', '')."""
    plugin_path = "$HOME/.claude/plugins/r17-hook-mp/hook.sh"

    # Ensure codex mapping is empty (not found) so Path 0 is skipped
    import commands.cmd_ingest as ci
    original_path = ci._CODEX_MAPPING_PATH
    nonexistent_path = tmp_path / "nonexistent-codex-mapping.json"
    try:
        ci._CODEX_MAPPING_PATH = nonexistent_path
        origin, url = detect_origin(plugin_path, plugin_path)
    finally:
        ci._CODEX_MAPPING_PATH = original_path

    assert origin == "plugin-managed", f"Expected 'plugin-managed', got '{origin}'"
    assert url == "", f"Expected empty url, got '{url}'"
