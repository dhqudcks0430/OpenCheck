"""Deterministic pre-gate for Consolidator proposals (spec §6.6, §6.7, S-B3/S-B6/S-B7/S-B8).

Consolidator output is untrusted structured data: nothing in it is executed, host-owned fields are
not authorable, and every rule fails closed. Each proposal is gated independently:

1. shape — only model-authorable keys; ``provenance`` must be the ① ``agent_proposed`` label;
   class-authority fields (④ I3) → ``WIKI:CLASS_AUTHORITY``; schema → ``WIKI:SCHEMA``;
   ``source_runs`` ⊆ the admitted bundle lineage → else ``WIKI:SCHEMA``;
2. staleness against the bundle-time ``authority_snapshot_digest`` → ``WIKI:STALE``;
3. generality lint → ``WIKI:NOT_GENERAL`` (category only);
4. kind rules — PITFALL_ADD (existing section, dev sources tied to the bundle, no duplicate),
   REGISTRY_LESSON_LINK (no TERMINAL unit, dev unit, existing PITFALLS id),
   RECIPE_PATCH (render, ④ temp-dir dry-run, NEW_RECIPE fixed form, impact classification,
   direct-case evidence and counterexamples, host dev regression).

Status: any rejecting code → ``GATE_REJECTED``; only ``WIKI:REGRESSION_NOT_MEASURED`` → ``HELD``;
otherwise ``READY_FOR_REVIEW``. Promotion is never decided here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from opencheck.contracts.serialization import canonical_hash
from opencheck.threat_models.models import PolicyAuthorityV1

from .authority import AuthorityTree, authority_digest, parse_pitfalls
from .contracts import (
    PROPOSAL_PROVENANCE,
    ConsolidatorProposalV1,
    NewRecipeValueV1,
    PitfallAddPayloadV1,
    RecipeEvidenceV1,
    RecipePatchPayloadV1,
    RegistryLessonLinkPayloadV1,
    RegressionResultV1,
    WikiProposalV1,
    is_agent_proposed,
    load_model,
    proposal_content_hash,
)
from .dryrun import dry_run_recipes
from .errors import SelfEvolutionError
from .lint import GeneralityLexicon, lint_texts
from .paths import AUTHORITY_PITFALLS, AUTHORITY_RECIPES_DIR
from .regression import RegressionPort, UnavailableRegression
from .render import GeneratedRebuilder, render_payload, unit_status

__all__ = [
    "CaseFact",
    "DevCaseEvidence",
    "GateContext",
    "GateOutcome",
    "gate_proposal",
    "gate_result_hash",
]

_MODEL_KEYS = frozenset({"kind", "payload", "evidence", "rationale", "source_runs", "provenance"})
# ④ I3 class authority (§5.6): never settable through a RECIPE_PATCH payload.
_CLASS_AUTHORITY_KEYS = frozenset({
    "confirmed_meaning", "oracle_mode", "expected_sink", "cwe", "poc_template_ref",
    "static_discovery", "kind", "schema_version", "languages",
})
# NEW_RECIPE value: only cwe/source_idioms/sink_idioms are proposer-settable; the rest is fixed.
_NEW_RECIPE_FIXED_KEYS = (_CLASS_AUTHORITY_KEYS - {"cwe"}) | {"sanitizers", "class"}
_EXP_ID = re.compile(r"^EXP-[0-9]{4}$")


@dataclass(frozen=True)
class CaseFact:
    content_hash: str
    fact_role: str  # SOURCE | SINK | FLOW_EDGE | ... (trusted fact store, §6.2)
    symbols: tuple[str, ...]


@dataclass(frozen=True)
class DevCaseEvidence:
    """One dev scored case and its candidate's evidence subgraph from the trusted fact store."""

    run_id: str
    case_id: str
    label: str  # TP | FP | FN
    facts: Mapping[str, CaseFact]


@dataclass(frozen=True)
class GateContext:
    tree: AuthorityTree
    authority_snapshot_digest: str  # captured when the bundle/view was built
    policy_authority: PolicyAuthorityV1
    lexicon: GeneralityLexicon
    source_runs: frozenset[tuple[str, str]]  # admitted (run_id, unit_id)
    dev_units: frozenset[str]
    view_pitfall_ids: frozenset[str]
    model_role: str
    case_evidence: Mapping[tuple[str, str], DevCaseEvidence] = field(default_factory=dict)
    # Every dev TP case of the lineage (ADVISORY check); ``None`` = not measured.
    dev_tp_evidence: tuple[DevCaseEvidence, ...] | None = None
    regression: RegressionPort = field(default_factory=UnavailableRegression)
    lineage: tuple = ()
    rebuild_generated: GeneratedRebuilder | None = None


