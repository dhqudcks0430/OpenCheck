"""Shared discovery (spec §2, §4.1): source-reading LLM over file batches -> egv-claim-v1 candidates.

Discovery modes share the PROMPT text, claim validation and de-duplication:
  batch       D0  file batches of at most MAX_BATCH_BYTES (no file cap)
  small       D0p file batches of at most SMALL_MAX_FILES files and SMALL_MAX_BYTES bytes; a single file larger than
              the byte cap is sent ALONE in its own call (never dropped), counted as oversized_single_file_batches
  graph_scope D1  function units from scope.run_scope, at most UNITS_PER_CALL units per call (``discover_units``)
  union       D2  D0 claims plus D1 claims whose ``claim_key`` is new (``union_claims``)
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from .contracts import Claim, validate_claim
from .llm import LlmFn, last_json

MAX_BATCH_BYTES = 40_000
MAX_FILE_BYTES = 120_000
SMALL_MAX_FILES = 3
SMALL_MAX_BYTES = 12_000
UNITS_PER_CALL = 3
_EXCLUDED_DIRS = {"tests", "test", "migrations", "node_modules", "venv", ".venv", "site-packages", ".git", "__pycache__"}

PROMPT = """You are a white-box security reviewer. Below are source files of one application (line-numbered).
Find every place where UNTRUSTED input (HTTP request data, uploaded files, headers, cookies, URL/path parameters,
message payloads, or parameters of functions that receive such input) can reach a DANGEROUS operation, across ALL
vulnerability classes (injection of commands/SQL/code/templates/XPath/LDAP, unsafe deserialization, path traversal,
SSRF, XXE, open redirect, XSS, ReDoS, weak hashing or weak randomness used for security, and others). Report only
concrete code locations; skip code that is clearly safe.

For each finding output an object:
  "file": repo-relative path of the DANGEROUS call, "line": its line number,
  "cwe": "CWE-<n>", "vuln_class": short name,
  "source": {"kind": "PARAM" or "EXPR", "text": parameter name, or the exact expression that reads untrusted input
             (e.g. a request accessor), "function": the function where that input enters, "file": its file},
  "sink": {"code": the dangerous call code, "callee": the called function/method name (last name only),
           "arg_index": 0-based POSITIONAL index of the argument that carries the dangerous input (null if keyword),
           "arg_role": what that argument controls (e.g. destination, command, query, path, code, pattern, data)},
  "rationale": <= 140 chars.
For weak hashing/randomness with no input flow, use the function containing the call as source.function and
"source": {"kind": "EXPR", "text": the call code}.
Output ONLY a JSON array of these objects (possibly empty).

FILES:
"""


def list_sources(repo: Path, suffix: str = ".py") -> list[str]:
    out = []
    for p in sorted(repo.rglob(f"*{suffix}")):
        rel = p.relative_to(repo)
        if any(part in _EXCLUDED_DIRS for part in rel.parts[:-1]) or rel.name.startswith("test_"):
            continue
        if p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_FILE_BYTES:
            out.append(rel.as_posix())
    return out


def batches(repo: Path, files: list[str], max_bytes: int = MAX_BATCH_BYTES, max_files: int | None = None) -> list[list[str]]:
    """Consecutive batches of at most ``max_bytes`` bytes (and ``max_files`` files). A file larger than ``max_bytes``
    on its own forms a single-file batch: it is never merged with another file and never dropped."""
    out, cur, size = [], [], 0
    for f in files:
        n = (repo / f).stat().st_size
        if cur and (size + n > max_bytes or (max_files is not None and len(cur) >= max_files)):
            out.append(cur)
            cur, size = [], 0
        cur.append(f)
        size += n
    if cur:
        out.append(cur)
    return out


def oversized_single_file_batches(repo: Path, planned: list[list[str]], max_bytes: int) -> int:
    """Number of planned batches that are one file larger than ``max_bytes`` (sent alone)."""
    return sum(1 for b in planned if len(b) == 1 and (repo / b[0]).stat().st_size > max_bytes)


def render_files(repo: Path, files: list[str]) -> str:
    parts = []
    for f in files:
        text = (repo / f).read_text(encoding="utf-8", errors="replace")
        numbered = "\n".join(f"{i}: {ln}" for i, ln in enumerate(text.splitlines(), 1))
        parts.append(f"=== {f} ===\n{numbered}")
    return "\n\n".join(parts)


_CONST_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_FALLBACK_CONTEXT = re.compile(r"^(?:import\s|from\s+\S+\s+import\s|[A-Z_][A-Z0-9_]*\s*(?::[^=]*)?=)")


def _literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return all(_literal(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(k is not None and _literal(k) for k in node.keys) and all(_literal(v) for v in node.values)
    if isinstance(node, ast.UnaryOp):
        return _literal(node.operand)
    if isinstance(node, ast.BinOp):
        return _literal(node.left) and _literal(node.right)
    return False


def context_lines(text: str) -> set[int]:
    """1-based line numbers of module-level import statements and module-level constants: a top-level assignment
    to plain names that are UPPER_CASE or bound to a literal. The source is parsed (``ast``), never executed;
    an unparsable file falls back to a column-0 line match."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return {i for i, ln in enumerate(text.splitlines(), 1) if _FALLBACK_CONTEXT.match(ln)}
    out: set[int] = set()
    for node in tree.body:
        keep = isinstance(node, (ast.Import, ast.ImportFrom))
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            keep = len(names) == len(targets) and (all(_CONST_NAME.match(n) for n in names) or _literal(node.value))
        if keep:
            out.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return out


