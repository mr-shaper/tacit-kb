import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "scripts"))
import pytest
from core.procedures import ProcedureExtractor

def test_extractor_constructor():
    e = ProcedureExtractor()
    assert e is not None

def test_extract_from_trace_returns_list():
    e = ProcedureExtractor()
    trace = "[2026-05-01T10:00:00] [verify-PASS]\n[2026-05-01T10:01:00] [PASS-FLAG]"
    result = e.extract_from_trace(trace)
    assert isinstance(result, list)

def test_extract_from_handoff_returns_list():
    e = ProcedureExtractor()
    handoff = "## §SHIPPED\n- step 1\n- step 2\n## §next"
    result = e.extract_from_handoff(handoff)
    assert isinstance(result, list)

def test_dedup_with_workflows():
    e = ProcedureExtractor()
    assert hasattr(e, "is_workflow_overlap")

def test_frontmatter_generated():
    e = ProcedureExtractor()
    proc = e.format_procedure(title="test", steps=["a", "b"])
    assert "type: procedure" in proc
    assert "subcategory: procedures" in proc
