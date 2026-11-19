"""REFINE wiring — the single-shot Critique→Analysis round trip (design 06 §4.5-§4.6, tasks T06-1 / T06-2).

When a Critique leaves a candidate ``weaken`` / ``unresolved`` (or its citations did not ground), the Orchestrator asks
the Analysis agent to strengthen it. The **agent** decides how: supplement citations (``REFINE_EVIDENCE``), repair the
inferred edges (``REFINE_GRAPH``) or answer that it has nothing more (``NO_FURTHER_EVIDENCE``). This module is host
scaffolding only:

* ``critique_finding_of`` — project a Critique result (after 07's normalization and counter-evidence grounding) into the
  finding the Analysis agent reads (grounded counter-evidence only, bounded sizes).
* ``RefineRequestV1`` / ``refine_scope_of`` — the request the Orchestrator builds, and the file scope it permits.
* ``check_refine_outcome`` — the ONE shared structural check of a REFINE outcome, used by the wire parser and by the
  Orchestrator on every injected seam result. Field and reference comparison only: target id, allowed kind, item
  contract, frozen identity, edge immutability for ``REFINE_EVIDENCE``, frozen-id re-binding, whole-result round trip.
  It never judges whether the answer is right — re-Critique and Stage 2 do that.
* ``parse_refine_output`` / ``build_refine_prompt`` / ``run_refine`` — the wire parser, the prompt and the single-shot
  entry point (prompt → injected ``llm`` → parse).

Every host check moves only toward retention: a violating outcome becomes ``REJECTED`` (the previous version is kept),
never a kill. Nothing here catches ``CleanRoomBreach`` (a ``BaseException``): it propagates to the Orchestrator's stop
handler. Dependency direction: ``core`` ← this module ← ``agents.orchestrator`` (this module never imports it).
"""
from __future__ import annotations

import warnings
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from opencheck.agents.analysis import (
    AnalysisLoopConfigV1,
    AnalysisLoopStateV1,
    AnalysisProposalV1,
    CandidateRejectionV1,
    resume_refine,
)
from opencheck.agents.critique import (
    Applicability,
    CritiqueReasonCode,
    CritiqueResultV1,
    RefutationMechanism,
    RequestedVerdict,
    SupportRefV1,
)
from opencheck.agents.prompt_common import LlmFn
from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.discovery import CandidateV1
from opencheck.core.dispatch import WorkUnitV1
from opencheck.core.evidence_verifier import (
    CitationFailureV1,
    CitationV1,
    GroundingResultV1,
)
from opencheck.core.ledger import line_key
from opencheck.core.metered_view import MeteredSnapshotView
from opencheck.core.state_policy import (  # RefineTrigger: values/meaning owned here (06), code location core
    CandidateIdentityV1,
    CritiqueNormalization,
    CritiqueVerdict,
    RefineTrigger,
)
from opencheck.threat_models.models_v2 import ThreatModelV2

__all__ = [
    "CritiqueFindingV1", "FindingCounterEvidenceV1", "FindingRebuttalV1", "RefineFailureCode", "RefineKind",
    "RefineOutcomeV1", "RefineRequestV1", "RefineStatus", "RefineTrigger", "allowed_kinds_of", "check_refine_outcome",
    "critique_finding_of", "refine_scope_of", "run_refine", "safe_audit_text",
]

RefineKind = Literal["REFINE_EVIDENCE", "REFINE_GRAPH"]
RefineStatus = Literal["REFINED", "NO_FURTHER_EVIDENCE", "REJECTED"]
RefineFailureCode = Literal[
    "REFINE_ANALYSIS_FAILED", "REFINE_OUTPUT_MALFORMED", "REFINE_OUTPUT_SCHEMA_INVALID",
    "REFINE_TARGET_MISMATCH", "REFINE_KIND_NOT_ALLOWED", "REFINE_KIND_VIOLATION",
    "REFINE_IDENTITY_CHANGED", "REFINE_OUTPUT_INVALID",
]
_ALLOWED_KINDS: dict[str, tuple[RefineKind, ...]] = {
    "EVIDENCE_REFERENCE_INVALID": ("REFINE_EVIDENCE",),
    "CRITIQUE_WEAKEN": ("REFINE_EVIDENCE", "REFINE_GRAPH"),
    "CRITIQUE_UNRESOLVED": ("REFINE_EVIDENCE", "REFINE_GRAPH"),
}
_TRIGGER_VERDICT = {"CRITIQUE_WEAKEN": "weaken", "CRITIQUE_UNRESOLVED": "unresolved"}
_MAX_COUNTER, _MAX_REBUTTALS, _MAX_REASON, _MAX_ARGUMENT, _MAX_VALUE = 16, 32, 500, 2000, 500
_MAX_RESPONSE, _MAX_DETAIL = 2000, 500


