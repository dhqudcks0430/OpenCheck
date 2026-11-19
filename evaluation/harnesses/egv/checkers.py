"""Deterministic class checkers (spec §4.3 r3): observations; only ReDoS may decide (CONFIRMED). Runtime-fact tables."""

from __future__ import annotations

import ast
import json
import os
import re as _re
import shutil
import signal
import subprocess
import sys
import tempfile
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

try:  # Python 3.11+
    import re._constants as sre_c  # type: ignore[import-not-found]
    import re._parser as sre_parse  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    import sre_constants as sre_c  # type: ignore[no-redef]
    import sre_parse  # type: ignore[no-redef]

from .contracts import Check, Claim, Witness

REDOS_CWES = frozenset({"CWE-1333", "CWE-400", "CWE-730"})
REGEX_APIS = frozenset({"match", "search", "fullmatch", "findall", "finditer", "sub", "subn", "split"})
PREFIX_ACCEPTING = frozenset({"match", "search", "findall", "finditer", "sub", "subn", "split"})
WEAK_HASH_CWES = frozenset({"CWE-327", "CWE-328", "CWE-916"})
WEAK_RANDOM_CWES = frozenset({"CWE-330", "CWE-338"})
WEAK_HASH_CALLEES = frozenset({"md5", "sha1", "md4"})
WEAK_HASH_NEW_NAMES = frozenset({"md5", "sha1", "md4", "md5-sha1"})
RANDOM_CALLEES = frozenset(
    {"random", "randint", "randrange", "uniform", "choice", "choices", "shuffle", "sample", "getrandbits", "seed",
     "triangular", "betavariate", "gauss"}
)
FOLLOWUP_CWES = frozenset({"CWE-94", "CWE-95"})
FOLLOWUP_CALLEES = {"compile": ("exec", "eval")}  # result must reach one of these to execute
_FLAG_NAMES = {"I": _re.IGNORECASE, "IGNORECASE": _re.IGNORECASE, "M": _re.MULTILINE, "MULTILINE": _re.MULTILINE, "S": _re.DOTALL, "DOTALL": _re.DOTALL,
               "X": _re.VERBOSE, "VERBOSE": _re.VERBOSE, "A": _re.ASCII, "ASCII": _re.ASCII}
PROBE = Path(__file__).with_name("redos_probe.py")
NS = (8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)
REPEATS = 3
PER_FAMILY_TIMEOUT_S = 6.0
SLOW_S = 0.5
GROWTH = 3.0  # doubling n: linear ~2x, quadratic ~4x, exponential >>
EARLY_N = 128  # a kill at or below this n is catastrophic (linear matching takes microseconds)
SUFFIXES = ("!", "\x00", "\n")


def applicable(claim: Claim) -> list[str]:
    names = []
    if claim.cwe in REDOS_CWES and claim.sink.callee in REGEX_APIS:
        names.append("redos")
    if claim.cwe in WEAK_HASH_CWES | WEAK_RANDOM_CWES:
        names.append("weak_primitive")
    if claim.cwe in FOLLOWUP_CWES and claim.sink.callee in FOLLOWUP_CALLEES:
        names.append("effect_followup")
    return names


# --- weak_primitive -----------------------------------------------------------------------
def _module_aliases(source_text: str, module: str) -> set[str]:
    """Names bound to ``module`` by top-level imports in the file (text match on import lines only)."""
    names = set()
    for line in source_text.splitlines():
        m = _re.match(r"\s*import\s+(.+)$", line)
        if m:
            for part in m.group(1).split(","):
                bits = part.strip().split()
                if bits and bits[0] == module:
                    names.add(bits[2] if len(bits) == 3 and bits[1] == "as" else module)
    return names


def _from_imports(source_text: str, module: str) -> set[str]:
    names = set()
    for line in source_text.splitlines():
        m = _re.match(rf"\s*from\s+{_re.escape(module)}\s+import\s+(.+)$", line)
        if m:
            for part in m.group(1).replace("(", "").replace(")", "").split(","):
                bits = part.strip().split()
                if bits:
                    names.add(bits[2] if len(bits) == 3 and bits[1] == "as" else bits[0])
    return names


