"""Pure CPGQL compiler (spec §6.1, §6.1.1, §9 I4/I5/I7). No I/O, no subprocess, no environment.

``emit="parity"`` reproduces the PoC ``compile_cpgql`` byte-for-byte when every class shares one
effective source set; it is a regression/golden surface only and never an evidence source.
``emit="flow"`` prints every hop of every ``reachableByFlows`` path as ``FLOWHOP`` records with each
repository-derived field neutralized; it is the only mode design ⑤ may consume.
"""
from __future__ import annotations

import re
from typing import Literal

from opencheck.threat_models.errors import PolicyError
from opencheck.threat_models.models import (
    FLOW_EMIT_VERSION,
    PARITY_EMIT_VERSION,
    CompiledQueryV1,
    ResolvedClassV1,
    ResolvedPolicyV1,
)

_CPG_PATH_RE = re.compile(r"/[A-Za-z0-9_./+-]{1,511}")

# Scala helper emitted in flow mode: neutralize line-protocol delimiters in repository-derived text.
_FLOW_CLEAN_DEF = (
    'def ocClean(s: String): String = '
    's.replace("\\n", " ").replace("\\r", " ").replace("|", " ")'
)


def validate_cpg_path(cpg_path: str) -> str:
    """I7: validate (never escape) the path interpolated into ``importCpg("…")``."""
    if (
        not isinstance(cpg_path, str)
        or not _CPG_PATH_RE.fullmatch(cpg_path)
        or "//" in cpg_path
        or ".." in cpg_path.split("/")
    ):
        raise PolicyError("POLICY_CPG_PATH_UNSAFE", "cpg_path rejected")
    return cpg_path


def _esc(value: str) -> str:
    # Make backslashes survive into the Scala string literal (PoC rule); '"' and ';' never pass I4.
    return value.replace("\\", "\\\\")


def _source_sets(classes: tuple[ResolvedClassV1, ...]) -> list[tuple[str, ...]]:
    sets: list[tuple[str, ...]] = []
    for item in classes:
        if item.source_regexes not in sets:
            sets.append(item.source_regexes)
    return sets


def _source_regex(sources: tuple[str, ...]) -> str:
    return "(" + "|".join(_esc(x) for x in sources) + ")"


def _ordered(resolved: ResolvedPolicyV1) -> tuple[list[ResolvedClassV1], list[ResolvedClassV1]]:
    sinks = [c for c in resolved.classes if c.kind == "sink"]
    dispatch = [c for c in resolved.classes if c.kind == "dispatch"]
    return sinks, dispatch


def _emit_parity(resolved: ResolvedPolicyV1, cpg_path: str, sets: list[tuple[str, ...]]) -> str:
    single = len(sets) == 1
    names = ["src"] if single else [f"src{k}" for k in range(len(sets))]
    lines = [f'importCpg("{cpg_path}")']
    for k, sources in enumerate(sets):
        lines.append(f'val {names[k]} = cpg.call.code(".*{_source_regex(sources)}.*").l')
        lines.append(f'println("SRCN|"+{names[k]}.size)' if single
                     else f'println("SRCN|{k}|"+{names[k]}.size)')
    sinks, dispatch = _ordered(resolved)
    for i, item in enumerate(sinks):
        src = names[sets.index(item.source_regexes)]
        idiom = "|".join(item.sink_idioms)
        lines += [
            f'val snk{i} = cpg.call.name("{idiom}").l',
            f'val fl{i} = snk{i}.argument.reachableByFlows({src}.iterator).l',
            (f'fl{i}.foreach{{ f => val e=f.elements.last; '
             f'println("FINDING|{item.cwe}|{item.vuln_class}|"+e.location.filename+":"'
             f'+e.lineNumber.getOrElse(-1)+"|"+e.code.take(40)) }}'),
        ]
    for j, item in enumerate(dispatch):
        src = names[sets.index(item.source_regexes)]
        var = "d" if len(dispatch) == 1 else f"d{j}"
        idiom = "|".join(item.sink_idioms)
        lines += [
            f'val {var} = cpg.call.name("{idiom}").argument.reachableByFlows({src}.iterator).l',
            (f'{var}.foreach{{ f => val e=f.elements.last; '
             f'println("DISPATCH|CWE-94/reflective|{item.vuln_class}|"+e.location.filename+":"'
             f'+e.lineNumber.getOrElse(-1)+"|"+e.code.take(40)) }}'),
        ]
    return "\n".join(lines)


def _emit_flow(resolved: ResolvedPolicyV1, cpg_path: str, sets: list[tuple[str, ...]]) -> str:
    lines = [f'importCpg("{cpg_path}")', _FLOW_CLEAN_DEF]
    for k, sources in enumerate(sets):
        lines.append(f'val src{k} = cpg.call.code(".*{_source_regex(sources)}.*").l')
        lines.append(f'println("SRCN|{k}|"+src{k}.size)')
    sinks, dispatch = _ordered(resolved)
    for i, item in enumerate(sinks + dispatch):
        k = sets.index(item.source_regexes)
        idiom = "|".join(item.sink_idioms)
        lines += [
            f'val snk{i} = cpg.call.name("{idiom}").l',
            f'val fl{i} = snk{i}.argument.reachableByFlows(src{k}.iterator).l',
            (f'fl{i}.zipWithIndex.foreach{{ case (f, fi) => f.elements.zipWithIndex.foreach{{ case (e, hi) => '
             f'println("FLOWHOP|{item.vuln_class}|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"'
             f'+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) }} }}'),
        ]
    return "\n".join(lines)


def compile_cpgql(resolved: ResolvedPolicyV1, cpg_path: str,
                  emit: Literal["parity", "flow"] = "flow") -> CompiledQueryV1:
    if not isinstance(resolved, ResolvedPolicyV1):
        raise TypeError("resolved must be a ResolvedPolicyV1")
    if emit not in ("parity", "flow"):
        raise ValueError("emit must be 'parity' or 'flow'")
    validate_cpg_path(cpg_path)
    sets = _source_sets(resolved.classes)
    script = (_emit_parity if emit == "parity" else _emit_flow)(resolved, cpg_path, sets)
    sinks, dispatch = _ordered(resolved)
    return CompiledQueryV1(
        language=resolved.language,
        emit=emit,
        emit_version=PARITY_EMIT_VERSION if emit == "parity" else FLOW_EMIT_VERSION,
        cpgql=script,
        classes=tuple(c.vuln_class for c in sinks + dispatch),
        source_set_count=len(sets),
        recipe_digest=resolved.recipe_digest,
        target_digest=resolved.target_digest,
    )