def safe_audit_text(text: str, limit: int) -> str:
    """A UTF-8-encodable rendering of ``text`` cut to ``limit`` (design 06 §4.5). An unpaired surrogate becomes an ASCII
    escape (``\\udc80``); an encodable string is returned unchanged (then cut). Representation only — no judgment."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")[:limit]


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


# ----------------------------------------------------------------------------------------- Critique finding


class FindingRebuttalV1(FrozenStrictModel):
    support: SupportRefV1
    reason: str = Field(max_length=_MAX_REASON)


class FindingCounterEvidenceV1(FrozenStrictModel):
    source_index: int = Field(ge=0)  # position in the raw Critique result's counter_evidence
    citation: CitationV1


class CritiqueFindingV1(FrozenStrictModel):
    """The Critique result as the Analysis agent reads it (design 06 §4.5). Only grounded counter-evidence is shown."""

    candidate_id: str = Field(min_length=1)
    verdict: Literal["weaken", "unresolved"]  # the effective verdict (the one the REFINE trigger names)
    raw_verdict: CritiqueVerdict
    requested_verdict: RequestedVerdict | None
    reason_code: CritiqueReasonCode | None
    normalization: CritiqueNormalization | None
    mechanism: RefutationMechanism | None
    applicability: Applicability | None
    affected_value: str | None = Field(default=None, max_length=_MAX_VALUE)
    rebuttals: tuple[FindingRebuttalV1, ...] = Field(max_length=_MAX_REBUTTALS)
    counter_evidence: tuple[FindingCounterEvidenceV1, ...] = Field(max_length=_MAX_COUNTER)
    withheld_counter_evidence: int = Field(ge=0)
    argument: str = Field(max_length=_MAX_ARGUMENT)
    truncated: bool

    @model_validator(mode="after")
    def _ordered(self) -> CritiqueFindingV1:
        idx = [c.source_index for c in self.counter_evidence]
        if idx != sorted(set(idx)):
            raise ValueError("counter_evidence source_index must be strictly ascending")
        return self


# (raw verdict, effective verdict, normalization, the counter-evidence grounding it requires) — 07 §4.2 rows that end
# REFINE-eligible. ``None`` in the last slot = any grounding (absent counter-evidence included).
_FINDING_ROWS = {
    ("weaken", "weaken", None): {None, "GROUNDED"},
    ("unresolved", "unresolved", None): {None, "GROUNDED", "EVIDENCE_REFERENCE_INVALID"},
    ("weaken", "unresolved", "WEAKEN_COUNTER_EVIDENCE_UNGROUNDED"): {"EVIDENCE_REFERENCE_INVALID"},
    ("suppress", "unresolved", "SUPPRESS_FROZEN_SUPPORT_UNMAPPED"): {"GROUNDED"},
}


def critique_finding_of(
    result: CritiqueResultV1,
    *,
    effective_verdict: CritiqueVerdict,
    normalization: CritiqueNormalization | None,
    counter_grounding: GroundingResultV1 | None,
) -> CritiqueFindingV1:
    """Project ``result`` into the finding for the next REFINE. Host wiring defects raise ``ValueError``."""
    if result.counter_evidence and counter_grounding is None:
        raise ValueError("counter-evidence present but its grounding result is missing")
    status = None if counter_grounding is None else counter_grounding.status
    allowed = _FINDING_ROWS.get((result.verdict, effective_verdict, normalization))
    if allowed is None or status not in allowed:
        raise ValueError(f"({result.verdict}, {effective_verdict}, {normalization}, {status}) is not a REFINE-eligible "
                         "row of the 07 normalization table")
    failed = set() if counter_grounding is None else {f.index for f in counter_grounding.failures}
    grounded = [(i, c) for i, c in enumerate(result.counter_evidence) if i not in failed]
    withheld = sum(1 for i in range(len(result.counter_evidence)) if i in failed)
    truncated = len(grounded) > _MAX_COUNTER
    ref = result.refutation
    rebuttals_raw = () if ref is None else ref.rebuttals
    truncated |= len(rebuttals_raw) > _MAX_REBUTTALS
    rebuttals = []
    for r in rebuttals_raw[:_MAX_REBUTTALS]:
        truncated |= len(r.reason) > _MAX_REASON
        rebuttals.append(FindingRebuttalV1(support=r.support, reason=r.reason[:_MAX_REASON]))
    affected = None if ref is None else ref.affected_value
    if affected is not None and len(affected) > _MAX_VALUE:
        truncated, affected = True, affected[:_MAX_VALUE]
    truncated |= len(result.argument) > _MAX_ARGUMENT
    return CritiqueFindingV1(
        candidate_id=result.candidate_id, verdict=effective_verdict, raw_verdict=result.verdict,  # type: ignore[arg-type]
        requested_verdict=result.requested_verdict, reason_code=result.reason_code, normalization=normalization,
        mechanism=None if ref is None else ref.mechanism, applicability=None if ref is None else ref.applicability,
        affected_value=affected, rebuttals=tuple(rebuttals),
        counter_evidence=tuple(FindingCounterEvidenceV1(source_index=i, citation=c) for i, c in grounded[:_MAX_COUNTER]),
        withheld_counter_evidence=withheld, argument=result.argument[:_MAX_ARGUMENT], truncated=truncated,
    )


# ------------------------------------------------------------------------------------------------- request


def _candidate_files(candidate: CandidateV1) -> frozenset[str]:
    return frozenset({candidate.entry.file, candidate.focus.file, *(lo.file for lo in candidate.cited_loci)})


class RefineRequestV1(FrozenStrictModel):
    """What the Orchestrator asks the refine seam (design 06 §4.5)."""

    candidate_id: str = Field(min_length=1)
    round: int = Field(ge=1)
    trigger: RefineTrigger
    allowed_kinds: tuple[RefineKind, ...]
    frozen_identity: CandidateIdentityV1
    unit: WorkUnitV1
    candidate: CandidateV1 | None
    citations: tuple[CitationV1, ...]
    grounding_failures: tuple[CitationFailureV1, ...]
    rejection: CandidateRejectionV1 | None
    critique_finding: CritiqueFindingV1 | None
    loop: AnalysisLoopStateV1 | None = None  # step ③: the state of the loop that emitted the candidate (07 §4.6)

    @model_validator(mode="after")
    def _shape(self) -> RefineRequestV1:
        if self.allowed_kinds != _ALLOWED_KINDS[self.trigger]:
            raise ValueError(f"allowed_kinds for {self.trigger} must be {_ALLOWED_KINDS[self.trigger]}")
        if self.frozen_identity.candidate_id != self.candidate_id:
            raise ValueError("frozen_identity belongs to a different candidate")
        if (self.candidate is None) == (self.rejection is None):
            raise ValueError("a refine request carries exactly one of candidate / rejection")
        if self.rejection is not None and (self.citations or self.grounding_failures):
            raise ValueError("a rejection repair carries no citations or grounding failures")
        if self.candidate is not None:
            if self.candidate.id != self.candidate_id:
                raise ValueError("the current candidate must carry the frozen id")
            if [(lo.file, lo.line, lo.role) for lo in self.candidate.cited_loci] != \
                    [(c.file, c.line, c.role) for c in self.citations]:
                raise ValueError("citations must be aligned 1:1 with the candidate's cited_loci")
        if self.critique_finding is not None and self.critique_finding.candidate_id != self.candidate_id:
            raise ValueError("critique_finding belongs to a different candidate")
        if self.trigger in _TRIGGER_VERDICT:
            if self.critique_finding is None or self.candidate is None:
                raise ValueError("a Critique trigger needs a critique_finding and a current candidate")
            if self.critique_finding.verdict != _TRIGGER_VERDICT[self.trigger]:
                raise ValueError("critique_finding.verdict does not match the trigger")
            if self.grounding_failures:
                raise ValueError("a Critique trigger carries no grounding failures")
        return self


def allowed_kinds_of(trigger: RefineTrigger) -> tuple[RefineKind, ...]:
    """The REFINE kinds the host permits for ``trigger`` (design 06 §4.5, D-10): a reference gap allows only
    ``REFINE_EVIDENCE``; a Critique finding allows both. The agent picks among them."""
    return _ALLOWED_KINDS[trigger]


def refine_scope_of(request: RefineRequestV1) -> frozenset[str]:
    """The files a loop-free REFINE request may render and cite: the unit's read scope ∪ the candidate's files ∪ the
    files of the finding's (grounded) counter-evidence (design 06 §4.5 "요청 scope"). A request carrying its ``loop``
    (step ③) is bounded by exposure instead: reads are free inside the snapshot, citations only of served lines."""
    scope = set(request.unit.read_scope)
    if request.candidate is not None:
        scope |= _candidate_files(request.candidate)
    if request.critique_finding is not None:
        scope |= {c.citation.file for c in request.critique_finding.counter_evidence}
    return frozenset(scope)


# ------------------------------------------------------------------------------------------------- outcome


class RefineOutcomeV1(FrozenStrictModel):
    """One REFINE outcome (design 06 §4.5). ``scope`` = the files the prompt actually rendered (host-filled)."""

    status: RefineStatus
    refine_kind: RefineKind | None = None
    proposal: AnalysisProposalV1 | None = None
    failure_code: RefineFailureCode | None = None
    response: str = Field(default="", max_length=_MAX_RESPONSE)
    detail: str = Field(default="", max_length=_MAX_DETAIL)
    scope: tuple[str, ...] = ()
    loop_after: AnalysisLoopStateV1 | None = None  # step ③: the loop state after this round (kept even if REJECTED)

    @model_validator(mode="after")
    def _status_shape(self) -> RefineOutcomeV1:
        if self.status == "REFINED":
            if self.refine_kind is None or self.proposal is None or self.failure_code is not None:
                raise ValueError("REFINED carries a refine_kind and a proposal and no failure_code")
        elif self.status == "REJECTED":
            if self.failure_code is None or self.refine_kind is not None or self.proposal is not None:
                raise ValueError("REJECTED carries a failure_code and no refine_kind / proposal")
        elif self.refine_kind is not None or self.proposal is not None or self.failure_code is not None:
            raise ValueError("NO_FURTHER_EVIDENCE carries no refine_kind, proposal or failure_code")
        if list(self.scope) != sorted(set(self.scope)):
            raise ValueError("scope must be a sorted tuple of distinct paths")
        return self


def _roundtrips(outcome: RefineOutcomeV1) -> bool:
    try:
        return RefineOutcomeV1.model_validate_json(outcome.model_dump_json()) == outcome
    except Exception:  # noqa: BLE001 — any (de)serialization failure means "does not round-trip"
        return False


def _safe_scope(scope: object, request: RefineRequestV1) -> tuple[str, ...]:
    """A rejection keeps the input scope only if it is a sorted tuple of distinct encodable paths inside the request
    scope (design 06 §4.5, r5 H1); otherwise the rejection's scope is empty."""
    if not isinstance(scope, tuple) or not all(isinstance(p, str) and _encodable(p) for p in scope):
        return ()
    if list(scope) != sorted(set(scope)):
        return ()
    if request.loop is None and not set(scope) <= refine_scope_of(request):
        return ()
    return scope