def weak_primitive(claim: Claim, witness: Witness, repo: Path) -> Check:
    call = witness.sink_call
    if not call:
        return Check("weak_primitive", "UNRESOLVED", {"why": "sink call not resolved in CPG"})
    if not call.get("callee_external"):
        return Check("weak_primitive", "UNRESOLVED", {"why": "callee is not external"})
    code = str(call.get("code") or "").replace(" ", "")
    if "usedforsecurity=False" in code:
        return Check("weak_primitive", "UNRESOLVED", {"observation": "usedforsecurity=False (declared non-security use)"})
    text = (repo / claim.file).read_text(encoding="utf-8", errors="replace")
    callee = claim.sink.callee
    if claim.cwe in WEAK_HASH_CWES:
        mods = _module_aliases(text, "hashlib")
        direct = callee in _from_imports(text, "hashlib")
        qualified = any(code.startswith(f"{alias}.{callee}(") for alias in mods)
        if callee in WEAK_HASH_CALLEES and (qualified or (direct and code.startswith(callee + "("))):
            return Check("weak_primitive", "UNRESOLVED", {"observation": "stdlib weak primitive call", "call": code})
        if callee == "new" and qualified:
            args = call.get("arg_codes") or []
            name = _literal_str(args[1] if len(args) > 1 else "")
            if name is not None and name.lower() in WEAK_HASH_NEW_NAMES:
                return Check("weak_primitive", "UNRESOLVED", {"observation": "stdlib weak primitive call", "call": code})
    if claim.cwe in WEAK_RANDOM_CWES and callee in RANDOM_CALLEES:
        mods = _module_aliases(text, "random")
        if any(code.startswith(f"{alias}.{callee}(") for alias in mods) or (
                callee in _from_imports(text, "random") and code.startswith(callee + "(")):
            return Check("weak_primitive", "UNRESOLVED", {"observation": "stdlib weak primitive call", "call": code})
    return Check("weak_primitive", "UNRESOLVED", {"observation": "not a tabled stdlib weak primitive", "call": code})


# --- effect_followup ----------------------------------------------------------------------
def effect_followup(witness: Witness) -> Check:
    flag = (witness.sink_call or {}).get("followup_exec")
    obs = {True: "compile result reaches exec/eval", False: "no static flow from compile result to exec/eval",
           None: "follow-up query unavailable"}[flag if flag in (True, False) else None]
    return Check("effect_followup", "UNRESOLVED", {"observation": obs, "witness": witness.status})


# --- redos --------------------------------------------------------------------------------
def _literal_str(code: str) -> str | None:
    try:
        value = ast.literal_eval(code.strip())
    except (ValueError, SyntaxError, MemoryError, RecursionError, TypeError):
        return None
    return value if isinstance(value, str) else None


def resolve_pattern(call: dict) -> tuple[str | None, int]:
    """Pattern + flags from the witness's Joern-resolved candidate codes; first string literal wins."""
    pattern = None
    for code in call.get("pattern_codes") or []:
        pattern = _literal_str(code)
        if pattern is not None:
            break
    flags = 0
    for code in call.get("flag_codes") or []:
        for part in str(code).replace(" ", "").split("|"):
            flags |= _FLAG_NAMES.get(part.split(".")[-1], 0)
    return pattern, flags


def _category_char(cat) -> str:
    name = str(cat)
    if "DIGIT" in name and "NOT" not in name:
        return "0"
    if "SPACE" in name and "NOT" not in name:
        return " "
    return "a"


def _repr_char(op, av) -> str | None:
    if op == sre_c.LITERAL:
        return chr(av)
    if op == sre_c.IN:
        for sub_op, sub_val in av:
            if sub_op == sre_c.LITERAL:
                return chr(sub_val)
            if sub_op == sre_c.RANGE:
                return chr(sub_val[0])
            if sub_op == sre_c.CATEGORY:
                return _category_char(sub_val)
    if op == sre_c.CATEGORY:
        return _category_char(av)
    if op == sre_c.ANY:
        return "a"
    return None


_REPEATS = tuple(x for x in (sre_c.MAX_REPEAT, sre_c.MIN_REPEAT, getattr(sre_c, "POSSESSIVE_REPEAT", None)) if x)


def pumps(parsed) -> list[str]:
    """Characters consumed by repeated sub-patterns (pump candidates), first-seen order, at most 3."""
    found: list[str] = []

    def walk(items, inside):
        for op, av in items:
            if op in _REPEATS:
                walk(av[2], True)
            elif op == sre_c.SUBPATTERN:
                walk(av[-1], inside)
            elif op == sre_c.BRANCH:
                for b in av[1]:
                    walk(b, inside)
            elif inside:
                ch = _repr_char(op, av)
                if ch is not None and ch not in found:
                    found.append(ch)

    walk(parsed, False)
    return found[:3]


def literal_prefix(parsed) -> str:
    out = []
    for op, av in parsed:
        if op == sre_c.LITERAL:
            out.append(chr(av))
        elif op != sre_c.AT:
            break
    return "".join(out)


@lru_cache(maxsize=1)
def _unshare_prefix() -> tuple[str, ...] | None:
    unshare = shutil.which("unshare")
    if not unshare:
        return None
    ok = subprocess.run([unshare, "--user", "--map-root-user", "--net", "true"], capture_output=True, check=False).returncode == 0
    return (unshare, "--user", "--map-root-user", "--net") if ok else None


