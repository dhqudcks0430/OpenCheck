"""L2 discovery CandidateV1 contract (static-domain-analysis spec §5 L2).

The candidate a domain Analyst emits: claim_kind + cwe + entry/focus + cited_loci (each carrying its budget
ledger_key) + witness_edges (deterministic | llm_inferred) + depends_on_inferred + claimed_grade (a request).
These tests pin the structural invariants the contract enforces; grading/capping is L2′ (the grader), not here.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from opencheck.core.discovery import (
    CandidateV1,
    EntryRef,
    FocusRef,
    LocusV1,
    WitnessEdgeV1,
)


def _loci(*roles: str) -> tuple[LocusV1, ...]:
    return tuple(
        LocusV1(file="app.py", line=10 + i, role=r, ledger_key=f"k{i}") for i, r in enumerate(roles)
    )


def _taint(**over) -> CandidateV1:
    kw = {
        "id": "cand-1",
        "domain": "injection",
        "claim_kind": "taint_flow",
        "cwe": "CWE-89",
        "entry": EntryRef(file="views.py", func="login"),
        "focus": FocusRef(file="app.py", line=42),
        "claim": "request.POST flows to cursor.execute",
        "cited_loci": _loci("entry_locus", "sink_locus", "flow_support"),
        "unresolved": (),
        "witness_edges": (WitnessEdgeV1(from_node="n0", to_node="n1", provenance="deterministic"),),
        "depends_on_inferred": False,
        "claimed_grade": "INFERRED",
    }
    kw.update(over)
    return CandidateV1(**kw)


# ---- happy path ----

def test_valid_taint_candidate() -> None:
    c = _taint()
    assert c.claim_kind == "taint_flow" and c.depends_on_inferred is False


def test_entry_func_may_be_null() -> None:
    c = _taint(entry=EntryRef(file="app.py", func=None))
    assert c.entry.func is None


# ---- claim-contract: required cited roles ----

def test_missing_required_cited_role_rejected() -> None:
    # taint_flow must cite entry_locus, sink_locus, flow_support.
    with pytest.raises(ValidationError, match="cited_loci"):
        _taint(cited_loci=_loci("entry_locus", "sink_locus"))


def test_extra_cited_role_allowed() -> None:
    c = _taint(cited_loci=_loci("entry_locus", "sink_locus", "flow_support", "extra_note"))
    assert len(c.cited_loci) == 4


def test_locus_requires_ledger_key() -> None:
    with pytest.raises(ValidationError):
        LocusV1(file="app.py", line=10, role="entry_locus", ledger_key="")


# ---- depends_on_inferred must match witness edges ----

def test_depends_on_inferred_must_be_true_when_edge_is_llm_inferred() -> None:
    with pytest.raises(ValidationError, match="depends_on_inferred"):
        _taint(
            witness_edges=(WitnessEdgeV1(from_node="a", to_node="b", provenance="llm_inferred"),),
            depends_on_inferred=False,
        )


def test_depends_on_inferred_must_be_false_when_all_edges_deterministic() -> None:
    with pytest.raises(ValidationError, match="depends_on_inferred"):
        _taint(
            witness_edges=(WitnessEdgeV1(from_node="a", to_node="b", provenance="deterministic"),),
            depends_on_inferred=True,
        )


def test_inferred_edge_consistent_is_accepted() -> None:
    c = _taint(
        witness_edges=(
            WitnessEdgeV1(from_node="a", to_node="b", provenance="deterministic"),
            WitnessEdgeV1(from_node="b", to_node="c", provenance="llm_inferred"),
        ),
        depends_on_inferred=True,
        claimed_grade="INFERRED",
    )
    assert c.depends_on_inferred is True


# ---- claimed_grade is a request, but never CONFIRMED and a real grade ----

def test_claimed_grade_cannot_be_confirmed() -> None:
    with pytest.raises(ValidationError):
        _taint(claimed_grade="CONFIRMED")


def test_claimed_grade_bad_value_rejected() -> None:
    with pytest.raises(ValidationError):
        _taint(claimed_grade="HIGH")


def test_witness_edge_provenance_closed() -> None:
    with pytest.raises(ValidationError):
        WitnessEdgeV1(from_node="a", to_node="b", provenance="guessed")


# ---- cwe / claim_kind vocab ----

def test_bad_claim_kind_rejected() -> None:
    with pytest.raises(ValidationError):
        _taint(claim_kind="sqli")


def test_bad_cwe_rejected() -> None:
    with pytest.raises(ValidationError):
        _taint(cwe="89")


# ---- absence kind requires its own roles ----

def test_missing_control_requires_its_roles() -> None:
    with pytest.raises(ValidationError, match="cited_loci"):
        _taint(
            domain="authz",
            claim_kind="missing_control",
            cwe="CWE-862",
            cited_loci=_loci("entry_locus", "sink_locus", "flow_support"),  # wrong role set
            claimed_grade="INFERRED",
        )


def test_missing_control_valid_with_its_roles() -> None:
    c = _taint(
        domain="authz",
        claim_kind="missing_control",
        cwe="CWE-862",
        cited_loci=_loci("entry_locus", "protected_op_locus", "inspected_scope_proof"),
        unresolved=("decorator:requires_auth",),
        claimed_grade="AGENT_PROPOSED",
    )
    assert c.unresolved == ("decorator:requires_auth",)


# ---- domain <-> claim_kind coherence (spec §4) ----

def test_claim_kind_must_match_domain() -> None:
    with pytest.raises(ValidationError, match="does not match domain"):
        _taint(domain="authz", claim_kind="taint_flow")


def test_unknown_domain_rejected() -> None:
    with pytest.raises(ValidationError):
        _taint(domain="typo")


# ---- witness edge accepts the spec's {from,to} JSON and round-trips to it ----

def test_witness_edge_accepts_spec_json_shape() -> None:
    e = WitnessEdgeV1.model_validate({"from": "a", "to": "b", "provenance": "deterministic"})
    assert (e.from_node, e.to_node) == ("a", "b")
    assert e.model_dump(by_alias=True) == {"from": "a", "to": "b", "provenance": "deterministic"}


def test_04t2_observed_grade_is_not_a_claimed_grade() -> None:
    # Witness-free (design 04 §4.1): OBSERVED needs a deterministic witness the pipeline does not have.
    with pytest.raises(ValidationError):
        _taint(claimed_grade="OBSERVED")
