"""Strict clean room for analysis-model calls (EGV spec amendment EXP-0017 §보안 불변식; PITFALLS#측정-7).

The legacy room (``llm.cleanroom_prefix``) masked three directories but left the model's shell/JS tools on, the rest of
HOME readable and the user's global AGENTS.md / hooks / plugins injected. This room is fail-closed by construction:

* the whole HOME, ``/tmp``, ``/var/tmp``, ``/mnt`` (+ caller masks, files or dirs, which must exist) are hidden;
* codex runs from its own release directory with a fresh per-call ``CODEX_HOME`` (``call_dir``) that holds nothing
  but a bind of the real ``auth.json`` — no config, AGENTS.md, skills, memories, sessions or plugins;
* shell / JS code mode / hooks / plugins / apps / browser / goals are disabled and user config + rules are ignored;
* the ``--json`` event stream is audited (any tool item at first appearance, any in-turn error, any tools-router line,
  malformed JSONL or a missing ``turn.completed`` fails the call), and the call's own rollout file is audited for the
  effective tool inventory and injected instructions.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .llm import EFFORT, MODEL, TIMEOUT_S, LlmReply

DISABLED_FEATURES = ("shell_tool", "unified_exec", "code_mode_host", "hooks", "plugins", "apps", "browser_use",
                     "computer_use", "goals", "skill_search", "skill_mcp_dependency_install")
HIDDEN_ROOTS = ("/tmp", "/var/tmp", "/mnt", "/media", "/Docker", "/run/user", "/srv")
ISO_NAME = ".oc-strict-codex-home"
# Tool names a model could use to reach outside the prompt. The inventory must contain none of them.
FORBIDDEN_TOOLS = ("exec_command", "shell", "apply_patch", "write_stdin", "view_image", "web_search", "read_file",
                   "list_dir", "grep_files")
FORBIDDEN_CONTEXT = ("<omx", "OMX:AGENTS", "AUTONOMOUS CODING AGENT", "# AGENTS.md instructions")
_ROUTER = "codex_core::tools::router"


class StrictRoomError(RuntimeError):
    pass


def real_codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def codex_release_dir() -> Path:
    exe = shutil.which("codex")
    if not exe:
        raise StrictRoomError("codex not found")
    return Path(exe).resolve().parent.parent


def codex_args(model: str, effort: str) -> list[str]:
    args = ["exec", "--json", "--ignore-user-config", "--ignore-rules", "--sandbox", "read-only",
            "--skip-git-repo-check", "--model", model, "-c", f'model_reasoning_effort="{effort}"',
            "-c", 'web_search="disabled"']
    for feature in DISABLED_FEATURES:
        args += ["--disable", feature]
    return args


def room_argv(call_dir: Path, masks: tuple[str, ...]) -> tuple[list[str], dict[str, str]]:
    """bwrap argv + env for one call. Raises StrictRoomError (fail-closed) on any unmet precondition."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise StrictRoomError("bwrap unavailable")
    if not masks:
        raise StrictRoomError("caller masks are mandatory (corpus, labels)")
    home, release, auth = Path.home(), codex_release_dir(), real_codex_home() / "auth.json"
    if not auth.is_file():
        raise StrictRoomError("auth.json missing")
    call_dir.mkdir(parents=True, exist_ok=True)
    if any(call_dir.iterdir()):
        raise StrictRoomError("call_dir must be fresh")
    (call_dir / "auth.json").touch()
    iso = home / ISO_NAME
    argv = [bwrap, "--die-with-parent", "--unshare-pid", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for root in (*HIDDEN_ROOTS, str(home)):
        if Path(root).is_dir():
            argv += ["--tmpfs", root]
    for m in masks:  # outside HOME they still need explicit hiding; inside HOME they are already gone
        p = Path(m)
        if not p.exists():
            raise StrictRoomError(f"mask does not exist: {m}")
        if home not in p.resolve().parents and p.resolve() != home:
            argv += ["--tmpfs", str(p)] if p.is_dir() else ["--ro-bind", "/dev/null", str(p)]
    resolv = Path("/etc/resolv.conf").resolve()  # WSL: /mnt/wsl/resolv.conf lives under a hidden root
    if resolv != Path("/etc/resolv.conf") and resolv.is_file():
        argv += ["--ro-bind", str(resolv), str(resolv)]
    argv += ["--ro-bind", str(release), str(release), "--bind", str(call_dir), str(iso),
             "--bind", str(auth), str(iso / "auth.json"), "--chdir", "/tmp"]
    env = {"PATH": f"{release / 'bin'}:/usr/bin:/bin", "HOME": str(home), "CODEX_HOME": str(iso), "LANG": "C.UTF-8"}
    return argv, env


def preflight(call_dir: Path, masks: tuple[str, ...]) -> None:
    """Canary: inside the room HOME holds only the iso home, hidden roots are empty and no mask is readable."""
    argv, env = room_argv(call_dir, masks)
    home = str(Path.home())
    release_top = codex_release_dir().relative_to(Path.home()).parts[0] if Path.home() in codex_release_dir().parents else ""
    allowed = " ".join(sorted({ISO_NAME, release_top} - {""}))
    checks = [f'test "$(ls -A {home} | sort | tr "\\n" " " | sed "s/ $//")" = "{allowed}"',
              *(f'test -z "$(find {r} -type f ! -path {Path("/etc/resolv.conf").resolve()} 2>/dev/null)"' for r in HIDDEN_ROOTS)]
    checks += [f'! cat "{m}" >/dev/null 2>&1 || test ! -s "{m}"' if not Path(m).is_dir() else f'test -z "$(ls -A {m} 2>/dev/null)"'
               for m in masks]
    p = subprocess.run([*argv, "sh", "-c", " && ".join(checks)], env=env, capture_output=True, text=True, check=False)
    for f in call_dir.iterdir():
        f.unlink()
    if p.returncode != 0:
        raise StrictRoomError(f"preflight failed: {p.stderr.strip()[:200]}")


def parse_events(stdout: str, stderr: str, returncode: int) -> LlmReply:
    text, tokens, tool_calls, problems = "", None, stderr.count(_ROUTER), []
    started = completed = False
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            problems.append("MALFORMED_EVENT")
            continue
        kind = event.get("type")
        if kind == "turn.started":
            started = True
        elif kind == "turn.completed":
            completed = True
            usage = event.get("usage") or {}
            if "input_tokens" in usage and "output_tokens" in usage:
                tokens = (tokens or 0) + int(usage["input_tokens"]) + int(usage["output_tokens"])
        elif kind in {"item.started", "item.updated", "item.completed"}:
            item = event.get("item") or {}
            itype = item.get("type")
            if itype == "agent_message":
                if kind == "item.completed":
                    text = item.get("text") or ""
            elif itype == "reasoning":
                pass
            elif itype == "error" and not started:
                pass  # startup notice (e.g. "Code Mode is unavailable"), emitted before the turn begins
            else:
                tool_calls += 1
        elif kind in {"error", "turn.failed"}:
            problems.append(kind.upper().replace(".", "_"))
    if tool_calls:
        return LlmReply(text, tokens, False, "TOOL_USE_DETECTED", tool_calls)
    if problems or not completed or returncode != 0 or not text:
        return LlmReply(text, tokens, False, (problems or [f"PROTOCOL rc={returncode} completed={completed}"])[0])
    return LlmReply(text, tokens, True)


def audit_rollout(call_dir: Path) -> list[str]:
    """Problems in the call's own rollout: forbidden tools offered, host instructions injected, or no rollout."""
    files = list((call_dir / "sessions").rglob("*.jsonl"))
    if len(files) != 1:
        return [f"ROLLOUT_COUNT={len(files)}"]
    problems = []
    for line in files[0].read_text(errors="replace").splitlines():
        try:
            o = json.loads(line)
        except json.JSONDecodeError:
            continue
        p = o.get("payload") or {}
        if o.get("type") == "world_state" and ((p.get("state") or {}).get("agents_md") or {}).get("text"):
            problems.append("AGENTS_MD_INJECTED")
        if o.get("type") == "response_item" and p.get("type") == "additional_tools":
            names = {t.get("name") for ns in p.get("tools", []) for t in (ns.get("tools") or [ns])}
            problems += [f"TOOL_OFFERED:{n}" for n in sorted(names & set(FORBIDDEN_TOOLS))]
        if o.get("type") == "response_item" and p.get("type") == "message" and p.get("role") in {"developer", "user"}:
            text = "".join(x.get("text", "") for x in p.get("content", []) if isinstance(x, dict))
            problems += [f"CONTEXT:{m}" for m in FORBIDDEN_CONTEXT if m in text]
    return sorted(set(problems))


def strict_llm(prompt: str, call_dir: Path, masks: tuple[str, ...], *, model: str = MODEL, effort: str = EFFORT,
               timeout_s: int = TIMEOUT_S) -> LlmReply:
    try:
        argv, env = room_argv(call_dir, masks)
    except StrictRoomError as e:
        return LlmReply("", None, False, f"CLEANROOM_UNAVAILABLE: {e}")
    try:
        # prompt via stdin ("-"): a single argv string is capped at MAX_ARG_STRLEN (128 KiB) and large files exceed it
        p = subprocess.run([*argv, "codex", *codex_args(model, effort), "-C", "/tmp", "-"], env=env, input=prompt,
                           capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        return LlmReply("", None, False, "TIMEOUT")
    finally:
        (call_dir / "auth.json").unlink(missing_ok=True)  # mount target only; never keep a credential copy
    reply = parse_events(p.stdout or "", p.stderr or "", p.returncode)
    surface = audit_rollout(call_dir)
    if surface and reply.error != "TOOL_USE_DETECTED":
        return LlmReply(reply.text, reply.tokens, False, "SURFACE:" + ",".join(surface), reply.tool_calls)
    return reply
