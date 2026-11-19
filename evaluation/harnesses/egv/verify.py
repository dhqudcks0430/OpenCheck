"""Verifiers (spec §4.4): EGV k=3 with witness evidence + slice; Arm B k=1 with whole-file source."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .contracts import MISSING, VERDICTS, Check, Claim, Vote, Witness
from .llm import LlmFn, last_json

SLICE_BYTES = 40_000
FILE_BYTES = 60_000

_TASK = (
    "Decide whether this is a REAL, exploitable vulnerability of the stated class. CONFIRMED only if attacker-"
    "controlled input really reaches the dangerous operation in a way that produces the CWE's effect (e.g. for SSRF "
    "the attacker must control the destination, for code injection the code must execute). REFUTED if a sanitizer, "
    "validator, safe API default, fixed destination, or unused result stops it. For weak hashing or weak randomness the "
    "weakness is using the weak primitive where its output matters for security. UNCERTAIN if the code shown is "
    "insufficient. Output ONLY one JSON object: {\"verdict\":\"CONFIRMED|REFUTED|UNCERTAIN\",\"reason\":\"<=200 chars\"}"
)


def _numbered(lines: list[str], start: int, end: int) -> str:
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(max(1, start), min(len(lines), end) + 1))


def _function_span(lines: list[str], line: int) -> tuple[int, int]:
    """Indentation-based span of the def/class enclosing ``line`` (text heuristic, no parsing of target code)."""
    start = line
    while start > 1 and not re.match(r"\s*(async\s+def|def|class)\s", lines[start - 1]):
        start -= 1
    indent = len(lines[start - 1]) - len(lines[start - 1].lstrip())
    end = start
    while end < len(lines):
        nxt = lines[end]
        if nxt.strip() and (len(nxt) - len(nxt.lstrip())) <= indent and end + 1 > line:
            break
        end += 1
    return start, end


def code_slice(repo: Path, claim: Claim, witness: Witness | None) -> str:
    """Sink and entry functions (+ functions on the witness path when given) + each file's imports and constants."""
    spans: dict[str, set[int]] = {}
    path_points = [(p["file"], p["line"]) for p in (witness.path if witness else ()) if p.get("line", -1) > 0]
    for f, ln in [(claim.file, claim.line)] + path_points:
        spans.setdefault(f, set()).add(ln)
    src_lines = (repo / claim.source.file).read_text(encoding="utf-8", errors="replace").splitlines()
    for i, text in enumerate(src_lines, 1):
        if re.match(rf"\s*(async\s+def|def)\s+{re.escape(claim.source.function)}\s*\(", text):
            spans.setdefault(claim.source.file, set()).add(i + 1 if i < len(src_lines) else i)
    out = []
    for f, lns in spans.items():
        path = repo / f
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        header = [i for i, t in enumerate(lines, 1) if re.match(r"(import|from)\s|[A-Za-z_][A-Za-z0-9_]*\s*=", t)]
        blocks = sorted({_function_span(lines, ln) for ln in lns if ln <= len(lines)})
        body = "\n...\n".join(_numbered(lines, a, b) for a, b in blocks)
        out.append(f"# {f}\n" + "\n".join(f"{i}: {lines[i - 1]}" for i in header[:60]) + "\n...\n" + body)
    return "\n\n".join(out)[:SLICE_BYTES]


def _claim_text(c: Claim) -> str:
    return (f"CLAIM: {c.cwe} ({c.vuln_class}) — untrusted {c.source.kind} `{c.source.text}` entering "
            f"`{c.source.function}` ({c.source.file}) reaches `{c.sink.code}` at {c.file}:{c.line}; claimed dangerous "
            f"argument index {c.sink.arg_index} ({c.sink.arg_role}). Discovery rationale: {c.rationale}")


def _render_witness(w: Witness) -> str:
    path = "\n  -> ".join(f"{p['file']}:{p['line']} [{p['method']}] {p['code']}" for p in w.path) or "(none)"
    sink = (w.sink_call or {}).get("code")
    return (f"DETERMINISTIC GRAPH WITNESS (Joern data flow; a fact, but data flow alone does not prove impact): "
            f"status={w.status} paths={w.n_paths}\n  {path}\n  sink call in graph: {sink}")


def _render_checks(checks: list[Check]) -> str:
    if not checks:
        return "none applicable"
    return "; ".join(f"{x.checker}: {json.dumps(x.evidence, ensure_ascii=False)[:400]}" for x in checks)


def egv_prompt(repo: Path, c: Claim, w: Witness, checks: list[Check]) -> str:
    """Same slice as nograph_prompt + graph witness + checker OBSERVATIONS (spec §4.4 r3)."""
    return (f"ROLE: verifier in a security pipeline.\n{_claim_text(c)}\n\n{_render_witness(w)}\n"
            f"DETERMINISTIC OBSERVATIONS (facts, not verdicts): {_render_checks(checks)}\n\n"
            f"{_TASK}\n\nCODE SLICE:\n{code_slice(repo, c, None)}")


def nograph_prompt(repo: Path, c: Claim) -> str:
    return f"ROLE: verifier in a security pipeline.\n{_claim_text(c)}\n\n{_TASK}\n\nCODE SLICE:\n{code_slice(repo, c, None)}"


def armb_prompt(repo: Path, c: Claim) -> str:
    text = (repo / c.file).read_text(encoding="utf-8", errors="replace")
    numbered = "\n".join(f"{i}: {ln}" for i, ln in enumerate(text.splitlines(), 1))[:FILE_BYTES]
    extra = ""
    if c.source.file != c.file:
        s = (repo / c.source.file).read_text(encoding="utf-8", errors="replace")
        extra = f"\n\nENTRY FILE {c.source.file}:\n" + "\n".join(f"{i}: {ln}" for i, ln in enumerate(s.splitlines(), 1))[:FILE_BYTES // 2]
    return f"ROLE: verifier in a security pipeline.\n{_claim_text(c)}\n\n{_TASK}\n\nFILE {c.file}:\n{numbered}{extra}"


def vote(llm: LlmFn, prompt: str) -> tuple[Vote, dict]:
    reply = llm(prompt)
    j = last_json(reply.text, dict) if reply.ok else None
    verdict = str((j or {}).get("verdict", "")).upper()
    v = Vote(verdict if verdict in VERDICTS else MISSING, str((j or {}).get("reason", reply.error))[:300])
    return v, {"prompt": prompt, "raw": reply.text, "tokens": reply.tokens, "error": reply.error}


def run_votes(llm: LlmFn, jobs: list[tuple[str, str]], workers: int = 6) -> dict[str, list[tuple[Vote, dict]]]:
    """jobs: [(claim_id, prompt)] -> {claim_id: [(vote, raw)]} in job order per claim."""
    out: dict[str, list[tuple[Vote, dict]]] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for cid, res in zip([j[0] for j in jobs], ex.map(lambda j: vote(llm, j[1]), jobs)):
            out.setdefault(cid, []).append(res)
    return out
