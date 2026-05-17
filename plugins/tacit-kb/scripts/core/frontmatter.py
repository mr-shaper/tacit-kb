"""FrontmatterParser — centralized YAML frontmatter parsing for tacit-kb (Phase 1)."""
import re
from datetime import datetime, timezone
from typing import Tuple

try:
    import yaml
except ImportError:
    yaml = None

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


class FrontmatterParser:
    """Parse YAML frontmatter from .md files. Bitemporal-aware."""

    def parse(self, raw: str) -> Tuple[dict, str]:
        match = FRONTMATTER_RE.match(raw)
        if not match:
            return {}, raw
        fm_text = match.group(1)
        body = raw[match.end():]
        if yaml:
            try:
                meta = yaml.safe_load(fm_text) or {}
            except yaml.YAMLError:
                meta = self._fallback_parse(fm_text)
        else:
            meta = self._fallback_parse(fm_text)
        return meta, body

    def _fallback_parse(self, fm_text: str) -> dict:
        meta = {}
        for line in fm_text.splitlines():
            if ":" in line and not line.startswith(("-", " ", "\t")):
                k, _, v = line.partition(":")
                meta[k.strip()] = v.strip()
        return meta

    def effective_tx_time(self, meta: dict):
        if "tx_time" in meta:
            return meta["tx_time"]
        return meta.get("last_ingested")

    def effective_valid_time(self, meta: dict):
        if "valid_time" in meta:
            return meta["valid_time"]
        return meta.get("last_ingested")
