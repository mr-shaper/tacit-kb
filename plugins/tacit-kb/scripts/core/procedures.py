"""ProcedureExtractor — auto-extract successful interaction traces as procedures (Phase 1)."""
from typing import Optional


class ProcedureExtractor:
    """Phase 1 rule-based procedure extraction. Phase 2 LLM 留 v2."""

    def extract_from_trace(self, trace: str) -> list:
        procedures: list = []
        lines = trace.splitlines()
        steps: list = []
        for line in lines:
            if "verify-PASS" in line or "PASS-FLAG" in line or "[FIRED]" in line:
                steps.append(line.strip())
        if steps:
            procedures.append({"title": "Auto-extracted from trace", "steps": steps})
        return procedures

    def extract_from_handoff(self, handoff: str) -> list:
        procedures: list = []
        if "§SHIPPED" not in handoff:
            return procedures
        lines = handoff.splitlines()
        steps: list = []
        in_shipped = False
        for line in lines:
            if "§SHIPPED" in line:
                in_shipped = True
                continue
            if in_shipped:
                if line.startswith("##"):
                    break
                if line.lstrip().startswith("-"):
                    steps.append(line.lstrip("- ").strip())
        if steps:
            procedures.append({"title": "Auto-extracted from handoff §SHIPPED", "steps": steps})
        return procedures

    def is_workflow_overlap(self, title: str, workflow_titles: list) -> bool:
        """Check if extracted procedure title overlaps with existing workflows class."""
        return any(title.lower() in w.lower() or w.lower() in title.lower() for w in workflow_titles)

    def format_procedure(self, title: str, steps: list, evidence: Optional[str] = None) -> str:
        fm = (
            "---\n"
            "type: procedure\n"
            "domain: patterns\n"
            "subcategory: procedures\n"
            f"title: {title}\n"
            "---\n\n"
        )
        body = f"# {title}\n\n## Steps\n"
        body += "\n".join(f"- {s}" for s in steps)
        if evidence:
            body += f"\n\n## Evidence\n{evidence}\n"
        return fm + body
