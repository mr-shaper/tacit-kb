import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "scripts"))
import pytest
from datetime import datetime, timezone
from core.bitemporal import BitemporalIndex
from core.frontmatter import FrontmatterParser


def test_bitemporal_index_constructor():
    idx = BitemporalIndex()
    assert idx is not None


def test_bitemporal_at_query():
    idx = BitemporalIndex()
    result = idx.at(tx_time=datetime.now(timezone.utc), valid_time=datetime.now(timezone.utc))
    assert isinstance(result, list)


def test_frontmatter_parses_tx_valid_time():
    parser = FrontmatterParser()
    raw = "---\ntx_time: 2026-04-30T00:00:00Z\nvalid_time: 2026-04-29T00:00:00Z\n---\nbody"
    meta, body = parser.parse(raw)
    assert "tx_time" in meta
    assert "valid_time" in meta


def test_frontmatter_back_compat_last_ingested():
    parser = FrontmatterParser()
    raw = "---\nlast_ingested: 2026-04-28T00:00:00Z\n---\nbody"
    meta, body = parser.parse(raw)
    effective_tx = parser.effective_tx_time(meta)
    assert effective_tx is not None


def test_frontmatter_handles_missing_frontmatter():
    parser = FrontmatterParser()
    meta, body = parser.parse("plain body no frontmatter")
    assert meta == {}
    assert body == "plain body no frontmatter"


def test_bitemporal_filter_stale():
    idx = BitemporalIndex()
    results = idx.at(tx_time=datetime.now(timezone.utc), valid_time=datetime.now(timezone.utc), filter_stale=True)
    assert all(not r.get("stale", False) for r in results)
