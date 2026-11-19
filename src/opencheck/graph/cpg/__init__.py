"""Joern CPG → Stage I substrate (WI-10 / design ⑤).

Spec: docs/design/infra/cpg-substrate.md.

Temporary location until WI-06 moves it (mechanically) to ``opencheck.graph.cpg``. Layer rule:
this is the lowest observation layer — it may import ``opencheck.contracts`` and design ④'s
``opencheck.threat_models`` only, never ``analysis_graph``/``taint_graph``/``stage_i``/``evaluation``
(``tests/arch/test_cpg_substrate_direction.py``). The existing ``AnalysisGraphV1``/
``BenignTaintGraphV1`` contracts are untouched; this unit supplies the parallel ``CpgStageIViewV1``.
"""
from __future__ import annotations

from opencheck.graph.cpg.contracts import (
    PROVISIONAL_LIMITS,
    CallEdgeV1,
    CpgBuildInputV1,
    CpgBuildTelemetryV1,
    CpgCoverageV1,
    CpgFileCoverageV1,
    CpgGapV1,
    CpgLimitsV1,
    CpgProjectionEnvelopeV1,
    CpgProjectionV1,
    FileNodeV1,
    FlowHopV1,
    ModuleProjectionV1,
    SourceSinkFlowV1,
    SpanV1,
    SymbolNodeV1,
    projection_bytes,
)
from opencheck.graph.cpg.errors import (
    CpgSubstrateError,
    load_envelope,
    load_projection,
)
from opencheck.graph.cpg.fallback import (
    AstFallbackOutcome,
    AstFallbackRunner,
    run_ast_fallback,
)
from opencheck.graph.cpg.pipeline import (
    build_envelope,
    build_envelope_from_inventory,
)
from opencheck.graph.cpg.status import (
    ERROR_CODES,
    LANGUAGE_TO_FRONTEND,
    PROVISIONAL_FRONTENDS,
    SUPPORTED_FRONTENDS,
    VERIFIED_FRONTENDS,
    effective_supported_frontends,
)
from opencheck.graph.cpg.view import CpgStageIViewV1, build_stage_i_view

__all__ = [
    "ERROR_CODES", "LANGUAGE_TO_FRONTEND", "PROVISIONAL_FRONTENDS", "PROVISIONAL_LIMITS", "SUPPORTED_FRONTENDS",
    "VERIFIED_FRONTENDS", "AstFallbackOutcome", "AstFallbackRunner", "CallEdgeV1", "CpgBuildInputV1",
    "CpgBuildTelemetryV1", "CpgCoverageV1", "CpgFileCoverageV1", "CpgGapV1", "CpgLimitsV1",
    "CpgProjectionEnvelopeV1", "CpgProjectionV1", "CpgStageIViewV1", "CpgSubstrateError", "FileNodeV1",
    "FlowHopV1", "ModuleProjectionV1", "SourceSinkFlowV1", "SpanV1", "SymbolNodeV1", "build_envelope",
    "build_envelope_from_inventory", "build_stage_i_view", "effective_supported_frontends", "load_envelope",
    "load_projection", "projection_bytes", "run_ast_fallback",
]