def render_units(repo: Path, units: list[tuple[str, int, int]]) -> str:
    """Function units grouped by file (first-appearance order): that file's import lines and module-level
    constants, then each unit's source lines, all with their original line numbers; ``...`` marks a gap."""
    by_file: dict[str, list[tuple[int, int]]] = {}
    for f, start, end in units:
        by_file.setdefault(f, []).append((start, end))
    parts = []
    for f, spans in by_file.items():
        lines = (repo / f).read_text(encoding="utf-8", errors="replace").splitlines()
        body = {i for s, e in spans for i in range(max(1, s), min(len(lines), e) + 1)}
        keep = sorted(context_lines("\n".join(lines)) | body)
        out, prev = [], 0
        for i in keep:
            if prev and i != prev + 1:
                out.append("...")
            out.append(f"{i}: {lines[i - 1]}")
            prev = i
        parts.append(f"=== {f} ===\n" + "\n".join(out))  # same header as render_files
    return "\n\n".join(parts)


def claim_key(claim: Claim) -> tuple:
    return (claim.file, claim.line, claim.cwe, claim.source.function, claim.sink.callee)


def _discover_prompts(repo: Path, llm: LlmFn, jobs: list[tuple[dict, str]], id_prefix: str) -> dict:
    """jobs: [(log_fields, rendered_source)] -> the discover() result (shared retry, validation, de-duplication)."""
    claims: list[Claim] = []
    dropped: dict[str, int] = {}
    log, failed, tokens, calls = [], [], 0, 0
    seen = set()
    for bi, (fields, rendered) in enumerate(jobs):
        prompt = PROMPT + rendered
        reply, parsed = None, None
        for _attempt in range(2):  # one retry (spec §8)
            reply = llm(prompt)
            calls += 1
            tokens = None if tokens is None or reply.tokens is None else tokens + reply.tokens
            parsed = last_json(reply.text, list) if reply.ok else None
            if parsed is not None:
                break
        log.append({"batch": bi, **fields, "raw": reply.text if reply else "", "tokens": reply.tokens if reply else None})
        if parsed is None:
            failed.append(bi)
            continue
        for raw in parsed:
            claim, why = validate_claim(raw, repo, f"{id_prefix}{len(claims):04d}")
            if claim is None:
                dropped[why] = dropped.get(why, 0) + 1
                continue
            key = claim_key(claim)
            if key in seen:
                dropped["duplicate"] = dropped.get("duplicate", 0) + 1
                continue
            seen.add(key)
            claims.append(claim)
    return {"claims": claims, "dropped": dropped, "batches": log, "tokens": tokens, "failed_batches": failed,
            "calls": calls}


def discover(repo: Path, llm: LlmFn, files: list[str] | None = None, *, max_bytes: int = MAX_BATCH_BYTES,
             max_files: int | None = None, id_prefix: str = "d") -> dict:
    """Return {claims: [Claim], dropped: {reason: n}, batches: [...], tokens: int|None, failed_batches: [...],
    calls: n, oversized_single_file_batches: n}."""
    files = list_sources(repo) if files is None else files
    planned = batches(repo, files, max_bytes, max_files)
    jobs = [({"files": b}, render_files(repo, b)) for b in planned]
    return {**_discover_prompts(repo, llm, jobs, id_prefix),
            "oversized_single_file_batches": oversized_single_file_batches(repo, planned, max_bytes)}


def discover_units(repo: Path, llm: LlmFn, units: list[tuple[str, int, int]], *, per_call: int = UNITS_PER_CALL,
                   id_prefix: str = "g") -> dict:
    """D1: the same prompt over explicit function units (file, start, end), at most ``per_call`` units per call.
    Same return shape as discover()."""
    jobs = []
    for i in range(0, len(units), per_call):
        chunk = units[i:i + per_call]
        files = list(dict.fromkeys(f for f, _, _ in chunk))
        jobs.append(({"files": files, "units": [list(u) for u in chunk]}, render_units(repo, chunk)))
    return _discover_prompts(repo, llm, jobs, id_prefix)


def union_claims(first: list[Claim], second: list[Claim]) -> tuple[list[Claim], dict[str, list[str]]]:
    """D2 = first plus each claim of second whose claim_key is new. Returns (claims, origin) where origin maps each
    kept claim_id to the ids (of either list) that share its key."""
    kept: list[Claim] = []
    by_key: dict[tuple, str] = {}
    origin: dict[str, list[str]] = {}
    for c in [*first, *second]:
        k = claim_key(c)
        if k in by_key:
            origin[by_key[k]].append(c.claim_id)
            continue
        if c.claim_id in origin:
            raise ValueError(f"claim_id collision in union: {c.claim_id}")
        by_key[k] = c.claim_id
        origin[c.claim_id] = [c.claim_id]
        kept.append(c)
    return kept, origin