def _reject(code: RefineFailureCode, request: RefineRequestV1, *, response: object, scope: object,
            detail: str, loop_after: AnalysisLoopStateV1 | None = None) -> RefineOutcomeV1:
    """The rejection shape every check produces: host-made, always serializable (06 §4.5). The round's loop state is
    kept: what the round read stays in the graph (06 §4.7)."""
    rejection = RefineOutcomeV1(
        status="REJECTED", failure_code=code,
        response=safe_audit_text(response, _MAX_RESPONSE) if isinstance(response, str) else "",
        detail=safe_audit_text(detail, _MAX_DETAIL), scope=_safe_scope(scope, request), loop_after=loop_after,
    )
    if not _roundtrips(rejection):  # unreachable by construction; keep the guarantee unconditional
        rejection = RefineOutcomeV1(status="REJECTED", failure_code=code, detail=code)
    return rejection


def _field_data(outcome: object) -> dict[str, Any] | None:
    """The outcome's field data as plain values (nested models included), or ``None`` if it cannot be read."""
    if not isinstance(outcome, RefineOutcomeV1):
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # a model_construct'ed value of the wrong type warns on dump
            return outcome.model_dump(by_alias=True)
    except Exception:  # noqa: BLE001 — unreadable field data is a structural defect (REJECTED), never a crash
        return None


