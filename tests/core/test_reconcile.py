"""L1 host-owned floor reconciliation (spec §5 L1 호스트 소유 바닥 조정).

At run end the host compares the ORIGINAL complete L1a floor against its OWN authoritative execution state
(completion receipts / partial / dispatched sets — not agent self-attestation) and closes each (file,
threat_model) obligation with exactly one disposition. completed derives from a host-held receipt (byte
exposure never counts as completion); a dispatched obligation with no valid result is failed; an
undispatched obligation is deferred; nothing disappears silently. Inconsistent state is fail-closed.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from opencheck.core.dispatch import CoverageFloorV1, WorkUnitV1
from opencheck.core.reconcile import (
    FloorOutcomeV1,
    ObligationRef,
    ReconciliationError,
    reconcile_floor,
)


def _unit(tm: str, file: str) -> WorkUnitV1:
    return WorkUnitV1(threat_model_id=tm, domain="injection", file=file, lang="python",
                      seed_loci=(), read_scope=(file,))


def _floor(*pairs: tuple[str, str]) -> CoverageFloorV1:
    units = tuple(_unit(tm, f) for tm, f in pairs)
    return CoverageFloorV1(units=units, threat_model_ids=tuple(sorted({tm for tm, _ in pairs})),
                           served_file_count=len({f for _, f in pairs}), residual_count=0)


def _ref(tm: str, file: str) -> ObligationRef:
    return ObligationRef(threat_model_id=tm, file=file)


def _outcome(*, completed=(), partial=(), dispatched=()) -> FloorOutcomeV1:
    return FloorOutcomeV1(
        completed=tuple(_ref(*p) for p in completed),
        partial=tuple(_ref(*p) for p in partial),
        dispatched=tuple(_ref(*p) for p in dispatched),
    )


# ---- complete closure ----

def test_every_obligation_is_closed_exactly_once() -> None:
    floor = _floor(("sql", "a.py"), ("sql", "b.py"))
    rec = reconcile_floor(floor, _outcome(completed=[("sql", "a.py")], dispatched=[("sql", "a.py")]))
    by = {(c.threat_model_id, c.file): c.disposition for c in rec.closed}
    assert len(rec.closed) == 2
    assert by[("sql", "a.py")] == "completed"
    assert by[("sql", "b.py")] == "deferred"  # never dispatched -> deferred


def test_all_four_dispositions() -> None:
    floor = _floor(("sql", "a.py"), ("sql", "b.py"), ("sql", "c.py"), ("sql", "d.py"))
    rec = reconcile_floor(floor, _outcome(
        completed=[("sql", "a.py")],
        partial=[("sql", "b.py")],
        dispatched=[("sql", "a.py"), ("sql", "b.py"), ("sql", "c.py")],  # c dispatched, no result -> failed
        # d never dispatched -> deferred
    ))
    by = {(c.threat_model_id, c.file): c.disposition for c in rec.closed}
    assert by[("sql", "a.py")] == "completed"
    assert by[("sql", "b.py")] == "partial"
    assert by[("sql", "c.py")] == "failed"
    assert by[("sql", "d.py")] == "deferred"
    assert (rec.completed_count, rec.partial_count, rec.failed_count, rec.deferred_count) == (1, 1, 1, 1)


def test_counts_sum_to_floor_size() -> None:
    floor = _floor(("sql", "a.py"), ("sql", "b.py"), ("sql", "c.py"))
    rec = reconcile_floor(floor, _outcome(dispatched=[("sql", "a.py")]))
    assert rec.completed_count + rec.failed_count + rec.partial_count + rec.deferred_count == len(rec.closed)


def test_empty_outcome_all_deferred() -> None:
    floor = _floor(("sql", "a.py"), ("sql", "b.py"))
    rec = reconcile_floor(floor, _outcome())
    assert rec.deferred_count == 2
    assert all(c.disposition == "deferred" for c in rec.closed)


# ---- byte exposure never counts as completion ----

def test_read_but_not_dispatched_is_deferred_not_completed() -> None:
    # recon read the file but the orchestrator never placed it for discovery -> deferred (not completed).
    floor = _floor(("sql", "a.py"))
    rec = reconcile_floor(floor, _outcome())  # the host holds no receipt and no dispatch
    assert rec.closed[0].disposition == "deferred"


def test_dispatched_without_receipt_is_failed_not_completed() -> None:
    # dispatched (e.g. L2 crashed) but the host holds no completion receipt -> failed, never completed.
    floor = _floor(("sql", "a.py"))
    rec = reconcile_floor(floor, _outcome(dispatched=[("sql", "a.py")]))
    assert rec.closed[0].disposition == "failed"


# ---- fail-closed on inconsistent host state ----

def test_phantom_reference_rejected() -> None:
    floor = _floor(("sql", "a.py"))
    with pytest.raises(ReconciliationError, match="not in the floor"):
        reconcile_floor(floor, _outcome(dispatched=[("sql", "ghost.py")]))


def test_completed_must_be_dispatched() -> None:
    floor = _floor(("sql", "a.py"))
    with pytest.raises(ReconciliationError, match="never dispatched"):
        reconcile_floor(floor, _outcome(completed=[("sql", "a.py")]))  # completed but not dispatched


def test_completed_and_partial_are_disjoint() -> None:
    floor = _floor(("sql", "a.py"))
    with pytest.raises(ReconciliationError, match="both completed and partial"):
        reconcile_floor(floor, _outcome(completed=[("sql", "a.py")], partial=[("sql", "a.py")],
                                        dispatched=[("sql", "a.py")]))


def test_wrong_threat_model_is_phantom() -> None:
    floor = _floor(("sql", "a.py"))
    with pytest.raises(ReconciliationError, match="not in the floor"):
        reconcile_floor(floor, _outcome(dispatched=[("xss", "a.py")]))


def test_closed_set_covers_exactly_the_floor() -> None:
    floor = _floor(("sql", "a.py"), ("xss", "a.py"), ("sql", "b.py"))
    rec = reconcile_floor(floor, _outcome())
    assert {(c.threat_model_id, c.file) for c in rec.closed} == {
        ("sql", "a.py"), ("xss", "a.py"), ("sql", "b.py")}


def test_obligation_ref_fields_required() -> None:
    with pytest.raises(ValidationError):
        ObligationRef(threat_model_id="", file="a.py")
