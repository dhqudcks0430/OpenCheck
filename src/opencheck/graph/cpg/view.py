"""``CpgStageIViewV1`` — read-only Stage I candidate view of a ``CpgProjectionV1`` (spec §5.3).

This is the only consumer contract of this unit. It does **not** produce, validate or feed the
existing ``AnalysisGraphV1``/``BenignTaintGraphV1`` contracts (U3 NON-GOAL; T13 checks statically that
this package never imports them). Adoption filter (fail-closed, §4.1): only flows of modules whose
substrate is CPG *and* that independently pass the adoption rule are exposed as candidate witnesses;
truncated witnesses are never exposed. Fallback modules carry only a ``PYTHON_AST`` marker — the two
paths are never merged into one flow list.
"""
from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from opencheck.contracts.models import FrozenStrictModel
from opencheck.graph.cpg.contracts import (
    CpgGapV1,
    CpgProjectionV1,
    FlowHopV1,
    FlowRouteProjection,
    Hash,
    QueryId,
    RepoPath,
    SpanV1,
)
from opencheck.graph.cpg.status import (
    CpgTruncationCode,
    FallbackReason,
    LanguageBucket,
    ModuleStatus,
    Substrate,
    cpg_adoptable,
)

VIEW_SCHEMA_VERSION = "cpg-stage-i-view-v1"
CandidatePath = Literal["CPG", "PYTHON_AST", "NONE"]


class CpgStageIHopRefV1(FrozenStrictModel):
    file_id: Hash
    path: RepoPath
    span: SpanV1
    code_digest: Hash


class CpgStageICandidateV1(FrozenStrictModel):
    """Candidate witness (scope, not evidence): OBSERVED ``reachableByFlows`` source→sink reachability.

    ``route_projection == "ENDPOINTS_ONLY"``: only the endpoints are projected; ``projected_hop_count``
    counts the projected hops (1 or 2), never Joern's observed path length (§4.0, not reproducible).
    """

    module_id: Hash
    flow_id: Hash
    query_id: QueryId
    source: CpgStageIHopRefV1
    sink: CpgStageIHopRefV1
    projected_hop_count: int = Field(ge=1, le=2)
    route_projection: FlowRouteProjection
    provenance: Literal["OBSERVED"]


class CpgStageIModuleViewV1(FrozenStrictModel):
    module_id: Hash
    module_root: str
    language: LanguageBucket
    status: ModuleStatus
    failure_code: str | None
    substrate: Substrate
    fallback_reason: FallbackReason | None
    candidate_path: CandidatePath     # PYTHON_AST = "this module's candidates come from the ast path"
    files_total: int = Field(ge=0)
    files_parsed: int = Field(ge=0)
    truncations: tuple[CpgTruncationCode, ...]
    gaps: tuple[CpgGapV1, ...]


class CpgStageIViewV1(FrozenStrictModel):
    schema_version: Literal["cpg-stage-i-view-v1"]
    projection_id: Hash
    modules: tuple[CpgStageIModuleViewV1, ...] = Field(min_length=1)
    candidates: tuple[CpgStageICandidateV1, ...]

    @model_validator(mode="after")
    def _only_cpg_candidates(self) -> CpgStageIViewV1:
        paths = {module.module_id: module.candidate_path for module in self.modules}
        for candidate in self.candidates:
            if paths.get(candidate.module_id) != "CPG":
                raise ValueError("candidates may only come from CPG-adopted modules")
        keys = [(c.module_id, c.flow_id) for c in self.candidates]
        if keys != sorted(set(keys)):
            raise ValueError("candidates must be sorted by (module_id, flow_id) without duplicates")
        return self


def _hop(hop: FlowHopV1, paths: dict[str, str]) -> CpgStageIHopRefV1:
    return CpgStageIHopRefV1(file_id=hop.file_id, path=paths[hop.file_id], span=hop.span, code_digest=hop.code_digest)


def build_stage_i_view(projection: CpgProjectionV1) -> CpgStageIViewV1:
    if type(projection) is not CpgProjectionV1:
        raise TypeError("projection must be a CpgProjectionV1")
    # Never trust an unvalidated instance (e.g. ``model_construct``): re-validate from its bytes.
    projection = CpgProjectionV1.model_validate_json(projection.model_dump_json())
    min_cov = projection.limits.min_parse_coverage
    modules: list[CpgStageIModuleViewV1] = []
    candidates: list[CpgStageICandidateV1] = []
    for module in projection.modules:
        coverage = module.coverage
        adopted = module.substrate == "CPG" and cpg_adoptable(
            module.build.status, truncations=tuple(coverage.truncations), files_parsed=coverage.files_parsed,
            files_total=coverage.files_total, min_parse_coverage=min_cov)
        path: CandidatePath = "CPG" if adopted else ("PYTHON_AST" if module.substrate == "PYTHON_AST_FALLBACK" else "NONE")
        modules.append(CpgStageIModuleViewV1(
            module_id=module.module_id, module_root=module.module_root, language=module.language,
            status=module.build.status, failure_code=module.build.failure_code, substrate=module.substrate,
            fallback_reason=module.fallback_reason, candidate_path=path, files_total=coverage.files_total,
            files_parsed=coverage.files_parsed, truncations=coverage.truncations, gaps=coverage.gaps))
        if not adopted:
            continue
        paths = {node.file_id: node.path for node in module.files}
        for flow in module.flows:
            if flow.truncated or flow.provenance != "OBSERVED":
                continue
            candidates.append(CpgStageICandidateV1(
                module_id=module.module_id, flow_id=flow.flow_id, query_id=flow.query_id,
                source=_hop(flow.source, paths), sink=_hop(flow.sink, paths),
                projected_hop_count=len(flow.hops), route_projection=flow.route_projection, provenance="OBSERVED"))
    candidates.sort(key=lambda c: (c.module_id, c.flow_id))
    return CpgStageIViewV1(schema_version=VIEW_SCHEMA_VERSION, projection_id=projection.projection_id,
                           modules=tuple(modules), candidates=tuple(candidates))
