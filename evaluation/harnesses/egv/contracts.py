"""EGV contracts (spec §4): claim, witness, check, vote, result. Stdlib only."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

VERDICTS = ("CONFIRMED", "REFUTED", "UNCERTAIN")
MISSING = "MISSING"
WITNESS_STATUSES = (
    "ROLE_FLOW",
    "OTHER_ARG_FLOW",
    "UNSPECIFIED_ARG_FLOW",
    "SINK_AMBIGUOUS",
    "NO_FLOW",
    "SINK_UNRESOLVED",
    "SOURCE_UNRESOLVED",
    "QUERY_FAILED",
)
CHECK_OUTCOMES = ("CONFIRMED", "UNRESOLVED")  # spec §4.3: checkers never refute
GRADES = ("CHECKED", "WITNESSED", "LLM_ONLY")
_CWE = re.compile(r"^CWE-\d{1,5}$")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Source:
    kind: str  # PARAM | EXPR
    text: str
    function: str  # function that receives / reads the untrusted input (the entry)
    file: str  # repo-relative file of that function


@dataclass(frozen=True)
class Sink:
    code: str
    callee: str
    arg_index: int | None
    arg_role: str
    arg_name: str | None = None


@dataclass(frozen=True)
class Claim:
    claim_id: str
    file: str  # sink call file (repo-relative)
    line: int  # sink call line (1-based)
    function: str  # entry function (== source.function); scorer rows use it
    cwe: str
    vuln_class: str
    source: Source
    sink: Sink
    rationale: str = ""

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Witness:
    status: str
    n_paths: int = 0
    path: tuple = ()
    sink_call: dict | None = None
    detail: str = ""


@dataclass(frozen=True)
class Check:
    checker: str
    outcome: str
    evidence: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Vote:
    verdict: str  # CONFIRMED | REFUTED | UNCERTAIN | MISSING (invalid / failed call)
    reason: str = ""


def _norm_cwe(raw) -> str | None:
    m = re.search(r"CWE-?\s*(\d{1,5})", str(raw or ""), re.IGNORECASE)
    return f"CWE-{int(m.group(1))}" if m else None


def _callee_from_code(code: str) -> str:
    m = re.match(r"\s*([A-Za-z_][\w.]*)\s*\(", code or "")
    return m.group(1).split(".")[-1] if m else ""


def _relpath(raw) -> str:
    path = str(raw or "").replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path.lstrip("/")


def validate_claim(raw: dict, repo_root: Path, claim_id: str) -> tuple[Claim | None, str]:
    """Return (claim, "") or (None, drop_reason). Paths must stay inside repo_root."""
    if not isinstance(raw, dict):
        return None, "not_object"
    file = _relpath(raw.get("file"))
    if not file or ".." in Path(file).parts:
        return None, "bad_file"
    path = (repo_root / file).resolve()
    root = repo_root.resolve()
    if root not in path.parents or not path.is_file():
        return None, "file_not_found"
    try:
        line = int(raw.get("line"))
    except (TypeError, ValueError):
        return None, "bad_line"
    n_lines = len(path.read_text(encoding="utf-8", errors="replace").splitlines())
    if not 1 <= line <= n_lines:
        return None, "line_out_of_range"
    cwe = _norm_cwe(raw.get("cwe"))
    if not cwe:
        return None, "bad_cwe"
    src = raw.get("source") or {}
    if isinstance(src, str):
        src = {"kind": "PARAM" if _IDENT.match(src.strip()) else "EXPR", "text": src}
    kind = str(src.get("kind") or "").upper()
    text = str(src.get("text") or "").strip()
    if kind not in ("PARAM", "EXPR") or not text or (kind == "PARAM" and not _IDENT.match(text)):
        return None, "bad_source"
    function = str(src.get("function") or raw.get("function") or "").strip()
    if not _IDENT.match(function):
        return None, "bad_function"
    src_file = _relpath(src.get("file") or file)
    src_path = (repo_root / src_file).resolve()
    if ".." in Path(src_file).parts or root not in src_path.parents or not src_path.is_file():
        return None, "source_file_not_found"
    snk = raw.get("sink") or {}
    if isinstance(snk, str):
        snk = {"code": snk}
    code = str(snk.get("code") or "").strip()
    callee = str(snk.get("callee") or "").strip().split(".")[-1] or _callee_from_code(code)
    if not code or not _IDENT.match(callee or ""):
        return None, "bad_sink"
    idx = snk.get("arg_index")
    try:
        idx = None if idx is None or idx == "" else int(idx)
    except (TypeError, ValueError):
        idx = None
    if idx is not None and not 0 <= idx <= 32:
        idx = None
    arg_name = str(snk.get("arg_name") or "").strip() or None
    if arg_name is not None and not _IDENT.match(arg_name):
        arg_name = None
    claim = Claim(
        claim_id=claim_id,
        file=file,
        line=line,
        function=function,
        cwe=cwe,
        vuln_class=str(raw.get("vuln_class") or "")[:80],
        source=Source(kind, text[:200], function, src_file),
        sink=Sink(code[:300], callee, idx, str(snk.get("arg_role") or "")[:40], arg_name),
        rationale=str(raw.get("rationale") or raw.get("why") or "")[:300],
    )
    return claim, ""
