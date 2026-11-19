"""Closed error-code vocabulary of Part B (spec §8, WIKI:* / HELDOUT:*).

Messages never echo matched tokens, identifiers or input content (§8: "범주만 기록").
"""

from __future__ import annotations

from typing import Final, Literal, TypeAlias

__all__ = ["SELF_EVOLUTION_CODES", "SelfEvolutionCode", "SelfEvolutionError"]

SelfEvolutionCode: TypeAlias = Literal[
    "WIKI:TARGET_NOT_DEV",
    "WIKI:TARGET_UNRESOLVED",
    "WIKI:LINEAGE_UNRESOLVED",
    "WIKI:PARTITION_HISTORY_REWRITTEN",
    "WIKI:PARTITION_DEV_REENTRY",
    "WIKI:INPUT_CONTAMINATED",
    "WIKI:UNIT_MISSING",
    "WIKI:RAW_MISSING",
    "WIKI:SCHEMA",
    "WIKI:NOT_GENERAL",
    "WIKI:RECIPE_INVALID",
    "WIKI:CLASS_AUTHORITY",
    "WIKI:EVIDENCE_UNLINKED",
    "WIKI:REGRESSION_FAILED",
    "WIKI:REGRESSION_NOT_MEASURED",
    "WIKI:DUPLICATE",
    "WIKI:STALE",
    "WIKI:PROMOTION_MISMATCH",
    "WIKI:PROMOTION_DRIFT",
    "WIKI:TERMINAL_UNIT",
    "WIKI:CAP_EXCEEDED",
    "WIKI:CONSOLIDATOR_FAILED",
    # Completion criterion §10-8: the authority-writing applier stays disabled until branch
    # protection and owner-required review are applied to the repository.
    "WIKI:APPLIER_DISABLED",
    "HELDOUT:TARGET_EVER_DEV",
    "HELDOUT:NOT_PREREGISTERED",
    "HELDOUT:DISCLOSURE_LOG_REWRITTEN",
]

SELF_EVOLUTION_CODES: Final[frozenset[str]] = frozenset(SelfEvolutionCode.__args__)  # type: ignore[attr-defined]


class SelfEvolutionError(Exception):
    """A fail-closed refusal. ``code`` is the closed §8 code; ``detail`` is a category only."""

    def __init__(self, code: SelfEvolutionCode, detail: str = "") -> None:
        if code not in SELF_EVOLUTION_CODES:  # pragma: no cover - programming error guard
            raise ValueError("unknown self-evolution code")
        super().__init__(f"{code}{': ' + detail if detail else ''}")
        self.code: SelfEvolutionCode = code
        self.detail = detail