def probe(pattern: str, flags: int, api: str, prefix: str, pump: str, suffix: str) -> dict | None:
    """Run one attack family. None when network isolation is unavailable (fail closed)."""
    iso = _unshare_prefix()
    if iso is None:
        return None
    arg = json.dumps({"pattern": pattern, "flags": flags, "api": api, "prefix": prefix, "pump": pump,
                      "suffix": suffix, "ns": list(NS), "repeats": REPEATS,
                      "cpu_s": int(PER_FAMILY_TIMEOUT_S) + 1, "as_bytes": 1 << 30})
    argv = [*iso, sys.executable, "-I", "-S", str(PROBE), arg]
    with tempfile.TemporaryDirectory(prefix="egv-redos-") as cwd:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                cwd=cwd, env={"PATH": "/usr/bin:/bin"}, start_new_session=True,
                                text=True)
        try:
            out, _ = proc.communicate(timeout=PER_FAMILY_TIMEOUT_S)
            timed_out = False
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
            timed_out = True
    timings, accepted = [], None
    for line in (out or "").splitlines():
        try:
            j = json.loads(line)
        except json.JSONDecodeError:
            continue
        timings = j.get("t", timings)
        accepted = j.get("accepted", accepted)
    complete = not timed_out and proc.returncode == 0 and len(timings) == len(NS)
    return {"timings": timings, "timed_out": timed_out, "complete": complete, "accepted": accepted,
            "rc": proc.returncode}


def classify(result: dict) -> str:
    """SUPERLINEAR | LINEAR | INCONCLUSIVE."""
    t = result["timings"]
    for (_, a), (_, b) in pairwise(t):
        if b >= SLOW_S and b >= GROWTH * max(a, 1e-6):
            return "SUPERLINEAR"
    if result["timed_out"]:
        killed_at = NS[len(t)] if len(t) < len(NS) else NS[-1]
        grew = len(t) >= 2 and t[-1][1] > 0.05 and t[-1][1] >= GROWTH * max(t[-2][1], 1e-6)
        return "SUPERLINEAR" if (killed_at <= EARLY_N or grew) else "INCONCLUSIVE"
    return "LINEAR" if result["complete"] else "INCONCLUSIVE"


def subject_index(api: str, form: str | None) -> int | None:
    """0-based positional index of the string being matched, for a verified stdlib ``re`` call form."""
    if form == "module":  # re.<api>(pattern, [repl,] string, ...)
        return 2 if api in ("sub", "subn") else 1
    if form == "compiled":  # <compiled>.<api>([repl,] string, ...)
        return 1 if api in ("sub", "subn") else 0
    return None


def redos(claim: Claim, witness: Witness) -> Check:
    call = witness.sink_call
    if not call:
        return Check("redos", "UNRESOLVED", {"why": "sink call not resolved in CPG"})
    pattern, flags = resolve_pattern(call)
    if pattern is None:
        return Check("redos", "UNRESOLVED", {"why": "pattern not a resolvable literal"})
    try:
        parsed = list(sre_parse.parse(pattern, flags))
    except Exception as exc:  # noqa: BLE001 - an invalid pattern is a fact, not a crash
        return Check("redos", "UNRESOLVED", {"why": f"pattern does not compile: {exc}"[:160]})
    api = claim.sink.callee
    form = call.get("regex_form")
    subject = subject_index(api, form)
    if subject is None:
        return Check("redos", "UNRESOLVED", {"why": f"not a verified stdlib re call (form={form})"})
    role_ok = witness.status == "ROLE_FLOW" and claim.sink.arg_index == subject
    families = []
    for pump in pumps(parsed) or ["a"]:
        for suffix in SUFFIXES:
            res = probe(pattern, flags, api, literal_prefix(parsed), pump, suffix)
            if res is None:
                return Check("redos", "UNRESOLVED", {"why": "network isolation unavailable (fail closed)"})
            kind = classify(res)
            families.append({"pump": pump, "suffix": suffix, "class": kind, "accepted": res["accepted"],
                             "timings": res["timings"][-3:]})
            if kind == "SUPERLINEAR":
                ev = {"pattern": pattern, "api": api, "families": families, "observation": "super-linear matching time"}
                if role_ok:
                    return Check("redos", "CONFIRMED", ev)
                return Check("redos", "UNRESOLVED", {**ev, "why": "attacker input not shown to reach the matched subject"})
    accepted = api in PREFIX_ACCEPTING and all(f["class"] == "LINEAR" and f["accepted"] is True for f in families)
    obs = ("no super-linear family; every attack string is accepted at the attack position by this prefix-accepting API"
           if accepted else "no super-linear family observed; forced rejection not excluded")
    return Check("redos", "UNRESOLVED", {"pattern": pattern, "api": api, "families": families, "observation": obs})


def run_checks(claim: Claim, witness: Witness, repo: Path) -> list[Check]:
    out = []
    for name in applicable(claim):
        if name == "redos":
            out.append(redos(claim, witness))
        elif name == "weak_primitive":
            out.append(weak_primitive(claim, witness, repo))
        elif name == "effect_followup":
            out.append(effect_followup(witness))
    return out
