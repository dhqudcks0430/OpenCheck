"""End-to-end static-domain pipeline: snapshot → coverage floor → orchestrate (Analysis / Verify / Critique / REFINE)
→ terminal records → ablation-scorable candidates (design 07 §4.3, 09 §4.4).

The integration seam that binds the ``src`` agents to a concrete LLM. The LLM is injected as a ``PhasedLlm`` — the
runner's accounting / clean-room wrapper takes ``(prompt, phase)`` — so the SAME wiring runs the non-billable dry run
and the billable clean-room run, and every call is tagged ``analysis_initial`` / ``analysis_refine`` / ``critique`` by
the adapter that makes it (never guessed from the prompt). The agents themselves keep the one-argument ``LlmFn``.

* **REFINE** runs while ``max_rounds`` > 0 (06 ``run_refine`` via ``_make_refine``); the refine harness is injected by
  the caller and is required when ``max_rounds`` > 0.
* **Analysis is the multi-turn loop** (04 ``run_analysis_loop``) over the footprint graph; every snapshot line an agent
  sees is rendered by one metered view over the pinned snapshot (01 ``pin_snapshot``, 08 ``MeteredSnapshotView``).
* **Joern optional, not consumed**: the agents read served text only.
* **Verify is deterministic** (the Evidence Verifier) and non-billable.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from evaluation.scoring.static_domain.scoring import (
    RETAINED_DISPOSITIONS,
    AblationCandidateV1,
    AblationDisposition,
    ConfidenceBand,
)
from opencheck.agents.analysis import run_analysis_loop
from opencheck.agents.critique import run_critique
from opencheck.agents.orchestrator import (
    AnalysisRequestV1,
    OrchestrationError,
    OrchestrationResultV1,
    TerminalRecordV1,
    run_orchestration,
)
from opencheck.agents.prompt_common import CleanRoomBreach, LlmFn, LlmReplyLike
from opencheck.agents.refine import (
    RefineOutcomeV1,
    RefineRequestV1,
    run_refine,
)
from opencheck.core.discovery import CandidateV1
from opencheck.core.dispatch import build_floor
from opencheck.core.evidence_verifier import (
    CitationV1,
    GroundingResultV1,
    SnapshotFileV1,
    verify_citations,
)
from opencheck.core.ledger import EvidenceLedger
from opencheck.core.metered_view import MeteredSnapshotView
from opencheck.core.repo_map import PinnedSnapshot, pin_snapshot
from opencheck.core.state_policy import (
    CallPhase,  # 07's phase-tag vocabulary (re-exported for the runners)
)
from opencheck.threat_models.loader_v2 import ThreatModelCatalog

# ----------------------------------------------------------------------------------- scoring-bridge mappings

# The agent's evidence grade → scoring confidence band (design 09 §4.4). Witness-free: INFERRED is the strongest
# grade, so no grade reaches HIGH (``band_reachability``). This is the ONLY grade→band mapping; it is applied once, to
# the frozen baseline grade, so pre and post arms share the band derivation. Its keys are exactly ``ClaimedGrade``.
_GRADE_BAND: dict[str, ConfidenceBand] = {"INFERRED": "MEDIUM", "AGENT_PROPOSED": "LOW"}
_WEAKEN: dict[ConfidenceBand, ConfidenceBand] = {"HIGH": "MEDIUM", "MEDIUM": "LOW", "LOW": "LOW"}


BandReachability = Literal["REACHABLE", "UNREACHABLE_WITNESS_FREE"]


def band_reachability() -> dict[str, BandReachability]:
    """Which confidence bands any grade can reach — computed from ``_GRADE_BAND`` (design 09 §4.4), so it cannot drift
    from the table. Reported next to the metrics; it never changes a metric."""
    reached = set(_GRADE_BAND.values())
    return {b: ("REACHABLE" if b in reached else "UNREACHABLE_WITNESS_FREE") for b in ("HIGH", "MEDIUM", "LOW")}


class PipelineError(RuntimeError):
    """A pipeline wiring/precondition failure (snapshot, floor, or an unsupported request) — never an agent outcome."""


@dataclass(frozen=True)
class PhasedLlm:
    """The runner-level call interface (design 07 §4.3 "호출 회계"): ``call(prompt, phase)`` is implemented by the
    runner's accounting / clean-room wrapper; each pipeline adapter binds its own phase tag."""

    call: Callable[[str, CallPhase], LlmReplyLike]

    def bind(self, phase: CallPhase) -> LlmFn:
        return lambda prompt: self.call(prompt, phase)

    @classmethod
    def blind(cls, fn: LlmFn) -> PhasedLlm:
        """Wrap a one-argument LLM that ignores the phase (test fakes written for ``LlmFn``)."""
        return cls(call=lambda prompt, _phase: fn(prompt))


