"""L1c Orchestrator — deterministic Analysis↔Critique↔REFINE allocation loop (design 07 §4.2-§4.5, §5).

The Orchestrator ALLOCATES and DRIVES: it places work units, spends the run budget on Analysis calls, routes each
candidate through grounding, Critique and REFINE, and closes the run. It does not write findings, grade, or kill — the
grade is the Analysis agent's (``claimed_grade``), the verdict is the Critique agent's, the REFINE kind is the Analysis
agent's, and every lifecycle transition is ``state_policy.decide_next``'s (the single transition authority; this
module never encodes a transition of its own). 결정사항 §3.1 keeps the early Orchestrator's judgment SMALL: when the
next action is fixed by state, no model judgment is used, so this implementation is plain deterministic code. The
Analysis / Critique / REFINE / Verifier seams are **injected callables**, so tests never call a provider.

1. **Dispatch** (coverage-first) — every unit gets its initial ``analyze`` call (one budget unit each) before any
   candidate is driven; once the budget is spent the remaining units are ``deferred``.
2. **Freeze** — every identifiable candidate (an accepted proposal, or a contract-rejected item whose identity parses)
   is frozen right after Analysis: identity, grade, the original output and its frozen support loci. An item whose
   identity does not parse (e.g. a grade outside ``ClaimedGrade``) is an audited item rejection only.
3. **Drive** — per candidate in id order, ``decide_next`` → ``VERIFY`` (``verify``), ``CRITIQUE`` (``critique``, the
   Critique parser re-validation, counter-evidence grounding, ``normalize_critique``), ``REFINE_ANALYSIS`` (one budget
   unit and one shared round; the injected ``refine`` result passes 06's ``check_refine_outcome`` before use; a
   ``REJECTED`` keeps the previous version) or ``TERMINAL`` (one record; a ``forwarded_refine_exhausted`` whose current
   version is ungrounded is recorded as its last grounded version).
4. **Close** — unit outcomes and the legacy ``FloorOutcomeV1`` projection of them.

Clean-room boundary events. A ``CleanRoomBreach`` (a ``BaseException`` raised by the runner adapter) passes through
every agent failure handler; the ONE handler here stops the run: no further seam call, the records already terminal
are kept, every unfinished unit is ``deferred/CLEANROOM_BREACH`` and the result is ``run_status=CLEANROOM_BREACH``.

Failure handling: agent failures retain (a failed Critique → ``failed`` → ``stands_conservative``; a failed REFINE →
``REJECTED``, round spent). Host wiring defects are a fail-closed ``OrchestrationError``. Witness edges are not checked
(``witness_grounding="NOT_VERIFIED"``); ``confidence`` is ``None`` (not measured); ``backtrace_verdict`` is the initial
loop's backtrace verdict, carried as a rank signal only.

Loop binding (step ③, design 07 §4.6): ``analyze`` returns the loop's ``AnalysisRunV1``; its final state goes into a
host-owned registry keyed by ``loop_id``, every frozen candidate is bound to the loop that emitted it, a REFINE request
carries that loop's state and the round's ``loop_after`` replaces it.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from opencheck.agents.analysis import (
    AnalysisLoopStateV1,
    AnalysisProposalV1,
    AnalysisRunV1,
    CandidateRejectionV1,
)
from opencheck.agents.critique import (
    CritiqueReasonCode,
    CritiqueResultV1,
    parse_critique_output,
)
from opencheck.agents.prompt_common import BreachCode, CleanRoomBreach
from opencheck.agents.refine import (
    RefineFailureCode,
    RefineKind,
    RefineOutcomeV1,
    RefineRequestV1,
    RefineStatus,
    allowed_kinds_of,
    check_refine_outcome,
    critique_finding_of,
    safe_audit_text,
)
from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.discovery import (
    CandidateV1,
    ClaimedGrade,
    EntryRef,
    FocusRef,
    LocusV1,
    WitnessEdgeV1,
)
from opencheck.core.dispatch import WorkUnitV1
from opencheck.core.evidence_verifier import (
    CitationFailureV1,
    CitationV1,
    GroundingResultV1,
    GroundingStatus,
)
from opencheck.core.reconcile import FloorOutcomeV1, ObligationRef
from opencheck.core.state_policy import (  # CandidateIdentityV1 / CritiqueNormalization re-exported (moved, 07 T07-1)
    CallPhase,
    CandidateIdentityV1,
    CritiqueNormalization,
    CritiqueVerdict,
    DecisionV1,
    ExhaustionCause,
    RefineTrigger,
    RunStatus,
    TerminalDisposition,
    decide_next,
    normalize_critique,
)
from opencheck.threat_models.models import CWE_PATTERN
from opencheck.threat_models.models_v2 import ClaimKind, Domain

__all__ = [
    "AnalysisRequestV1", "AnalyzeFn", "CandidateIdentityV1", "CleanRoomBreachV1", "CritiqueFn",
    "CritiqueNormalization", "CritiqueRoundV1", "FrozenBaselineV1", "OrchestrationError", "OrchestrationResultV1",
    "RefineAttemptV1", "RefineFn", "TerminalRecordV1", "UnitOutcomeV1", "VerifyFn", "run_orchestration",
]

UnitStatus = Literal["completed", "partial", "failed", "deferred"]
BacktraceVerdict = Literal["REACHES", "SAFE", "UNKNOWN"]
_Support = frozenset[tuple[str, int, str]]
_Locus = tuple[str, int, str]
_Cwe = Annotated[str, Field(pattern=CWE_PATTERN)]
_BREACH_REASON = "CLEANROOM_BREACH"


class OrchestrationError(ValueError):
    """A harness-wiring defect (not agent output): fail closed rather than mis-record the run."""


def _identity_of(c: CandidateV1) -> CandidateIdentityV1:
    return CandidateIdentityV1(candidate_id=c.id, domain=c.domain, claim_kind=c.claim_kind, cwe=c.cwe, entry=c.entry,
                               focus=c.focus, claim=c.claim, grade=c.claimed_grade)


def _identity_from_rejection(rejection: CandidateRejectionV1, cid: str) -> CandidateIdentityV1 | None:
    """The identity of a contract-rejected item, or ``None`` if it is not identifiable (an audited item rejection, e.g.
    a grade outside ``ClaimedGrade``). The unit's domain is deliberately NOT checked: a parseable wrong-domain item is
    still identifiable."""
    try:
        item = json.loads(rejection.raw_item)
        if not isinstance(item, dict):
            return None
        ident = CandidateIdentityV1.model_validate_json(json.dumps({
            "candidate_id": cid, "domain": item.get("domain"), "claim_kind": item.get("claim_kind"),
            "cwe": item.get("cwe"), "entry": item.get("entry"), "focus": item.get("focus"),
            "claim": item.get("claim"), "grade": item.get("grade"),
        }))
    except (ValueError, TypeError, ValidationError):
        return None
    return ident


def _utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _raw_support(rejection: CandidateRejectionV1) -> _Support | None:
    """The (file, line, role) loci a rejected item cited, or ``None`` when they cannot be read (mapping unknown). A
    coordinate string UTF-8 cannot encode (an unpaired surrogate the raw JSON carried as an escape) names no snapshot
    file and could not be serialized into the frozen baseline: such loci are unreadable too (creview1 H3)."""
    try:
        loci = json.loads(rejection.raw_item).get("cited_loci")
        if not isinstance(loci, list):
            return None
        out = set()
        for lo in loci:
            f, n, r = lo["file"], lo["line"], lo["role"]
            if not (isinstance(f, str) and isinstance(n, int) and not isinstance(n, bool) and isinstance(r, str)):
                return None
            if not (_utf8(f) and _utf8(r)):
                return None
            out.add((f, n, r))
        return frozenset(out)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _support(candidate: CandidateV1) -> _Support:
    return frozenset((lo.file, lo.line, lo.role) for lo in candidate.cited_loci)


class AnalysisRequestV1(FrozenStrictModel):
    """The initial-Analysis request (design 07 §4.3): analyze ``unit``, ids under ``id_prefix``. REFINE requests are
    06's ``RefineRequestV1``."""

    unit: WorkUnitV1
    id_prefix: str = Field(min_length=1)


