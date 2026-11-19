"""08-T0 — the clean-room boundary signal type (design 08 §4.6). No LLM."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from opencheck.agents.prompt_common import CleanRoomBreach

AGENTS_DIR = Path(__file__).resolve().parents[2] / "src/opencheck/agents"


def test_08t0_breach_is_not_an_exception() -> None:
    assert issubclass(CleanRoomBreach, BaseException)
    assert not issubclass(CleanRoomBreach, Exception)
    caught_by_exception = False
    with pytest.raises(CleanRoomBreach) as info:
        try:
            raise CleanRoomBreach("SURFACE", "SURFACE:AGENTS_MD_INJECTED", phase="critique", call_index=2)
        except Exception:  # noqa: BLE001 — the agents' failure handlers look like this; they must not catch it
            caught_by_exception = True
    assert not caught_by_exception
    assert (info.value.code, info.value.phase, info.value.call_index) == ("SURFACE", "critique", 2)


def test_08t0_breach_fields_are_validated() -> None:
    assert len(CleanRoomBreach("TOOL_USE_DETECTED", "x" * 900, phase="p", call_index=1).detail) == 500
    for kwargs in ({"code": "TIMEOUT"}, {"call_index": 0}, {"call_index": True}, {"phase": ""}):
        args = {"code": "SURFACE", "detail": "d", "phase": "p", "call_index": 1, **kwargs}
        with pytest.raises(ValueError):
            CleanRoomBreach(args["code"], args["detail"], phase=args["phase"], call_index=args["call_index"])


def test_08t0_agents_never_catch_base_exception() -> None:
    # Only the Orchestrator's single stop handler catches CleanRoomBreach (by name). No agent module may swallow it
    # with ``except BaseException`` or a bare ``except:``.
    for path in sorted(AGENTS_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"except\s+BaseException\b", text), path.name
        assert not re.search(r"except\s*:", text), path.name
