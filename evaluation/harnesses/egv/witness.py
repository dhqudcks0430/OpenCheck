"""Role-aware witness (spec §4.2) + follow-up / pattern resolution, via JoernExecutor (network-isolated).

One Joern session per run. Each claim is evaluated inside a Future with a per-claim timeout so one
exploding ``reachableByFlows`` becomes ``QUERY_FAILED`` for that claim instead of stalling the run.
Joern argument indices: positional argument ``i`` (0-based, as claimed) is ``argumentIndex == i + 1``;
index 0 is the receiver when present.
"""

from __future__ import annotations

import json
from pathlib import Path

from .checkers import FOLLOWUP_CALLEES, REGEX_APIS
from .contracts import Claim, Witness

LINE_SLACK = 2
PER_CLAIM_TIMEOUT_S = 90
OUT_PREFIX = "EGVJSON "

_TEMPLATE = Path(__file__).with_name("witness_template.sc").read_text(encoding="utf-8")


def _s(value: str) -> str:
    """Scala string literal (JSON escaping is valid Scala escaping; ASCII-only)."""
    return json.dumps(value, ensure_ascii=True)


def build_script(cpg_path: Path, claims: list[Claim]) -> str:
    rows = []
    for c in claims:
        rows.append(
            "C({id}, {file}, {line}, {callee}, {idx}, {aname}, {scode}, {fn}, {sfile}, {kind}, {text}, {pat}, {follow})".format(
                id=_s(c.claim_id), file=_s(c.file), line=int(c.line), callee=_s(c.sink.callee),
                idx=-1 if c.sink.arg_index is None else int(c.sink.arg_index), aname=_s(c.sink.arg_name or ""),
                scode=_s(c.sink.code), fn=_s(c.source.function),
                sfile=_s(c.source.file), kind=_s(c.source.kind), text=_s(c.source.text),
                pat="true" if c.sink.callee in REGEX_APIS else "false",
                follow=_s(c.sink.callee if c.sink.callee in FOLLOWUP_CALLEES else ""),
            )
        )
    follow_sinks = sorted({s for sinks in FOLLOWUP_CALLEES.values() for s in sinks})
    return (
        _TEMPLATE.replace("__CPG__", _s(str(cpg_path)))
        .replace("__CLAIMS__", ",\n  ".join(rows))
        .replace("__FOLLOW_SINKS__", ", ".join(_s(s) for s in follow_sinks))
        .replace("__SLACK__", str(LINE_SLACK))
        .replace("__TIMEOUT__", str(PER_CLAIM_TIMEOUT_S))
        .replace("__PREFIX__", OUT_PREFIX)
    )


def parse_output(stdout: str, claims: list[Claim]) -> dict[str, Witness]:
    """Map claim_id -> Witness. A claim with no output line is QUERY_FAILED (never NO_FLOW)."""
    got: dict[str, Witness] = {}
    for line in stdout.splitlines():
        if not line.startswith(OUT_PREFIX):
            continue
        try:
            j = json.loads(line[len(OUT_PREFIX):])
        except json.JSONDecodeError:
            continue
        got[j["id"]] = Witness(
            status=j["status"], n_paths=int(j.get("n_paths", 0)), path=tuple(j.get("path") or ()),
            sink_call=j.get("sink_call"), detail=str(j.get("detail") or ""),
        )
    return {c.claim_id: got.get(c.claim_id, Witness("QUERY_FAILED", detail="no output line")) for c in claims}


def run_witness(executor, cpg_path: Path, claims: list[Claim], workdir: Path, *, max_memory_mb: int = 6144) -> dict[str, Witness]:
    if not claims:
        return {}
    script = build_script(cpg_path, claims)
    budget = 120 + PER_CLAIM_TIMEOUT_S * len(claims)
    res = executor.query(script, workdir, timeout_s=budget, max_memory_mb=max_memory_mb)
    return parse_output(res.stdout or "", claims)