AnalyzeFn = Callable[[AnalysisRequestV1], AnalysisRunV1]  # step ③: the loop's result and final state (07 §4.6)
CritiqueFn = Callable[[CandidateV1], CritiqueResultV1]
RefineFn = Callable[[RefineRequestV1], RefineOutcomeV1]
VerifyFn = Callable[[tuple[CitationV1, ...]], GroundingResultV1]


class FrozenBaselineV1(FrozenStrictModel):
    """The per-candidate baseline frozen right after Analysis, before any verify / Critique (design 07 §4.2)."""

    candidate_id: str = Field(min_length=1)
    claim: str = Field(min_length=1)
    grade: ClaimedGrade
    confidence: None = None
    grounding_status: GroundingStatus
    identity: CandidateIdentityV1
    candidate: CandidateV1 | None
    citations: tuple[CitationV1, ...]
    rejection: CandidateRejectionV1 | None
    # Structural (file, line, role) support coordinates at freeze time, sorted (audit; normalize_critique's
    # frozen_support). A rejected item's are read from its raw cited_loci; None only when unreadable.
    support_loci: tuple[_Locus, ...] | None

    @model_validator(mode="after")
    def _consistent(self) -> FrozenBaselineV1:
        i = self.identity
        if (self.candidate_id, self.claim, self.grade) != (i.candidate_id, i.claim, i.grade):
            raise ValueError("baseline id/claim/grade must equal its identity")
        if (self.candidate is None) == (self.rejection is None):
            raise ValueError("a baseline freezes exactly one of the original candidate / the rejected item")
        if self.support_loci is not None and list(self.support_loci) != sorted(set(self.support_loci)):
            raise ValueError("support_loci must be sorted and distinct")
        if self.candidate is not None:
            if _identity_of(self.candidate) != i or not self.citations:
                raise ValueError("a candidate baseline needs its own identity and citations")
            if self.support_loci != tuple(sorted(_support(self.candidate))):
                raise ValueError("a candidate baseline's support_loci are its cited_loci coordinates")
        elif self.citations or self.grounding_status != "EVIDENCE_REFERENCE_INVALID":
            raise ValueError("a rejected-item baseline has no citations and an EVIDENCE_REFERENCE_INVALID status")
        return self


class RefineAttemptV1(FrozenStrictModel):
    """One REFINE round of a candidate (design 07 §4.2). ``response`` / ``detail`` are audit text only."""

    round: int = Field(ge=1)
    trigger: RefineTrigger
    status: RefineStatus
    refine_kind: RefineKind | None
    failure_code: RefineFailureCode | None
    grounding_after: GroundingStatus | None  # re-grounding of the REFINED version; None otherwise
    grounding_failures_after: tuple[CitationFailureV1, ...]
    response: str = Field(max_length=2000)
    detail: str = Field(max_length=500)

    @model_validator(mode="after")
    def _shape(self) -> RefineAttemptV1:
        if (self.status == "REFINED") != (self.refine_kind is not None):
            raise ValueError("refine_kind iff REFINED")
        if (self.status == "REJECTED") != (self.failure_code is not None):
            raise ValueError("failure_code iff REJECTED")
        if (self.status == "REFINED") != (self.grounding_after is not None):
            raise ValueError("grounding_after iff REFINED (the refined version is always re-grounded)")
        if self.grounding_failures_after and self.grounding_after != "EVIDENCE_REFERENCE_INVALID":
            raise ValueError("grounding_failures_after only for a REFINED version that did not ground")
        return self