def breach_of(reply: LlmReplyLike, *, phase: str, call_index: int) -> CleanRoomBreach | None:
    """The clean-room stop signal a strict_room reply carries, or ``None`` (design 08 §4.6): ``SURFACE:*`` (the call's
    rollout offered a forbidden tool or carried injected host context) or ``TOOL_USE_DETECTED`` (the event stream shows a
    tool item). Every other failure code (``TIMEOUT``, ``PROTOCOL``, ...) is an ordinary failed call. Pure; the runner
    adapters raise what it returns."""
    error = getattr(reply, "error", "")
    if not isinstance(error, str):
        return None
    if error.startswith("SURFACE:"):
        return CleanRoomBreach("SURFACE", error, phase=phase, call_index=call_index)
    if error.startswith("TOOL_USE_DETECTED"):
        return CleanRoomBreach("TOOL_USE_DETECTED", error, phase=phase, call_index=call_index)
    return None


# --------------------------------------------------------------------------------------------- snapshot


def _snapshot_map(view: MeteredSnapshotView) -> dict[str, SnapshotFileV1]:
    """The frozen snapshot the Evidence Verifier grounds citations against: every served file's decoded lines (the one
    decode rule, design 01 §4.5) and its pinned raw-bytes ``content_hash`` — the same hash every render header carries."""
    return {p: SnapshotFileV1(path=p, content_hash=view.content_hash(p), lines=view.lines(p))
            for p in sorted(view.served_paths)}


# --------------------------------------------------------------------------------------------- adapters


def _make_analyze(llm: LlmFn, catalog: ThreatModelCatalog, playbook: str, harness: str, view: MeteredSnapshotView):
    def analyze(req: AnalysisRequestV1):
        return run_analysis_loop(req.unit, threat_model=catalog[req.unit.threat_model_id], playbook_text=playbook,
                                 harness_text=harness, view=view, llm=llm, id_prefix=req.id_prefix)

    return analyze


def _make_critique(llm: LlmFn, playbook: str, critique_harness: str, view: MeteredSnapshotView):
    def critique(candidate: CandidateV1):
        return run_critique(candidate, playbook, critique_harness, view, llm=llm)

    return critique


def _make_refine(llm: LlmFn, catalog: ThreatModelCatalog, playbook: str, analysis_harness: str, refine_harness: str,
                 view: MeteredSnapshotView):
    """The REFINE seam (design 07 §4.3 "REFINE 어댑터 전제"): pin 06 ``run_refine``'s inputs from the request, or raise
    ``OrchestrationError`` BEFORE any LLM call when they cannot be pinned (a wiring defect, not a spent round). The
    request carries the loop it resumes (07 §4.6)."""
    def refine(req: RefineRequestV1) -> RefineOutcomeV1:
        if req.unit.threat_model_id not in catalog:
            raise OrchestrationError(f"refine: unknown threat model {req.unit.threat_model_id!r}")
        tm = catalog[req.unit.threat_model_id]
        if tm.meta.domain != req.unit.domain:  # the unit pins the domain, never the frozen identity
            raise OrchestrationError(f"refine: unit domain {req.unit.domain!r} != threat-model domain {tm.meta.domain!r}")
        if req.candidate is not None:
            needed = {req.candidate.entry.file, req.candidate.focus.file, *(lo.file for lo in req.candidate.cited_loci)}
            missing = sorted(p for p in needed if not view.is_served(p))
            if missing:
                raise OrchestrationError(f"refine: candidate file(s) not served: {missing}")
        try:
            return run_refine(req, threat_model=tm, playbook_text=playbook, analysis_harness_text=analysis_harness,
                              refine_harness_text=refine_harness, view=view, llm=llm)
        except ValueError as exc:  # raised before the LLM call (no loop, unserved file, focus not in the loop)
            raise OrchestrationError(f"refine: {exc}") from exc

    return refine


def _make_verify(snapshot: Mapping[str, SnapshotFileV1]):
    def verify(citations: tuple[CitationV1, ...]) -> GroundingResultV1:
        return verify_citations(citations, dict(snapshot))

    return verify


# --------------------------------------------------------------------------------------------- driver


def run_pipeline(
    repo_root: Path | PinnedSnapshot,
    *,
    repo_label: str,
    catalog: ThreatModelCatalog,
    playbook: str,
    analysis_harness: str,
    critique_harness: str,
    llm: PhasedLlm,
    budget: int,
    max_rounds: int = 0,
    refine_harness: str | None = None,
) -> OrchestrationResultV1:
    """Snapshot → floor → orchestrate. Deterministic given ``llm``. Preconditions fail closed (``PipelineError``)
    before any snapshot or LLM call: ``llm`` must be a ``PhasedLlm``; ``max_rounds`` > 0 needs a non-blank
    ``refine_harness`` (07 §4.3). ``repo_root`` is pinned once here (01 ``pin_snapshot``) unless the caller already
    pinned it (the Stage 1 runner does, to put the revision into the handoff); every agent reads through one metered
    view over that pin (08 §4.3)."""
    if not isinstance(llm, PhasedLlm):
        raise PipelineError(f"llm must be a PhasedLlm (got {type(llm).__name__}); wrap a one-argument fake with "
                            "PhasedLlm.blind")
    if not isinstance(max_rounds, int) or isinstance(max_rounds, bool) or max_rounds < 0:
        raise PipelineError(f"max_rounds must be a non-negative int, got {max_rounds!r}")
    if max_rounds > 0 and (not isinstance(refine_harness, str) or not refine_harness.strip()):
        raise PipelineError("max_rounds > 0 requires a non-blank refine_harness")
    pinned = repo_root if isinstance(repo_root, PinnedSnapshot) else pin_snapshot(repo_root, repo_label=repo_label)
    floor = build_floor(pinned.inventory, pinned.contents, catalog)
    view = MeteredSnapshotView(pinned, EvidenceLedger())

    analyze = _make_analyze(llm.bind("analysis_initial"), catalog, playbook, analysis_harness, view)
    critique = _make_critique(llm.bind("critique"), playbook, critique_harness, view)
    refine = _make_refine(llm.bind("analysis_refine"), catalog, playbook, analysis_harness, refine_harness or "",
                          view)
    verify = _make_verify(_snapshot_map(view))

    return run_orchestration(
        floor.units, analyze=analyze, critique=critique, refine=refine, verify=verify, max_rounds=max_rounds,
        budget=budget,
    )


