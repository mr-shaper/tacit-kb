"""Unit tests for skip_skill_check flag honor in cmd_skill_check.py

3 cases:
  A: .upstream.json 含 "skip_skill_check": true  → 输出 SKIPPED, 不进 ⚠️/❌
  B: .upstream.json 含 "skip_skill_check": false  → 正常 check 行为
  C: .upstream.json 不含字段                      → 默认 False, 正常 check 行为
"""

import io
import json
import sys
import types
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure the scripts directory is on sys.path so commands module is importable
SCRIPTS_DIR = Path(__file__).parent.parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from commands.cmd_skill_check import cmd_skill_check, SHELF_DIR, BACKUP_DIR


def _make_args(**kwargs):
    """Build a minimal argparse-like Namespace for cmd_skill_check."""
    defaults = {
        "name": None,
        "upgrade": False,
        "force": False,
        "quiet": False,
        "rollback": None,
        "diff": False,
        "show_changelog": False,
        "dry_run": False,
        "check_official": False,
        "update_snapshot": False,
    }
    defaults.update(kwargs)
    ns = types.SimpleNamespace(**defaults)
    return ns


def _make_skill_entry(skill_name: str, skip_skill_check=None) -> dict:
    """Build a minimal skill info dict as returned by _find_upstream_skills."""
    d = {
        "_skill_name": skill_name,
        "_skill_dir": Path(f"/tmp/fake-shelf/{skill_name}"),
        "_upstream_file": Path(f"/tmp/fake-shelf/{skill_name}/.upstream.json"),
        "source": "fakeowner/fakerepo",
        "branch": "main",
        "installed_commit": "aabbccdd11223344",
        "local_modifications": False,
        "modified_files": [],
    }
    if skip_skill_check is not None:
        d["skip_skill_check"] = skip_skill_check
    return d


class TestSkipSkillCheckFlag(unittest.TestCase):

    def _run_check(self, skills, args_kwargs=None):
        """
        Patch _find_upstream_skills + _gh_latest_commit, capture stdout,
        run cmd_skill_check, return printed lines.
        """
        args = _make_args(**(args_kwargs or {}))

        # Fake GitHub response: newer SHA (different from installed "aabbccdd…") → triggers "has update"
        fake_sha = "deadbeef99999999"  # different prefix from installed "aabbccdd" → ⚠️

        def fake_gh(source, branch="main"):
            return (fake_sha, "2026-01-01T00:00:00Z", None)

        # Patch .upstream.json writes so we don't touch real FS
        def fake_write(text, encoding="utf-8"):
            pass

        for s in skills:
            s["_upstream_file"] = MagicMock()
            s["_upstream_file"].read_text.return_value = json.dumps({
                "last_checked": "2026-01-01"
            })
            s["_upstream_file"].write_text = fake_write

        captured = io.StringIO()
        with patch("commands.cmd_skill_check._find_upstream_skills", return_value=skills), \
             patch("commands.cmd_skill_check._gh_latest_commit", side_effect=fake_gh), \
             patch("sys.stdout", captured):
            cmd_skill_check(args)

        return captured.getvalue()

    # ------------------------------------------------------------------
    # Case A: skip_skill_check = true
    # ------------------------------------------------------------------
    def test_case_a_skip_true_outputs_skipped(self):
        """When skip_skill_check=True, the skill line must contain SKIPPED."""
        skill = _make_skill_entry("video-wrapper", skip_skill_check=True)
        output = self._run_check([skill])
        self.assertIn("SKIPPED", output, f"Expected SKIPPED in output:\n{output}")
        self.assertIn("video-wrapper", output)

    def test_case_a_skip_true_not_in_update_bucket(self):
        """When skip_skill_check=True, the skill must NOT appear in ⚠️ update output."""
        skill = _make_skill_entry("video-wrapper", skip_skill_check=True)
        output = self._run_check([skill])
        # The ⚠️ update line format includes the source "fakeowner/fakerepo"
        lines_with_update = [l for l in output.splitlines() if "⚠️" in l and "fakeowner/fakerepo" in l]
        self.assertEqual(len(lines_with_update), 0,
                         f"Skipped skill should NOT appear in ⚠️ update lines:\n{output}")

    def test_case_a_skipped_counter_in_stats(self):
        """When skip_skill_check=True, stats line must include 🔒 SKIPPED: 1."""
        skill = _make_skill_entry("video-wrapper", skip_skill_check=True)
        output = self._run_check([skill])
        self.assertIn("🔒 SKIPPED: 1", output, f"Expected skipped counter in stats:\n{output}")

    # ------------------------------------------------------------------
    # Case B: skip_skill_check = false (explicit)
    # ------------------------------------------------------------------
    def test_case_b_skip_false_is_checked(self):
        """When skip_skill_check=False, the skill must go through normal check (appear in ⚠️)."""
        skill = _make_skill_entry("normal-skill", skip_skill_check=False)
        output = self._run_check([skill])
        self.assertNotIn("SKIPPED", output, f"skill with skip=False should NOT be skipped:\n{output}")
        # Since fake_sha != installed[:8], it should show as update
        self.assertIn("⚠️", output, f"Expected ⚠️ update indicator:\n{output}")

    # ------------------------------------------------------------------
    # Case C: skip_skill_check field absent (default False)
    # ------------------------------------------------------------------
    def test_case_c_field_absent_defaults_to_normal_check(self):
        """When skip_skill_check field is absent, behavior should be normal check."""
        skill = _make_skill_entry("another-skill")  # no skip_skill_check key
        self.assertNotIn("skip_skill_check", skill)
        output = self._run_check([skill])
        self.assertNotIn("SKIPPED", output, f"skill with no skip field should NOT be skipped:\n{output}")
        self.assertIn("⚠️", output, f"Expected ⚠️ update indicator:\n{output}")

    # ------------------------------------------------------------------
    # Mixed: one skip + one normal
    # ------------------------------------------------------------------
    def test_mixed_skip_and_normal(self):
        """One skip + one normal: skip counter=1, normal skill in ⚠️ bucket."""
        skills = [
            _make_skill_entry("skip-me", skip_skill_check=True),
            _make_skill_entry("check-me", skip_skill_check=False),
        ]
        output = self._run_check(skills)
        self.assertIn("🔒 SKIPPED: 1", output)
        self.assertIn("SKIPPED", output)
        # The non-skipped skill should appear in ⚠️ lines
        update_lines = [l for l in output.splitlines() if "⚠️" in l and "fakeowner/fakerepo" in l]
        self.assertGreaterEqual(len(update_lines), 1,
                                f"Expected at least one ⚠️ update line for non-skipped skill:\n{output}")


if __name__ == "__main__":
    unittest.main()
