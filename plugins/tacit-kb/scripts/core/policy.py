"""Policy engine — read/write/forget decision rules for tacit-kb (Phase 1 rule-based).

Phase 1: deterministic rule-based (no LLM, no integration with kb.py runtime).
Phase 2 (留 v2): LLM-based decision + dedup + integration with kb.py query.

Compound 三铁律:
  (a) 摄取即结构化 (原子性 15-20 知识点)
  (b) Compound > one-shot (工作日志→周报→简历复利)
  (c) 知识库是内容生产上游
  — Policy.write 必标 compound_check=True
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import json


# Finding-4 fix: DOMAINS fallback（config.json 为 SSOT）。
# Policy.DOMAINS 仅在 config.json 不可用时作兜底。
_DOMAINS_FALLBACK = frozenset({
    "ai-systems",
    "your-domain"  # configure: add your domain names,
    "short-drama",
    "skills",
    "quant",
    "content",
    "general",
})


def _load_domains_from_config(kb_dir: Optional[Path] = None) -> frozenset:
    """Load valid domain list from config.json; fallback to _DOMAINS_FALLBACK."""
    if kb_dir is None:
        # Default path: single-host public release uses "knowledge-base".
        # Override via TACIT_KB_DIR env var for testing or multi-host setups.
        import os
        kb_override = os.environ.get("TACIT_KB_DIR")
        icloud = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/AI/Claude"
        kb_dir = icloud / (kb_override if kb_override else "knowledge-base")
    config_path = Path(kb_dir) / "config.json"
    try:
        with open(config_path, encoding="utf-8") as f:
            data = json.load(f)
        domains = data.get("domains")
        if domains and isinstance(domains, list):
            return frozenset(domains)
    except (OSError, json.JSONDecodeError):
        pass
    return _DOMAINS_FALLBACK


@dataclass
class PolicyDecision:
    """Outcome of a Policy decision call."""

    action: str  # "read" / "write" / "skip" / "merge" / "forget"
    results: list = field(default_factory=list)
    target: str = ""  # "raw" / "raw_only" / "patterns" / "wiki"
    compound_check: bool = False
    reason: str = ""


class Policy:
    """Rule-based policy engine for tacit-kb Agentic Memory (Phase 1).

    Three operations:
      - read:   decide what to retrieve from KB (Phase 1: stub; integration留 v2)
      - write:  decide whether/where to write based on domain + hint
      - forget: decide whether to remove a KB entry (only when superseded)

    Domain and hint validation is strict: unknown values → action="skip".

    Finding-4 fix: DOMAINS 从 config.json 动态读取（SSOT），不再硬编码三源分裂。
    kb_dir 可选注入（默认 hostname-aware 路径，与 cmd_helpers 同逻辑）。
    """

    # Finding-4 fix: DOMAINS 动态属性，实例化时从 config.json 加载
    def __init__(self, kb_dir: Optional[Path] = None):
        self.DOMAINS = _load_domains_from_config(kb_dir)

    # Class-level fallback for code that accesses Policy.DOMAINS directly (向后兼容)
    _DOMAINS_CLASS_FALLBACK = _DOMAINS_FALLBACK

    # hint types aligned with doc-sync v3 routes.md 6 change_types
    # + knowledge taxonomy types (decision/exemplar/analogy/evolution/procedure)
    HINTS = frozenset({
        "decision",
        "exemplar",
        "analogy",
        "evolution",
        "procedure",
        "qa_archive",
    })

    VALID_ACTIONS = frozenset({"read", "write", "skip", "merge", "forget"})

    # Hints that land in raw_only (no patterns extraction)
    RAW_ONLY_HINTS = frozenset({"qa_archive"})

    def read(
        self,
        query: str,
        domain: Optional[str] = None,
        top_k: int = 5,
        filter_stale: bool = False,
    ) -> PolicyDecision:
        """Decide what to read from KB.

        Phase 1: returns empty results list (integration with kb.query() 留 v2).
        top_k bounds the result slice to guard against oversized requests.
        filter_stale removes entries marked stale=True when integrated in v2.
        """
        results: list = []  # Phase 2: integrate kb.query(query, domain, top_k)
        if filter_stale:
            results = [r for r in results if not r.get("stale", False)]
        return PolicyDecision(
            action="read",
            results=results[:top_k],
            compound_check=False,
        )

    def write(
        self,
        content: str,
        domain: str,
        hint: str,
    ) -> PolicyDecision:
        """Decide whether/where to write a KB entry.

        Rules:
          - unknown domain → skip
          - unknown hint   → skip
          - hint == qa_archive → target="raw_only" (no patterns extraction)
          - otherwise      → target="patterns"
          - Compound 三铁律 #2: any successful write must mark compound_check=True
        """
        if domain not in self.DOMAINS:
            return PolicyDecision(
                action="skip",
                reason=f"unknown domain: {domain}",
            )
        if hint not in self.HINTS:
            return PolicyDecision(
                action="skip",
                reason=f"unknown hint: {hint}",
            )

        # qa_archive: store in raw only, skip patterns pipeline
        target = "raw_only" if hint in self.RAW_ONLY_HINTS else "patterns"

        # Compound 三铁律 (b): every write call enforces compound tracking
        return PolicyDecision(
            action="write",
            target=target,
            compound_check=True,
            reason=f"domain={domain} hint={hint} target={target}",
        )

    def forget(
        self,
        slug: str,
        evidence_supersedes: Optional[str] = None,
    ) -> PolicyDecision:
        """Decide whether to forget (archive/remove) a KB entry.

        Policy: only forget when explicit supersede evidence is provided.
        Without evidence, return skip to prevent accidental data loss.
        """
        if not evidence_supersedes:
            return PolicyDecision(
                action="skip",
                reason="no supersede evidence — refusing to forget without proof",
            )
        return PolicyDecision(
            action="forget",
            reason=f"superseded by {evidence_supersedes}",
        )
