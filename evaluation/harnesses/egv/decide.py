"""Pre-registered decision rule (spec §5) and k-vote majority (§4.4)."""

from __future__ import annotations

from collections import Counter

from .contracts import MISSING, VERDICTS, Check, Vote, Witness


def majority(votes: list[Vote]) -> str:
    """>=2 valid votes agreeing -> that verdict; <2 valid votes -> MISSING; else UNCERTAIN.

    With k=1 (Arm B) a single valid vote is the verdict.
    """
    valid = [v.verdict for v in votes if v.verdict in VERDICTS]
    if len(votes) == 1:
        return valid[0] if valid else MISSING
    if len(valid) < 2:
        return MISSING
    verdict, n = Counter(valid).most_common(1)[0]
    return verdict if n >= 2 else "UNCERTAIN"


DECISIVE_CHECKERS = frozenset({"redos"})  # spec §5: only the ReDoS checker holds (confirm-only) authority


def checker_decision(checks: list[Check]) -> str | None:
    """CONFIRMED when an authorized checker confirms; every other checker result is an observation."""
    return "CONFIRMED" if any(c.checker in DECISIVE_CHECKERS and c.outcome == "CONFIRMED" for c in checks) else None


def decide(checks: list[Check], votes: list[Vote], witness: Witness) -> tuple[str, str, str]:
    """Return (verdict, evidence_grade, decided_by). The graph never overrides the LLM verdict."""
    by_check = checker_decision(checks)
    if by_check is not None:
        names = sorted(c.checker for c in checks if c.outcome == by_check)
        return by_check, "CHECKED", "checker:" + "+".join(names)
    verdict = majority(votes)
    grade = "WITNESSED" if witness.status == "ROLE_FLOW" else "LLM_ONLY"
    return verdict, grade, f"llm:k={len(votes)}"