@dataclass(frozen=True)
class GateOutcome:
    status: str
    codes: tuple[str, ...]
    proposal: WikiProposalV1 | None  # None when the output was not even schema-valid
    changes: Mapping[str, bytes] = field(default_factory=dict)


def gate_result_hash(proposal: WikiProposalV1) -> str:
    return canonical_hash({
        "status": proposal.status,
        "gate_result": proposal.gate_result.model_dump(mode="json"),
        "regression": proposal.regression.model_dump(mode="json") if proposal.regression else None,
        "impact": proposal.impact,
        "review_flags": list(proposal.review_flags),
    })


def _rejected(codes: set[str]) -> GateOutcome:
    return GateOutcome("GATE_REJECTED", tuple(sorted(codes)), None)


def _class_authority_attempt(raw: Mapping[str, Any]) -> bool:
    payload = raw.get("payload")
    if raw.get("kind") != "RECIPE_PATCH" or not isinstance(payload, dict):
        return False
    if _CLASS_AUTHORITY_KEYS & set(payload):
        return True
    value = payload.get("value")
    return isinstance(value, dict) and bool(_NEW_RECIPE_FIXED_KEYS & set(value))


def _texts(proposal: ConsolidatorProposalV1) -> list[str]:
    payload = proposal.payload
    if isinstance(payload, PitfallAddPayloadV1):
        return [payload.section, payload.text]
    if isinstance(payload, RecipePatchPayloadV1):
        value = payload.value
        idioms = [value] if isinstance(value, str) else [*value.source_idioms, *value.sink_idioms]
        return [payload.vuln_class, *idioms]
    return [payload.unit_id, payload.lesson]


def _normalize(text: str) -> str:
    return " ".join(text.split()).rstrip(". ").lower()


# --- kind rules ------------------------------------------------------------------------------
def _gate_pitfall(payload: PitfallAddPayloadV1, ctx: GateContext, codes: set[str]) -> None:
    sections, items = parse_pitfalls(ctx.tree.get(AUTHORITY_PITFALLS, b"").decode("utf-8"))
    if payload.section not in sections:
        codes.add("WIKI:SCHEMA")
    bundle_units = {unit for _, unit in ctx.source_runs}
    exp_sources = [s for s in payload.sources if _EXP_ID.match(s)]
    pitfall_sources = [s[len("PITFALLS#"):] for s in payload.sources if s.startswith("PITFALLS#")]
    if not exp_sources or any(s not in bundle_units or s not in ctx.dev_units for s in exp_sources):
        codes.add("WIKI:SCHEMA")  # sources must be dev lineage and tied to the bundle's runs
    if any(s not in ctx.view_pitfall_ids for s in pitfall_sources):
        codes.add("WIKI:SCHEMA")
    wanted = _normalize(" ".join(payload.text.split()))
    if any(_normalize(item.statement) == wanted or _normalize(item.body) == wanted for item in items):
        codes.add("WIKI:DUPLICATE")


def _gate_lesson_link(payload: RegistryLessonLinkPayloadV1, ctx: GateContext, codes: set[str]) -> None:
    status = unit_status(ctx.tree, payload.unit_id)
    if status is None:
        codes.add("WIKI:SCHEMA")
    elif status == "TERMINAL":
        codes.add("WIKI:TERMINAL_UNIT")
    if payload.unit_id not in ctx.dev_units:
        codes.add("WIKI:SCHEMA")  # held-out lineage units are never lesson targets
    _, items = parse_pitfalls(ctx.tree.get(AUTHORITY_PITFALLS, b"").decode("utf-8"))
    if payload.lesson[len("PITFALLS#"):] not in {item.id for item in items}:
        codes.add("WIKI:SCHEMA")


def _impact(op: str) -> str:
    if op in {"ADD_SOURCE_IDIOM", "ADD_SINK_IDIOM", "NEW_RECIPE"}:
        return "WIDENING"
    if op == "REMOVE_IDIOM":
        return "NARROWING"
    return "ADVISORY"  # ADD_SANITIZER: ④ v1 sanitizer_hints, no CPG pruning (§6.7)


def _idiom_matchers(payload: RecipePatchPayloadV1, base_tree: AuthorityTree) -> list[tuple[str, str]]:
    """(mode, idiom) where mode is ``regex`` (source idioms) or ``ident`` (sink/sanitizer idioms)."""
    value = payload.value
    if isinstance(value, NewRecipeValueV1):
        return [("regex", v) for v in value.source_idioms] + [("ident", v) for v in value.sink_idioms]
    if payload.op == "ADD_SOURCE_IDIOM":
        return [("regex", value)]
    if payload.op == "REMOVE_IDIOM":
        raw = base_tree.get(f"{AUTHORITY_RECIPES_DIR}/{payload.vuln_class}.json", b"{}")
        entry = json.loads(raw.decode("utf-8")).get("languages", {}).get(payload.language, {})
        return [("regex", value)] if value in entry.get("source_idioms", []) else [("ident", value)]
    return [("ident", value)]


