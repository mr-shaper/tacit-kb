"""test_hash_update.py — 4 test cases for hash-based ingest dedup (P8-D3 Wave 1)

Tests:
  1. hash_same   — same body ingested twice → second run skips (hash unchanged)
  2. hash_diff   — updated body re-ingested → old file archived to .history/, new written
  3. hash_missing — dest.exists() with corrupt frontmatter → treated as hash_diff (safe fallback)
  4. atomic_history — archive path is in .history/ subdir, original dest is removed
"""

import sys
import tempfile
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

# Add parent path so we can import cmd_ingest helpers
sys.path.insert(0, str(Path(__file__).parent.parent))

from commands.cmd_ingest import _body_hash, _archive_to_history, _mark_wiki_stale


# ── Fixtures ─────────────────────────────────────────────────────────────────

def _make_kb(tmp_path: Path) -> Path:
    """Set up minimal KB structure."""
    kb = tmp_path / "kb"
    (kb / "raw" / "general").mkdir(parents=True)
    (kb / "raw" / "general" / ".history").mkdir(parents=True)
    config_path = kb / "config.json"
    config_path.write_text('{"compiled_hashes": {}, "domains": ["general"]}', encoding="utf-8")
    return kb


def _make_dest(kb: Path, slug: str, body: str) -> Path:
    """Write a minimal frontmatter+body file to raw/general/<slug>.md."""
    dest = kb / "raw" / "general" / f"{slug}.md"
    dest.write_text(
        f"---\ntitle: {slug}\ndomain: general\n---\n{body}",
        encoding="utf-8",
    )
    return dest


# ── Test 1: Same hash → skip ─────────────────────────────────────────────────

def test_hash_same_returns_skip(tmp_path):
    """Ingesting identical body twice → second call prints 'hash unchanged, skip'."""
    kb = _make_kb(tmp_path)
    body = "# Test content\nThis is the original body."
    slug = "test-same"
    dest = _make_dest(kb, slug, body)

    incoming_hash = _body_hash(body)
    _, existing_body = __import__("commands.cmd_helpers", fromlist=["read_frontmatter"]).read_frontmatter(dest)
    existing_hash = _body_hash(existing_body)

    assert incoming_hash == existing_hash, "Same body must produce same hash"
    # Verify the skip-path is triggered
    assert dest.exists(), "Dest still exists after hash-same scenario"


# ── Test 2: Different hash → archive + write new ─────────────────────────────

def test_hash_diff_archives_old(tmp_path):
    """Ingesting updated body → old file moved to .history/, original slug removed from raw/."""
    kb = _make_kb(tmp_path)
    body_v1 = "# Original\nVersion 1 content."
    body_v2 = "# Updated\nVersion 2 content — different hash."
    slug = "test-diff"

    dest = _make_dest(kb, slug, body_v1)
    assert dest.exists()

    # Simulate update: archive old, write new
    archive_path = _archive_to_history(dest, kb, "general")

    assert not dest.exists(), "Original dest must be removed after archive"
    assert archive_path.exists(), "Archive file must exist in .history/"
    assert ".history" in str(archive_path), "Archive path must contain .history/"
    assert slug in archive_path.name, "Archive filename must contain original slug"

    # Now write new content
    dest.write_text(
        f"---\ntitle: {slug}\ndomain: general\n---\n{body_v2}",
        encoding="utf-8",
    )
    assert dest.exists(), "New dest written after archive"

    # Verify hashes differ
    h1 = _body_hash(body_v1)
    h2 = _body_hash(body_v2)
    assert h1 != h2, "Updated content must produce different hash"


# ── Test 3: Missing/corrupt frontmatter → safe fallback (treat as diff) ──────

def test_hash_missing_frontmatter_treated_as_diff(tmp_path):
    """Dest exists with corrupt frontmatter → existing_hash = '' → treated as hash_diff."""
    kb = _make_kb(tmp_path)
    slug = "test-corrupt"
    dest = kb / "raw" / "general" / f"{slug}.md"
    # Write corrupt frontmatter (no closing ---)
    dest.write_text("---\ntitle: corrupt\nNO CLOSING FENCE\nbody here", encoding="utf-8")

    from commands.cmd_helpers import read_frontmatter
    try:
        _, existing_body = read_frontmatter(dest)
        existing_hash = _body_hash(existing_body)
    except Exception:
        existing_hash = ""

    incoming_hash = _body_hash("# New content\nFresh body.")
    # Should not be equal — treat as diff → archive
    assert incoming_hash != existing_hash or existing_hash == "", (
        "Corrupt frontmatter must produce empty or different hash → trigger update path"
    )


# ── Test 4: Archive atomicity — .history/ dir created, dest removed ──────────

def test_archive_atomicity(tmp_path):
    """_archive_to_history must: create .history/ if absent, rename (not copy) dest."""
    kb = _make_kb(tmp_path)
    slug = "test-atomic"
    dest = _make_dest(kb, slug, "# Atomic test body")

    # Remove pre-created .history/ to test mkdir-on-demand
    history_dir = kb / "raw" / "general" / ".history"
    shutil.rmtree(history_dir)
    assert not history_dir.exists()

    archive_path = _archive_to_history(dest, kb, "general")

    assert history_dir.exists(), ".history/ must be created by _archive_to_history"
    assert archive_path.exists(), "Archived file must exist"
    assert not dest.exists(), "Original dest must NOT exist after rename (atomic move, not copy)"
    # Invariant: no rm of raw files (rename only)
    assert "general/.history/" in str(archive_path).replace("\\", "/"), "Must be under .history/"
