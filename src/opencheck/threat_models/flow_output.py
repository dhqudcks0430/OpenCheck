"""Line-protocol parser for ``emit="flow"`` output (spec §6.1.1, version ``opencheck.cpgql-emit.flow.v2``).

Pure string parsing; it runs nothing. Records:

* ``SRCN|<k>|<n>`` — arity 3.
* ``FLOWHOP|<class>|<flow_idx>|<hop_idx>|<file>|<line>|<code>`` — arity 7 (hop 0 = source, last = sink).

Any ``SRCN|``/``FLOWHOP|`` record whose field count differs from its fixed arity, whose
host-controlled fields do not validate, or whose class was not compiled is rejected as
``FLOW_RECORD_MALFORMED``; the flow it names (when attributable) is dropped whole, so a residual
delimiter from a hostile path or code string can never produce a flow. The parser stamps no
provenance — design ⑤ stamps ``OBSERVED`` only on the returned ``flows``. Lines are split on
``\\n`` only (``str.splitlines`` would also split on other separators a repository string may hold).
Other lines (Joern banners, warnings) are ignored.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from opencheck.contracts.models import FrozenStrictModel
from opencheck.threat_models.models import FLOW_EMIT_VERSION, CompiledQueryV1

FLOWHOP_ARITY = 7
SRCN_ARITY = 3
_INDEX_RE = re.compile(r"0|[1-9][0-9]{0,8}")
_LINE_RE = re.compile(r"-1|0|[1-9][0-9]{0,8}")

MalformedReason = Literal[
    "WRONG_ARITY", "BAD_INDEX", "BAD_LINE", "UNKNOWN_CLASS", "DUPLICATE_HOP", "HOP_GAP", "BAD_SOURCE_SET",
]


class FlowHopV1(FrozenStrictModel):
    file: str
    line: int | None
    code: str


class ParsedFlowV1(FrozenStrictModel):
    vuln_class: str
    flow_idx: int = Field(ge=0)
    hops: tuple[FlowHopV1, ...] = Field(min_length=1)


class MalformedFlowRecordV1(FrozenStrictModel):
    """No record content is kept: line number and a closed reason only."""

    line_no: int = Field(ge=1)
    code: Literal["FLOW_RECORD_MALFORMED"] = "FLOW_RECORD_MALFORMED"
    reason: MalformedReason


class FlowParseResultV1(FrozenStrictModel):
    emit_version: Literal["opencheck.cpgql-emit.flow.v2"] = FLOW_EMIT_VERSION
    source_counts: dict[int, int]
    flows: tuple[ParsedFlowV1, ...]
    malformed: tuple[MalformedFlowRecordV1, ...]


def parse_flow_output(stdout: str, compiled: CompiledQueryV1) -> FlowParseResultV1:
    if compiled.emit != "flow":
        raise ValueError("flows may only be parsed from emit='flow' output (§6.1.1)")
    classes = set(compiled.classes)
    malformed: list[MalformedFlowRecordV1] = []
    poisoned: set[tuple[str, int]] = set()
    hops: dict[tuple[str, int], dict[int, FlowHopV1]] = {}
    order: list[tuple[str, int]] = []
    source_counts: dict[int, int] = {}

    def reject(line_no: int, reason: MalformedReason, key: tuple[str, int] | None = None) -> None:
        malformed.append(MalformedFlowRecordV1(line_no=line_no, reason=reason))
        if key is not None:
            poisoned.add(key)

    for line_no, line in enumerate(stdout.split("\n"), start=1):
        if line.startswith("SRCN|"):
            fields = line.split("|")
            if len(fields) != SRCN_ARITY:
                reject(line_no, "WRONG_ARITY")
            elif not (_INDEX_RE.fullmatch(fields[1]) and _INDEX_RE.fullmatch(fields[2])):
                reject(line_no, "BAD_INDEX")
            elif int(fields[1]) >= compiled.source_set_count or int(fields[1]) in source_counts:
                reject(line_no, "BAD_SOURCE_SET")
            else:
                source_counts[int(fields[1])] = int(fields[2])
            continue
        if not line.startswith("FLOWHOP|"):
            continue
        fields = line.split("|")
        key = None
        if len(fields) >= 3 and fields[1] in classes and _INDEX_RE.fullmatch(fields[2]):
            key = (fields[1], int(fields[2]))
        if len(fields) != FLOWHOP_ARITY:
            reject(line_no, "WRONG_ARITY", key)
            continue
        _, name, _flow_idx, hop_idx, file, line_text, code = fields
        if name not in classes:
            reject(line_no, "UNKNOWN_CLASS")
            continue
        if key is None or not _INDEX_RE.fullmatch(hop_idx):
            reject(line_no, "BAD_INDEX", key)
            continue
        if not _LINE_RE.fullmatch(line_text):
            reject(line_no, "BAD_LINE", key)
            continue
        bucket = hops.setdefault(key, {})
        if key not in order:
            order.append(key)
        if int(hop_idx) in bucket:
            reject(line_no, "DUPLICATE_HOP", key)
            continue
        number = int(line_text)
        bucket[int(hop_idx)] = FlowHopV1(file=file, line=None if number == -1 else number, code=code)

    flows: list[ParsedFlowV1] = []
    seen: set[tuple[str, FlowHopV1, FlowHopV1]] = set()
    for key in order:
        if key in poisoned:
            continue
        bucket = hops[key]
        if sorted(bucket) != list(range(len(bucket))):
            malformed.append(MalformedFlowRecordV1(line_no=1, reason="HOP_GAP"))
            continue
        path = tuple(bucket[i] for i in range(len(bucket)))
        dedup = (key[0], path[0], path[-1])  # (class, source hop, sink hop)
        if dedup in seen:
            continue
        seen.add(dedup)
        flows.append(ParsedFlowV1(vuln_class=key[0], flow_idx=key[1], hops=path))
    return FlowParseResultV1(source_counts=source_counts, flows=tuple(flows), malformed=tuple(malformed))