class CritiqueRoundV1(FrozenStrictModel):
    """One Critique of a candidate (design 07 §4.2, audit): the raw parser result and how the host normalized it."""

    raw: CritiqueResultV1
    effective_verdict: CritiqueVerdict
    normalization: CritiqueNormalization | None
    counter_grounding: GroundingStatus | None
    counter_grounding_failures: tuple[CitationFailureV1, ...]
    after_round: int = Field(ge=0)

    @model_validator(mode="after")
    def _shape(self) -> CritiqueRoundV1:
        if (self.effective_verdict != self.raw.verdict) != (self.normalization is not None):
            raise ValueError("the effective verdict differs from the raw one only by a coded normalization")
        if self.counter_grounding_failures and self.counter_grounding != "EVIDENCE_REFERENCE_INVALID":
            raise ValueError("counter_grounding_failures only for ungrounded counter-evidence")
        return self


class TerminalRecordV1(FrozenStrictModel):
    """One candidate's terminal record (design 07 §4.2). In a completed run every identifiable candidate has one."""

    candidate_id: str = Field(min_length=1)
    threat_model_id: str = Field(min_length=1)
    file: str = Field(min_length=1)
    domain: Domain
    claim_kind: ClaimKind
    cwe: _Cwe
    entry: EntryRef
    focus: FocusRef
    claim: str = Field(min_length=1)
    grade: ClaimedGrade
    confidence: None = None
    cited_loci: tuple[LocusV1, ...]
    witness_edges: tuple[WitnessEdgeV1, ...]
    grounding_status: GroundingStatus
    grounding_failures: tuple[CitationFailureV1, ...]
    disposition: TerminalDisposition
    decision_reason: str = Field(min_length=1)
    rounds_used: int = Field(ge=0)
    budget_truncated: bool
    refine_log: tuple[RefineAttemptV1, ...]
    critique: CritiqueResultV1 | None
    critique_verdict: CritiqueVerdict | None
    critique_normalization: CritiqueNormalization | None
    counter_evidence_grounding: GroundingStatus | None
    critique_history: tuple[CritiqueRoundV1, ...]
    reverted_to_last_grounded: bool
    exhaustion_cause: ExhaustionCause | None
    backtrace_verdict: BacktraceVerdict | None = None
    # Witness edges are not verified (no endpoint check before T07-5): NOT_VERIFIED, never implied grounded.
    witness_grounding: Literal["NOT_VERIFIED"] | None
    frozen_baseline: FrozenBaselineV1

    @model_validator(mode="after")
    def _consistent(self) -> TerminalRecordV1:
        if self.frozen_baseline.candidate_id != self.candidate_id:
            raise ValueError("frozen_baseline belongs to a different candidate")
        if (self.critique is None) != (self.disposition == "inconclusive"):
            raise ValueError("critique is None iff the candidate is inconclusive")
        if (self.critique is None) != (self.critique_verdict is None) or \
                (self.critique is None) != (self.critique_history == ()):
            raise ValueError("critique, critique_verdict and critique_history are present together")
        if self.critique is None:
            if self.critique_normalization is not None or self.counter_evidence_grounding is not None:
                raise ValueError("an uncritiqued candidate has no normalization / counter-evidence grounding")
        else:
            if self.critique.candidate_id != self.candidate_id or self.grounding_status != "GROUNDED":
                raise ValueError("a critique is recorded only for this candidate once it was grounded")
            if (self.critique_verdict != self.critique.verdict) != (self.critique_normalization is not None):
                raise ValueError("the effective verdict differs from the critique's only by a coded normalization")
            last = self.critique_history[-1]
            if (last.raw, last.effective_verdict, last.normalization) != (
                    self.critique, self.critique_verdict, self.critique_normalization):
                raise ValueError("the last critique round is the recorded critique")
        if self.disposition == "forwarded_refine_exhausted":
            if self.critique_verdict not in ("weaken", "unresolved") or self.grounding_status != "GROUNDED":
                raise ValueError("forwarded_refine_exhausted follows a weaken/unresolved critique, at a grounded version")
        elif self.reverted_to_last_grounded:
            raise ValueError("only a forwarded_refine_exhausted record can be reverted")
        if (self.exhaustion_cause is not None) != (self.disposition in ("inconclusive", "forwarded_refine_exhausted")):
            raise ValueError("exhaustion_cause iff an exhausted disposition")
        if self.budget_truncated != (self.exhaustion_cause == "BUDGET"):
            raise ValueError("budget_truncated iff the exhaustion cause is BUDGET")
        if len(self.refine_log) != self.rounds_used:
            raise ValueError("one refine_log entry per round used")
        return self


class UnitOutcomeV1(FrozenStrictModel):
    """How one work unit closed in this run. ``reason`` is set for failed/deferred/partial. ``rejections`` keeps every
    contract-rejected item for audit (identifiable ones also appear in ``candidate_ids``)."""

    threat_model_id: str = Field(min_length=1)
    file: str = Field(min_length=1)
    status: UnitStatus
    reason: str | None = None
    candidate_ids: tuple[str, ...] = ()
    rejections: tuple[CandidateRejectionV1, ...] = ()


