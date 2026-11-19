"""L1 host-owned floor reconciliation (static-domain-analysis spec §5 L1 호스트 소유 바닥 조정).

The deterministic close-out the Host runs at the end of a run: it takes the ORIGINAL, complete L1a coverage
floor (every ``(file, threat_model)`` obligation) and the Host's **own authoritative execution state**, and
closes **each** obligation with **exactly one** disposition. This enforces the floor-completeness invariant —
the LLM layers may rearrange or reinforce the floor but never shrink it, and no obligation vanishes silently.

The state is **host-owned, not agent-attested** (spec §5 L1: "완료 증거 필수", "바이트 노출 != 발굴 수행"): the
Host supplies the obligations it independently holds a completion receipt for, the ones that ran partially,
and the ones the orchestrator dispatched. A disposition is then derived, not trusted from a self-reported
flag:

* ``completed`` — the Host holds a completion receipt (valid discovery output, ``must_cite`` met);
* ``partial`` — dispatched and ran, but budget truncated it;
* ``failed`` — dispatched but produced no valid terminal result (crash / invalid output / ``must_cite`` unmet);
* ``deferred`` — never dispatched (the orchestrator did not place it; mere reading does not count).

``unread`` bytes and traversal pending-frontiers are tracked and reported **independently** (they are not
dispositions and are produced elsewhere). Any reference outside the floor, or an inconsistent state (a
completed/partial obligation that was never dispatched, or an obligation both completed and partial), is a
fail-closed :class:`ReconciliationError`.
"""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.dispatch import CoverageFloorV1

# The closing dispositions (spec §5 L1); PENDING is the pre-run state, never a closing disposition.
ClosingDisposition = Literal["completed", "deferred", "failed", "partial"]


class ReconciliationError(ValueError):
    """The host-owned outcome is inconsistent with the floor (phantom reference or impossible state)."""


class ObligationRef(FrozenStrictModel):
    """Identity of one floor obligation: a (threat_model, file) pair."""

    threat_model_id: str = Field(min_length=1)
    file: str = Field(min_length=1)


class FloorOutcomeV1(FrozenStrictModel):
    """The Host's authoritative execution state for a run (not agent self-attestation).

    ``completed`` are obligations the Host holds a completion receipt for; ``partial`` ran but were
    budget-truncated; ``dispatched`` are every obligation the orchestrator actually placed. ``completed`` and
    ``partial`` must each be a subset of ``dispatched`` (output cannot exist without placement) and must be
    disjoint; every reference must name a floor obligation.
    """

    completed: tuple[ObligationRef, ...] = ()
    partial: tuple[ObligationRef, ...] = ()
    dispatched: tuple[ObligationRef, ...] = ()


def _keys(refs: tuple[ObligationRef, ...]) -> set[tuple[str, str]]:
    return {(r.threat_model_id, r.file) for r in refs}


class ClosedObligationV1(FrozenStrictModel):
    """One floor obligation closed with exactly one disposition."""

    threat_model_id: str
    file: str
    disposition: ClosingDisposition


class ReconciliationV1(FrozenStrictModel):
    """The run's closed floor: one ClosedObligationV1 per original obligation, plus disposition tallies."""

    closed: tuple[ClosedObligationV1, ...]
    completed_count: int = Field(ge=0)
    deferred_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    partial_count: int = Field(ge=0)


def reconcile_floor(floor: CoverageFloorV1, outcome: FloorOutcomeV1) -> ReconciliationV1:
    """Close every floor obligation with exactly one disposition from host-owned state; fail closed on conflict."""
    obligations = {(u.threat_model_id, u.file) for u in floor.units}
    completed = _keys(outcome.completed)
    partial = _keys(outcome.partial)
    dispatched = _keys(outcome.dispatched)

    for name, group in (("completed", completed), ("partial", partial), ("dispatched", dispatched)):
        stray = group - obligations
        if stray:
            raise ReconciliationError(f"{name} references obligations not in the floor: {sorted(stray)}")
    both = completed & partial
    if both:
        raise ReconciliationError(f"obligations are both completed and partial: {sorted(both)}")
    undispatched_output = (completed | partial) - dispatched
    if undispatched_output:
        raise ReconciliationError(
            f"obligations have output but were never dispatched: {sorted(undispatched_output)}"
        )

    def _disposition(key: tuple[str, str]) -> ClosingDisposition:
        if key in completed:
            return "completed"
        if key in partial:
            return "partial"
        if key in dispatched:
            return "failed"  # dispatched but no valid terminal result
        return "deferred"  # never placed

    closed = tuple(
        ClosedObligationV1(threat_model_id=tm, file=f, disposition=_disposition((tm, f)))
        for tm, f in sorted(obligations)
    )
    tally = {"completed": 0, "deferred": 0, "failed": 0, "partial": 0}
    for c in closed:
        tally[c.disposition] += 1
    return ReconciliationV1(
        closed=closed,
        completed_count=tally["completed"],
        deferred_count=tally["deferred"],
        failed_count=tally["failed"],
        partial_count=tally["partial"],
    )
