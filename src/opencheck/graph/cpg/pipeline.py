"""End-to-end substrate run: inventory → modules → Joern per module → projection + telemetry (§5, §7).

Modules are built independently; no flow crosses modules (§7). Joern runs only when the executor
guarantees network isolation (fail-closed, §7/§8); otherwise every module is ``UNAVAILABLE``. The
``provisional_smoke`` flag is scoped to Java modules only (§4.3): other modules of a mixed monorepo are
planned exactly as without the flag. Configured resource caps are enforced, never only recorded:
``max_loc`` before Joern runs, ``max_cpg_bytes``/``max_memory_mb``/output inside :func:`build_module`;
each applied value is reported in ``telemetry.host_limits`` (``None`` = not applied). The result is a
``CpgProjectionEnvelopeV1`` whose ``projection`` is byte-deterministic for the same inputs and whose
``telemetry`` is execution-only (T7, T10).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from opencheck.graph.cpg.contracts import (
    ENVELOPE_SCHEMA_VERSION,
    PROVISIONAL_LIMITS,
    CpgBuildTelemetryV1,
    CpgLimitsV1,
    CpgProjectionEnvelopeV1,
    source_inventory_hash,
)
from opencheck.graph.cpg.discovery import (
    ModulePlan,
    collect_inventory,
    plan_modules,
)
from opencheck.graph.cpg.errors import CpgSubstrateError
from opencheck.graph.cpg.paths import PathEscapeError
from opencheck.graph.cpg.projection import (
    ModuleBuildRecord,
    assemble_projection,
    module_loc,
)
from opencheck.graph.cpg.queries import query_set_hash
from opencheck.graph.cpg.runner import BuildRun, CpgExecutor, build_module
from opencheck.graph.cpg.status import expected_frontend
from opencheck.threat_models import ResolvedPolicyV1


@dataclass(frozen=True)
class _Timing:
    wall_ms: int | None
    peak_rss_mb: int | None
    cpg_bytes: int | None
    limit_exceeded: str | None = None


def _module_relative(path: str, root: str) -> str:
    return path if root == "." else path[len(root) + 1:]


def build_envelope_from_inventory(
    inventory: Mapping[str, bytes], *, policies: Mapping[str, ResolvedPolicyV1], executor: CpgExecutor | None,
    limits: CpgLimitsV1 = PROVISIONAL_LIMITS, provisional_smoke: bool = False, workdir_base: Path | None = None,
) -> CpgProjectionEnvelopeV1:
    inventory = dict(sorted(inventory.items()))
    try:
        plans = plan_modules(tuple(inventory))
    except PathEscapeError as exc:
        raise CpgSubstrateError("PATH_ESCAPE", str(exc)) from exc
    if len(plans) > limits.max_modules:
        raise CpgSubstrateError("LIMIT_EXCEEDED", "module count exceeds limits.max_modules")
    # Fail-closed sandbox gate: an executor that cannot guarantee network isolation is "Joern unavailable".
    isolated = executor is not None and getattr(executor, "network_isolated", False) is True
    joern_version = executor.joern_version if executor is not None and isolated else None
    available = joern_version is not None
    records: list[ModuleBuildRecord] = []
    timings: dict[str, _Timing] = {}
    for plan in plans:
        smoke = provisional_smoke and plan.detected_language == "java"  # PROVISIONAL frontend scope only
        frontend = expected_frontend(plan.detected_language, smoke) if plan.discovered else None
        if frontend is None or not available:
            records.append(ModuleBuildRecord(plan=plan, joern_available=available, joern_version=joern_version,
                                             provisional_smoke=smoke, build_outcome="NOT_ATTEMPTED"))
            timings[plan.module_root] = _Timing(None, None, None)
            continue
        assert executor is not None and plan.detected_language is not None
        policy = policies.get(plan.detected_language)
        if policy is None:
            raise ValueError(f"no resolved ④ policy supplied for language {plan.detected_language!r}")
        built = plan.files[: limits.max_files_per_module]
        if limits.max_loc is not None and module_loc(plan, inventory) > limits.max_loc:
            # LIMIT_EXCEEDED before Joern runs: the build fails closed, nothing is parsed or adopted.
            records.append(ModuleBuildRecord(
                plan=plan, joern_available=True, joern_version=joern_version, provisional_smoke=smoke,
                build_outcome="BUILD_ERROR", frontend_version=executor.frontend_version(frontend),
                built_files=tuple(built), stage="limit"))
            timings[plan.module_root] = _Timing(None, None, None, "max_loc")
            continue
        run: BuildRun = build_module(
            executor, frontend=frontend, files={_module_relative(p, plan.module_root): inventory[p] for p in built},
            policy=policy, parse_timeout_s=limits.parse_timeout_s, query_timeout_s=limits.query_timeout_s,
            max_memory_mb=limits.max_memory_mb, max_cpg_bytes=limits.max_cpg_bytes, workdir_base=workdir_base)
        records.append(ModuleBuildRecord(
            plan=plan, joern_available=True, joern_version=joern_version, provisional_smoke=smoke,
            build_outcome=run.build_outcome, frontend_version=run.frontend_version, built_files=tuple(built),  # type: ignore[arg-type]
            joern_input_root=run.joern_input_root, structure_stdout=run.structure_stdout, flow_stdout=run.flow_stdout,
            flow_compiled=run.flow_compiled, stage=run.stage))
        timings[plan.module_root] = _Timing(run.wall_ms, run.peak_rss_mb, run.cpg_bytes, run.limit_exceeded)
    sih = source_inventory_hash(inventory)
    projection = assemble_projection(records, sih=sih, query_set_hash=query_set_hash(policies), inventory=inventory,
                                     limits=limits)
    # Applied caps as reported by the executor (``None`` = not applied), never the configured value alone.
    host = dict(executor.host_limits(limits.max_memory_mb)) if executor is not None else {}
    host.update({"parse_timeout_s": limits.parse_timeout_s, "query_timeout_s": limits.query_timeout_s,
                 "max_loc": limits.max_loc, "max_cpg_bytes": limits.max_cpg_bytes})
    telemetry = tuple(sorted(
        (CpgBuildTelemetryV1(projection_id=projection.projection_id, module_id=m.module_id,
                             wall_ms=timings[m.module_root].wall_ms, peak_rss_mb=timings[m.module_root].peak_rss_mb,
                             cpg_bytes=timings[m.module_root].cpg_bytes, host_limits=dict(sorted(host.items())),
                             limit_exceeded=timings[m.module_root].limit_exceeded)  # type: ignore[arg-type]
         for m in projection.modules),
        key=lambda item: item.module_id))
    return CpgProjectionEnvelopeV1(schema_version=ENVELOPE_SCHEMA_VERSION, projection=projection, telemetry=telemetry)


def build_envelope(repo_root: Path, **kwargs) -> CpgProjectionEnvelopeV1:
    """Read the inventory (``PATH_ESCAPE`` on links/escapes) and build the envelope."""
    try:
        inventory = collect_inventory(repo_root)
    except PathEscapeError as exc:
        raise CpgSubstrateError("PATH_ESCAPE", str(exc)) from exc
    return build_envelope_from_inventory(inventory, **kwargs)


__all__ = ["ModulePlan", "build_envelope", "build_envelope_from_inventory"]
