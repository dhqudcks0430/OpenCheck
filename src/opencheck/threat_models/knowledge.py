"""Knowledge loader — the per-agent harness text (design 02 §4.6, task 02-T7).

``load_harness(role)`` reads the packaged ``agents/harness/<role>.md`` (UTF-8) for the Analysis, Critique and REFINE
calls. Callers (the runners, tests) read the text and inject it; the pipeline never reads a harness itself (07 §4.3).
Fail-closed before any LLM call: an unknown role, a missing / unreadable file, undecodable bytes or an empty /
whitespace-only file raise ``KnowledgeError``. File I/O stays inside the package directory. This module imports nothing
outside ``opencheck.threat_models`` / ``opencheck.contracts`` (architecture rule), so it locates the harness directory
by path, not by importing ``opencheck.agents``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, get_args

HarnessRole = Literal["analysis", "critique", "refine"]
KnowledgeErrorCode = Literal["HARNESS_ROLE_UNKNOWN", "HARNESS_MISSING", "HARNESS_UNDECODABLE", "HARNESS_EMPTY"]

HARNESS_DIR = Path(__file__).resolve().parents[1] / "agents" / "harness"


class KnowledgeError(Exception):
    """A typed, fail-closed knowledge-loading error. ``code`` is one of ``KnowledgeErrorCode``."""

    def __init__(self, code: KnowledgeErrorCode, detail: str = "") -> None:
        super().__init__(f"{code}: {detail[:160]}" if detail else code)
        self.code: KnowledgeErrorCode = code


def load_harness(role: str, *, harness_dir: Path = HARNESS_DIR) -> str:
    """The harness text for ``role`` — the exact file bytes decoded as UTF-8 (no normalization)."""
    if role not in get_args(HarnessRole):
        raise KnowledgeError("HARNESS_ROLE_UNKNOWN", repr(role))
    path = harness_dir / f"{role}.md"
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise KnowledgeError("HARNESS_MISSING", f"{role}: {type(exc).__name__}") from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise KnowledgeError("HARNESS_UNDECODABLE", role) from None
    if not text.strip():
        raise KnowledgeError("HARNESS_EMPTY", role)
    return text
