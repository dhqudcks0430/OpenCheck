"""State Policy — deterministic lifecycle transitions + round/budget enforcement (design 07 §4.1-§4.2).

LLM-free host code. ``decide_next`` is the single allowed-transition function the Orchestrator obeys: it maps a
candidate's ``phase``, the latest host result (citation grounding, or the normalized Critique verdict) and the
round / budget / decline state to the next action. It never judges a candidate:

* ``analyzed`` -> ``VERIFY``; ``verified`` + GROUNDED -> ``CRITIQUE``;
* a reference gap (``verified`` + EVIDENCE_REFERENCE_INVALID) or a ``weaken`` / ``unresolved`` Critique -> ``REFINE_ANALYSIS``
  while rounds and budget remain and Analysis has not declined; when exhausted -> ``inconclusive`` (a gap that never
  grounded, no Critique) or ``forwarded_refine_exhausted`` (after a Critique — forwarded to Stage 2, never a kill);
* ``suppress`` with grounded counter-evidence -> ``suppressed`` (the only kill); ungrounded -> ``stands_conservative``;
  ``stand`` -> ``stands``; ``failed`` -> ``stands_conservative``.

There is no ``REJECTED`` and no ``weakened``; the final true/false-positive call is Stage 2's.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.discovery import DOMAIN_CLAIM, ClaimedGrade, EntryRef, FocusRef
from opencheck.threat_models.models import CWE_PATTERN
from opencheck.threat_models.models_v2 import ClaimKind, Domain

Phase = Literal["analyzed", "verified", "critiqued"]
Action = Literal["VERIFY", "CRITIQUE", "REFINE_ANALYSIS", "TERMINAL"]
GroundingStatus = Literal["GROUNDED", "EVIDENCE_REFERENCE_INVALID"]
# Values and meaning are module 06's (design 06 §4.2-§4.3); this file is only the code location (no import cycle).
CritiqueVerdict = Literal["suppress", "weaken", "stand", "failed", "unresolved"]
TerminalDisposition = Literal["stands", "suppressed", "stands_conservative", "inconclusive",
                              "forwarded_refine_exhausted"]
# Run status of an orchestration (design 07 §4.1, §4.5). Stage ④ adds 03's "RECON_FAILED".
RunStatus = Literal["COMPLETED", "CLEANROOM_BREACH"]
# The runner's call-accounting phase tag (design 07 §4.3); ``pipeline.PhasedLlm`` binds it. Defined here so the
# Orchestrator's breach record can name it without ``src`` importing ``evaluation``.
CallPhase = Literal["analysis_initial", "analysis_refine", "critique"]
# Why a candidate's REFINE ended without a further round: the first that holds of declined → rounds → budget (07 §4.1).
ExhaustionCause = Literal["DECLINED", "ROUNDS", "BUDGET"]
# REFINE trigger vocabulary — values and meaning are module 06's (design 06 §4.5); code location only (no import cycle).
RefineTrigger = Literal["EVIDENCE_REFERENCE_INVALID", "CRITIQUE_WEAKEN", "CRITIQUE_UNRESOLVED"]
# Host normalization of a Critique verdict into a transition input (design 07 §4.2); only ever toward retention.
CritiqueNormalization = Literal["WEAKEN_COUNTER_EVIDENCE_UNGROUNDED", "SUPPRESS_FROZEN_SUPPORT_UNMAPPED"]
_Cwe = Annotated[str, Field(pattern=CWE_PATTERN)]
_VERDICTS = frozenset({"suppress", "weaken", "stand", "failed", "unresolved"})


class CandidateIdentityV1(FrozenStrictModel):
    """What makes a candidate identifiable and scorable (design 07 §4.2). A REFINE may not change any of it."""

    candidate_id: str = Field(min_length=1)
    domain: Domain
    claim_kind: ClaimKind
    cwe: _Cwe
    entry: EntryRef
    focus: FocusRef
    claim: str = Field(min_length=1)
    grade: ClaimedGrade

    @model_validator(mode="after")
    def _coherent(self) -> CandidateIdentityV1:
        # Mirrors CandidateV1 exactly (no stricter rule): an identity check must never reject a valid CandidateV1.
        if self.claim_kind != DOMAIN_CLAIM[self.domain]:
            raise ValueError("claim_kind does not match domain")
        return self


def normalize_critique(
    *,
    raw_verdict: str,
    counter_grounding: str | None,
    frozen_support: frozenset[tuple[str, int, str]] | None,
    current_support: frozenset[tuple[str, int, str]],
) -> tuple[CritiqueVerdict, CritiqueNormalization | None]:
    """The Critique agent's verdict → the transition input ``decide_next`` sees (design 07 §4.2 priority table).

    Host rule, not a judgment: it never creates a ``suppress`` and only moves toward retention. First row that holds:
    1. ``failed`` → ``failed``.
    2. ``suppress`` whose counter-evidence did not ground → ``suppress`` unchanged (→ retained, no REFINE).
    3. grounded ``suppress`` whose frozen support is unreadable or not all in the current version's support →
       ``unresolved`` + ``SUPPRESS_FROZEN_SUPPORT_UNMAPPED``.
    4. ``weaken`` whose counter-evidence did not ground → ``unresolved`` + ``WEAKEN_COUNTER_EVIDENCE_UNGROUNDED``.
    5. otherwise the raw verdict.
    """
    if raw_verdict not in _VERDICTS:
        raise ValueError(f"unknown critique verdict {raw_verdict!r}")
    if counter_grounding not in (None, "GROUNDED", "EVIDENCE_REFERENCE_INVALID"):
        raise ValueError(f"unknown counter-evidence grounding {counter_grounding!r}")
    if raw_verdict == "failed":
        return "failed", None
    if raw_verdict == "suppress":
        if counter_grounding != "GROUNDED":
            return "suppress", None
        if frozen_support is None or not frozen_support <= current_support:
            return "unresolved", "SUPPRESS_FROZEN_SUPPORT_UNMAPPED"
        return "suppress", None
    if raw_verdict == "weaken" and counter_grounding == "EVIDENCE_REFERENCE_INVALID":
        return "unresolved", "WEAKEN_COUNTER_EVIDENCE_UNGROUNDED"
    return raw_verdict, None  # type: ignore[return-value]

_REFINE_ELIGIBLE = frozenset({"weaken", "unresolved"})
_CRITIQUE_TRIGGER: dict[str, RefineTrigger] = {"weaken": "CRITIQUE_WEAKEN", "unresolved": "CRITIQUE_UNRESOLVED"}


class DecisionV1(FrozenStrictModel):
    """The next action. ``TERMINAL`` ⇔ a disposition; ``REFINE_ANALYSIS`` ⇔ ``next_round`` and ``refine_trigger``;
    ``exhaustion`` only on a TERMINAL from an exhausted row (design 07 §4.1)."""

    action: Action
    terminal_disposition: TerminalDisposition | None = None
    next_round: int | None = None
    refine_trigger: RefineTrigger | None = None
    exhaustion: ExhaustionCause | None = None
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def _shape(self) -> DecisionV1:
        if (self.action == "TERMINAL") != (self.terminal_disposition is not None):
            raise ValueError("TERMINAL iff a terminal_disposition")
        if (self.action == "REFINE_ANALYSIS") != (self.next_round is not None and self.refine_trigger is not None):
            raise ValueError("REFINE_ANALYSIS iff next_round and refine_trigger")
        if self.action != "REFINE_ANALYSIS" and (self.next_round is not None or self.refine_trigger is not None):
            raise ValueError("next_round / refine_trigger only for REFINE_ANALYSIS")
        if self.exhaustion is not None and self.action != "TERMINAL":
            raise ValueError("exhaustion only on a TERMINAL decision")
        return self


def decide_next(
    *,
    phase: str,
    grounding: str | None,
    critique: str | None,
    rnd: int,
    max_rounds: int,
    budget_remaining: int,
    prior_critique: str | None = None,
    analysis_declined: bool = False,
) -> DecisionV1:
    """Return the next allowed action for a candidate at ``phase`` (design 07 §4.1 table); fail closed on inconsistent
    inputs. ``critique`` is the just-finished Critique's normalized verdict (phase ``critiqued`` only);
    ``prior_critique`` is the candidate's last REFINE-eligible verdict (read in phase ``verified`` only)."""
    for name, value in (("rnd", rnd), ("max_rounds", max_rounds), ("budget_remaining", budget_remaining)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f"{name} must be a non-negative int, got {value!r}")
    if not isinstance(analysis_declined, bool):
        raise ValueError("analysis_declined must be a bool")  # noqa: TRY004 — one fail-closed error type (07 §4.1)
    if prior_critique not in (None, "weaken", "unresolved"):
        raise ValueError(f"prior_critique must be None, weaken or unresolved, got {prior_critique!r}")
    if phase != "verified" and prior_critique is not None:
        raise ValueError("prior_critique is read only in the verified phase")
    # Exhaustion cause: the first that holds of declined -> rounds -> budget (07 E-10).
    cause: ExhaustionCause | None = (
        "DECLINED" if analysis_declined else "ROUNDS" if rnd >= max_rounds else "BUDGET" if budget_remaining <= 0
        else None)

    if phase == "analyzed":
        return DecisionV1(action="VERIFY", reason="ground the citations before critique")

    if phase == "verified":
        if grounding not in ("GROUNDED", "EVIDENCE_REFERENCE_INVALID"):
            raise ValueError("verified phase requires a grounding result")
        if grounding == "GROUNDED":
            return DecisionV1(action="CRITIQUE", reason="citations grounded; adversarial critique")
        if cause is None:
            return DecisionV1(action="REFINE_ANALYSIS", next_round=rnd + 1, refine_trigger="EVIDENCE_REFERENCE_INVALID",
                              reason="reference gap; supplement evidence and re-verify")
        if prior_critique is None:
            return DecisionV1(action="TERMINAL", terminal_disposition="inconclusive", exhaustion=cause,
                              reason=f"reference gap never grounded ({cause}); typed evidence gap")
        return DecisionV1(action="TERMINAL", terminal_disposition="forwarded_refine_exhausted", exhaustion=cause,
                          reason=f"refine exhausted ({cause}) after a {prior_critique} critique; forwarded to Stage 2")

    if phase == "critiqued":
        if critique == "suppress":
            if grounding == "GROUNDED":
                return DecisionV1(action="TERMINAL", terminal_disposition="suppressed",
                                  reason="bound suppression with grounded counter-evidence")
            return DecisionV1(action="TERMINAL", terminal_disposition="stands_conservative",
                              reason="ungrounded suppression cannot kill; candidate retained")
        if critique == "stand":
            return DecisionV1(action="TERMINAL", terminal_disposition="stands", reason="critique could not break it")
        if critique == "failed":
            return DecisionV1(action="TERMINAL", terminal_disposition="stands_conservative",
                              reason="critique failed; candidate retained")
        if critique in _REFINE_ELIGIBLE:
            if cause is None:
                return DecisionV1(action="REFINE_ANALYSIS", next_round=rnd + 1,
                                  refine_trigger=_CRITIQUE_TRIGGER[critique],
                                  reason=f"critique {critique}; ask Analysis for more evidence")
            return DecisionV1(action="TERMINAL", terminal_disposition="forwarded_refine_exhausted", exhaustion=cause,
                              reason=f"critique {critique}, refine exhausted ({cause}); forwarded to Stage 2")
        raise ValueError(f"critiqued phase requires a known verdict, got {critique!r}")

    raise ValueError(f"unknown phase {phase!r}")