class CleanRoomBreachV1(FrozenStrictModel):
    """The clean-room boundary event that stopped the run (design 07 §4.5)."""

    code: BreachCode
    phase: CallPhase
    call_index: int = Field(ge=1)
    candidate_id: str | None
    id_prefix: str | None


class OrchestrationResultV1(FrozenStrictModel):
    """The run: one record per terminal candidate, one outcome per unit, the legacy floor projection, counters, and the
    run status. ``units`` is authoritative for per-unit state; the step-① artifacts carry run_status, breach and
    records (design 07 §4.3)."""

    records: tuple[TerminalRecordV1, ...]
    units: tuple[UnitOutcomeV1, ...]
    floor_outcome: FloorOutcomeV1
    max_rounds: int = Field(ge=0)
    budget: int = Field(ge=0)
    budget_remaining: int = Field(ge=0)
    analysis_calls: int = Field(ge=0)
    critique_calls: int = Field(ge=0)
    refine_calls: int = Field(ge=0)
    run_status: RunStatus
    breach: CleanRoomBreachV1 | None
    loops: tuple[AnalysisLoopStateV1, ...] = ()  # the loop registry at run end (07 §4.6), loop_id order

    @model_validator(mode="after")
    def _counters(self) -> OrchestrationResultV1:
        if self.budget - self.budget_remaining != self.analysis_calls:
            raise ValueError("budget - budget_remaining must equal analysis_calls")
        if (self.run_status == "CLEANROOM_BREACH") != (self.breach is not None):
            raise ValueError("breach iff run_status == CLEANROOM_BREACH")
        logged = sum(len(r.refine_log) for r in self.records)
        if (self.refine_calls != logged) if self.run_status == "COMPLETED" else (self.refine_calls < logged):
            raise ValueError("refine_calls must account for every recorded REFINE round")
        if self.refine_calls > self.analysis_calls:
            raise ValueError("refine_calls are a subset of analysis_calls")
        return self


# --------------------------------------------------------------------------------------------------- internals


class _Attempt:
    """A REFINE round under construction (its REFINED version's grounding arrives with the next VERIFY)."""

    def __init__(self, rnd: int, trigger: RefineTrigger, outcome: RefineOutcomeV1) -> None:
        self.rnd, self.trigger, self.outcome = rnd, trigger, outcome
        self.grounding_after: GroundingStatus | None = None
        self.failures_after: tuple[CitationFailureV1, ...] = ()

    def model(self) -> RefineAttemptV1:
        o = self.outcome
        return RefineAttemptV1(
            round=self.rnd, trigger=self.trigger, status=o.status, refine_kind=o.refine_kind,
            failure_code=o.failure_code, grounding_after=self.grounding_after,
            grounding_failures_after=self.failures_after, response=o.response, detail=o.detail)


class _Track:
    """Mutable per-candidate loop state (internal). ``ident`` and the original output are frozen at construction."""

    def __init__(self, unit: WorkUnitV1, prefix: str, ident: CandidateIdentityV1, *, loop_id: str,
                 backtrace_verdict: BacktraceVerdict | None = None,
                 proposal: AnalysisProposalV1 | None = None, rejection: CandidateRejectionV1 | None = None) -> None:
        self.unit, self.prefix, self.ident = unit, prefix, ident
        self.loop_id = loop_id  # the loop that emitted it: host-bound at freeze, never inferred from the id
        self.backtrace_verdict = backtrace_verdict  # the initial loop's backtrace verdict (04 §5.2), never re-run
        self.original, self.rejection = proposal, rejection  # frozen before any verify/critique
        self.current = proposal
        self.baseline_grounding: GroundingStatus | None = None if proposal is not None else "EVIDENCE_REFERENCE_INVALID"
        self.grounding: GroundingResultV1 | None = None
        self.last_grounded: tuple[AnalysisProposalV1, GroundingResultV1] | None = None
        self.attempts: list[_Attempt] = []
        self.pending: _Attempt | None = None  # a REFINED round awaiting its re-grounding
        self.history: list[CritiqueRoundV1] = []
        self.critique: CritiqueResultV1 | None = None
        self.verdict: CritiqueVerdict | None = None
        self.normalization: CritiqueNormalization | None = None
        self.counter_status: GroundingStatus | None = None
        self.counter_grounding: GroundingResultV1 | None = None  # the last Critique's full counter-evidence grounding
        self.last_refine_eligible: CritiqueVerdict | None = None
        self.declined = False
        self.rnd = 0
        self.frozen_support: _Support | None = (
            _support(proposal.candidate) if proposal is not None else
            _raw_support(rejection) if rejection is not None else None)
        self.wrong_domain = ident.domain != unit.domain
        self.record: TerminalRecordV1 | None = None

    @property
    def grounding_status(self) -> GroundingStatus:
        # No verify result yet only for an unrepaired contract-rejected item: its typed reference gap.
        return self.grounding.status if self.grounding is not None else "EVIDENCE_REFERENCE_INVALID"


class _UnitRun:
    def __init__(self, unit: WorkUnitV1, prefix: str, status: UnitStatus, reason: str | None, tracks: list[_Track],
                 rejections: tuple[CandidateRejectionV1, ...] = (), *, placed: bool = True,
                 loop: AnalysisLoopStateV1 | None = None) -> None:
        self.unit, self.prefix, self.status, self.reason = unit, prefix, status, reason
        self.tracks, self.rejections, self.placed, self.loop = tracks, rejections, placed, loop


