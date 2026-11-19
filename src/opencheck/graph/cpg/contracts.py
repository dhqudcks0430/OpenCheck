"""``CpgProjectionV1`` and sub-contracts (spec §4). Frozen, ``extra="forbid"``, fail-closed.

Every derived value (ids, ``status``, ``failure_code``, ``language``, ``frontend``, ``substrate``,
``fallback_reason``, ``parse_ratio``, ``projection_id``) is recomputed by the validators from the
represented facts; a mismatch is a validation error, which the loader reports as
``PROJECTION_SCHEMA_INVALID``. Raw source code is never carried (hashes + spans only, §8.5).
Telemetry lives in :class:`CpgBuildTelemetryV1`, outside ``projection_id`` (§4.0.1).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from opencheck.contracts.identifiers import HASH_PATTERN
from opencheck.contracts.models import FrozenStrictModel
from opencheck.contracts.serialization import (
    canonical_hash,
    canonical_json_bytes,
    sha256_bytes,
)
from opencheck.graph.cpg.paths import is_module_root, is_repo_relative
from opencheck.graph.cpg.status import (
    BuildOutcome,
    CpgIntegrityError,
    CpgTruncationCode,
    Discovery,
    FallbackReason,
    Frontend,
    LanguageBucket,
    ModuleStatus,
    StatusFacts,
    Substrate,
    cpg_adoptable,
    derive_status,
    expected_failure_code,
    expected_fallback_reason,
    expected_frontend,
    expected_substrate,
    language_bucket,
    parse_ratio_text,
)

PROJECTION_SCHEMA_VERSION = "cpg-projection-v1"
ENVELOPE_SCHEMA_VERSION = "cpg-projection-envelope-v1"

Hash = Annotated[str, StringConstraints(pattern=HASH_PATTERN)]


def _bytes_between(low: int, high: int):
    def check(value: str) -> str:
        size = len(value.encode("utf-8"))
        if not low <= size <= high:
            raise ValueError(f"text must be {low}..{high} UTF-8 bytes")
        return value
    return AfterValidator(check)


def _repo_path(value: str) -> str:
    if not is_repo_relative(value):
        raise ValueError("path must be repository-relative POSIX without '.'/'..' segments")
    return value


def _module_root(value: str) -> str:
    if not is_module_root(value):
        raise ValueError("module_root must be '.' or a repository-relative POSIX path")
    return value


RepoPath = Annotated[str, AfterValidator(_repo_path)]
ModuleRoot = Annotated[str, AfterValidator(_module_root)]
Name256 = Annotated[str, _bytes_between(1, 256)]
FullName = Annotated[str, _bytes_between(1, 4096)]
LanguageToken = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_+#-]{0,31}$")]
VersionText = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$")]
QueryId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,63}$")]
Coverage = Annotated[str, StringConstraints(pattern=r"^(0(\.[0-9]{1,4})?|1(\.0{1,4})?)$")]


# --------------------------------------------------------------------------- common types (§4.1)

class SpanV1(FrozenStrictModel):
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    start_column: int | None = Field(ge=0)
    end_column: int | None = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> SpanV1:
        if self.end_line < self.start_line:
            raise ValueError("end_line must be >= start_line")
        return self


class CpgLimitsV1(FrozenStrictModel):
    """All fields required (no defaults). Bound into ``projection_id``.

    ``min_parse_coverage`` is a decimal *string* ("0.8"): canonical artifacts forbid floats, so the
    ratio is compared exactly with :class:`fractions.Fraction`.

    ``max_memory_mb``/``max_cpg_bytes``/``max_loc``: ``None`` = no cap (NOT_MEASURED, decision lock §3). A
    positive value is always enforced, never merely recorded: ``max_loc`` (sum of the module's source LOC,
    ``build.loc``) is checked before Joern runs, ``max_cpg_bytes`` on the ``joern-parse`` output and
    ``max_memory_mb`` on the kernel peak RSS. A breach fails the module build closed (``BUILD_ERROR``/
    ``QUERY_ERROR`` → Python fallback, otherwise no candidates) and is named in the telemetry's
    ``limit_exceeded``. ``max_loc`` is also cross-checked here: a module over it can never be ``PARSED``.
    """

    parse_timeout_s: int = Field(ge=1)
    query_timeout_s: int = Field(ge=1)
    max_modules: int = Field(ge=1)
    max_files_per_module: int = Field(ge=1)
    max_symbols: int = Field(ge=1)
    max_calls: int = Field(ge=1)
    max_flows: int = Field(ge=1)
    max_hops: int = Field(ge=2)
    min_parse_coverage: Coverage
    max_memory_mb: int | None = Field(ge=1)
    max_cpg_bytes: int | None = Field(ge=1)
    max_loc: int | None = Field(ge=1)


# Owner-RESOLVED provisional limits (decision lock 2026-11-13 §3). Tightened by amendment after T10.
PROVISIONAL_LIMITS = CpgLimitsV1(
    parse_timeout_s=900, query_timeout_s=600, max_modules=64, max_files_per_module=2000, max_symbols=50000,
    max_calls=200000, max_flows=10000, max_hops=64, min_parse_coverage="0.8",
    max_memory_mb=None, max_cpg_bytes=None, max_loc=None,
)

FileCoverageStatus = Literal["PARSED", "PARSE_FAILED", "SKIPPED_UNSUPPORTED", "SKIPPED_LIMIT"]
FileFailureCode = Literal[
    "FILE_NOT_IN_CPG", "CPG_BUILD_FAILED", "CPG_BUILD_TIMEOUT",                    # PARSE_FAILED
    "UNSUPPORTED_LANGUAGE", "MODULE_DISCOVERY_FAILED", "JOERN_UNAVAILABLE",          # SKIPPED_UNSUPPORTED
    "FILE_LIMIT",                                                                    # SKIPPED_LIMIT
]
_FILE_CODES_BY_STATUS: dict[str, frozenset[str]] = {
    "PARSE_FAILED": frozenset({"FILE_NOT_IN_CPG", "CPG_BUILD_FAILED", "CPG_BUILD_TIMEOUT"}),
    "SKIPPED_UNSUPPORTED": frozenset({"UNSUPPORTED_LANGUAGE", "MODULE_DISCOVERY_FAILED", "JOERN_UNAVAILABLE"}),
    "SKIPPED_LIMIT": frozenset({"FILE_LIMIT"}),
}


class CpgFileCoverageV1(FrozenStrictModel):
    file_id: Hash
    status: FileCoverageStatus
    failure_code: FileFailureCode | None

    @model_validator(mode="after")
    def _code(self) -> CpgFileCoverageV1:
        if self.status == "PARSED":
            if self.failure_code is not None:
                raise ValueError("PARSED files carry no failure_code")
        elif self.failure_code not in _FILE_CODES_BY_STATUS[self.status]:
            raise ValueError("failure_code does not match file status")
        return self


GapKind = Literal[
    "CROSS_MODULE_FLOW",           # a hop resolved into another module (never a candidate, §7)
    "UNMAPPED_FLOW_HOP",           # a hop outside the module's file inventory (library/stub/unknown)
    "MALFORMED_FLOW_RECORD",       # line-protocol record rejected by the ④ flow parser
    "MALFORMED_STRUCTURE_RECORD",  # structure record rejected (arity/field validation)
    "UNMAPPED_STRUCTURE_RECORD",   # method/call in a file outside the module inventory (synthetic/stub)
    "UNLOCATED_RECORD",            # record without a line number: no span is forged, record skipped
    "OVERSIZE_RECORD",             # name/field over its byte cap: record skipped, never truncated
    "DYNAMIC_CALL_TARGET",         # call whose target is an expression (no static name): not a call edge
    "FOREIGN_LANGUAGE_FILES",      # files of another language under this module root (not parsed here)
    "NON_ADOPTED_CPG_RESULTS",     # CPG produced results that the fail-closed adoption rule discarded
    "FLOW_ROUTE_NOT_PROJECTED",    # per flow: Joern's intermediate route is not projected (endpoints only, §4.0)
]


class CpgGapV1(FrozenStrictModel):
    """Non-candidate fact (§5 table): recorded for visibility only, never a witness."""

    kind: GapKind
    count: int = Field(ge=1)


class CpgCoverageV1(FrozenStrictModel):
    files_total: int = Field(ge=0)
    files_parsed: int = Field(ge=0)
    files: tuple[CpgFileCoverageV1, ...]
    truncations: tuple[CpgTruncationCode, ...]
    gaps: tuple[CpgGapV1, ...]
    parse_ratio: Annotated[str, StringConstraints(pattern=r"^(0|[1-9][0-9]*)/(0|[1-9][0-9]*)$")]

    @model_validator(mode="after")
    def _consistent(self) -> CpgCoverageV1:
        if self.files_total != len(self.files):
            raise ValueError("files_total must equal the number of per-file records")
        if self.files_parsed != sum(1 for item in self.files if item.status == "PARSED"):
            raise ValueError("files_parsed must equal count(PARSED)")
        ids = [item.file_id for item in self.files]
        if ids != sorted(set(ids)):
            raise ValueError("coverage.files must be sorted by file_id without duplicates")
        if list(self.truncations) != sorted(set(self.truncations)):
            raise ValueError("truncations must be sorted and unique")
        kinds = [gap.kind for gap in self.gaps]
        if kinds != sorted(set(kinds)):
            raise ValueError("gaps must be sorted by kind and unique")
        if self.parse_ratio != parse_ratio_text(self.files_parsed, self.files_total):
            raise ValueError("parse_ratio must be 'files_parsed/files_total'")
        if any(item.status == "SKIPPED_LIMIT" for item in self.files) and "FILE_LIMIT" not in self.truncations:
            raise ValueError("SKIPPED_LIMIT files require a FILE_LIMIT truncation")
        return self


# --------------------------------------------------------------------------- module contract (§4.2)

class FileNodeV1(FrozenStrictModel):
    file_id: Hash
    path: RepoPath
    content_hash: Hash


class SymbolNodeV1(FrozenStrictModel):
    """``cpg.method`` with ``isExternal=false`` only."""

    symbol_id: Hash
    file_id: Hash
    name: Name256
    full_name: FullName | None
    span: SpanV1


class CallEdgeV1(FrozenStrictModel):
    """Structural relation only — never flow evidence (§5 table)."""

    call_id: Hash
    file_id: Hash
    span: SpanV1
    caller_symbol_id: Hash | None
    callee_symbol_id: Hash | None
    callee_name: Name256
    resolved: bool

    @model_validator(mode="after")
    def _resolved(self) -> CallEdgeV1:
        if self.resolved != (self.callee_symbol_id is not None):
            raise ValueError("resolved must equal (callee_symbol_id is not None)")
        return self


class FlowHopV1(FrozenStrictModel):
    file_id: Hash
    span: SpanV1
    symbol_id: Hash | None
    code_digest: Hash


FlowRouteProjection = Literal["ENDPOINTS_ONLY"]


class SourceSinkFlowV1(FrozenStrictModel):
    """Candidate witness from ``reachableByFlows``. ``provenance`` is fixed to OBSERVED (§8.2).

    ``route_projection == "ENDPOINTS_ONLY"``: Joern's intermediate route between source and sink is
    **not** projected — it is not reproducible across CPG builds (§4.0), so it may neither appear in the
    witness nor influence status/identity. ``hops`` is exactly ``(source, sink)``, or ``(source,)`` when both
    are the same line; it is never a claim about the observed path length. The elision is also counted
    in the module's ``coverage.gaps`` as ``FLOW_ROUTE_NOT_PROJECTED`` (one per flow).
    """

    flow_id: Hash
    query_id: QueryId
    source: FlowHopV1
    sink: FlowHopV1
    hops: tuple[FlowHopV1, ...] = Field(min_length=1, max_length=2)
    route_projection: FlowRouteProjection
    provenance: Literal["OBSERVED"]
    truncated: bool

    @model_validator(mode="after")
    def _ends(self) -> SourceSinkFlowV1:
        if self.hops[0] != self.source or self.hops[-1] != self.sink:
            raise ValueError("source/sink must equal the first/last hop")
        if len(self.hops) != (1 if self.source == self.sink else 2):
            raise ValueError("an ENDPOINTS_ONLY witness carries exactly (source, sink), or (source,) when they coincide")
        return self


class CpgBuildInputV1(FrozenStrictModel):
    """Reproducible build facts only (bound into ``projection_id``); ``status`` is recomputed."""

    joern_available: bool
    provisional_smoke: bool
    build_outcome: BuildOutcome
    frontend: Frontend | None
    frontend_version: VersionText | None
    joern_version: VersionText | None
    status: ModuleStatus
    failure_code: Literal[
        "UNSUPPORTED_LANGUAGE", "JOERN_UNAVAILABLE", "CPG_BUILD_FAILED", "CPG_BUILD_TIMEOUT", "CPG_QUERY_FAILED",
        "CPG_QUERY_TIMEOUT", "CPG_PARTIAL", "MODULE_DISCOVERY_FAILED",
    ] | None
    file_count: int = Field(ge=0)
    loc: int | None = Field(ge=0)


class ModuleProjectionV1(FrozenStrictModel):
    module_id: Hash
    module_root: ModuleRoot
    discovery: Discovery
    detected_language: LanguageToken | None
    language: LanguageBucket
    substrate: Substrate
    fallback_reason: FallbackReason | None
    build: CpgBuildInputV1
    files: tuple[FileNodeV1, ...]
    symbols: tuple[SymbolNodeV1, ...]
    calls: tuple[CallEdgeV1, ...]
    flows: tuple[SourceSinkFlowV1, ...]
    coverage: CpgCoverageV1

    def status_facts(self) -> StatusFacts:
        return StatusFacts(
            discovery=self.discovery,
            detected_language=self.detected_language,
            joern_available=self.build.joern_available,
            provisional_smoke=self.build.provisional_smoke,
            build_outcome=self.build.build_outcome,
            files_total=self.coverage.files_total,
            files_parsed=self.coverage.files_parsed,
            truncations=tuple(self.coverage.truncations),
            has_build_products=bool(self.symbols or self.calls or self.flows),
        )

    @model_validator(mode="after")
    def _integrity(self) -> ModuleProjectionV1:
        build = self.build
        try:
            status = derive_status(self.status_facts())
            if build.status != status:
                raise CpgIntegrityError("recorded status differs from the status derived from facts")
            if build.failure_code != expected_failure_code(status, build.build_outcome):
                raise CpgIntegrityError("failure_code is not bound 1:1 to status/build_outcome")
        except CpgIntegrityError as exc:
            raise ValueError(f"PROJECTION_SCHEMA_INVALID: {exc}") from exc
        smoke = build.provisional_smoke
        if self.language != language_bucket(self.detected_language, smoke):
            raise ValueError("language bucket does not match detected_language")
        attempted = build.build_outcome != "NOT_ATTEMPTED"
        if build.frontend != (expected_frontend(self.detected_language, smoke) if attempted else None):
            raise ValueError("frontend must be the supported mapping of detected_language iff a build was attempted")
        if not attempted and build.frontend_version is not None:
            raise ValueError("frontend_version must be None when no build was attempted")
        if (build.joern_version is None) == build.joern_available:
            raise ValueError("joern_version is present iff joern_available")
        if build.file_count != self.coverage.files_total:
            raise ValueError("build.file_count must equal coverage.files_total")
        if not attempted:
            want = expected_failure_code(status, "NOT_ATTEMPTED")
            if any(item.status != "SKIPPED_UNSUPPORTED" or item.failure_code != want for item in self.coverage.files):
                raise ValueError("files of a non-attempted module are SKIPPED_UNSUPPORTED with the module failure code")
        if self.fallback_reason is not None and self.language != "python":
            raise ValueError("fallback_reason is only valid for python modules")
        if self.substrate == "PYTHON_AST_FALLBACK" and self.language != "python":
            raise ValueError("PYTHON_AST_FALLBACK requires language python")
        if any(flow.truncated for flow in self.flows) and not self.coverage.truncations:
            raise ValueError("a truncated flow requires a non-empty coverage.truncations")
        elided = {gap.kind: gap.count for gap in self.coverage.gaps}.get("FLOW_ROUTE_NOT_PROJECTED", 0)
        if elided != len(self.flows):
            raise ValueError("coverage.gaps FLOW_ROUTE_NOT_PROJECTED must count every (endpoints-only) flow")
        if self.substrate != "CPG" and (self.symbols or self.calls or self.flows):
            raise ValueError("only a CPG-substrate module may carry symbols/calls/flows (no mixing)")
        return self


class CpgProjectionV1(FrozenStrictModel):
    schema_version: Literal["cpg-projection-v1"]
    projection_id: Hash
    source_inventory_hash: Hash
    query_set_hash: Hash
    limits: CpgLimitsV1
    modules: tuple[ModuleProjectionV1, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _cross_check(self) -> CpgProjectionV1:
        limits = self.limits
        ids = [module.module_id for module in self.modules]
        if ids != sorted(set(ids)):
            raise ValueError("modules must be sorted by module_id without duplicates")
        if len(self.modules) > limits.max_modules:
            raise ValueError("module count exceeds limits.max_modules")
        roots = [module.module_root for module in self.modules]
        if len(set(roots)) != len(roots):
            raise ValueError("module roots must be unique")
        for module in self.modules:
            _check_module(module, self.source_inventory_hash, limits)
        if self.projection_id != derive_projection_id(
            self.source_inventory_hash, self.query_set_hash, limits, self.modules,
        ):
            raise ValueError("projection_id does not match its inputs")
        return self


def _check_module(module: ModuleProjectionV1, sih: str, limits: CpgLimitsV1) -> None:
    if module.module_id != derive_module_id(sih, module.module_root):
        raise ValueError("module_id does not match (source_inventory_hash, module_root)")
    file_ids = [node.file_id for node in module.files]
    if file_ids != sorted(set(file_ids)):
        raise ValueError("files must be sorted by file_id without duplicates")
    for node in module.files:
        if node.file_id != derive_file_id(sih, node.path):
            raise ValueError("file_id does not match (source_inventory_hash, path)")
        if module.module_root != "." and not node.path.startswith(module.module_root + "/"):
            raise ValueError("file lies outside its module root")
    if {item.file_id for item in module.coverage.files} != set(file_ids):
        raise ValueError("coverage.files must list every module file exactly once")
    known_files = set(file_ids)
    symbol_ids = [symbol.symbol_id for symbol in module.symbols]
    if symbol_ids != sorted(set(symbol_ids)):
        raise ValueError("symbols must be sorted by symbol_id without duplicates")
    known_symbols = set(symbol_ids)
    for symbol in module.symbols:
        if symbol.file_id not in known_files:
            raise ValueError("symbol references an unknown file_id")
        if symbol.symbol_id != derive_symbol_id(module.module_id, symbol.file_id, symbol.full_name or symbol.name, symbol.span):
            raise ValueError("symbol_id does not match its identity inputs")
    call_ids = [call.call_id for call in module.calls]
    if call_ids != sorted(set(call_ids)):
        raise ValueError("calls must be sorted by call_id without duplicates")
    for call in module.calls:
        if call.file_id not in known_files:
            raise ValueError("call references an unknown file_id")
        for ref in (call.caller_symbol_id, call.callee_symbol_id):
            if ref is not None and ref not in known_symbols:
                raise ValueError("call references an unknown symbol_id")
        if call.call_id != derive_call_id(module.module_id, call):
            raise ValueError("call_id does not match its identity inputs")
    flow_ids = [flow.flow_id for flow in module.flows]
    if flow_ids != sorted(set(flow_ids)):
        raise ValueError("flows must be sorted by flow_id without duplicates")
    for flow in module.flows:
        if len(flow.hops) > limits.max_hops:
            raise ValueError("flow exceeds limits.max_hops")
        for hop in flow.hops:
            if hop.file_id not in known_files:
                raise ValueError("flow hop references an unknown file_id")
            if hop.symbol_id is not None and hop.symbol_id not in known_symbols:
                raise ValueError("flow hop references an unknown symbol_id")
        if flow.flow_id != derive_flow_id(module.module_id, flow.query_id, flow.hops):
            raise ValueError("flow_id does not match (module_id, query_id, hops)")
    if (limits.max_loc is not None and module.build.loc is not None and module.build.loc > limits.max_loc
            and module.build.build_outcome not in ("NOT_ATTEMPTED", "BUILD_ERROR")):
        raise ValueError("module exceeds limits.max_loc but was built (a configured max_loc is enforced, never ignored)")
    if len(module.symbols) > limits.max_symbols or len(module.calls) > limits.max_calls or len(module.flows) > limits.max_flows:
        raise ValueError("module exceeds a count limit without recording a truncation")
    coverage = module.coverage
    status = module.build.status
    adoptable = cpg_adoptable(
        status, truncations=tuple(coverage.truncations), files_parsed=coverage.files_parsed,
        files_total=coverage.files_total, min_parse_coverage=limits.min_parse_coverage,
    )
    want_substrate = expected_substrate(status, module.language, adoptable)
    if module.substrate != want_substrate:
        raise ValueError(f"substrate {module.substrate} is not allowed for status {status} (expected {want_substrate})")
    if module.fallback_reason != expected_fallback_reason(status, module.substrate):
        raise ValueError("fallback_reason does not match status/substrate")


# --------------------------------------------------------------------------- identity (pure)

def source_inventory_hash(sources: Mapping[str, bytes]) -> str:
    """Same definition as the existing Stage I inventory hash (``analysis_graph.python_symbols``)."""
    return canonical_hash({
        "domain": "python-analysis-source-inventory-v1",
        "sources": [
            {"path": path, "content_hash": canonical_hash({"domain": "python-source-bytes-v1", "bytes_hex": data.hex()}), "byte_size": len(data)}
            for path, data in sorted(sources.items())
        ],
    })


def content_hash(data: bytes) -> str:
    return sha256_bytes(data)


def derive_file_id(sih: str, path: str) -> str:
    return canonical_hash({"domain": "cpg-file-v1", "source_inventory_hash": sih, "path": path})


def derive_module_id(sih: str, module_root: str) -> str:
    return canonical_hash({"domain": "cpg-module-v1", "source_inventory_hash": sih, "module_root": module_root})


def _span_json(span: SpanV1) -> dict[str, Any]:
    return span.model_dump(mode="json")


def derive_symbol_id(module_id: str, file_id: str, name_key: str, span: SpanV1) -> str:
    return canonical_hash({"domain": "cpg-symbol-v1", "module_id": module_id, "file_id": file_id,
                           "name": name_key, "span": _span_json(span)})


def derive_call_id(module_id: str, call: CallEdgeV1) -> str:
    return canonical_hash({
        "domain": "cpg-call-v1", "module_id": module_id, "file_id": call.file_id, "span": _span_json(call.span),
        "caller": call.caller_symbol_id, "callee": call.callee_symbol_id, "callee_name": call.callee_name,
    })


def derive_flow_id(module_id: str, query_id: str, hops: Iterable[FlowHopV1]) -> str:
    return canonical_hash({"domain": "cpg-flow-v1", "module_id": module_id, "query_id": query_id,
                           "hops": [hop.model_dump(mode="json") for hop in hops]})


def derive_projection_id(sih: str, query_set_hash: str, limits: CpgLimitsV1,
                         modules: Iterable[ModuleProjectionV1]) -> str:
    return canonical_hash({
        "domain": "cpg-projection-v1", "source_inventory_hash": sih, "query_set_hash": query_set_hash,
        "limits": limits.model_dump(mode="json"), "modules": [m.model_dump(mode="json") for m in modules],
    })


# --------------------------------------------------------------------------- telemetry + envelope

HostLimitKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


ExceededLimit = Literal["max_memory_mb", "max_output_bytes", "max_cpg_bytes", "max_loc"]


class CpgBuildTelemetryV1(FrozenStrictModel):
    """Execution telemetry. Outside ``projection_id`` and the projection bytes; ``None`` = NOT_MEASURED.

    ``host_limits`` records what the executor actually applied (e.g. ``network_isolated`` 1/0,
    ``sandbox_refused`` 1 when Joern was present but not run because isolation was unavailable,
    ``rlimit_data_mb``/``rss_watchdog_mb``/``max_cpg_bytes``/``max_loc`` = enforced cap or ``None`` when no cap
    was applied). ``limit_exceeded`` names the cap this module breached (§8 ``LIMIT_EXCEEDED`` at module
    scope: the build fails closed as ``BUILD_ERROR``/``QUERY_ERROR``), ``None`` otherwise. ``max_loc`` is
    checked before Joern runs (no process is started); the others stop the Joern stage that breached them.
    """

    projection_id: Hash
    module_id: Hash
    wall_ms: int | None = Field(ge=0)
    peak_rss_mb: int | None = Field(ge=0)
    cpg_bytes: int | None = Field(ge=0)
    host_limits: dict[HostLimitKey, int | None]
    limit_exceeded: ExceededLimit | None


class CpgProjectionEnvelopeV1(FrozenStrictModel):
    schema_version: Literal["cpg-projection-envelope-v1"]
    projection: CpgProjectionV1
    telemetry: tuple[CpgBuildTelemetryV1, ...]

    @model_validator(mode="after")
    def _bound(self) -> CpgProjectionEnvelopeV1:
        modules = {module.module_id for module in self.projection.modules}
        ids = [item.module_id for item in self.telemetry]
        if ids != sorted(set(ids)):
            raise ValueError("telemetry must be sorted by module_id without duplicates")
        for item in self.telemetry:
            if item.projection_id != self.projection.projection_id or item.module_id not in modules:
                raise ValueError("telemetry must reference this projection and one of its modules")
        return self


def projection_bytes(projection: CpgProjectionV1) -> bytes:
    """Canonical serialization of the projection (telemetry excluded by construction)."""
    return canonical_json_bytes(projection.model_dump(mode="json"))