# --------------------------------------------------------------------------------------- scoring bridge


def record_to_ablation(record: TerminalRecordV1) -> AblationCandidateV1:
    """Project a terminal record onto an ablation candidate (amendment cl. 9). The pre-arm band comes from the
    FROZEN baseline grade; pre-arm eligibility from the frozen baseline grounding — both independent of the final
    disposition. The post band is the retained survivor's band, one band lower when its last effective Critique
    verdict was ``weaken`` (design 09 §4.4); a suppressed or inconclusive candidate has no post band.
    """
    baseline_band = _GRADE_BAND[record.frozen_baseline.grade]
    baseline_grounded = record.frozen_baseline.grounding_status == "GROUNDED"
    disposition: AblationDisposition = record.disposition
    if disposition in RETAINED_DISPOSITIONS:
        post: ConfidenceBand | None = _WEAKEN[baseline_band] if record.critique_verdict == "weaken" else baseline_band
    else:
        post = None
    focus_line = record.focus.line
    # Canonical entry identity. EntryRef.func is null at module scope; a candidate and its answer-key label must
    # share this exact spelling for the scorer to match them (label alignment is an E2E-preregistration concern).
    entry = f"{record.entry.file}::{record.entry.func}" if record.entry.func is not None else record.entry.file
    return AblationCandidateV1(
        candidate_id=record.candidate_id,
        domain=record.domain,
        # The prediction's location is the FOCUS (sink/protected-op) file+line — what the answer-key label pins —
        # NOT the unit's dispatch file (record.file), which is only scheduling provenance and can differ for a
        # cross-file flow. Pairing record.file with focus.line would place the finding in the wrong file.
        file=record.focus.file,
        entry=entry,
        focus_line=focus_line,
        line_span=(focus_line, focus_line),
        cwe_ids=(record.cwe,),
        baseline_confidence=baseline_band,
        baseline_grounded=baseline_grounded,
        post_confidence=post,
        disposition=disposition,
        # Rank tier only (design 09 §4.4): a SAFE backtrace demotes ranking, never band / eligibility. Every record's
        # backtrace verdict is None before stage ③, so every candidate is tier 0 until then.
        rank_tier=1 if record.backtrace_verdict == "SAFE" else 0,
    )


def records_to_ablation(records: tuple[TerminalRecordV1, ...]) -> list[AblationCandidateV1]:
    return [record_to_ablation(r) for r in records]


# ------------------------------------------------------------------------------------ shared report fragments

_PHASES: tuple[CallPhase, ...] = ("analysis_initial", "analysis_refine", "critique")


def phase_tokens(calls: list[dict]) -> dict[str, dict]:
    """``PhaseTokens`` per phase tag (design 09 §4.5 공통 조각) from call records ``{"kind": <phase>, "tokens": ...}``:
    the plain sum of the calls' token counts. A phase with a call that reported no usage (``tokens is None``) reports
    ``tokens = null`` (no partial sum); a phase with no call is ``{0, 0, 0}`` (measured: nothing happened)."""
    out: dict[str, dict] = {}
    for phase in _PHASES:
        mine = [c.get("tokens") for c in calls if c["kind"] == phase]
        unknown = sum(1 for t in mine if t is None)
        out[phase] = {"calls": len(mine), "tokens": None if unknown else sum(mine), "calls_without_usage": unknown}
    return out


def tokens_status(by_phase: dict[str, dict]) -> str:
    return "MEASURED" if all(p["calls_without_usage"] == 0 for p in by_phase.values()) else "NOT_MEASURED"


def rounds_summary(records: tuple[TerminalRecordV1, ...]) -> dict:
    """``Rounds``: records per ``rounds_used`` value (decimal-string keys, ascending) and the budget-truncated count."""
    counts: dict[int, int] = {}
    for r in records:
        counts[r.rounds_used] = counts.get(r.rounds_used, 0) + 1
    return {"rounds_used": {str(k): counts[k] for k in sorted(counts)},
            "budget_truncated": sum(1 for r in records if r.budget_truncated)}


def breach_json(result: OrchestrationResultV1) -> dict | None:
    return None if result.breach is None else result.breach.model_dump(mode="json")
