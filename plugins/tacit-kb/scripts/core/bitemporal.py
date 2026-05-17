"""BitemporalIndex — query KB by transaction time + valid time (Phase 1 stub)."""
from datetime import datetime, timezone
from typing import Optional


class BitemporalIndex:
    def at(self, tx_time: Optional[datetime] = None, valid_time: Optional[datetime] = None,
           filter_stale: bool = False) -> list:
        results: list = []
        if filter_stale:
            results = [r for r in results if not r.get("stale", False)]
        return results
