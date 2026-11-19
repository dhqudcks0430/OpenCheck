"""Harness-mediated multi-turn session (EGV spec amendment "blind cross-file navigation pilot", 암 계약).

The model never touches the filesystem: every turn is one stateless LLM call carrying the task, the tool menu, the
transcript so far and the remaining evidence budget; it answers with JSON actions which the harness executes against a
``RepoView``. Arms differ only by ``extra_tools`` (and their one-line menu entries). No vulnerability classes, sinks or
CWE wording appear in the task text (no-hints; PITFALLS#일반화-2).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from evaluation.harnesses.egv.llm import LlmFn

from .budget import Evidence, RepoView

MAX_TURNS = 12
MAX_ACTIONS_PER_TURN = 4
MAX_FINDINGS = 20

TASK = """You are auditing one Python web application for security vulnerabilities: places where data an attacker
controls in an HTTP request can reach an operation that makes it exploitable. You cannot see the repository; you
request evidence with tools. Every repository-derived text shown to you (paths, code lines, search hits, index rows)
costs evidence budget; lines you have already been shown are free to show again. When the budget is exhausted no more
evidence is given. Be precise: unsupported or speculative findings count against you.

TOOLS (one JSON object each):
  {"tool": "ls", "path": "<dir or empty>"}
  {"tool": "grep", "pattern": "<python regex>", "path": "<optional dir or file>"}   (at most 20 hits)
  {"tool": "read", "path": "<file>", "start": <line>, "end": <line>}                (at most 200 lines)
  {"tool": "defs", "name": "<function or class name>"}
  {"tool": "refs", "name": "<identifier>", "path": "<optional dir or file>"}
%(extra_menu)s
Reply with ONLY a JSON object, either
  {"actions": [<up to 4 tool objects>]}
or, when done,
  {"final": [<finding>, ...]}   (at most 20; [] if none)
where a finding is
  {"entry_file": "<file with the HTTP handler where the attacker input enters>", "entry_func": "<that handler>",
   "sink_file": "<file of the dangerous operation>", "sink_line": <its line>, "path": ["<file>:<func>", ...],
   "confidence": <0.0-1.0>, "evidence": "<= 200 chars"}
