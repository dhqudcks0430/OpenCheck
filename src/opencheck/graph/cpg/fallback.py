"""Python-ast fallback dispatch (spec §6).

The projection already decides *which* modules fall back (``substrate=PYTHON_AST_FALLBACK`` +
``fallback_reason``, Python modules only, recomputed by the validators). This module only hands
those modules' bytes to an injected runner — normally the existing, unchanged
``analysis_graph``/``taint_graph`` analyzers wired by the caller. The CPG layer is the lowest
observation layer and therefore never imports those packages itself (layer direction, §11).

Outputs are kept per module and are never merged with CPG flows (no mixing). A runner failure is
recorded (not hidden) and never turns into CPG candidates. A CPG result with zero flows is not a
fallback trigger (§6).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from opencheck.graph.cpg.contracts import CpgProjectionV1

AstFallbackRunner = Callable[[str, Mapping[str, bytes]], object]


@dataclass(frozen=True)
class AstFallbackOutcome:
    module_id: str
    module_root: str
    fallback_reason: str
    output: object | None
    error: str | None        # exception class name when the runner failed (visible, never silent)


def fallback_module_sources(projection: CpgProjectionV1, inventory: Mapping[str, bytes]) -> dict[str, dict[str, bytes]]:
    """``module_id`` → repo-relative path → bytes, for fallback modules only."""
    out: dict[str, dict[str, bytes]] = {}
    for module in projection.modules:
        if module.substrate == "PYTHON_AST_FALLBACK":
            out[module.module_id] = {node.path: inventory[node.path] for node in sorted(module.files, key=lambda n: n.path)}
    return out


def run_ast_fallback(projection: CpgProjectionV1, inventory: Mapping[str, bytes],
                     runner: AstFallbackRunner) -> tuple[AstFallbackOutcome, ...]:
    sources = fallback_module_sources(projection, inventory)
    outcomes: list[AstFallbackOutcome] = []
    for module in projection.modules:
        if module.module_id not in sources:
            continue
        assert module.fallback_reason is not None and module.language == "python"
        try:
            outcomes.append(AstFallbackOutcome(module.module_id, module.module_root, module.fallback_reason,
                                               runner(module.module_root, sources[module.module_id]), None))
        except Exception as exc:  # noqa: BLE001 - recorded as a visible fallback failure
            outcomes.append(AstFallbackOutcome(module.module_id, module.module_root, module.fallback_reason,
                                               None, type(exc).__name__))
    return tuple(outcomes)
