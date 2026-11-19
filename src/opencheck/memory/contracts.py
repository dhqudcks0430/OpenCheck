"""Part B wire contracts (spec §5.4–§5.10).

Field *roles* are the invariant (spec §5 preamble). Every model is frozen, strict,
``extra="forbid"`` and length-bounded. Adding a value to a closed vocabulary requires a spec
amendment.

* ``TargetPartitionV1`` / ``SealedRunManifestV1`` — target identity by origin, revision and tree
  digest; append-only partition history (§5.9).
* ``HeldoutEvalManifestV1`` / ``DisclosureEventV1`` — pre-registered held-out measurement and its
  separate append-only disclosure log (§5.10).
* ``TrajectoryBundleV1`` / ``DevWikiViewV1`` — the only Consolidator input (§5.4, §5.5).
* ``ConsolidatorProposalV1`` — the **untrusted** model-authored proposal shape (S-B7).
* ``WikiProposalV1`` — the stored proposal: model fields + host metadata (§5.6).
* ``PromotionBindingV1`` — the gate result bound to the exact authority diff (§5.8).

``provenance`` on a proposal is the ① ``Provenance`` enum's agent-proposal *label value*, validated
with ``coerce_provenance`` (``PROPOSAL_GRADE`` below is this package's single ① reference); it is not a
① ``ProvenanceStampV1`` and the ``consolidator`` issuer is outside ① (D-8).
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Final, Literal, Self, TypeAlias, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from opencheck.contracts.identifiers import HASH_PATTERN
from opencheck.contracts.serialization import canonical_hash
from opencheck.graph.schema.provenance import (
    Provenance,
    ProvenanceViolation,
    coerce_provenance,
)

__all__ = [
    "CONSOLIDATOR_MODEL_ROLE",
    "HELDOUT_PARTITIONS",
    "MAX_PROPOSALS_PER_RUN",
    "PROPOSAL_GRADE",
    "PROPOSAL_PROVENANCE",
    "ConsolidatorProposalV1",
    "DevWikiViewV1",
    "DisclosureEventV1",
    "EvidenceCaseV1",
    "FactRefV1",
    "GateResultV1",
    "HeldoutEvalManifestV1",
    "HeldoutManifestRefV1",
    "LineageEntryV1",
    "LineageItemV1",
    "NewRecipeValueV1",
    "OriginV1",
    "PartitionRowV1",
    "PitfallAddPayloadV1",
    "PitfallViewItemV1",
    "PromotionBindingV1",
    "RecipeEvidenceV1",
    "RecipePatchPayloadV1",
    "RecipeViewItemV1",
    "RegistryLessonLinkPayloadV1",
    "RegistryViewItemV1",
    "RegressionResultV1",
    "ScoredCaseV1",
    "ScoringV1",
    "SealedRunManifestV1",
    "SourceRunV1",
    "TargetPartitionV1",
    "TargetRecordV1",
    "TargetRefV1",
    "TrajectoryBundleV1",
    "TrajectoryStepV1",
    "WikiProposalV1",
    "is_agent_proposed",
    "load_model",
    "model_digest",
    "proposal_content_hash",
    "proposal_file_hash",
]

# D-9: per-run proposal cap; D-5: Consolidator model role (pinned in the experiment unit).
MAX_PROPOSALS_PER_RUN: Final = 5
CONSOLIDATOR_MODEL_ROLE: Final = "gpt-5.6-sol@high"
PROPOSAL_GRADE: Final = Provenance.AGENT_PROPOSED  # D-8: the only ① grade this package names
PROPOSAL_PROVENANCE: Final = PROPOSAL_GRADE.value
HELDOUT_PARTITIONS: Final = frozenset({"heldout_frozen", "heldout_reserved"})


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, populate_by_name=True)


M = TypeVar("M", bound=BaseModel)


def load_model(model: type[M], value: Any) -> M:
    """Validate a JSON-shaped value (dict/list from ``json.loads``) through JSON mode."""
    if isinstance(value, (bytes, bytearray)):
        return model.model_validate_json(value)
    return model.model_validate_json(json.dumps(value, ensure_ascii=False))


def model_digest(model: BaseModel) -> str:
    return canonical_hash(model.model_dump(mode="json", by_alias=True))


# --- primitive types ----------------------------------------------------------------------
Hash = Annotated[str, StringConstraints(pattern=HASH_PATTERN)]
Commit = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,64}$")]
Ident = Annotated[
    str, StringConstraints(min_length=1, max_length=256, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$")
]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")]
ExpId = Annotated[str, StringConstraints(pattern=r"^EXP-[0-9]{4}$")]
ProposalId = Annotated[str, StringConstraints(pattern=r"^WP-[0-9]{4}$")]
ManifestId = Annotated[str, StringConstraints(pattern=r"^HM-[0-9]{4}$")]
ModelRole = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}@[a-z]{2,16}$")]
PitfallRef = Annotated[str, StringConstraints(pattern=r"^PITFALLS#[^\s#()]{1,64}$")]
SourceToken = Annotated[str, StringConstraints(pattern=r"^(EXP-[0-9]{4}|PITFALLS#[^\s#()]{1,64})$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=512)]
Partition: TypeAlias = Literal["dev", "heldout_frozen", "heldout_reserved"]
Label: TypeAlias = Literal["TP", "FP", "FN"]
Verdict: TypeAlias = Literal["CONFIRMED", "REFUTED", "INCONCLUSIVE", "UNOBSERVABLE"]


def _unique(values: tuple[Any, ...], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{label} must be unique")


# --- §5.9 target partition and sealed run manifest ------------------------------------------
class OriginV1(_Model):
    repo_id: Ident
    revision: Ident


class PartitionRowV1(_Model):
    partition: Partition
    effective_commit: Commit
    reason: ShortText


class TargetRecordV1(_Model):
    key: Slug
    slug: Slug
    aliases: tuple[Slug, ...] = Field(default=(), max_length=32)
    origin: OriginV1
    tree_digest: Hash
    derived_from: tuple[Slug, ...] = Field(default=(), max_length=32)
    partition: Partition
    ever_heldout: bool
    ever_dev: bool
    history: tuple[PartitionRowV1, ...] = Field(min_length=1, max_length=256)


class TargetPartitionV1(_Model):
    schema_: Literal["target-partition-v1"] = Field(alias="schema")
    targets: tuple[TargetRecordV1, ...] = Field(default=(), max_length=1024)

    @model_validator(mode="after")
    def _unique_keys(self) -> Self:
        _unique(tuple(t.key for t in self.targets), "target keys")
        return self


class LineageItemV1(_Model):
    kind: Literal["run", "label_manifest", "derived_dataset"]
    ref: Ident
    digest: Hash


class HeldoutManifestRefV1(_Model):
    manifest_id: ManifestId
    digest: Hash
    commit: Commit


class SealedRunManifestV1(_Model):
    run_id: Ident
    experiment_unit_id: ExpId
    display_slug: Slug | None = None  # display only; never decides the partition (§5.4)
    origin: OriginV1
    tree_digest: Hash
    impl_revision: Commit
    partition_file_commit: Commit
    lineage: tuple[LineageItemV1, ...] = Field(default=(), max_length=64)
    sealed_at_commit: Commit
    launch_commit: Commit | None = None
    heldout_manifest_ref: HeldoutManifestRefV1 | None = None


# --- §5.10 held-out pre-registered evaluation manifest ------------------------------------
class HeldoutTargetV1(_Model):
    key: Slug
    repo_id: Ident
    revision: Ident
    tree_digest: Hash


class DigestRefV1(_Model):
    ref: Ident
    digest: Hash


class EvaluatorRefV1(_Model):
    path: Ident
    commit: Commit
    digest: Hash


class MetricDefV1(_Model):
    name: Ident
    definition: ShortText


class MetricsV1(_Model):
    definitions: tuple[MetricDefV1, ...] = Field(min_length=1, max_length=16)
    primary: Ident

    @model_validator(mode="after")
    def _primary_defined(self) -> Self:
        if self.primary not in {m.name for m in self.definitions}:
            raise ValueError("primary metric must be defined")
        return self


class ArmV1(_Model):
    name: Ident
    impl_revision: Commit
    model_roles: tuple[ShortText, ...] = Field(min_length=1, max_length=16)


class SelectionV1(_Model):
    arms: tuple[ArmV1, ...] = Field(min_length=1, max_length=8)
    run_rule: ShortText
    thresholds: ShortText
    verdict_mapping: ShortText


class HeldoutEvalManifestV1(_Model):
    schema_: Literal["heldout-eval-manifest-v1"] = Field(alias="schema")
    manifest_id: ManifestId
    target: HeldoutTargetV1
    labels: DigestRefV1
    evaluator: EvaluatorRefV1
    metrics: MetricsV1
    selection: SelectionV1
    experiment_unit_id: ExpId
    reuse_policy: Literal["SINGLE_USE"]


class DisclosureEventV1(_Model):
    seq: int = Field(ge=1, le=1_000_000)
    event: Literal["CORPUS_ACCESSED", "LABELS_ACCESSED", "RUN_STARTED", "RESULTS_DISCLOSED"]
    actor_role: Ident
    run_id: Ident | None
    commit: Commit
    purpose: ShortText


# --- §5.4 trajectory bundle -------------------------------------------------------------
StepPhase: TypeAlias = Literal[
    "plan", "validation", "execution", "observation", "judge_assessment", "critique", "final"
]


class TrajectoryStepV1(_Model):
    attempt_no: int = Field(ge=0, le=64)
    candidate_id: Ident
    phase: StepPhase
    summary: str = Field(default="", max_length=1024)
    ref_digest: Hash | None = None
    reason_code: Ident | None = None
    final_verdict: Verdict | None = None
    boundary_code: Ident | None = None  # §6.3 no-verdict boundary: never a verdict

    @model_validator(mode="after")
    def _final_shape(self) -> Self:
        if self.phase == "final":
            if (self.final_verdict is None) == (self.boundary_code is None):
                raise ValueError("final step carries exactly one of final_verdict / boundary_code")
        elif self.final_verdict is not None or self.boundary_code is not None:
            raise ValueError("only the final step carries a verdict or boundary code")
        return self


class ScoredCaseV1(_Model):
    case_id: Ident
    candidate_id: Ident | None = None
    gt_id: Ident | None = None
    label: Label


class ScoringV1(_Model):
    status: Literal["MEASURED", "NOT_MEASURED"]
    cases: tuple[ScoredCaseV1, ...] = Field(default=(), max_length=4096)

    @model_validator(mode="after")
    def _not_measured_is_empty(self) -> Self:
        if self.status == "NOT_MEASURED" and self.cases:
            raise ValueError("NOT_MEASURED scoring carries no cases")
        return self


class TargetRefV1(_Model):
    key: Slug
    display_slug: Slug
    partition: Literal["dev"]


class LineageEntryV1(_Model):
    kind: Literal["run", "label_manifest", "derived_dataset"]
    ref: Ident
    digest: Hash
    partition: Literal["dev"]


class TrajectoryBundleV1(_Model):
    version: Literal["trajectory-bundle-v1"] = "trajectory-bundle-v1"
    run_id: Ident
    experiment_unit_id: ExpId
    run_manifest_digest: Hash
    target_ref: TargetRefV1
    lineage: tuple[LineageEntryV1, ...] = Field(default=(), max_length=64)
    steps: tuple[TrajectoryStepV1, ...] = Field(default=(), max_length=512)
    scoring: ScoringV1
    dev_view_digest: Hash
    redaction: Literal["hash_length_reason_only"] = "hash_length_reason_only"


# --- §5.5 dev-allowed Wiki view ------------------------------------------------------------
class RecipeViewItemV1(_Model):
    vuln_class: Slug
    text: str = Field(min_length=1, max_length=4096)


class PitfallViewItemV1(_Model):
    id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    section: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class RegistryViewItemV1(_Model):
    id: ExpId
    status: Ident
    changed_vars: tuple[Annotated[str, StringConstraints(max_length=256)], ...] = Field(max_length=64)
    verdict: Ident | None
    lessons: tuple[Annotated[str, StringConstraints(max_length=1024)], ...] = Field(max_length=64)


class DevWikiViewV1(_Model):
    version: Literal["dev-wiki-view-v1"] = "dev-wiki-view-v1"
    recipes: tuple[RecipeViewItemV1, ...] = Field(default=(), max_length=64)
    pitfalls: tuple[PitfallViewItemV1, ...] = Field(default=(), max_length=512)
    registry: tuple[RegistryViewItemV1, ...] = Field(default=(), max_length=1024)


# --- §5.6 proposals ------------------------------------------------------------------------
class PitfallAddPayloadV1(_Model):
    section: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    sources: tuple[SourceToken, ...] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def _shape(self) -> Self:
        lines = self.text.split("\n")
        if not 1 <= len(lines) <= 3 or any(not line.strip() for line in lines):
            raise ValueError("text is 1-3 non-empty declarative lines")
        if "<" in self.text or self.text.lstrip().startswith(("#", "-", "*")):
            raise ValueError("text must not carry markup, anchors or list/heading syntax")
        _unique(self.sources, "sources")
        return self


class NewRecipeValueV1(_Model):
    """Only the proposer-settable part of a NEW_RECIPE; every class-authority field is fixed (§5.6)."""

    cwe: Annotated[str, StringConstraints(pattern=r"^CWE-[1-9][0-9]{0,5}$")]
    source_idioms: tuple[Annotated[str, StringConstraints(max_length=256)], ...] = Field(
        min_length=1, max_length=32
    )
    sink_idioms: tuple[Annotated[str, StringConstraints(max_length=256)], ...] = Field(
        min_length=1, max_length=32
    )


RecipeOp: TypeAlias = Literal[
    "ADD_SOURCE_IDIOM", "ADD_SINK_IDIOM", "ADD_SANITIZER", "REMOVE_IDIOM", "NEW_RECIPE"
]


class RecipePatchPayloadV1(_Model):
    vuln_class: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,47}$")] = Field(alias="class")
    language: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
    op: RecipeOp
    value: Annotated[str, StringConstraints(min_length=1, max_length=256)] | NewRecipeValueV1

    @model_validator(mode="after")
    def _value_shape(self) -> Self:
        if (self.op == "NEW_RECIPE") != isinstance(self.value, NewRecipeValueV1):
            raise ValueError("NEW_RECIPE carries a recipe value; other ops carry one idiom string")
        return self


class RegistryLessonLinkPayloadV1(_Model):
    unit_id: ExpId
    lesson: PitfallRef


class FactRefV1(_Model):
    fact_id: Ident
    content_hash: Hash


class EvidenceCaseV1(_Model):
    run_id: Ident
    case_id: Ident
    label: Label
    fact_ref: FactRefV1


class RecipeEvidenceV1(_Model):
    cases: tuple[EvidenceCaseV1, ...] = Field(default=(), max_length=32)
    counterexamples: tuple[EvidenceCaseV1, ...] = Field(default=(), max_length=64)


class SourceRunV1(_Model):
    run_id: Ident
    unit_id: ExpId


ProposalKind: TypeAlias = Literal["PITFALL_ADD", "RECIPE_PATCH", "REGISTRY_LESSON_LINK"]
Payload: TypeAlias = PitfallAddPayloadV1 | RecipePatchPayloadV1 | RegistryLessonLinkPayloadV1
PAYLOAD_MODELS: Final[dict[str, type[_Model]]] = {
    "PITFALL_ADD": PitfallAddPayloadV1,
    "RECIPE_PATCH": RecipePatchPayloadV1,
    "REGISTRY_LESSON_LINK": RegistryLessonLinkPayloadV1,
}


def is_agent_proposed(value: object) -> bool:
    """D-8: the ① enum label ``agent_proposed`` (exact value match via ``coerce_provenance``)."""
    try:
        return coerce_provenance(value) is PROPOSAL_GRADE  # type: ignore[arg-type]
    except (ProvenanceViolation, TypeError):
        return False


class ConsolidatorProposalV1(_Model):
    """The untrusted, model-authored part of one proposal (S-B7). No host field is authorable."""

    kind: ProposalKind
    payload: Payload
    evidence: RecipeEvidenceV1 | None = None
    rationale: str = Field(default="", max_length=1024)  # never a gate input
    source_runs: tuple[SourceRunV1, ...] = Field(min_length=1, max_length=16)
    provenance: str = PROPOSAL_PROVENANCE

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if not is_agent_proposed(self.provenance):
            raise ValueError("provenance must be the agent_proposed label")
        if not isinstance(self.payload, PAYLOAD_MODELS[self.kind]):
            raise ValueError("payload does not match kind")  # noqa: TRY004 - pydantic needs ValueError
        if (self.kind == "RECIPE_PATCH") != (self.evidence is not None):
            raise ValueError("evidence is required for RECIPE_PATCH and forbidden otherwise")
        _unique(self.source_runs, "source_runs")
        return self


class RegressionResultV1(_Model):
    """§6.7 host-computed dev regression. ``NOT_MEASURED`` metrics are ``None``, never 0."""

    status: Literal["MEASURED", "NOT_MEASURED"]
    before: int | None = None
    after: int | None = None
    delta_candidates: int | None = None
    recovered_tp: int | None = None
    lost_tp: int | None = None
    removed_fp: int | None = None
    new_unlabelled: int | None = None
    # |after △ before|: 0 iff the candidate set is unchanged (ADVISORY invariance, §6.7, S-B7).
    changed_candidates: int | None = None
    recovered_case_ids: tuple[Ident, ...] = ()
    lost_case_ids: tuple[Ident, ...] = ()
    removed_fp_case_ids: tuple[Ident, ...] = ()

    @model_validator(mode="after")
    def _measured_shape(self) -> Self:
        metrics = (self.before, self.after, self.delta_candidates, self.recovered_tp,
                   self.lost_tp, self.removed_fp, self.new_unlabelled, self.changed_candidates)
        ids = self.recovered_case_ids + self.lost_case_ids + self.removed_fp_case_ids
        if self.status == "NOT_MEASURED":
            if any(m is not None for m in metrics) or ids:
                raise ValueError("NOT_MEASURED regression carries no metric values")
        elif any(m is None for m in metrics):
            raise ValueError("MEASURED regression carries every metric")
        return self


class GateResultV1(_Model):
    codes: tuple[Ident, ...] = ()
    categories: tuple[Ident, ...] = ()  # e.g. lint categories; never the matched token
    passed_checks: tuple[Ident, ...] = ()

    @model_validator(mode="after")
    def _canonical(self) -> Self:
        for name in ("codes", "categories", "passed_checks"):
            values = getattr(self, name)
            if values != tuple(sorted(set(values))):
                raise ValueError(f"{name} must be sorted and unique")
        return self


ProposalStatus: TypeAlias = Literal[
    "PROPOSED", "GATE_REJECTED", "HELD", "READY_FOR_REVIEW", "PROMOTED", "DECLINED", "WITHDRAWN"
]
Impact: TypeAlias = Literal["WIDENING", "NARROWING", "ADVISORY", "NONE"]


class WikiProposalV1(_Model):
    proposal_id: ProposalId
    provenance: str  # the ① agent-proposal label only (validated below, D-8)
    proposed_by: Literal["consolidator"]
    model_role: ModelRole
    source_runs: tuple[SourceRunV1, ...] = Field(min_length=1, max_length=16)
    kind: ProposalKind
    payload: Payload
    evidence: RecipeEvidenceV1 | None = None
    rationale: str = Field(default="", max_length=1024)
    status: ProposalStatus
    gate_result: GateResultV1
    regression: RegressionResultV1 | None = None
    impact: Impact
    review_flags: tuple[Ident, ...] = ()
    authority_snapshot_digest: Hash
    validated_on: Literal["exploratory_only"] = "exploratory_only"
    promoted_in: Commit | None = None
    content_hash: Hash

    @model_validator(mode="after")
    def _bound(self) -> Self:
        if not is_agent_proposed(self.provenance):
            raise ValueError("provenance must be the agent-proposal label")
        if not isinstance(self.payload, PAYLOAD_MODELS[self.kind]):
            raise ValueError("payload does not match kind")  # noqa: TRY004 - pydantic needs ValueError
        if (self.status == "PROMOTED") != (self.promoted_in is not None):
            raise ValueError("promoted_in is set exactly when PROMOTED")
        if self.review_flags != tuple(sorted(set(self.review_flags))):
            raise ValueError("review_flags must be sorted and unique")
        if self.content_hash != proposal_content_hash(self.model_dump(mode="json", by_alias=True)):
            raise ValueError("content_hash does not match the proposal content")
        return self


def proposal_content_hash(document: dict[str, Any]) -> str:
    """Canonical hash of a proposal document excluding its own ``content_hash`` field."""
    body = {key: value for key, value in document.items() if key != "content_hash"}
    return canonical_hash(body)


class PromotionBindingV1(_Model):
    version: Literal["promotion-binding-v1"] = "promotion-binding-v1"
    proposal_id: ProposalId
    proposal_content_hash: Hash
    base_authority_digest: Hash
    applied_diff_hash: Hash
    gate_result_hash: Hash
    gate_impl_revision: Commit


def proposal_file_hash(raw: bytes) -> str:
    """``PromotionBindingV1.proposal_content_hash``: canonical hash of a ``proposal.json`` document."""
    return canonical_hash(json.loads(raw.decode("utf-8")))
