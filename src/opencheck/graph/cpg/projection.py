"""Pure CPG → ``CpgProjectionV1`` normalization (spec §5): relativize paths, hash, sort, limit.

Same inventory + same raw Joern output + same queries/limits → byte-identical projection (T7).
Nothing here runs a process or reads a file; :mod:`runner` supplies :class:`ModuleBuildRecord`.
Limits are never applied silently: overflow records a ``CpgTruncationCode``, which makes the module
non-adoptable (fail-closed), and the discarded results are counted in ``NON_ADOPTED_CPG_RESULTS``.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import ValidationError

from opencheck.contracts.serialization import sha256_bytes
from opencheck.graph.cpg.contracts import (
    PROJECTION_SCHEMA_VERSION,
    CallEdgeV1,
    CpgBuildInputV1,
    CpgCoverageV1,
    CpgFileCoverageV1,
    CpgGapV1,
    CpgLimitsV1,
    CpgProjectionV1,
    FileNodeV1,
    FlowHopV1,
    ModuleProjectionV1,
    SourceSinkFlowV1,
    SpanV1,
    SymbolNodeV1,
    content_hash,
    derive_call_id,
    derive_file_id,
    derive_flow_id,
    derive_module_id,
    derive_projection_id,
    derive_symbol_id,
)
from opencheck.graph.cpg.discovery import ModulePlan
from opencheck.graph.cpg.errors import CpgSubstrateError
from opencheck.graph.cpg.paths import is_repo_relative, join_root
from opencheck.graph.cpg.queries import (
    RawCall,
    RawMethod,
    parse_structure_output,
)
from opencheck.graph.cpg.status import (
    BuildOutcome,
    StatusFacts,
    cpg_adoptable,
    derive_status,
    expected_failure_code,
    expected_fallback_reason,
    expected_frontend,
    expected_substrate,
    language_bucket,
    parse_ratio_text,
)
from opencheck.threat_models import CompiledQueryV1


@dataclass(frozen=True)
class ModuleBuildRecord:
    """Reproducible result of one module build attempt (no timing; telemetry is separate)."""

    plan: ModulePlan
    joern_available: bool
    joern_version: str | None
    provisional_smoke: bool
    build_outcome: BuildOutcome
    frontend_version: str | None = None
    built_files: tuple[str, ...] = ()        # repo paths handed to joern-parse (within the file limit)
    joern_input_root: str | None = None      # absolute directory joern-parse read (stripped from names)
    structure_stdout: str | None = None
    flow_stdout: str | None = None
    flow_compiled: CompiledQueryV1 | None = None
    stage: str = field(default="")           # "limit" | "parse" | "structure" | "flow": where a failure happened


def source_loc(data: bytes) -> int:
    """Lines of one source file (``build.loc`` sums it over the module; ``limits.max_loc`` caps that sum)."""
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def module_loc(plan: ModulePlan, inventory: Mapping[str, bytes]) -> int:
    return sum(source_loc(inventory[path]) for path in plan.files)


def _module_relative(name: str, input_root: str | None) -> str | None:
    if input_root and name.startswith(input_root.rstrip("/") + "/"):
        name = name[len(input_root.rstrip("/")) + 1:]
    while name.startswith("./"):
        name = name[2:]
    return name if is_repo_relative(name) else None


def _span(line: int | None, line_end: int | None, column: int | None, column_end: int | None) -> SpanV1 | None:
    if line is None or line < 1:
        return None
    end = line_end if line_end is not None and line_end >= line else line
    return SpanV1(start_line=line, end_line=end,
                  start_column=column if column is not None and column >= 0 else None,
                  end_column=column_end if column_end is not None and column_end >= 0 else None)


def _fits(text: str, low: int, high: int) -> bool:
    return low <= len(text.encode("utf-8")) <= high


class _Gaps:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def add(self, kind: str, count: int = 1) -> None:
        if count > 0:
            self.counts[kind] = self.counts.get(kind, 0) + count

    def freeze(self) -> tuple[CpgGapV1, ...]:
        return tuple(CpgGapV1(kind=kind, count=n) for kind, n in sorted(self.counts.items()))  # type: ignore[arg-type]


def assemble_module(record: ModuleBuildRecord, *, sih: str, inventory: Mapping[str, bytes], limits: CpgLimitsV1,
                    all_paths: frozenset[str]) -> ModuleProjectionV1:
    plan = record.plan
    module_id = derive_module_id(sih, plan.module_root)
    file_ids = {path: derive_file_id(sih, path) for path in plan.files}
    files = tuple(sorted((FileNodeV1(file_id=file_ids[p], path=p, content_hash=content_hash(inventory[p])) for p in plan.files),
                         key=lambda node: node.file_id))
    gaps = _Gaps()
    gaps.add("FOREIGN_LANGUAGE_FILES", plan.foreign_files)
    truncations: set[str] = set()
    outcome = record.build_outcome
    per_file: dict[str, tuple[str, str | None]] = {}
    symbols: dict[str, SymbolNodeV1] = {}
    calls: dict[str, CallEdgeV1] = {}
    flows: dict[str, SourceSinkFlowV1] = {}

    if outcome == "NOT_ATTEMPTED":
        if plan.discovered and record.joern_available and expected_frontend(plan.detected_language, record.provisional_smoke):
            raise CpgSubstrateError("PROJECTION_SCHEMA_INVALID", "supported module with Joern available was not built")
        facts_status = derive_status(StatusFacts(
            discovery="IDENTIFIED" if plan.discovered else "FAILED", detected_language=plan.detected_language,
            joern_available=record.joern_available, provisional_smoke=record.provisional_smoke,
            build_outcome="NOT_ATTEMPTED", files_total=len(plan.files), files_parsed=0, truncations=(),
            has_build_products=False))
        code = expected_failure_code(facts_status, "NOT_ATTEMPTED")
        per_file = {path: ("SKIPPED_UNSUPPORTED", code) for path in plan.files}
    else:
        built = set(record.built_files)
        for path in plan.files:
            if path not in built:
                per_file[path] = ("SKIPPED_LIMIT", "FILE_LIMIT")
                truncations.add("FILE_LIMIT")
        structure = parse_structure_output(record.structure_stdout or "") if record.structure_stdout is not None else None
        structure_ok = structure is not None and structure.complete and record.stage != "structure"
        if outcome == "PARSE_TIMEOUT":
            truncations.add("PARSE_TIMEOUT")
        if outcome == "QUERY_TIMEOUT":
            truncations.add("QUERY_TIMEOUT")
        if not structure_ok:
            code = "CPG_BUILD_TIMEOUT" if outcome in ("PARSE_TIMEOUT", "QUERY_TIMEOUT") else "CPG_BUILD_FAILED"
            for path in built:
                per_file[path] = ("PARSE_FAILED", code)
        else:
            assert structure is not None
            gaps.add("MALFORMED_STRUCTURE_RECORD", structure.malformed)
            parsed: set[str] = set()
            for name in structure.files:
                rel = _module_relative(name, record.joern_input_root)
                if rel is None:
                    continue
                repo = join_root(plan.module_root, rel)
                if repo in built:
                    parsed.add(repo)
            for path in built:
                per_file[path] = ("PARSED", None) if path in parsed else ("PARSE_FAILED", "FILE_NOT_IN_CPG")
            index_to_symbol = _symbols(structure.methods, record, plan.module_root, built, module_id, file_ids, symbols, gaps)
            _calls(structure.calls, record, plan.module_root, built, module_id, file_ids, index_to_symbol, calls, gaps)
            if outcome == "PARSED" and record.flow_compiled is not None and record.flow_stdout is not None:
                _flows(record, plan.module_root, built, all_paths, module_id, file_ids, flows, gaps, inventory)
        if len(symbols) > limits.max_symbols:
            truncations.add("SYMBOL_LIMIT")
        if len(calls) > limits.max_calls:
            truncations.add("CALL_LIMIT")
        if len(flows) > limits.max_flows:
            truncations.add("FLOW_LIMIT")

    coverage_files = tuple(sorted(
        (CpgFileCoverageV1(file_id=file_ids[p], status=s, failure_code=c) for p, (s, c) in per_file.items()),  # type: ignore[arg-type]
        key=lambda item: item.file_id))
    files_parsed = sum(1 for item in coverage_files if item.status == "PARSED")
    trunc = tuple(sorted(truncations))
    facts = StatusFacts(
        discovery="IDENTIFIED" if plan.discovered else "FAILED", detected_language=plan.detected_language,
        joern_available=record.joern_available, provisional_smoke=record.provisional_smoke, build_outcome=outcome,
        files_total=len(plan.files), files_parsed=files_parsed, truncations=trunc,
        has_build_products=bool(symbols or calls or flows))
    status = derive_status(facts)
    language = language_bucket(plan.detected_language, record.provisional_smoke)
    adoptable = cpg_adoptable(status, truncations=trunc, files_parsed=files_parsed, files_total=len(plan.files),
                              min_parse_coverage=limits.min_parse_coverage)
    substrate = expected_substrate(status, language, adoptable)
    if substrate != "CPG":
        gaps.add("NON_ADOPTED_CPG_RESULTS", len(symbols) + len(calls) + len(flows))
        symbols, calls, flows = {}, {}, {}
    gaps.add("FLOW_ROUTE_NOT_PROJECTED", len(flows))  # every projected witness is endpoints-only
    attempted = outcome != "NOT_ATTEMPTED"
    build = CpgBuildInputV1(
        joern_available=record.joern_available, provisional_smoke=record.provisional_smoke, build_outcome=outcome,
        frontend=expected_frontend(plan.detected_language, record.provisional_smoke) if attempted else None,  # type: ignore[arg-type]
        frontend_version=record.frontend_version if attempted else None,
        joern_version=record.joern_version if record.joern_available else None,
        status=status, failure_code=expected_failure_code(status, outcome),  # type: ignore[arg-type]
        file_count=len(plan.files), loc=module_loc(plan, inventory),
    )
    return ModuleProjectionV1(
        module_id=module_id, module_root=plan.module_root, discovery="IDENTIFIED" if plan.discovered else "FAILED",
        detected_language=plan.detected_language, language=language, substrate=substrate,
        fallback_reason=expected_fallback_reason(status, substrate),  # type: ignore[arg-type]
        build=build, files=files,
        symbols=tuple(symbols[k] for k in sorted(symbols)), calls=tuple(calls[k] for k in sorted(calls)),
        flows=tuple(flows[k] for k in sorted(flows)),
        coverage=CpgCoverageV1(files_total=len(plan.files), files_parsed=files_parsed, files=coverage_files,
                               truncations=trunc, gaps=gaps.freeze(), parse_ratio=parse_ratio_text(files_parsed, len(plan.files))),  # type: ignore[arg-type]
    )


def _map_file(name: str, record: ModuleBuildRecord, root: str, built: set[str]) -> str | None:
    rel = _module_relative(name, record.joern_input_root)
    if rel is None:
        return None
    repo = join_root(root, rel)
    return repo if repo in built else None


def _symbols(methods: tuple[RawMethod, ...], record: ModuleBuildRecord, root: str, built: set[str], module_id: str,
             file_ids: dict[str, str], out: dict[str, SymbolNodeV1], gaps: _Gaps) -> dict[int, str]:
    index_to_symbol: dict[int, str] = {}
    for method in methods:
        path = _map_file(method.file, record, root, built)
        if path is None:
            gaps.add("UNMAPPED_STRUCTURE_RECORD")
            continue
        span = _span(method.line, method.line_end, method.column, method.column_end)
        if span is None:
            gaps.add("UNLOCATED_RECORD")
            continue
        full_name = method.full_name or None
        if not _fits(method.name, 1, 256) or (full_name is not None and not _fits(full_name, 1, 4096)):
            gaps.add("OVERSIZE_RECORD")
            continue
        file_id = file_ids[path]
        symbol_id = derive_symbol_id(module_id, file_id, full_name or method.name, span)
        out.setdefault(symbol_id, SymbolNodeV1(symbol_id=symbol_id, file_id=file_id, name=method.name,
                                               full_name=full_name, span=span))
        index_to_symbol[method.index] = symbol_id
    return index_to_symbol


def _calls(raw: tuple[RawCall, ...], record: ModuleBuildRecord, root: str, built: set[str], module_id: str,
           file_ids: dict[str, str], index_to_symbol: dict[int, str], out: dict[str, CallEdgeV1], gaps: _Gaps) -> None:
    for item in raw:
        path = _map_file(item.file, record, root, built)
        if path is None:
            gaps.add("UNMAPPED_STRUCTURE_RECORD")
            continue
        span = _span(item.line, None, item.column, None)
        if span is None:
            gaps.add("UNLOCATED_RECORD")
            continue
        if not item.name:
            gaps.add("DYNAMIC_CALL_TARGET")
            continue
        if not _fits(item.name, 1, 256):
            gaps.add("OVERSIZE_RECORD")
            continue
        caller = index_to_symbol.get(item.caller_index) if item.caller_index is not None else None
        callee = index_to_symbol.get(item.callee_index) if item.callee_index is not None else None
        draft = CallEdgeV1(call_id="sha256:" + "0" * 64, file_id=file_ids[path], span=span, caller_symbol_id=caller,
                           callee_symbol_id=callee, callee_name=item.name, resolved=callee is not None)
        call_id = derive_call_id(module_id, draft)
        out.setdefault(call_id, draft.model_copy(update={"call_id": call_id}))


_FLOW_INDEX = re.compile(r"0|[1-9][0-9]{0,8}")


def _line_digest(data: bytes, line: int) -> str | None:
    lines = data.split(b"\n")
    return sha256_bytes(lines[line - 1].rstrip(b"\r")) if 1 <= line <= len(lines) else None


def _endpoint(hop, record: ModuleBuildRecord, root: str, built: set[str], all_paths: frozenset[str],
              inventory: Mapping[str, bytes]) -> tuple[tuple[str, int] | None, str | None]:
    rel = _module_relative(hop.file, record.joern_input_root)
    repo = join_root(root, rel) if rel is not None else None
    if repo is None or repo not in built:
        return None, "CROSS_MODULE_FLOW" if repo is not None and repo in all_paths else "UNMAPPED_FLOW_HOP"
    if hop.line is None or hop.line < 1 or _line_digest(inventory[repo], hop.line) is None:
        return None, "UNLOCATED_RECORD"
    return (repo, hop.line), None


_FLOWHOP_ARITY = 7                                   # FLOWHOP|class|flow_idx|hop_idx|file|line|code (④ §6.1.1)
_HOP_LINE = re.compile(r"-1|0|[1-9][0-9]{0,8}")


@dataclass(frozen=True)
class _EndpointRecord:
    file: str
    line: int | None


@dataclass(frozen=True)
class _EndpointFlow:
    query_id: str
    source: _EndpointRecord
    sink: _EndpointRecord


def _endpoint_record(fields: list[str]) -> _EndpointRecord | None:
    """One endpoint ``FLOWHOP`` record, validated as the ④ parser would; ``None`` = malformed."""
    if len(fields) != _FLOWHOP_ARITY or not _HOP_LINE.fullmatch(fields[5]):
        return None
    number = int(fields[5])
    return _EndpointRecord(file=fields[4], line=None if number == -1 else number)


def endpoint_flows(stdout: str, compiled: CompiledQueryV1) -> tuple[tuple[_EndpointFlow, ...], int]:
    """Endpoints-only reading of ④ ``emit="flow"`` output (spec §4.0): ``(flows, malformed_count)``.

    The ④ parser drops a whole flow when *any* of its records is malformed, so a malformed intermediate
    hop changed whether a flow was adopted (``[2,4]`` → 1 flow, ``[2,bogus,4]`` → 0 flows, different
    ``projection_id``). Here only the endpoints decide: records are grouped by their script-generated
    ``(class, flow_idx)`` key and placed by the script-generated ``hop_idx`` (fields 1-3 come from the
    query script, never from the target: ``ocClean`` strips ``|`` and newlines from file/code), so the
    endpoints are hop ``0`` (source) and the largest hop index (sink) whatever the intermediate records
    look like. Intermediate records are not validated, not counted and never reach the projection.

    A flow is excluded — honestly, one ``MALFORMED_FLOW_RECORD`` each — only when an endpoint is itself
    not determinable: hop 0 missing, an endpoint index with several records, an endpoint record that fails
    the ④ arity/line validation, or an attributable record whose ``hop_idx`` is absent or unreadable (it
    might be the sink). Conversely a record whose ``hop_idx`` is readable and strictly between the
    endpoints cannot change them, whatever its payload: it has no effect at all. A ``FLOWHOP`` line that names no compiled class/flow cannot belong to any flow's endpoints and
    is counted once as well. Pure; order-insensitive by construction (``flow_idx`` is grouping only).
    """
    if compiled.emit != "flow":
        raise ValueError("flows may only be read from emit='flow' output (§6.1.1)")
    classes = set(compiled.classes)
    groups: dict[tuple[str, str], dict[int, list[list[str]]]] = {}
    unplaceable: set[tuple[str, str]] = set()
    malformed = 0
    for line in stdout.split("\n"):
        if not line.startswith("FLOWHOP|"):
            continue
        fields = line.split("|")
        if len(fields) < 3 or fields[1] not in classes or not _FLOW_INDEX.fullmatch(fields[2]):
            malformed += 1                                  # unattributable: belongs to no flow
            continue
        key = (fields[1], fields[2])
        hops = groups.setdefault(key, {})
        if len(fields) < 4 or not _FLOW_INDEX.fullmatch(fields[3]):
            unplaceable.add(key)                            # absent/unreadable hop_idx: it might be the sink
            continue
        hops.setdefault(int(fields[3]), []).append(fields)
    flows: list[_EndpointFlow] = []
    for key, hops in groups.items():
        if key in unplaceable or 0 not in hops:
            malformed += 1
            continue
        last = max(hops)
        source = _endpoint_record(hops[0][0]) if len(hops[0]) == 1 else None
        sink = _endpoint_record(hops[last][0]) if len(hops[last]) == 1 else None
        if source is None or sink is None:
            malformed += 1
            continue
        flows.append(_EndpointFlow(query_id=key[0], source=source, sink=sink))
    return tuple(flows), malformed


def _flows(record: ModuleBuildRecord, root: str, built: set[str], all_paths: frozenset[str], module_id: str,
           file_ids: dict[str, str], out: dict[str, SourceSinkFlowV1], gaps: _Gaps,
           inventory: Mapping[str, bytes]) -> None:
    """Endpoint-only witnesses (spec §4.0; §4.2/§5.3 amendment proposed in the WI-10 work item).

    Six PyGoat pysrc2cpg builds returned identical (query, source line, sink line) endpoint sets but 10-12
    distinct intermediate routes, so the intermediate route is not a reproducible fact. It is therefore
    neither projected nor used for anything that reaches the projection: admission (record validation,
    mapping/location checks — :func:`endpoint_flows`), ``HOP_LIMIT``, status, gaps and
    ``flow_id``/``projection_id`` depend on the endpoints alone. Every witness says so
    (``route_projection="ENDPOINTS_ONLY"``) and the module counts the elision as a
    ``FLOW_ROUTE_NOT_PROJECTED`` gap, so the witness never poses as the complete observed path.
    """
    assert record.flow_compiled is not None and record.flow_stdout is not None
    parsed, malformed = endpoint_flows(record.flow_stdout, record.flow_compiled)
    gaps.add("MALFORMED_FLOW_RECORD", malformed)
    for flow in parsed:
        source, problem = _endpoint(flow.source, record, root, built, all_paths, inventory)
        sink = None
        if problem is None:
            sink, problem = _endpoint(flow.sink, record, root, built, all_paths, inventory)
        if problem is not None:
            gaps.add(problem)
            continue
        assert source is not None and sink is not None
        ends = [source] if source == sink else [source, sink]
        hops = [FlowHopV1(file_id=file_ids[repo], span=SpanV1(start_line=line, end_line=line, start_column=None, end_column=None),
                          symbol_id=None, code_digest=_line_digest(inventory[repo], line))  # type: ignore[arg-type]
                for repo, line in ends]
        flow_id = derive_flow_id(module_id, flow.query_id, hops)
        out.setdefault(flow_id, SourceSinkFlowV1(
            flow_id=flow_id, query_id=flow.query_id, source=hops[0], sink=hops[-1], hops=tuple(hops),
            route_projection="ENDPOINTS_ONLY", provenance="OBSERVED", truncated=False))


def assemble_projection(records: list[ModuleBuildRecord] | tuple[ModuleBuildRecord, ...], *, sih: str,
                        query_set_hash: str, inventory: Mapping[str, bytes], limits: CpgLimitsV1) -> CpgProjectionV1:
    """Assemble and validate (fail-closed: any violation is ``PROJECTION_SCHEMA_INVALID``)."""
    if len(records) > limits.max_modules:
        raise CpgSubstrateError("LIMIT_EXCEEDED", "module count exceeds limits.max_modules")
    all_paths = frozenset(inventory)
    try:
        modules = tuple(sorted(
            (assemble_module(r, sih=sih, inventory=inventory, limits=limits, all_paths=all_paths) for r in records),
            key=lambda module: module.module_id))
        return CpgProjectionV1(
            schema_version=PROJECTION_SCHEMA_VERSION, projection_id=derive_projection_id(sih, query_set_hash, limits, modules),
            source_inventory_hash=sih, query_set_hash=query_set_hash, limits=limits, modules=modules)
    except ValidationError as exc:
        raise CpgSubstrateError("PROJECTION_SCHEMA_INVALID", f"{exc.error_count()} error(s)") from exc