_MAX_FIELD_DEPTH = 32  # a valid RefineOutcomeV1 dump nests well under 10 containers deep


def _field_defect(value: object) -> str | None:
    """``"UNENCODABLE"`` (a string UTF-8 cannot encode), ``"TOO_DEEP"`` (containers nested past ``_MAX_FIELD_DEPTH``,
    which no valid outcome has) or ``None``. Iterative, so malformed field data can never exhaust the stack."""
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        v, depth = stack.pop()
        if isinstance(v, str):
            if not _encodable(v):
                return "UNENCODABLE"
        elif isinstance(v, (dict, list, tuple)):
            if depth >= _MAX_FIELD_DEPTH:
                return "TOO_DEEP"
            children = [*v.keys(), *v.values()] if isinstance(v, dict) else v
            stack.extend((c, depth + 1) for c in children)
    return None


def _identity(candidate: CandidateV1, frozen_id: str) -> CandidateIdentityV1:
    return CandidateIdentityV1(candidate_id=frozen_id, domain=candidate.domain, claim_kind=candidate.claim_kind,
                               cwe=candidate.cwe, entry=candidate.entry, focus=candidate.focus, claim=candidate.claim,
                               grade=candidate.claimed_grade)


def _refined_defect(outcome: RefineOutcomeV1, request: RefineRequestV1) -> tuple[RefineFailureCode, str] | None:
    """Checks 3-7 of design 06 §4.5 on a structurally valid REFINED outcome (first failing check wins)."""
    proposal, kind = outcome.proposal, outcome.refine_kind
    assert proposal is not None and kind is not None
    cand = proposal.candidate
    if cand.id != request.candidate_id:  # 3
        return "REFINE_TARGET_MISMATCH", f"proposal targets {cand.id!r}, expected {request.candidate_id!r}"
    if kind not in request.allowed_kinds:  # 4
        return "REFINE_KIND_NOT_ALLOWED", f"{kind} is not allowed for trigger {request.trigger}"
    try:  # 5 — item contract
        CandidateV1.model_validate_json(cand.model_dump_json())
    except Exception as exc:  # noqa: BLE001
        return "REFINE_OUTPUT_INVALID", f"candidate does not re-validate: {type(exc).__name__}"
    if cand.domain != request.unit.domain:
        return "REFINE_OUTPUT_INVALID", f"domain {cand.domain!r} is not the unit's domain {request.unit.domain!r}"
    if request.loop is None:  # a loop-free request: the file scope bounds the references
        outside = sorted(_candidate_files(cand) - set(outcome.scope))
        if outside:
            return "REFINE_OUTPUT_INVALID", f"candidate references file(s) outside the rendered scope: {outside}"
        if not set(outcome.scope) <= refine_scope_of(request):
            return "REFINE_OUTPUT_INVALID", "rendered scope is outside the request scope"
    elif outcome.loop_after is None:
        return "REFINE_OUTPUT_INVALID", "a REFINED outcome of a loop request carries no loop_after"
    elif any(lo.ledger_key not in outcome.loop_after.served_keys for lo in cand.cited_loci):
        return "REFINE_OUTPUT_INVALID", "a cited line was not served to the loop"
    if any(e.provenance != "llm_inferred" for e in cand.witness_edges):
        return "REFINE_OUTPUT_INVALID", "witness_edges provenance must be llm_inferred"
    if [(lo.file, lo.line, lo.role) for lo in cand.cited_loci] != [(c.file, c.line, c.role) for c in proposal.citations]:
        return "REFINE_OUTPUT_INVALID", "citations are not aligned 1:1 with cited_loci"
    if any(lo.ledger_key != line_key(lo.line, lo.file) for lo in cand.cited_loci):
        return "REFINE_OUTPUT_INVALID", "cited_loci ledger_key is not the locus's line key"
    if _identity(cand, request.candidate_id) != request.frozen_identity:  # 6
        return "REFINE_IDENTITY_CHANGED", "the refined candidate changed its frozen identity"
    if kind == "REFINE_EVIDENCE" and request.candidate is not None \
            and cand.witness_edges != request.candidate.witness_edges:  # 7
        return "REFINE_KIND_VIOLATION", "REFINE_EVIDENCE must not change witness_edges"
    return None


