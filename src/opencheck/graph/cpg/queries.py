"""Fixed CPGQL queries and their line-protocol parser (spec §5, §8.3).

The structure query is a code constant. The only value ever placed into a query is the host-generated
CPG path, which is validated by design ④'s :func:`validate_cpg_path` (never escaped, never derived
from the target). Target paths/source strings are never interpolated (CPGQL injection, T8). Flow
queries come only from design ④'s ``compile_cpgql(emit="flow")``; prompts and model output have no
input into either. Every repository-derived field is neutralized in Scala (``ocClean``) and the
parser enforces fixed arities, so a hostile file name or symbol cannot forge a record.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from opencheck.contracts.serialization import canonical_hash, sha256_bytes
from opencheck.threat_models import (
    CompiledQueryV1,
    ResolvedPolicyV1,
    compile_cpgql,
    validate_cpg_path,
)

STRUCTURE_QUERY_VERSION = "opencheck.cpg-structure.v1"
STRUCTURE_DONE = "OCDONE|structure"
FLOW_DONE = "OCDONE|flow"
# Placeholder used only to hash the query *templates* (the real path is per-run and not identity).
_HASH_CPG_PATH = "/opencheck/cpg.bin"

_STRUCTURE_BODY = """\
def ocClean(s: String): String = s.replace("\\n", " ").replace("\\r", " ").replace("|", " ")
def ocLine(o: Option[Any]): String = o.map(_.toString).getOrElse("-1")
cpg.file.name.l.foreach{ n => println("OCFILE|"+ocClean(n)) }
val ocMethods = cpg.method.isExternal(false).l
val ocIndex = ocMethods.zipWithIndex.toMap
ocMethods.zipWithIndex.foreach{ case (m, i) => println("OCMETHOD|"+i+"|"+ocClean(m.filename)+"|"+ocClean(m.name)+"|"+ocClean(m.fullName)+"|"+ocLine(m.lineNumber)+"|"+ocLine(m.lineNumberEnd)+"|"+ocLine(m.columnNumber)+"|"+ocLine(m.columnNumberEnd)) }
cpg.call.nameNot("<operator>.*").l.foreach{ c => val m = c.method; val own = c.callee.isExternal(false).l; val t = if (own.size == 1) ocIndex.get(own.head).map(_.toString).getOrElse("-1") else "-1"; println("OCCALL|"+ocClean(m.filename)+"|"+ocLine(c.lineNumber)+"|"+ocLine(c.columnNumber)+"|"+ocClean(c.name)+"|"+ocIndex.get(m).map(_.toString).getOrElse("-1")+"|"+t) }
println("OCDONE|structure")"""


def structure_query(cpg_path: str) -> str:
    return f'importCpg("{validate_cpg_path(cpg_path)}")\n{_STRUCTURE_BODY}'


def flow_query(policy: ResolvedPolicyV1, cpg_path: str) -> tuple[CompiledQueryV1, str]:
    compiled = compile_cpgql(policy, cpg_path, emit="flow")
    return compiled, f'{compiled.cpgql}\nprintln("{FLOW_DONE}")'


def query_set_hash(policies: Mapping[str, ResolvedPolicyV1]) -> str:
    """Hash of the fixed structure query + every ④ flow query template and policy digest."""
    flows = {}
    for language, policy in sorted(policies.items()):
        if policy.language != language:
            raise ValueError("policy language does not match its key")
        compiled, text = flow_query(policy, _HASH_CPG_PATH)
        flows[language] = {
            "emit_version": compiled.emit_version, "recipe_digest": compiled.recipe_digest,
            "target_digest": compiled.target_digest, "query_digest": sha256_bytes(text.encode("utf-8")),
        }
    return canonical_hash({
        "domain": "cpg-query-set-v1", "structure_version": STRUCTURE_QUERY_VERSION,
        "structure_digest": sha256_bytes(structure_query(_HASH_CPG_PATH).encode("utf-8")), "flows": flows,
    })


# --------------------------------------------------------------------------- structure parser

_INT = re.compile(r"-1|0|[1-9][0-9]{0,8}")
_IDX = re.compile(r"0|[1-9][0-9]{0,8}")


@dataclass(frozen=True)
class RawMethod:
    index: int
    file: str
    name: str
    full_name: str
    line: int | None
    line_end: int | None
    column: int | None
    column_end: int | None


@dataclass(frozen=True)
class RawCall:
    file: str
    line: int | None
    column: int | None
    name: str
    caller_index: int | None
    callee_index: int | None


@dataclass(frozen=True)
class StructureOutput:
    files: tuple[str, ...]
    methods: tuple[RawMethod, ...]
    calls: tuple[RawCall, ...]
    malformed: int
    complete: bool


def _opt(text: str) -> int | None:
    value = int(text)
    return None if value == -1 else value


def parse_structure_output(stdout: str) -> StructureOutput:
    """Pure parser; records with a wrong arity or invalid numeric field are counted, never guessed."""
    files: list[str] = []
    methods: list[RawMethod] = []
    calls: list[RawCall] = []
    malformed = 0
    complete = False
    seen_index: set[int] = set()
    for line in stdout.split("\n"):
        if line == STRUCTURE_DONE:
            complete = True
            continue
        if line.startswith("OCFILE|"):
            fields = line.split("|")
            if len(fields) != 2:
                malformed += 1
                continue
            files.append(fields[1])
        elif line.startswith("OCMETHOD|"):
            fields = line.split("|")
            if len(fields) != 9 or not _IDX.fullmatch(fields[1]) or not all(_INT.fullmatch(x) for x in fields[5:9]):
                malformed += 1
                continue
            index = int(fields[1])
            if index in seen_index:
                malformed += 1
                continue
            seen_index.add(index)
            methods.append(RawMethod(index, fields[2], fields[3], fields[4], _opt(fields[5]), _opt(fields[6]),
                                     _opt(fields[7]), _opt(fields[8])))
        elif line.startswith("OCCALL|"):
            fields = line.split("|")
            if len(fields) != 7 or not all(_INT.fullmatch(x) for x in (fields[2], fields[3], fields[5], fields[6])):
                malformed += 1
                continue
            calls.append(RawCall(fields[1], _opt(fields[2]), _opt(fields[3]), fields[4], _opt(fields[5]), _opt(fields[6])))
    return StructureOutput(tuple(files), tuple(methods), tuple(calls), malformed, complete)
