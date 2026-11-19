"""Shared prompt/parse primitives for the static-domain agents (Analysis, Critique).

These were originally private to ``analysis.py``; Critique reached into them, coupling the two agents. They are
the deterministic, agent-neutral parts of talking to an injected LLM — the clean-room reply shape, the escaping that
neutralises repository bytes so they cannot fake a line break or a prompt-structure marker (the renderer itself is
``core.metered_view``, design 08 §4.3), and the strict single-JSON-value decode (fence-stripped, duplicate-key-rejecting).
Nothing here is specific to either agent's role, threat model, or output schema, so both import it instead of
one importing the other.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, Literal, Protocol, get_args


class LlmReplyLike(Protocol):
    """Structural view of the clean-room reply (``evaluation/.../llm.py`` ``LlmReply``) — no src→evaluation import."""

    @property
    def text(self) -> str: ...

    @property
    def ok(self) -> bool: ...

    @property
    def error(self) -> str: ...


LlmFn = Callable[[str], LlmReplyLike]


# ------------------------------------------------------------------------------------------ clean-room breach

BreachCode = Literal["SURFACE", "TOOL_USE_DETECTED"]


class CleanRoomBreach(BaseException):
    """A clean-room boundary event (the model tried a tool, or forbidden context was injected) — design 08 §4.6.

    Raised only by the runner adapter that receives the strict_room reply, after it recorded the call. It derives from
    ``BaseException`` on purpose: the agents' ``except Exception`` failure handlers (retain / re-request / ``failed``)
    must NOT fold it into an ordinary failure. The single place that catches it is the Orchestrator's stop handler.
    """

    def __init__(self, code: BreachCode, detail: str, *, phase: str, call_index: int) -> None:
        if code not in get_args(BreachCode):
            raise ValueError(f"unknown breach code {code!r}")
        if not isinstance(phase, str) or not phase:
            raise ValueError("phase must be a non-empty str")
        if not isinstance(call_index, int) or isinstance(call_index, bool) or call_index < 1:
            raise ValueError(f"call_index must be an int >= 1, got {call_index!r}")
        detail = str(detail)[:500]
        super().__init__(f"{code}: {detail}")
        self.code: BreachCode = code
        self.detail = detail
        self.phase = phase
        self.call_index = call_index


# ------------------------------------------------------------------------------------------------- decoding

_FENCE = re.compile(r"\A```(?:json)?[ \t]*\n(?P<body>.*)\n```\Z", re.DOTALL)


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """``json.loads`` keeps the LAST duplicate key, which would silently erase an earlier value (e.g. a second
    ``"candidates"`` emptying the first) — reject duplicates at every nesting level instead."""
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj
