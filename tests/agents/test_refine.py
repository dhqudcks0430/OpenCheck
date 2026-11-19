"""T06-1 / T06-2 / T06-4 — REFINE types, the shared structural check, the harness and ``run_refine`` resuming the
candidate's loop (design 06 §4.5, §4.7, §9). Fake LLM only; no provider call. Every outcome these functions return is
asserted to survive the whole-result serialization round trip (design 06 check 9, r5 H1). Step ③ removed the single-shot
wire (its checks 1-2 and prompt): a REFINE item now comes from the loop's EMIT, so the check cases below build the
outcome from an item the way ``run_refine`` does.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import ValidationError

from opencheck.agents.analysis import (
    AnalysisProposalV1,
    CandidateRejectionV1,
    parse_candidate_item,
    run_analysis_loop,
)
from opencheck.agents.critique import CritiqueResultV1, run_critique
from opencheck.agents.prompt_common import CleanRoomBreach
from opencheck.agents.refine import (
    RefineOutcomeV1,
    RefineRequestV1,
    allowed_kinds_of,
    check_refine_outcome,
    critique_finding_of,
    refine_scope_of,
    run_refine,
    safe_audit_text,
)
from opencheck.core.dispatch import WorkUnitV1
from opencheck.core.evidence_verifier import (
    CitationFailureV1,
    CitationV1,
    GroundingResultV1,
)
from opencheck.core.ledger import EvidenceLedger
from opencheck.core.metered_view import MeteredSnapshotView
from opencheck.core.repo_map import pin_contents
from opencheck.core.state_policy import CandidateIdentityV1
from opencheck.threat_models.loader_v2 import load_threat_models
from tests.turn_fake import ItemAgent, refine_turn, settle_focus, turn

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "src/opencheck"
ANALYSIS_HARNESS = (PKG / "agents/harness/analysis.md").read_text(encoding="utf-8")
REFINE_HARNESS = (PKG / "agents/harness/refine.md").read_text(encoding="utf-8")
CRITIQUE_HARNESS = (PKG / "agents/harness/critique.md").read_text(encoding="utf-8")
PLAYBOOK = (PKG / "playbooks/injection.md").read_text(encoding="utf-8")
TM = load_threat_models(PKG / "threat_models/data/threat-models")["injection.sql"]
TARGET_TOKENS = ("vulnpy", "pygoat", "dvna", "djangoat", "dvpwa", "benchmarkpython", "repopairbench", "heldout")

VIEWS = (
    "from flask import request\n"
    "\n"
    "def search(cursor):\n"
    '    q = request.args.get("q")\n'
    "    sql = \"SELECT * FROM t WHERE n='\" + q + \"'\"\n"
    "    cursor.execute(sql)\n"
)
HELPERS = "def clean(x):\n    return x\n"
HV, HH = (hashlib.sha256(t.encode()).hexdigest() for t in (VIEWS, HELPERS))
FILES = {"pkg/views.py": VIEWS}
CID = "u0000-000"
UNIT = WorkUnitV1(threat_model_id="injection.sql", domain="injection", file="pkg/views.py", lang="python",
                  seed_loci=(6,), read_scope=("pkg/views.py",))
EDGES = [{"from": "pkg/views.py:4", "to": "pkg/views.py:6", "provenance": "llm_inferred"}]


def _item(**over) -> dict:
    item = {
        "domain": "injection", "claim_kind": "taint_flow", "cwe": "CWE-89",
        "entry": {"file": "pkg/views.py", "func": "search"}, "focus": {"file": "pkg/views.py", "line": 6},
        "claim": "q from the request is concatenated into SQL executed by cursor.execute.",
        "cited_loci": [
            {"file": "pkg/views.py", "line": 4, "role": "entry_locus", "snippet": 'q = request.args.get("q")',
             "content_hash": HV},
            {"file": "pkg/views.py", "line": 5, "role": "flow_support", "snippet": "+ q +", "content_hash": HV},
            {"file": "pkg/views.py", "line": 6, "role": "sink_locus", "snippet": "cursor.execute(sql)",
             "content_hash": HV},
        ],
        "unresolved": [], "witness_edges": EDGES, "grade": "INFERRED",
    }
    item.update(over)
    return item


PROP = parse_candidate_item(_item(), CID, "injection")
CAND = PROP.candidate
IDENT = CandidateIdentityV1(candidate_id=CID, domain=CAND.domain, claim_kind=CAND.claim_kind, cwe=CAND.cwe,
                            entry=CAND.entry, focus=CAND.focus, claim=CAND.claim, grade=CAND.claimed_grade)


def _counter(line: int = 6, file: str = "pkg/views.py", snippet: str = "cursor.execute(sql)") -> CitationV1:
    return CitationV1(file=file, line=line, role="counter", snippet=snippet, content_hash=HV if "views" in file else HH)


def _weaken(n_counter: int = 1, argument: str = "The value passes a type check.") -> CritiqueResultV1:
    return CritiqueResultV1.model_validate_json(json.dumps({
        "candidate_id": CID, "verdict": "weaken", "requested_verdict": "weaken",
        "refutation": {"mechanism": "guarded", "applicability": "SOME", "target_claim": CAND.claim,
                       "affected_value": "q", "rebuttals": [{"support": {"file": "pkg/views.py", "line": 6,
                                                                         "role": "sink_locus"},
                                                             "counter_evidence": [0], "reason": "guard"}]},
        "counter_evidence": [_counter().model_dump() for _ in range(n_counter)], "argument": argument,
    }))


GROUNDED = GroundingResultV1(status="GROUNDED", failures=())


def _finding(result: CritiqueResultV1 | None = None, effective="weaken", normalization=None, grounding=GROUNDED):
    return critique_finding_of(result or _weaken(), effective_verdict=effective, normalization=normalization,
                               counter_grounding=grounding)


def _req(trigger="CRITIQUE_WEAKEN", *, candidate=CAND, rejection=None, finding="default", unit=UNIT,
         identity=IDENT, failures=()) -> RefineRequestV1:
    if finding == "default":
        finding = _finding() if trigger.startswith("CRITIQUE") else None
    return RefineRequestV1(
        candidate_id=CID, round=1, trigger=trigger, allowed_kinds=allowed_kinds_of(trigger), frozen_identity=identity,
        unit=unit, candidate=candidate, citations=PROP.citations if candidate is not None else (),
        grounding_failures=failures, rejection=rejection, critique_finding=finding,
    )


def _wire(kind="REFINE_EVIDENCE", candidate="default", cid=CID, response="Re-read the call site.") -> str:
    if candidate == "default":
        candidate = None if kind == "NO_FURTHER_EVIDENCE" else _item()
    return json.dumps({"candidate_id": cid, "refine_kind": kind, "candidate": candidate, "response": response})


def _rt(outcome: RefineOutcomeV1) -> RefineOutcomeV1:
    assert RefineOutcomeV1.model_validate_json(outcome.model_dump_json()) == outcome  # check 9 guarantee
    return outcome


def _parse(raw, request=None, files=frozenset(FILES)) -> RefineOutcomeV1:
    """An item → outcome, as ``run_refine`` builds it from a REFINE EMIT (an item the candidate contract rejects is
    ``REJECTED/REFINE_OUTPUT_INVALID``), then the shared check (checks 0, 3-9)."""
    request = request or _req()
    doc, scope = json.loads(raw), tuple(sorted(files))
    if doc["refine_kind"] == "NO_FURTHER_EVIDENCE":
        return _rt(check_refine_outcome(RefineOutcomeV1(status="NO_FURTHER_EVIDENCE", response=doc["response"],
                                                        scope=scope), request))
    try:
        prop = parse_candidate_item(doc["candidate"], doc["candidate_id"], request.unit.domain)
    except (ValidationError, ValueError, TypeError):
        return _rt(check_refine_outcome(RefineOutcomeV1(status="REJECTED", failure_code="REFINE_OUTPUT_INVALID",
                                                        scope=scope), request))
    return _rt(check_refine_outcome(RefineOutcomeV1(status="REFINED", refine_kind=doc["refine_kind"], proposal=prop,
                                                    response=doc["response"], scope=scope), request))


def _check(outcome, request=None) -> RefineOutcomeV1:
    return _rt(check_refine_outcome(outcome, request or _req()))


def _code(outcome: RefineOutcomeV1) -> str | None:
    return outcome.failure_code


# ------------------------------------------------------------------------------------- critique_finding_of


def test_t061_finding_only_for_refine_eligible_effective_verdicts() -> None:
    assert _finding().verdict == "weaken"
    for effective in ("stand", "suppress", "failed"):
        with pytest.raises(ValueError):
            _finding(effective=effective)


def test_t061_finding_rejects_triples_outside_the_normalization_table() -> None:
    with pytest.raises(ValueError):  # raw weaken cannot become unresolved without its normalization
        _finding(effective="unresolved")
    with pytest.raises(ValueError):  # normalization claimed, but the counter-evidence grounded
        _finding(effective="unresolved", normalization="WEAKEN_COUNTER_EVIDENCE_UNGROUNDED")
    suppress = CritiqueResultV1.model_validate_json(_weaken().model_copy(update={
        "verdict": "suppress", "requested_verdict": "suppress"}).model_dump_json().replace('"SOME"', '"ALL"'))
    with pytest.raises(ValueError):  # a valid suppress (no normalization) is terminal, never REFINE-eligible
        _finding(suppress, effective="suppress")
    got = _finding(suppress, effective="unresolved", normalization="SUPPRESS_FROZEN_SUPPORT_UNMAPPED")
    assert (got.verdict, got.raw_verdict) == ("unresolved", "suppress")


def test_t061_weaken_ungrounded_becomes_unresolved_finding_and_request() -> None:
    bad = GroundingResultV1(status="EVIDENCE_REFERENCE_INVALID",
                            failures=(CitationFailureV1(index=0, reason="snippet_mismatch"),))
    got = _finding(effective="unresolved", normalization="WEAKEN_COUNTER_EVIDENCE_UNGROUNDED", grounding=bad)
    assert (got.verdict, got.raw_verdict, got.normalization) == ("unresolved", "weaken",
                                                                 "WEAKEN_COUNTER_EVIDENCE_UNGROUNDED")
    assert got.counter_evidence == () and got.withheld_counter_evidence == 1
    assert _req("CRITIQUE_UNRESOLVED", finding=got).trigger == "CRITIQUE_UNRESOLVED"


def test_t061_parser_downgraded_suppress_with_ungrounded_counter_is_refinable() -> None:
    downgraded = CritiqueResultV1(
        candidate_id=CID, verdict="unresolved", requested_verdict="suppress", refutation=_weaken().refutation,
        counter_evidence=(_counter(),), argument="claimed neutralized", reason_code="SUPPRESS_COUNTER_EVIDENCE_UNBOUND")
    bad = GroundingResultV1(status="EVIDENCE_REFERENCE_INVALID",
                            failures=(CitationFailureV1(index=0, reason="snippet_mismatch"),))
    got = _finding(downgraded, effective="unresolved", grounding=bad)
    assert got.counter_evidence == () and got.withheld_counter_evidence >= 1
    assert got.reason_code == "SUPPRESS_COUNTER_EVIDENCE_UNBOUND"
    _req("CRITIQUE_UNRESOLVED", finding=got)


def test_t061_finding_keeps_source_index_of_grounded_counter_evidence() -> None:
    three = _weaken(3)
    one_failed = GroundingResultV1(status="EVIDENCE_REFERENCE_INVALID",
                                   failures=(CitationFailureV1(index=1, reason="line_out_of_range"),))
    bad = critique_finding_of(three, effective_verdict="unresolved", normalization="WEAKEN_COUNTER_EVIDENCE_UNGROUNDED",
                              counter_grounding=one_failed)
    assert [c.source_index for c in bad.counter_evidence] == [0, 2] and bad.withheld_counter_evidence == 1


def test_t061_finding_truncates_at_the_caps() -> None:
    got = _finding(_weaken(20, argument="a" * 2500))
    assert [c.source_index for c in got.counter_evidence] == list(range(16))
    assert got.truncated is True and got.withheld_counter_evidence == 0 and len(got.argument) == 2000
    assert _finding().truncated is False


def test_t061_finding_needs_the_grounding_of_present_counter_evidence() -> None:
    with pytest.raises(ValueError):
        _finding(grounding=None)


# -------------------------------------------------------------------------------------- request invariants


def test_t061_request_allowed_kinds_follow_the_trigger() -> None:
    assert allowed_kinds_of("EVIDENCE_REFERENCE_INVALID") == ("REFINE_EVIDENCE",)
    assert allowed_kinds_of("CRITIQUE_WEAKEN") == allowed_kinds_of("CRITIQUE_UNRESOLVED") == (
        "REFINE_EVIDENCE", "REFINE_GRAPH")
    with pytest.raises(ValidationError):  # a Critique trigger must allow both kinds
        RefineRequestV1.model_validate(_req().model_dump() | {"allowed_kinds": ("REFINE_EVIDENCE",)})


def test_t061_request_shape_rules() -> None:
    rejection = CandidateRejectionV1(index=0, reason="missing role", raw_item=json.dumps(_item()))
    _req("EVIDENCE_REFERENCE_INVALID", candidate=None, rejection=rejection)
    with pytest.raises(ValidationError):  # both candidate and rejection
        _req("EVIDENCE_REFERENCE_INVALID", rejection=rejection)
    with pytest.raises(ValidationError):  # neither
        _req("EVIDENCE_REFERENCE_INVALID", candidate=None)
    with pytest.raises(ValidationError):  # Critique trigger without a finding
        _req("CRITIQUE_WEAKEN", finding=None)
    with pytest.raises(ValidationError):  # finding verdict does not match the trigger
        _req("CRITIQUE_UNRESOLVED")
    other = _finding().model_copy(update={"candidate_id": "u0000-001"})
    with pytest.raises(ValidationError):  # finding of another candidate
        RefineRequestV1.model_validate(_req().model_dump() | {"critique_finding": other.model_dump()})


def test_t061_refine_scope_unions_read_scope_candidate_files_and_counter_files() -> None:
    helper_ce = CritiqueResultV1.model_validate_json(_weaken().model_dump_json().replace(
        '"file":"pkg/views.py","line":6,"content_hash":"' + HV, '"file":"pkg/helpers.py","line":1,"content_hash":"' + HH
    ).replace('"snippet":"cursor.execute(sql)","role":"counter"', '"snippet":"def clean(x):","role":"counter"'))
    assert refine_scope_of(_req(finding=_finding(helper_ce))) == {"pkg/views.py", "pkg/helpers.py"}
    assert refine_scope_of(_req()) == {"pkg/views.py"}


# -------------------------------------------------------------------------------------------- wire parser


def test_t061_parse_refined_rebinds_the_frozen_id_and_records_the_scope() -> None:
    out = _parse(_wire())
    assert out.status == "REFINED" and out.refine_kind == "REFINE_EVIDENCE"
    assert out.proposal is not None and out.proposal.candidate.id == CID
    assert out.scope == ("pkg/views.py",) and out.response == "Re-read the call site." and out.failure_code is None


def test_t061_parse_no_further_evidence() -> None:
    out = _parse(_wire("NO_FURTHER_EVIDENCE"))
    assert (out.status, out.proposal, out.refine_kind) == ("NO_FURTHER_EVIDENCE", None, None)


def test_t061_check3_target_and_check4_kind() -> None:
    assert _code(_parse(_wire(cid="u0000-001"))) == "REFINE_TARGET_MISMATCH"
    req = _req("EVIDENCE_REFERENCE_INVALID", finding=None,
               failures=(CitationFailureV1(index=0, reason="snippet_mismatch"),))
    assert _code(_parse(_wire("REFINE_GRAPH"), req)) == "REFINE_KIND_NOT_ALLOWED"
    assert _parse(_wire("NO_FURTHER_EVIDENCE"), req).status == "NO_FURTHER_EVIDENCE"  # always allowed


@pytest.mark.parametrize("over", [
    {"focus": {"file": "pkg/elsewhere.py", "line": 3}},  # outside the rendered scope
    {"grade": "OBSERVED"},  # outside ClaimedGrade -> item admission fails before the identity check
    {"witness_edges": [{"from": "a", "to": "b", "provenance": "deterministic"}]},
    {"domain": "authz"},  # domain alone: unit domain / DOMAIN_CLAIM mismatch at check 5, never reaches 6
    {"claim_kind": "missing_control"},
])
def test_t061_check5_item_contract(over) -> None:
    assert _code(_parse(_wire(candidate=_item(**over)))) == "REFINE_OUTPUT_INVALID"


@pytest.mark.parametrize("over", [
    {"cwe": "CWE-564"}, {"entry": {"file": "pkg/views.py", "func": "other"}},
    {"focus": {"file": "pkg/views.py", "line": 5}},
    {"claim": "A different claim about the same sink."}, {"grade": "AGENT_PROPOSED"},
    {"claim": " q from the request is concatenated into SQL executed by cursor.execute."},  # whitespace only
])
def test_t061_check6_identity(over) -> None:
    assert _code(_parse(_wire("REFINE_GRAPH", candidate=_item(**over)))) == "REFINE_IDENTITY_CHANGED"


def test_t061_wrong_domain_rejection_repair_is_never_accepted() -> None:
    # Frozen identity domain X (authz) from a wrong-domain rejected item; the unit domain is Y (injection).
    authz = _item(domain="authz", claim_kind="missing_control", cwe="CWE-639",
                  cited_loci=[{"file": "pkg/views.py", "line": n, "role": r, "snippet": s, "content_hash": HV}
                              for n, r, s in ((4, "entry_locus", 'q = request.args.get("q")'),
                                              (6, "protected_op_locus", "cursor.execute(sql)"),
                                              (3, "inspected_scope_proof", "def search(cursor):"))])
    ident = IDENT.model_copy(update={"domain": "authz", "claim_kind": "missing_control", "cwe": "CWE-639"})
    rejection = CandidateRejectionV1(index=0, reason="wrong domain", raw_item=json.dumps(authz))
    req = _req("EVIDENCE_REFERENCE_INVALID", candidate=None, rejection=rejection, identity=ident)
    assert _code(_parse(_wire(candidate=authz), req)) == "REFINE_OUTPUT_INVALID"  # kept X: item contract
    fixed = _item(cwe="CWE-639")  # corrected to Y (and its claim kind): passes 5, then identity differs
    assert _code(_parse(_wire(candidate=fixed), req)) == "REFINE_IDENTITY_CHANGED"


def test_t061_check7_evidence_kind_keeps_edges() -> None:
    moved = _item(witness_edges=[{"from": "pkg/views.py:5", "to": "pkg/views.py:6", "provenance": "llm_inferred"}])
    assert _code(_parse(_wire("REFINE_EVIDENCE", candidate=moved))) == "REFINE_KIND_VIOLATION"
    assert _parse(_wire("REFINE_GRAPH", candidate=moved)).status == "REFINED"
    rejection = CandidateRejectionV1(index=0, reason="missing role", raw_item=json.dumps(_item()))
    repair = _req("EVIDENCE_REFERENCE_INVALID", candidate=None, rejection=rejection)
    assert _parse(_wire("REFINE_EVIDENCE", candidate=moved), repair).status == "REFINED"  # nothing to compare


# -------------------------------------------------------------------------------- shared check, direct use


def _refined(candidate=None, citations=None, kind="REFINE_EVIDENCE", scope=("pkg/views.py",)) -> RefineOutcomeV1:
    prop = AnalysisProposalV1(candidate=candidate or CAND, citations=citations or PROP.citations)
    return RefineOutcomeV1(status="REFINED", refine_kind=kind, proposal=prop, response="ok", scope=scope)


def test_t061_check_accepts_a_valid_direct_outcome() -> None:
    assert _check(_refined()).status == "REFINED"


def test_t061_check_direct_cases() -> None:
    assert _code(_check(_refined(CAND.model_copy(update={"id": "u0000-009"})))) == "REFINE_TARGET_MISMATCH"
    ev_req = _req("EVIDENCE_REFERENCE_INVALID", finding=None)
    assert _code(_check(_refined(kind="REFINE_GRAPH"), ev_req)) == "REFINE_KIND_NOT_ALLOWED"
    shifted = tuple(c.model_copy(update={"line": c.line + 0}) for c in PROP.citations[::-1])
    assert _code(_check(_refined(citations=shifted))) == "REFINE_OUTPUT_INVALID"  # coordinates differ from loci
    assert _code(_check(_refined(scope=()))) == "REFINE_OUTPUT_INVALID"  # candidate file outside outcome.scope
    assert _code(_check(_refined(scope=("pkg/other.py", "pkg/views.py")))) == "REFINE_OUTPUT_INVALID"  # ⊄ request
    other_unit = UNIT.model_copy(update={"domain": "authz"})
    assert _code(_check(_refined(), _req(unit=other_unit))) == "REFINE_OUTPUT_INVALID"  # domain != unit domain
    changed = CAND.model_copy(update={"claim": "Another claim."})
    assert _code(_check(_refined(changed))) == "REFINE_IDENTITY_CHANGED"
    edges = CAND.model_copy(update={"witness_edges": ()})
    edges = edges.model_copy(update={"depends_on_inferred": False})
    assert _code(_check(_refined(edges))) == "REFINE_KIND_VIOLATION"


def test_t064_check_binds_ledger_key_to_the_line_key() -> None:
    # step ③ (04 §5.1, 08 §4.2): each locus's ledger_key is its own line:<n>:<path> key
    loci = tuple(lo.model_copy(update={"ledger_key": f"sha256:{HV}"}) for lo in CAND.cited_loci)
    assert _code(_check(_refined(CAND.model_copy(update={"cited_loci": loci})))) == "REFINE_OUTPUT_INVALID"
    other = tuple(lo.model_copy(update={"ledger_key": f"line:{lo.line + 1}:{lo.file}"}) for lo in CAND.cited_loci)
    assert _code(_check(_refined(CAND.model_copy(update={"cited_loci": other})))) == "REFINE_OUTPUT_INVALID"
    assert all(lo.ledger_key == f"line:{lo.line}:{lo.file}" for lo in CAND.cited_loci)
    assert _check(_refined()).status == "REFINED"


def test_t061_check_lone_surrogate_field_is_rejected_without_raising() -> None:
    bad = CAND.model_copy(update={"claim": CAND.claim + "\udc80"})
    out = _check(_refined(bad))
    assert _code(out) == "REFINE_OUTPUT_INVALID"


def test_t061_check_audit_text_surrogates_become_safe_rejections() -> None:
    nfe = RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                          failure_code=None, response="none\udc80", detail="", scope=("pkg/views.py",))
    out = _check(nfe)
    assert _code(out) == "REFINE_OUTPUT_INVALID" and out.response == "none\\udc80"
    assert out.scope == ("pkg/views.py",)
    seam = RefineOutcomeV1.model_construct(status="REJECTED", refine_kind=None, proposal=None,
                                           failure_code="REFINE_ANALYSIS_FAILED", response="",
                                           detail="boom\udc80", scope=())
    out = _check(seam)
    assert _code(out) == "REFINE_OUTPUT_INVALID" and out.detail == "outcome holds text that UTF-8 cannot encode"
    out.model_dump_json()


def test_t061_check_status_combinations_from_model_construct() -> None:
    refined_no_proposal = RefineOutcomeV1.model_construct(status="REFINED", refine_kind="REFINE_EVIDENCE",
                                                          proposal=None, failure_code=None, response="",
                                                          detail="", scope=())
    assert _code(_check(refined_no_proposal)) == "REFINE_OUTPUT_SCHEMA_INVALID"
    nfe_with_code = RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                                    failure_code="REFINE_OUTPUT_INVALID", response="",
                                                    detail="", scope=())
    assert _code(_check(nfe_with_code)) == "REFINE_OUTPUT_SCHEMA_INVALID"


def test_t061_r5h1_malformed_constructed_field_is_caught_from_field_data() -> None:
    # r5 H1: a model_construct'ed nested value of the wrong type must not pass on instance reuse.
    bad_prop = AnalysisProposalV1.model_construct(candidate=CAND, citations="not a tuple")
    out = _check(RefineOutcomeV1(status="REFINED", refine_kind="REFINE_EVIDENCE", proposal=bad_prop, response="ok",
                                 scope=("pkg/views.py",)))
    assert _code(out) == "REFINE_OUTPUT_SCHEMA_INVALID"
    wrong_type = RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                                 failure_code=None, response=123, detail="", scope=())
    out = _check(wrong_type)
    assert _code(out) == "REFINE_OUTPUT_SCHEMA_INVALID" and out.response == ""
    unsorted = RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                               failure_code=None, response="", detail="",
                                               scope=("pkg/views.py", "pkg/a.py"))
    out = _check(unsorted)
    assert _code(out) == "REFINE_OUTPUT_SCHEMA_INVALID" and out.scope == ()  # not sorted -> not kept


def test_t061_r5h1_surrogate_in_a_scope_string_yields_an_empty_rejection_scope() -> None:
    sur = "pkg/v\udc80.py"
    unit = UNIT.model_copy(update={"read_scope": ("pkg/views.py", sur)})  # even inside the request scope
    for scope in ((sur,), ("pkg/views.py", sur)):
        nfe = RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                              failure_code=None, response="", detail="", scope=scope)
        out = _check(nfe, _req(unit=unit))
        assert _code(out) == "REFINE_OUTPUT_INVALID" and out.scope == ()


def test_t061_rejection_keeps_a_safe_in_scope_scope_only() -> None:
    outside = RefineOutcomeV1(status="NO_FURTHER_EVIDENCE", response="x", scope=("pkg/other.py",))
    out = _check(outside)
    assert _code(out) == "REFINE_OUTPUT_INVALID" and out.scope == ()
    inside = _check(_refined(CAND.model_copy(update={"claim": "Another claim."})))
    assert inside.scope == ("pkg/views.py",)


def test_t061_safe_audit_text() -> None:
    assert safe_audit_text("plain", 10) == "plain"
    assert safe_audit_text("a\udc80b", 100) == "a\\udc80b"
    assert len(safe_audit_text("x" * 50, 5)) == 5


# ---------------------------------------------------------------------------------- T06-2 / T06-4: harness


def test_t062_harness_carries_no_target_tokens() -> None:
    for token in TARGET_TOKENS:
        assert token not in REFINE_HARNESS.lower()


def test_t064_refine_harness_states_mode_precedence_and_the_turn_contract() -> None:
    assert REFINE_HARNESS.startswith("# REFINE MODE")
    assert "narrows the OUTPUT CONTRACT of the\nanalysis harness" in REFINE_HARNESS
    assert "## REFINE OUTPUT CONTRACT" in REFINE_HARNESS
    example = json.loads(REFINE_HARNESS.split("```json\n", 1)[1].split("\n```", 1)[0])
    assert set(example) == {"nodes", "edges", "action"}
    assert set(example["action"]) == {"kind", "refine_kind", "candidate"} and example["action"]["kind"] == "EMIT"
    assert "provenance" not in json.dumps(example)


def test_t064_refine_harness_states_both_decline_outcomes_and_the_conditional_path_keep() -> None:
    # NO_FURTHER_EVIDENCE (a SETTLE of the focus) forwards only a critiqued candidate; REFINE_EVIDENCE keeps the support
    # path only when a current candidate exists (refine.py check 7)
    flat = " ".join(REFINE_HARNESS.split())
    decline = flat.split("If you have no further evidence to give, `SETTLE`", 1)[1].split("**Never change", 1)[0]
    assert "with a `critique_finding`" in decline and "forwarded for dynamic confirmation" in decline
    assert "without a `critique_finding`" in decline and "closes as inconclusive" in decline
    assert "it is not forwarded" in decline
    evidence = flat.split("- `REFINE_EVIDENCE` —", 1)[1].split("- `REFINE_GRAPH`", 1)[0]
    assert "When the request carries a current `candidate`" in evidence and "same support path" in evidence
    assert "When `candidate` is `null`" in evidence and "no current version to keep" in evidence


# ------------------------------------------------------------------------------- T06-4: REFINE resumes the loop


@dataclass(frozen=True)
class Reply:
    text: str
    ok: bool = True
    error: str = ""


class Scripted:
    """A one-argument fake: the initial loop is played by ``ItemAgent``; REFINE turns by ``refine(prompt)``."""

    def __init__(self, refine=None, raises: BaseException | None = None) -> None:
        self.agent = ItemAgent(lambda prompt: [_item()])
        self.refine, self.raises, self.prompts = refine, raises, []

    def __call__(self, prompt: str):
        self.prompts.append(prompt)
        if "# REFINE REQUEST" in prompt:
            if self.raises is not None:
                raise self.raises
            return Reply(self.refine(prompt))
        return Reply(self.agent(prompt))


VIEW = MeteredSnapshotView(pin_contents({p: t.encode() for p, t in FILES.items()}, repo_label="t"), EvidenceLedger())


def _loop():
    run = run_analysis_loop(UNIT, threat_model=TM, playbook_text=PLAYBOOK, harness_text=ANALYSIS_HARNESS, view=VIEW,
                            llm=Scripted(), id_prefix="u0000")
    (prop,) = run.proposals
    return run.loop_state, prop


def _loop_req(trigger="CRITIQUE_WEAKEN"):
    state, prop = _loop()
    return _req(trigger, candidate=prop.candidate).model_copy(update={"citations": prop.citations, "loop": state})


def _resume(req, llm) -> RefineOutcomeV1:
    return _rt(run_refine(req, threat_model=TM, playbook_text=PLAYBOOK, analysis_harness_text=ANALYSIS_HARNESS,
                          refine_harness_text=REFINE_HARNESS, view=VIEW, llm=llm))


def _grew(before, after) -> bool:
    return ({n.id for n in before.graph.nodes} <= {n.id for n in after.graph.nodes}
            and {e.key for e in before.graph.edges} <= {e.key for e in after.graph.edges}
            and set(before.served_keys) <= set(after.served_keys) and after.loop_id == before.loop_id)


def test_t064_refined_rejected_and_declined_each_carry_a_grown_loop_after() -> None:
    req = _loop_req()
    refined = _resume(req, Scripted(refine_turn(_item())))
    assert refined.status == "REFINED" and refined.proposal.candidate.id == CID
    changed = _resume(req, Scripted(refine_turn(_item(claim="A different claim about the same sink."))))
    assert _code(changed) == "REFINE_IDENTITY_CHANGED"
    declined = _resume(req, Scripted(settle_focus("nothing more")))
    assert declined.status == "NO_FURTHER_EVIDENCE" and declined.response == "nothing more"
    for out in (refined, changed, declined):
        assert out.loop_after is not None and _grew(req.loop, out.loop_after)
        assert out.loop_after.steps_used > req.loop.steps_used


def test_t064_refine_graph_may_change_the_path_and_evidence_may_not() -> None:
    req = _loop_req()
    entry, _, sink = _item()["cited_loci"]
    flow = {**entry, "role": "flow_support", "snippet": "request.args.get"}
    moved = _item(cited_loci=[entry, flow, sink])  # support path 4 -> 6: line 5 is no longer on it
    assert _code(_resume(req, Scripted(refine_turn(moved, "REFINE_EVIDENCE")))) == "REFINE_KIND_VIOLATION"
    assert _resume(req, Scripted(refine_turn(moved, "REFINE_GRAPH"))).status == "REFINED"


def test_t064_refine_turns_end_no_further_evidence_when_the_steps_run_out() -> None:
    req = _loop_req()
    llm = Scripted(lambda prompt: turn({"kind": "CONTINUE", "targets": [
        {"file": "pkg/views.py", "symbol": None, "start": 1, "end": 2, "reason": "reread"}]}))
    out = _resume(req, llm)
    assert out.status == "NO_FURTHER_EVIDENCE" and out.loop_after is not None
    assert sum("# REFINE REQUEST" in p for p in llm.prompts) == 6  # refine_max_steps


def test_t064_failed_calls_are_refine_analysis_failed_with_the_loop_kept() -> None:
    req = _loop_req()
    out = _resume(req, Scripted(raises=RuntimeError("down")))
    assert _code(out) == "REFINE_ANALYSIS_FAILED" and out.loop_after is not None and _grew(req.loop, out.loop_after)


def test_t064_caller_errors_raise_before_any_call() -> None:
    llm = Scripted(refine_turn(_item()))
    with pytest.raises(ValueError, match="loop state"):
        _resume(_req(), llm)  # a step-3 request carries its loop
    with pytest.raises(ValueError, match="refine_harness_text"):
        run_refine(_loop_req(), threat_model=TM, playbook_text=PLAYBOOK, analysis_harness_text=ANALYSIS_HARNESS,
                   refine_harness_text="  ", view=VIEW, llm=llm)
    empty = MeteredSnapshotView(pin_contents({}, repo_label="e"), EvidenceLedger())
    with pytest.raises(ValueError, match="not served"):
        run_refine(_loop_req(), threat_model=TM, playbook_text=PLAYBOOK, analysis_harness_text=ANALYSIS_HARNESS,
                   refine_harness_text=REFINE_HARNESS, view=empty, llm=llm)
    assert not any("# REFINE REQUEST" in p for p in llm.prompts)


def test_t064_refine_prompt_carries_the_request_without_unit_or_loop() -> None:
    req = _loop_req()
    llm = Scripted(refine_turn(_item()))
    _resume(req, llm)
    prompt = next(p for p in llm.prompts if "# REFINE REQUEST" in p)
    heads = ["# Analysis agent", "# REFINE MODE", "# THREAT MODEL", "# PLAYBOOK", "# REFINE REQUEST",
             "# FOOTPRINT SUMMARY", "# LAST TURN", "# SOURCE WINDOWS"]
    assert [prompt.index(h) for h in heads] == sorted(prompt.index(h) for h in heads)
    request_json = json.loads(prompt.split("# REFINE REQUEST", 1)[1].split("```json\n", 1)[1].split("\n```", 1)[0])
    assert "unit" not in request_json and "loop" not in request_json and request_json["candidate_id"] == CID
    assert "REFINE CRITIQUE_WEAKEN" in prompt.split("## OBLIGATIONS", 1)[1]  # the request's unmet item is an obligation
    for token in TARGET_TOKENS:
        assert token not in prompt.lower()


def test_t062_clean_room_breach_propagates_from_refine_and_critique() -> None:
    breach = CleanRoomBreach("TOOL_USE_DETECTED", "TOOL_USE_DETECTED", phase="analysis_refine", call_index=3)
    with pytest.raises(CleanRoomBreach):
        _resume(_loop_req(), Scripted(raises=breach))

    def raising(prompt):
        raise breach
    with pytest.raises(CleanRoomBreach):
        run_critique(CAND, PLAYBOOK, CRITIQUE_HARNESS, VIEW, llm=raising)


# ---- creview2 H3: the shared check rejects deeply nested malformed field data and never raises ----


def _deep(n: int) -> list:
    deep: list = []
    for _ in range(n):
        deep = [deep]
    return deep


@pytest.mark.parametrize("field", ["response", "scope", "detail"])
def test_creview2_h3_deeply_nested_field_data_is_rejected_not_raised(field) -> None:
    body = {"status": "NO_FURTHER_EVIDENCE", "refine_kind": None, "proposal": None, "failure_code": None,
            "response": "", "detail": "", "scope": ()}
    body[field] = _deep(100_000)
    out = _check(RefineOutcomeV1.model_construct(**body))
    assert out.status == "REJECTED" and _code(out) == "REFINE_OUTPUT_SCHEMA_INVALID"
    assert out.response == "" and out.scope == () and "nests deeper" in out.detail


def test_creview2_h3_residual_check_failure_is_a_schema_rejection(monkeypatch) -> None:
    import opencheck.agents.refine as refine_mod

    def boom(*_a, **_k):
        raise RecursionError("maximum recursion depth exceeded")
    monkeypatch.setattr(refine_mod, "_field_data", boom)
    out = _check(RefineOutcomeV1(status="NO_FURTHER_EVIDENCE", response="ok", scope=()))
    assert out.status == "REJECTED" and _code(out) == "REFINE_OUTPUT_SCHEMA_INVALID"
    assert out.detail == "structural check failed on malformed data: RecursionError"
