"""Evidence Verifier — cited-reference-match grounding (결정사항 §3.5; detailed-spec amendment clause 6).

Deterministic and LLM-free. It verifies ONLY that an agent's cited locations really exist in the exact
snapshot — each cited fact is real, not fabricated: the file is in the snapshot, its content hash matches
(ledger/snapshot binding), the line is in range, and the cited snippet actually appears on that line. It does
**not** judge reachability, attacker control, guard/impact, grade, or vulnerability — those are the agents'
job; doing them here would rebuild the removed deterministic grader (결정사항 §3.5 "의미적 reachability를 새로
판단하지 않으며 Critique verdict를 대신하지 않는다"). A mismatch is a typed ``EVIDENCE_REFERENCE_INVALID`` gap,
never ``REJECTED``: the caller keeps the candidate and feeds the gap to the REFINE loop (amendment §7).
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from opencheck.contracts.models import FrozenStrictModel

_HASH = r"^[0-9a-f]{64}$"
_Hash = Annotated[str, Field(pattern=_HASH)]
GroundingStatus = Literal["GROUNDED", "EVIDENCE_REFERENCE_INVALID"]
FailureReason = Literal[
    "no_citations", "file_not_in_snapshot", "content_hash_mismatch", "line_out_of_range", "snippet_mismatch",
]


class CitationV1(FrozenStrictModel):
    """One cited location an agent offers as evidence. ``snippet`` is the exact code it claims is at line."""

    file: str = Field(min_length=1)
    line: int = Field(ge=1)
    content_hash: _Hash
    snippet: str = Field(min_length=1)
    role: str = Field(min_length=1)

    @model_validator(mode="after")
    def _snippet_single_nonblank_line(self) -> CitationV1:
        if not self.snippet.strip():
            raise ValueError("snippet must be non-blank")
        if "\n" in self.snippet or "\r" in self.snippet:
            raise ValueError("snippet must be a single line")
        return self


class SnapshotFileV1(FrozenStrictModel):
    """One file of the frozen snapshot: its content hash and its lines (1-based by index+1)."""

    path: str = Field(min_length=1)
    content_hash: _Hash
    lines: tuple[str, ...]


class CitationFailureV1(FrozenStrictModel):
    """Why one citation did not ground. ``index`` is the citation's position (-1 for the whole-set case)."""

    index: int
    reason: FailureReason


class GroundingResultV1(FrozenStrictModel):
    """Grounding outcome: GROUNDED, or EVIDENCE_REFERENCE_INVALID with the citations that failed.

    Carries no verdict/grade/kill field by design — grounding is existence verification, not judgement.
    """

    status: GroundingStatus
    failures: tuple[CitationFailureV1, ...]


def _check(citation: CitationV1, files: dict[str, SnapshotFileV1]) -> FailureReason | None:
    snap = files.get(citation.file)
    if snap is None:
        return "file_not_in_snapshot"
    if citation.content_hash != snap.content_hash:
        return "content_hash_mismatch"
    if not 1 <= citation.line <= len(snap.lines):
        return "line_out_of_range"
    # Literal substring match on the trimmed snippet: the cited text must appear VERBATIM on the line
    # (internal whitespace preserved). Trimming only the ends tolerates incidental surrounding spaces /
    # indentation without letting "superuser" match "super user" or "returnx" match "return x".
    if citation.snippet.strip() not in snap.lines[citation.line - 1]:
        return "snippet_mismatch"
    return None


def verify_citations(
    citations: tuple[CitationV1, ...],
    files: dict[str, SnapshotFileV1],
) -> GroundingResultV1:
    """Ground every citation against the snapshot. Empty citations is itself a gap (not a pass)."""
    if not citations:
        return GroundingResultV1(
            status="EVIDENCE_REFERENCE_INVALID",
            failures=(CitationFailureV1(index=-1, reason="no_citations"),),
        )
    failures = tuple(
        CitationFailureV1(index=i, reason=reason)
        for i, c in enumerate(citations)
        if (reason := _check(c, files)) is not None
    )
    status: GroundingStatus = "GROUNDED" if not failures else "EVIDENCE_REFERENCE_INVALID"
    return GroundingResultV1(status=status, failures=failures)