def check_refine_outcome(outcome: RefineOutcomeV1, request: RefineRequestV1) -> RefineOutcomeV1:
    """The shared structural check (design 06 §4.5 checks 0 and 3-9). Never raises; every returned value round-trips.

    Check 0 reads the outcome's **field data** (so a ``model_construct``'ed instance cannot pass on reuse): (a) any
    string in it that UTF-8 cannot encode → ``REFINE_OUTPUT_INVALID``; containers nested deeper than any valid outcome
    → ``REFINE_OUTPUT_SCHEMA_INVALID``; (b) the field data must re-validate as a ``RefineOutcomeV1`` (types, lengths,
    status combination, sorted scope) → else ``REFINE_OUTPUT_SCHEMA_INVALID``. (a) precedes (b) because pydantic's
    ``str`` validation itself refuses unpaired surrogates. Any residual failure of a check on malformed data is
    itself a ``REFINE_OUTPUT_SCHEMA_INVALID`` rejection (creview2 H3), never an exception out of the seam.
    """
    try:
        return _check_refine_outcome(outcome, request)
    except Exception as exc:  # noqa: BLE001 — defense in depth: malformed field data rejects, never aborts the run
        try:
            return _reject("REFINE_OUTPUT_SCHEMA_INVALID", request, response="", scope=(),
                           detail=f"structural check failed on malformed data: {type(exc).__name__}")
        except Exception:  # noqa: BLE001
            return RefineOutcomeV1(status="REJECTED", failure_code="REFINE_OUTPUT_SCHEMA_INVALID",
                                   detail="REFINE_OUTPUT_SCHEMA_INVALID")


