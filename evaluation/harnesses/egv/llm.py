"""LLM boundary (spec §4.4, §7-3): codex exec in a bwrap clean room, read-only sandbox, no API key, stdin closed.

``LlmFn`` is injectable so tests never call a provider.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

MODEL = "gpt-5.6-luna"
EFFORT = "medium"
TIMEOUT_S = 600


@dataclass(frozen=True)
class LlmReply:
    text: str
    tokens: int | None
    ok: bool
    error: str = ""
    tool_calls: int = 0


LlmFn = Callable[[str], LlmReply]


REPO_ROOT = Path(__file__).resolve().parents[3]
CLEANROOM_MASKS = ("/tmp", "/var/tmp", str(REPO_ROOT / "results"))


@lru_cache(maxsize=1)
def cleanroom_prefix() -> tuple[str, ...] | None:
    """bubblewrap view (spec §7-3): / read-only, HOME writable (codex state), label locations masked by tmpfs."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        return None
    argv = [bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--bind", str(Path.home()), str(Path.home())]
    for mask in CLEANROOM_MASKS:
        argv += ["--tmpfs", mask]
    argv += ["--chdir", "/tmp"]
    check = " && ".join(f'test -z "$(ls -A {m})"' for m in CLEANROOM_MASKS)
    probe = subprocess.run([*argv, "sh", "-c", check], capture_output=True, check=False)
    return tuple(argv) if probe.returncode == 0 else None


def codex_llm(prompt: str, *, model: str = MODEL, effort: str = EFFORT, timeout_s: int = TIMEOUT_S,
              require_cleanroom: bool = False) -> LlmReply:
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    room = cleanroom_prefix()
    if room is None and require_cleanroom:
        return LlmReply("", None, False, "CLEANROOM_UNAVAILABLE")
    base = ["codex", "exec", "-c", f'model_reasoning_effort="{effort}"', "--model", model, "--sandbox", "read-only",
            "--skip-git-repo-check"]
    with tempfile.TemporaryDirectory(prefix="egv-llm-") as cwd:
        argv = [*room, *base, "-C", "/tmp", prompt] if room else [*base, "-C", cwd, prompt]
        try:
            p = subprocess.run(argv, check=False, capture_output=True, text=True, timeout=timeout_s,
                               stdin=subprocess.DEVNULL, env=env)
        except subprocess.TimeoutExpired:
            return LlmReply("", None, False, "TIMEOUT")
    m = re.search(r"tokens used\s*\n\s*([\d,]+)", p.stderr or "")
    tokens = int(m.group(1).replace(",", "")) if m else None
    return LlmReply(p.stdout or "", tokens, p.returncode == 0, "" if p.returncode == 0 else f"rc={p.returncode}")


def last_json(text: str, want: type):
    """Last JSON value of the wanted type (list or dict) in ``text``; None if absent."""
    decoder = json.JSONDecoder()
    found = None
    for i, ch in enumerate(text):
        if ch not in "[{":
            continue
        try:
            value, _ = decoder.raw_decode(text[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, want):
            found = value
    return found