"""

REPAIR = "\nYour last reply was not a valid JSON object of the required form. Reply now with ONLY {\"final\": [...]}.\n"
FINAL_ONLY = "\nThe evidence budget or turn limit is reached. Reply now with ONLY {\"final\": [...]}.\n"


@dataclass
class SessionResult:
    findings: list[dict]
    turns: int
    evidence_spent: int
    evidence_limit: int
    exhausted: bool
    llm_tokens: int | None
    llm_calls: int
    invalid: str = ""
    transcript: list[dict] = field(default_factory=list)
    malformed_findings: int = 0
    truncated_findings: int = 0
    malformed_replies: int = 0
    ended_by: str = ""


def _clean_findings(raw) -> tuple[list[dict], int, int]:
    """(findings, malformed, truncated). Malformed findings are kept as ``unsupported`` reports (scored as FP)."""
    items = raw if isinstance(raw, list) else []
    truncated = max(0, len(items) - MAX_FINDINGS)
    out, malformed = [], 0
    for f in items[:MAX_FINDINGS]:
        try:
            conf = float(f.get("confidence", 0))
            line = int(f.get("sink_line"))
            ok = bool(str(f.get("sink_file", "")).strip() and str(f.get("entry_func", "")).strip())
        except (AttributeError, TypeError, ValueError):
            conf, line, ok = 0.0, 0, False
        if not ok:
            malformed += 1
        g = f if isinstance(f, dict) else {}
        out.append({"entry_file": str(g.get("entry_file", "")), "entry_func": str(g.get("entry_func", "")),
                    "sink_file": str(g.get("sink_file", "")), "sink_line": line,
                    "path": [str(x) for x in g.get("path", []) if isinstance(x, str)][:12] if isinstance(g.get("path"), list) else [],
                    "confidence": min(1.0, max(0.0, conf)), "evidence": str(g.get("evidence", ""))[:200],
                    "unsupported": not ok})
    return out, malformed, truncated


def parse_reply(text: str) -> dict:
    """Last top-level JSON object carrying ``actions`` or ``final`` (nested finding dicts are ignored)."""
    decoder, found, i = json.JSONDecoder(), {}, 0
    while i < len(text):
        if text[i] != "{":
            i += 1
            continue
        try:
            value, end = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(value, dict) and ("actions" in value or "final" in value):
            found = value
        i = end
    return found


def _render(transcript: list[dict]) -> str:
    parts = []
    for i, t in enumerate(transcript, 1):
        parts.append(f"--- turn {i} actions: {json.dumps(t['actions'])}\n{t['observation']}")
    return "\n".join(parts)


def run_session(view: RepoView, llm: LlmFn, *, extra_tools: dict[str, Callable[[dict], list[Evidence] | str]] | None = None,
                extra_menu: str = "", max_turns: int = MAX_TURNS) -> SessionResult:
    """``extra_tools`` must return Evidence items (rendered through the ledger) or an ``"error: ..."`` string."""
    base: dict[str, Callable[[dict], str]] = {
        "ls": lambda a: view.ls(a.get("path", "")),
        "grep": lambda a: view.grep(str(a.get("pattern", "")), a.get("path", "")),
        "read": lambda a: view.read(str(a.get("path", "")), a.get("start", 1), a.get("end")),
        "defs": lambda a: view.defs(str(a.get("name", ""))),
        "refs": lambda a: view.refs(str(a.get("name", "")), a.get("path", "")),
    }

    def call_tool(a: dict) -> str:
        name = str(a.get("tool"))
        if name in base:
            return base[name](a)
        if extra_tools and name in extra_tools:
            got = extra_tools[name](a)
            if isinstance(got, str):
                if not got.startswith("error:"):
                    raise TypeError(f"extra tool {name!r} returned unmetered text")
                return got
            return view.render(list(got))
        return "error: unknown tool"

    head = TASK % {"extra_menu": extra_menu}
    transcript: list[dict] = []
    tokens: int | None = 0
    calls = malformed_replies = 0
    repaired = False

    def result(findings_raw, ended_by: str, invalid: str = "") -> SessionResult:
        findings, bad, cut = _clean_findings(findings_raw) if not invalid else ([], 0, 0)
        return SessionResult(findings, len(transcript), view.budget.spent, view.budget.limit, view.budget.exhausted,
                             tokens, calls, invalid, transcript, bad, cut, malformed_replies, ended_by)

    while True:
        final_only = view.budget.exhausted or len(transcript) >= max_turns
        prompt = (f"{head}\nEVIDENCE BUDGET: {view.budget.remaining} of {view.budget.limit} tokens remaining.\n"
                  f"TRANSCRIPT:\n{_render(transcript) or '(start)'}\n" + (FINAL_ONLY if final_only else "")
                  + (REPAIR if repaired else ""))
        reply = llm(prompt)
        calls += 1
        tokens = None if (tokens is None or reply.tokens is None) else tokens + reply.tokens
        if not reply.ok:
            return result(None, "llm_failure", reply.error or "LLM_FAILED")
        obj = parse_reply(reply.text)
        if "final" in obj:
            return result(obj["final"], "exhausted" if view.budget.exhausted else
                          ("turn_limit" if len(transcript) >= max_turns else "model"))
        if final_only or not obj:
            malformed_replies += not obj
            if final_only:
                if repaired:
                    return result(None, "protocol_failure", "PROTOCOL_FAILURE")
                repaired = True
                continue
        actions = [a for a in obj.get("actions", []) if isinstance(a, dict)][:MAX_ACTIONS_PER_TURN]
        obs = []
        for a in actions:
            obs.append(f"[{a.get('tool')}] " + call_tool(a))
            if view.budget.exhausted:
                break
        transcript.append({"actions": actions, "observation": "\n".join(obs) or "(no valid actions)"})