def _check_refine_outcome(outcome: RefineOutcomeV1, request: RefineRequestV1) -> RefineOutcomeV1:
    data = _field_data(outcome)
    response = getattr(outcome, "response", "")
    scope = getattr(outcome, "scope", ())
    if data is None:
        return _reject("REFINE_OUTPUT_SCHEMA_INVALID", request, response=response, scope=scope,
                       detail=f"not a readable RefineOutcomeV1 ({type(outcome).__name__})")
    defect = _field_defect(data)
    if defect == "UNENCODABLE":  # 0(a)
        return _reject("REFINE_OUTPUT_INVALID", request, response=response, scope=scope,
                       detail="outcome holds text that UTF-8 cannot encode")
    if defect == "TOO_DEEP":
        return _reject("REFINE_OUTPUT_SCHEMA_INVALID", request, response=response, scope=scope,
                       detail=f"outcome field data nests deeper than {_MAX_FIELD_DEPTH} levels")
    try:  # 0(b)
        valid = RefineOutcomeV1.model_validate(data)
    except ValidationError as exc:
        return _reject("REFINE_OUTPUT_SCHEMA_INVALID", request, response=response, scope=scope,
                       detail=f"invalid RefineOutcomeV1: {exc.error_count()} error(s): {exc.errors()[0]['msg']}")
    if valid.status == "REFINED":
        defect = _refined_defect(valid, request)
        if defect is not None:
            return _reject(defect[0], request, response=valid.response, scope=valid.scope, detail=defect[1],
                           loop_after=valid.loop_after)
        assert valid.proposal is not None
        try:  # 8 — frozen-id re-binding through a serialization round trip
            rebound = CandidateV1.model_validate_json(
                valid.proposal.candidate.model_copy(update={"id": request.candidate_id}).model_dump_json())
        except Exception as exc:  # noqa: BLE001
            return _reject("REFINE_OUTPUT_INVALID", request, response=valid.response, scope=valid.scope,
                           detail=f"frozen-id re-binding failed: {type(exc).__name__}", loop_after=valid.loop_after)
        valid = valid.model_copy(update={"proposal": AnalysisProposalV1(candidate=rebound,
                                                                         citations=valid.proposal.citations)})
    elif request.loop is None and not set(valid.scope) <= refine_scope_of(request):
        return _reject("REFINE_OUTPUT_INVALID", request, response=valid.response, scope=valid.scope,
                       detail="rendered scope is outside the request scope", loop_after=valid.loop_after)
    if not _roundtrips(valid):  # 9
        return _reject("REFINE_OUTPUT_INVALID", request, response=valid.response, scope=valid.scope,
                       detail="outcome does not survive a serialization round trip")
    return valid


