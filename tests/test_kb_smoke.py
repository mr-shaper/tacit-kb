"""tacit-kb smoke test — basic import + cli help no crash."""
import subprocess
import sys
import os

STAGING = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KB_PY = os.path.join(STAGING, "plugins", "tacit-kb", "scripts", "kb.py")


def test_kb_help_no_crash():
    """kb.py --help 跑通 0 exit + 输出 usage."""
    result = subprocess.run(
        [sys.executable, KB_PY, "--help"],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, f"kb.py --help failed: {result.stderr}"
    assert "usage" in result.stdout.lower(), "expected 'usage' in --help output"


def test_import_core_deps():
    """yaml + fastembed 真活体可 import (venv check)."""
    import yaml  # noqa: F401
    import fastembed  # noqa: F401


def test_manifest_json_valid():
    """manifest.json jq empty PASS."""
    import json
    with open(os.path.join(STAGING, "manifest.json")) as f:
        data = json.load(f)
    assert "entities" in data
    assert len(data["entities"]) >= 5


if __name__ == "__main__":
    test_kb_help_no_crash()
    test_import_core_deps()
    test_manifest_json_valid()
    print("OK: 3 smoke tests PASSED")