def _symbol_matches(symbol: str, matchers: list[tuple[str, str]]) -> bool:
    for mode, idiom in matchers:
        if mode == "ident" and (symbol == idiom or symbol.rsplit(".", 1)[-1] == idiom):
            return True
        if mode == "regex":
            try:
                if re.search(idiom, symbol):
                    return True
            except re.error:
                return False
    return False


def _linked(case, ctx: GateContext, matchers, label: str, flow_only: bool) -> bool:
    evidence = ctx.case_evidence.get((case.run_id, case.case_id))
    if evidence is None or evidence.label != label or case.label != label:
        return False
    if case.run_id not in {run for run, _ in ctx.source_runs}:
        return False
    fact = evidence.facts.get(case.fact_ref.fact_id)
    if fact is None or fact.content_hash != case.fact_ref.content_hash:
        return False
    if flow_only and fact.fact_role != "FLOW_EDGE":
        return False
    return any(_symbol_matches(symbol, matchers) for symbol in fact.symbols)


def _gate_recipe(
    payload: RecipePatchPayloadV1,
    evidence: RecipeEvidenceV1,
    ctx: GateContext,
    codes: set[str],
    flags: set[str],
    categories: set[str],
) -> tuple[dict[str, bytes], RegressionResultV1 | None, str]:
    impact = _impact(payload.op)
    try:
        changes = render_payload("RECIPE_PATCH", payload, ctx.tree)
    except SelfEvolutionError as error:
        codes.add(error.code)
        return {}, None, impact
    recipe_files = {
        path.rsplit("/", 1)[-1]: raw
        for path, raw in {**ctx.tree, **changes}.items()
        if path.startswith(AUTHORITY_RECIPES_DIR + "/")
    }
    policy_code = dry_run_recipes(recipe_files, ctx.policy_authority)
    if policy_code is not None:
        codes.add("WIKI:RECIPE_INVALID")
        categories.add(policy_code)  # the ④ error code is preserved (§8)
        return changes, None, impact

    matchers = _idiom_matchers(payload, ctx.tree)
    wanted = "FN" if impact == "WIDENING" else "FP"
    flow_only = payload.op == "ADD_SANITIZER"
    if not evidence.cases or not all(_linked(c, ctx, matchers, wanted, flow_only) for c in evidence.cases):
        codes.add("WIKI:EVIDENCE_UNLINKED")
    if not all(_linked(c, ctx, matchers, "TP", False) for c in evidence.counterexamples):
        codes.add("WIKI:EVIDENCE_UNLINKED")
    if impact != "WIDENING":
        flags.add("NARROWING_REQUIRES_EVIDENCE")

    cited = {c.case_id for c in evidence.cases}
    if impact == "ADVISORY":
        if ctx.dev_tp_evidence is None:
            codes.add("WIKI:REGRESSION_NOT_MEASURED")
        elif any(tp.label != "TP" for tp in ctx.dev_tp_evidence):
            codes.add("WIKI:EVIDENCE_UNLINKED")  # the hidden-TP check needs TP witness evidence only
        elif any(
            fact.fact_role == "FLOW_EDGE" and any(_symbol_matches(s, matchers) for s in fact.symbols)
            for tp in ctx.dev_tp_evidence
            for fact in tp.facts.values()
        ):
            codes.add("WIKI:REGRESSION_FAILED")  # the sanitizer would bias the judge on a dev TP
        if evidence.counterexamples:
            # The set of dev TPs the sanitizer could hide must be empty; a cited TP contradicts it.
            codes.add("WIKI:EVIDENCE_UNLINKED")

    regression = ctx.regression.measure(payload, ctx.tree, changes, ctx.lineage)
    if regression.status == "NOT_MEASURED":
        codes.add("WIKI:REGRESSION_NOT_MEASURED")
        return changes, regression, impact
    assert regression.lost_tp is not None and regression.recovered_tp is not None
    if impact == "WIDENING":
        if (regression.recovered_tp < 1 or not cited & set(regression.recovered_case_ids)
                or regression.lost_tp != 0):
            codes.add("WIKI:REGRESSION_FAILED")
        if regression.new_unlabelled > regression.recovered_tp * 10:  # type: ignore[operator]
            flags.add("PRECISION_RISK")
    elif impact == "NARROWING":
        if (regression.removed_fp < 1 or not cited & set(regression.removed_fp_case_ids)  # type: ignore[operator]
                or regression.lost_tp != 0):
            codes.add("WIKI:REGRESSION_FAILED")
        if {c.case_id for c in evidence.counterexamples} != set(regression.lost_case_ids):
            codes.add("WIKI:EVIDENCE_UNLINKED")
    elif not _candidate_set_unchanged(regression):
        # ADVISORY (§6.7, S-B7): lost_tp = 0 and an unchanged candidate set — a same-size swap
        # (one TP gone, one FP added) keeps delta_candidates = 0 but is still a change.
        codes.add("WIKI:REGRESSION_FAILED")
    return changes, regression, impact