# ---------------------------------------------------------------------------------------------- run (§4.7)


def run_refine(
    request: RefineRequestV1,
    *,
    threat_model: ThreatModelV2,
    playbook_text: str,
    analysis_harness_text: str,
    refine_harness_text: str,
    view: MeteredSnapshotView,
    llm: LlmFn,
    config: AnalysisLoopConfigV1 | None = None,
) -> RefineOutcomeV1:
    """The REFINE entry point (design 06 §4.7): reopen the candidate's loop with 04 ``resume_refine`` and map its end to
    an outcome that passes ``check_refine_outcome``. EMIT → ``REFINED`` (checks 3-9), an EMIT the candidate contract
    rejects → ``REJECTED/REFINE_OUTPUT_INVALID``, SETTLE of the focus or spent steps → ``NO_FURTHER_EVIDENCE``, a failed
    call → ``REJECTED/REFINE_ANALYSIS_FAILED``. Every outcome carries ``loop_after``. Caller errors (empty harness, no
    ``loop``, a candidate file the view does not serve) raise ``ValueError`` before any ``llm`` call; after the call
    nothing raises. ``CleanRoomBreach`` is not caught."""
    if not analysis_harness_text.strip():
        raise ValueError("analysis_harness_text must be non-empty")
    if not refine_harness_text.strip():
        raise ValueError("refine_harness_text must be non-empty")
    if request.loop is None:
        raise ValueError("a step-3 REFINE request carries the loop state it resumes")
    if request.candidate is not None:
        missing = sorted(p for p in _candidate_files(request.candidate) if not view.is_served(p))
        if missing:
            raise ValueError(f"candidate file(s) not served: {missing}")
    result = resume_refine(
        request.loop, request, threat_model=threat_model, playbook_text=playbook_text,
        harness_text=f"{analysis_harness_text.rstrip()}\n\n{refine_harness_text.rstrip()}", view=view, llm=llm,
        config=config)
    after, scope = result.loop_after, result.scope
    if result.end == "EMIT" and result.proposal is not None:
        assert result.refine_kind is not None
        outcome = RefineOutcomeV1(status="REFINED", refine_kind=result.refine_kind, proposal=result.proposal,
                                  scope=scope, loop_after=after)
    elif result.end == "EMIT":
        outcome = _reject("REFINE_OUTPUT_INVALID", request, response="", scope=scope, loop_after=after,
                          detail=f"candidate item rejected: {result.invalid_reason}")
    elif result.end in ("SETTLE", "STEPS_EXHAUSTED"):
        outcome = RefineOutcomeV1(status="NO_FURTHER_EVIDENCE", response=safe_audit_text(result.note, _MAX_RESPONSE),
                                  scope=scope, loop_after=after)
    else:
        outcome = _reject("REFINE_ANALYSIS_FAILED", request, response="", scope=scope, loop_after=after,
                          detail=f"REFINE loop ended {result.end}")
    return check_refine_outcome(outcome, request)