def _int_arg(name: str, value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative int, got {value!r}")
    return value


def _check_proposal(proposal: object, where: str) -> AnalysisProposalV1:
    if not isinstance(proposal, AnalysisProposalV1):
        raise OrchestrationError(f"{where}: analyze must return AnalysisProposalV1 items, got {type(proposal).__name__}")
    loci = [(lo.file, lo.line, lo.role) for lo in proposal.candidate.cited_loci]
    cites = [(c.file, c.line, c.role) for c in proposal.citations]
    if loci != cites:
        raise OrchestrationError(f"{where}: citations are not aligned 1:1 with cited_loci for {proposal.candidate.id!r}")
    # Witness-free vocabulary (04 §4, 06 §4.5): every newly emitted edge is llm_inferred. The generic CandidateV1 still
    # models the legacy vocabulary, so the typed seam enforces it here, as the wire parser and the REFINE check do.
    if any(e.provenance != "llm_inferred" for e in proposal.candidate.witness_edges):
        raise OrchestrationError(f"{where}: witness_edges provenance must be llm_inferred for {proposal.candidate.id!r}")
    return proposal


def _verify(verify: VerifyFn, citations: tuple[CitationV1, ...]) -> GroundingResultV1:
    try:
        result = verify(citations)
    except Exception as exc:  # the verifier is deterministic harness code: a crash is a wiring defect
        raise OrchestrationError(f"verify raised {type(exc).__name__}: {exc}") from exc
    if not isinstance(result, GroundingResultV1):
        raise OrchestrationError(f"verify must return GroundingResultV1, got {type(result).__name__}")
    return result


def _failed_critique(candidate: CandidateV1, code: CritiqueReasonCode, detail: str) -> CritiqueResultV1:
    return CritiqueResultV1(
        candidate_id=candidate.id, verdict="failed", requested_verdict=None, refutation=None, counter_evidence=(),
        argument="", reason_code=code, detail=safe_audit_text(detail, 2000),
    )


def _critique(critique: CritiqueFn, candidate: CandidateV1) -> CritiqueResultV1:
    """Run the injected Critique and re-validate it against ``candidate`` with the Critique parser (so the suppression
    binding holds whatever built the result). Any failure is a coded ``failed`` verdict (retain). ``CleanRoomBreach``
    is not an ``Exception`` and passes through to the stop handler."""
    try:
        result = critique(candidate)
    except Exception as exc:  # noqa: BLE001 — a Critique seam failure must retain the candidate
        return _failed_critique(candidate, "CRITIQUE_LLM_FAILED", f"{type(exc).__name__}: {exc}")
    if not isinstance(result, CritiqueResultV1):
        return _failed_critique(candidate, "CRITIQUE_OUTPUT_SCHEMA_INVALID",
                                f"critique returned {type(result).__name__}, not CritiqueResultV1")
    try:  # re-check the model invariants (a model_copy-built result skips them)
        result = CritiqueResultV1.model_validate_json(result.model_dump_json())
    except Exception as exc:  # noqa: BLE001 — any (de)serialization/validation failure retains the candidate
        return _failed_critique(candidate, "CRITIQUE_OUTPUT_SCHEMA_INVALID", f"invalid CritiqueResultV1: {exc}")
    if result.candidate_id != candidate.id:
        return _failed_critique(candidate, "CRITIQUE_TARGET_MISMATCH",
                                f"result targets {result.candidate_id!r}, expected {candidate.id!r}")
    if result.verdict == "failed" or result.verdict != result.requested_verdict:
        return result  # already failed / downgraded to unresolved: re-validation may only keep it conservative
    raw = json.dumps({
        "candidate_id": result.candidate_id, "verdict": result.requested_verdict,
        "refutation": None if result.refutation is None else result.refutation.model_dump(),
        "counter_evidence": [c.model_dump() for c in result.counter_evidence], "argument": result.argument,
    })
    return parse_critique_output(raw, candidate)


def _host_rejection(code: RefineFailureCode, detail: str) -> RefineOutcomeV1:
    """The two REJECTED lines 07 writes itself (seam exception, wrong return type) — design 07 §4.3."""
    return RefineOutcomeV1(status="REJECTED", failure_code=code, response="", detail=safe_audit_text(detail, 500))


def _refine_request(track: _Track, trigger: RefineTrigger, loop: AnalysisLoopStateV1 | None) -> RefineRequestV1:
    finding = None
    if track.history:  # conditional projection: only once the candidate was critiqued (07 §5-4)
        last = track.history[-1]
        try:
            finding = critique_finding_of(last.raw, effective_verdict=last.effective_verdict,
                                          normalization=last.normalization, counter_grounding=track.counter_grounding)
        except ValueError as exc:  # the projection's preconditions are host invariants: a wiring defect
            raise OrchestrationError(f"critique finding for {track.ident.candidate_id!r}: {exc}") from exc
    cur = track.current
    failures = track.grounding.failures if trigger == "EVIDENCE_REFERENCE_INVALID" and track.grounding else ()
    try:
        return RefineRequestV1(
            candidate_id=track.ident.candidate_id, round=track.rnd, trigger=trigger,
            allowed_kinds=allowed_kinds_of(trigger), frozen_identity=track.ident, unit=track.unit,
            candidate=None if cur is None else cur.candidate, citations=() if cur is None else cur.citations,
            grounding_failures=failures, rejection=track.rejection if cur is None else None, critique_finding=finding,
            loop=loop,
        )
    except ValidationError as exc:  # the host built an inconsistent request: a wiring defect
        raise OrchestrationError(f"invalid RefineRequestV1 for {track.ident.candidate_id!r}: {exc}") from exc


def _refine(refine: RefineFn, request: RefineRequestV1) -> RefineOutcomeV1:
    """Call the injected refine seam and accept its result only through 06's shared check (07 §4.3 seam table)."""
    try:
        outcome = refine(request)
    except OrchestrationError:
        raise  # a wiring defect (e.g. the pipeline adapter's preconditions): stop the run
    except Exception as exc:  # noqa: BLE001 — any other seam failure spends the round and keeps the version
        return _host_rejection("REFINE_ANALYSIS_FAILED", f"{type(exc).__name__}: {exc}")
    if not isinstance(outcome, RefineOutcomeV1):
        return _host_rejection("REFINE_OUTPUT_SCHEMA_INVALID", type(outcome).__name__)
    try:  # the shared check never raises; if it ever did on malformed data, it is a rejection, not a run abort
        return check_refine_outcome(outcome, request)
    except Exception as exc:  # noqa: BLE001 — spends the round and keeps the previous version (07 §4.3)
        return _host_rejection("REFINE_OUTPUT_SCHEMA_INVALID", f"shared check failed: {type(exc).__name__}")


def _record(track: _Track, decision: DecisionV1) -> TerminalRecordV1:
    assert track.baseline_grounding is not None and decision.terminal_disposition is not None
    disposition = decision.terminal_disposition
    ident, cur, grounding, reverted = track.ident, track.current, track.grounding, False
    if disposition == "forwarded_refine_exhausted" and track.grounding_status != "GROUNDED":
        if track.last_grounded is None:  # a forwarded candidate was critiqued, and only grounded versions are
            raise OrchestrationError(f"{ident.candidate_id!r}: no grounded version to revert to")
        (cur, grounding), reverted = track.last_grounded, True
    baseline = FrozenBaselineV1(
        candidate_id=ident.candidate_id, claim=ident.claim, grade=ident.grade, grounding_status=track.baseline_grounding,
        identity=ident, candidate=None if track.original is None else track.original.candidate,
        citations=() if track.original is None else track.original.citations, rejection=track.rejection,
        support_loci=None if track.frozen_support is None else tuple(sorted(track.frozen_support)),
    )
    return TerminalRecordV1(
        candidate_id=ident.candidate_id, threat_model_id=track.unit.threat_model_id, file=track.unit.file,
        domain=ident.domain, claim_kind=ident.claim_kind, cwe=ident.cwe, entry=ident.entry, focus=ident.focus,
        claim=ident.claim, grade=ident.grade,
        cited_loci=() if cur is None else cur.candidate.cited_loci,
        witness_edges=() if cur is None else cur.candidate.witness_edges,
        grounding_status=grounding.status if grounding is not None else "EVIDENCE_REFERENCE_INVALID",
        grounding_failures=() if grounding is None else grounding.failures,
        disposition=disposition, decision_reason=decision.reason, rounds_used=track.rnd,
        budget_truncated=decision.exhaustion == "BUDGET", refine_log=tuple(a.model() for a in track.attempts),
        critique=track.critique, critique_verdict=track.verdict, critique_normalization=track.normalization,
        counter_evidence_grounding=track.counter_status, critique_history=tuple(track.history),
        reverted_to_last_grounded=reverted, exhaustion_cause=decision.exhaustion,
        backtrace_verdict=track.backtrace_verdict,
        witness_grounding="NOT_VERIFIED" if cur is not None and cur.candidate.witness_edges else None,
        frozen_baseline=baseline,
    )


def _place(unit: WorkUnitV1, prefix: str, analyze: AnalyzeFn, seen_ids: set[str]) -> _UnitRun:
    """Run the initial Analysis loop for one unit and freeze every identifiable candidate it produced."""
    status: UnitStatus = "completed"
    reason: str | None = None
    proposals: tuple[object, ...] = ()
    rejections: tuple[CandidateRejectionV1, ...] = ()
    loop: AnalysisLoopStateV1 | None = None
    verdicts: dict[str, BacktraceVerdict] = {}
    try:
        run = analyze(AnalysisRequestV1(unit=unit, id_prefix=prefix))
    except Exception as exc:  # noqa: BLE001 — an Analysis seam crash fails the unit, never the run
        # safe_audit_text: an unpaired surrogate in the message would make the str field refuse it (pydantic 2.13)
        status, reason = "failed", safe_audit_text(f"ANALYSIS_CALL_RAISED: {type(exc).__name__}: {exc}", 2000)
    else:
        if not isinstance(run, AnalysisRunV1):
            raise OrchestrationError(f"analyze must return AnalysisRunV1, got {type(run).__name__}")
        if run.loop_id != prefix:
            raise OrchestrationError(f"analyze returned loop {run.loop_id!r} for unit prefix {prefix!r}")
        proposals, rejections, loop = run.proposals, run.rejections, run.loop_state
        verdicts = {b.candidate_id: b.verdict for b in run.backtraces if b.not_run_reason is None}
        if run.termination == "LLM_FAILED" and not proposals:
            status, reason = "failed", "ANALYSIS_LLM_FAILED"

    tracks: list[_Track] = []

    def _admit(ident: CandidateIdentityV1, *, accepted: bool) -> None:
        if not ident.candidate_id.startswith(f"{prefix}-") or ident.candidate_id in seen_ids:
            raise OrchestrationError(f"candidate id {ident.candidate_id!r} is outside prefix {prefix!r} or duplicated")
        # An ACCEPTED proposal is domain-pinned by the Analysis harness, so a mismatch is wiring. A REJECTED item may be
        # a wrong-domain candidate the contract refused: it is kept (recorded) and fails the unit at close.
        if accepted and ident.domain != unit.domain:
            raise OrchestrationError(f"candidate {ident.candidate_id!r} domain {ident.domain!r} != {unit.domain!r}")
        seen_ids.add(ident.candidate_id)

    for raw in proposals:
        proposal = _check_proposal(raw, "initial")
        ident = _identity_of(proposal.candidate)
        _admit(ident, accepted=True)
        tracks.append(_Track(unit, prefix, ident, loop_id=prefix, backtrace_verdict=verdicts.get(ident.candidate_id),
                             proposal=proposal))  # frozen here, before any verify/critique
    unidentifiable = 0
    for rejection in rejections:
        ident = _identity_from_rejection(rejection, f"{prefix}-{rejection.index:03d}")
        if ident is None:
            unidentifiable += 1  # audited item rejection: no candidate id, baseline, record or repair
            continue
        _admit(ident, accepted=False)
        tracks.append(_Track(unit, prefix, ident, loop_id=prefix, backtrace_verdict=verdicts.get(ident.candidate_id),
                             rejection=rejection))
    if unidentifiable and status == "completed":
        status, reason = "failed", f"ANALYSIS_CANDIDATE_REJECTED: {unidentifiable} unidentifiable item(s)"
    tracks.sort(key=lambda t: t.ident.candidate_id)  # canonical = output position
    return _UnitRun(unit, prefix, status, reason, tracks, rejections, loop=loop)


class _Counters:
    def __init__(self, budget: int) -> None:
        self.remaining, self.analysis, self.critique, self.refine = budget, 0, 0, 0


def _loop_after(loops: dict[str, AnalysisLoopStateV1], track: _Track, outcome: RefineOutcomeV1) -> None:
    """Replace the candidate's loop state with the round's ``loop_after`` (07 §4.6), whatever the status. A different
    loop id or a shrunk graph is a wiring defect."""
    after, before = outcome.loop_after, loops.get(track.loop_id)
    if after is None:
        return
    if before is None or after.loop_id != before.loop_id:
        raise OrchestrationError(f"refine returned loop {after.loop_id!r} for loop {track.loop_id!r}")
    if not ({n.id for n in before.graph.nodes} <= {n.id for n in after.graph.nodes}
            and {e.key for e in before.graph.edges} <= {e.key for e in after.graph.edges}
            and set(before.served_keys) <= set(after.served_keys)):
        raise OrchestrationError(f"refine shrank loop {track.loop_id!r}")
    loops[track.loop_id] = after


def _drive(track: _Track, *, critique: CritiqueFn, refine: RefineFn, verify: VerifyFn, max_rounds: int,
           n: _Counters, loops: dict[str, AnalysisLoopStateV1]) -> TerminalRecordV1:
    """Drive one candidate through ``decide_next`` until TERMINAL (design 07 §5-4)."""
    phase = "analyzed" if track.current is not None else "verified"
    step_cap = 3 * (max_rounds + 1) + 4  # decide_next guarantees termination; this guards a policy regression
    for _ in range(step_cap):
        grounding = {"analyzed": None, "verified": track.grounding_status, "critiqued": track.counter_status}[phase]
        decision = decide_next(
            phase=phase, grounding=grounding, critique=track.verdict if phase == "critiqued" else None,
            rnd=track.rnd, max_rounds=max_rounds, budget_remaining=n.remaining,
            prior_critique=track.last_refine_eligible if phase == "verified" else None,
            analysis_declined=track.declined)
        if decision.action == "VERIFY":
            assert track.current is not None
            track.grounding = _verify(verify, track.current.citations)
            if track.baseline_grounding is None:
                track.baseline_grounding = track.grounding.status  # first verify of the original output
            if track.grounding.status == "GROUNDED":
                track.last_grounded = (track.current, track.grounding)
            if track.pending is not None:  # the re-grounding of the last REFINED version
                track.pending.grounding_after = track.grounding.status
                track.pending.failures_after = track.grounding.failures if track.grounding.status != "GROUNDED" else ()
                track.pending = None
            phase = "verified"
        elif decision.action == "CRITIQUE":
            assert track.current is not None
            n.critique += 1
            result = _critique(critique, track.current.candidate)
            ce = result.counter_evidence
            counter = _verify(verify, ce) if ce else None
            status = None if counter is None else counter.status
            effective, normalization = normalize_critique(
                raw_verdict=result.verdict, counter_grounding=status, frozen_support=track.frozen_support,
                current_support=_support(track.current.candidate))
            track.history.append(CritiqueRoundV1(
                raw=result, effective_verdict=effective, normalization=normalization, counter_grounding=status,
                counter_grounding_failures=counter.failures if counter is not None and status != "GROUNDED" else (),
                after_round=track.rnd))
            track.critique, track.verdict, track.normalization = result, effective, normalization
            track.counter_status, track.counter_grounding = status, counter
            if effective in ("weaken", "unresolved"):
                track.last_refine_eligible = effective
            phase = "critiqued"
        elif decision.action == "REFINE_ANALYSIS":
            assert decision.next_round is not None and decision.refine_trigger is not None
            n.remaining -= 1
            n.analysis += 1
            n.refine += 1
            track.rnd = decision.next_round
            request = _refine_request(track, decision.refine_trigger, loops.get(track.loop_id))
            outcome = _refine(refine, request)
            _loop_after(loops, track, outcome)
            attempt = _Attempt(track.rnd, decision.refine_trigger, outcome)
            track.attempts.append(attempt)
            if outcome.status == "REFINED":
                assert outcome.proposal is not None
                track.current = outcome.proposal  # frozen id re-bound by check_refine_outcome
                track.grounding, track.pending = None, attempt  # re-verified next
                phase = "analyzed"
            elif outcome.status == "NO_FURTHER_EVIDENCE":
                track.declined = True  # phase unchanged: the next decision closes the candidate
            # REJECTED: nothing changes (previous version, grounding and Critique kept); the round is spent
        else:
            return _record(track, decision)
    raise OrchestrationError(f"candidate {track.ident.candidate_id!r} exceeded the step bound")


def _unit_outcome(run: _UnitRun, *, stopped: bool) -> UnitOutcomeV1:
    status, reason = run.status, run.reason
    unfinished = (run.placed and any(t.record is None for t in run.tracks)) or (not run.placed and stopped)
    if stopped and unfinished:
        status, reason = "deferred", _BREACH_REASON
    elif run.placed and status == "completed":
        unrepaired = [t for t in run.tracks if t.rejection is not None and t.current is None]
        causes = {t.ident.candidate_id: (t.record.exhaustion_cause if t.record else None) for t in run.tracks}
        if any(t.wrong_domain for t in run.tracks):
            status, reason = "failed", "ANALYSIS_CANDIDATE_REJECTED: candidate(s) outside the unit's domain"
        elif any(causes[t.ident.candidate_id] != "BUDGET" for t in unrepaired):
            status, reason = "failed", "ANALYSIS_CANDIDATE_REJECTED: contract-rejected candidate(s) not repaired"
        elif any(t.record is not None and t.record.budget_truncated for t in run.tracks):
            status, reason = "partial", "budget exhausted during candidate refinement"
    return UnitOutcomeV1(threat_model_id=run.unit.threat_model_id, file=run.unit.file, status=status, reason=reason,
                         candidate_ids=tuple(t.ident.candidate_id for t in run.tracks), rejections=run.rejections)


# --------------------------------------------------------------------------------------------------- loop


def run_orchestration(
    work_units: Sequence[WorkUnitV1],
    *,
    analyze: AnalyzeFn,
    critique: CritiqueFn,
    refine: RefineFn,
    verify: VerifyFn,
    max_rounds: int,
    budget: int,
) -> OrchestrationResultV1:
    """Allocate and drive the Analysis↔Critique↔REFINE loop over ``work_units``; see the module docstring."""
    max_rounds = _int_arg("max_rounds", max_rounds)
    budget = _int_arg("budget", budget)
    units = tuple(work_units)
    keys = [(u.threat_model_id, u.file) for u in units]
    if len(set(keys)) != len(keys):
        raise OrchestrationError("duplicate work units (same threat_model_id, file)")

    n = _Counters(budget)
    runs = [_UnitRun(u, f"u{i:04d}", "deferred", "budget exhausted before placement", [], placed=False)
            for i, u in enumerate(units)]
    records: list[TerminalRecordV1] = []
    seen_ids: set[str] = set()
    breach: CleanRoomBreachV1 | None = None
    loops: dict[str, AnalysisLoopStateV1] = {}  # the loop registry (07 §4.6): one loop per placed unit
    active_prefix: str | None = None
    active_candidate: str | None = None

    try:  # the ONE clean-room stop handler (design 07 §4.5)
        # ---- 1-3. dispatch (coverage-first) + freeze -------------------------------------------------------------
        for i, run in enumerate(runs):
            if n.remaining == 0:
                continue  # stays deferred: no budget left for its initial call
            n.remaining -= 1
            n.analysis += 1
            active_prefix = run.prefix
            runs[i] = _place(run.unit, run.prefix, analyze, seen_ids)
            if runs[i].loop is not None:
                loops[runs[i].prefix] = runs[i].loop
        active_prefix = None
        # ---- 4. drive each candidate through decide_next until TERMINAL ----------------------------------------
        for run in runs:
            for track in run.tracks:
                active_candidate = track.ident.candidate_id
                track.record = _drive(track, critique=critique, refine=refine, verify=verify,
                                      max_rounds=max_rounds, n=n, loops=loops)
                records.append(track.record)
        active_candidate = None
    except CleanRoomBreach as signal:
        if signal.phase not in ("analysis_initial", "analysis_refine", "critique"):
            raise OrchestrationError(f"clean-room breach with an unknown phase tag {signal.phase!r}") from None
        breach = CleanRoomBreachV1(code=signal.code, phase=signal.phase, call_index=signal.call_index,  # type: ignore[arg-type]
                                   candidate_id=active_candidate, id_prefix=active_prefix)

    # ---- 5. close: unit outcomes + the legacy floor projection ----------------------------------------------------
    outcomes = [_unit_outcome(run, stopped=breach is not None) for run in runs]

    def _refs(statuses: set[str]) -> tuple[ObligationRef, ...]:
        return tuple(ObligationRef(threat_model_id=o.threat_model_id, file=o.file)
                     for o in outcomes if o.status in statuses)

    floor_outcome = FloorOutcomeV1(
        completed=_refs({"completed"}), partial=_refs({"partial"}),
        dispatched=_refs({"completed", "partial", "failed"}),
    )
    return OrchestrationResultV1(
        records=tuple(records), units=tuple(outcomes), floor_outcome=floor_outcome, max_rounds=max_rounds,
        budget=budget, budget_remaining=n.remaining, analysis_calls=n.analysis, critique_calls=n.critique,
        refine_calls=n.refine, run_status="CLEANROOM_BREACH" if breach is not None else "COMPLETED", breach=breach,
        loops=tuple(loops[k] for k in sorted(loops)),
    )