def _candidate_set_unchanged(regression: RegressionResultV1) -> bool:
    return (
        regression.lost_tp == 0
        and regression.delta_candidates == 0
        and regression.changed_candidates == 0
        and regression.recovered_tp == 0
        and regression.removed_fp == 0
        and regression.new_unlabelled == 0
        and not (regression.lost_case_ids or regression.recovered_case_ids or regression.removed_fp_case_ids)
    )


def gate_proposal(raw: Any, proposal_id: str, ctx: GateContext) -> GateOutcome:
    """Gate one untrusted proposal object. Never raises for proposal content."""
    if not isinstance(raw, dict) or not set(raw) <= _MODEL_KEYS:
        return _rejected({"WIKI:SCHEMA"})
    if "provenance" in raw and not is_agent_proposed(raw["provenance"]):
        return _rejected({"WIKI:SCHEMA"})
    if _class_authority_attempt(raw):
        return _rejected({"WIKI:CLASS_AUTHORITY"})
    try:
        proposal = load_model(ConsolidatorProposalV1, raw)
    except (ValidationError, ValueError):
        return _rejected({"WIKI:SCHEMA"})
    if not {(s.run_id, s.unit_id) for s in proposal.source_runs} <= ctx.source_runs:
        return _rejected({"WIKI:SCHEMA"})

    codes: set[str] = set()
    flags: set[str] = set()
    categories: set[str] = set(lint_texts(_texts(proposal), ctx.lexicon))
    if authority_digest(ctx.tree) != ctx.authority_snapshot_digest:
        codes.add("WIKI:STALE")
    if categories:
        codes.add("WIKI:NOT_GENERAL")

    changes: dict[str, bytes] = {}
    regression: RegressionResultV1 | None = None
    impact = "NONE"
    payload = proposal.payload
    if isinstance(payload, PitfallAddPayloadV1):
        _gate_pitfall(payload, ctx, codes)
    elif isinstance(payload, RegistryLessonLinkPayloadV1):
        _gate_lesson_link(payload, ctx, codes)
    else:
        assert proposal.evidence is not None
        changes, regression, impact = _gate_recipe(payload, proposal.evidence, ctx, codes, flags, categories)
    if not codes and not changes:
        try:
            changes = render_payload(proposal.kind, payload, ctx.tree, ctx.rebuild_generated)
        except SelfEvolutionError as error:
            codes.add(error.code)

    if codes - {"WIKI:REGRESSION_NOT_MEASURED"}:
        status = "GATE_REJECTED"
    elif codes:
        status = "HELD"
    else:
        status = "READY_FOR_REVIEW"
    checks = {"schema", "provenance", "source_runs"}
    if "WIKI:NOT_GENERAL" not in codes:
        checks.add("generality")
    if "WIKI:STALE" not in codes:
        checks.add("fresh")
    document = {
        "proposal_id": proposal_id,
        "provenance": PROPOSAL_PROVENANCE,
        "proposed_by": "consolidator",
        "model_role": ctx.model_role,
        "source_runs": [s.model_dump(mode="json") for s in proposal.source_runs],
        "kind": proposal.kind,
        "payload": proposal.payload.model_dump(mode="json", by_alias=True),
        "evidence": proposal.evidence.model_dump(mode="json") if proposal.evidence else None,
        "rationale": proposal.rationale,
        "status": status,
        "gate_result": {"codes": sorted(codes), "categories": sorted(categories),
                        "passed_checks": sorted(checks)},
        "regression": regression.model_dump(mode="json") if regression else None,
        "impact": impact,
        "review_flags": sorted(flags),
        "authority_snapshot_digest": ctx.authority_snapshot_digest,
        "validated_on": "exploratory_only",
        "promoted_in": None,
    }
    document["content_hash"] = proposal_content_hash(document)
    stored = load_model(WikiProposalV1, document)
    return GateOutcome(status, tuple(sorted(codes)), stored, changes if status != "GATE_REJECTED" else {})
