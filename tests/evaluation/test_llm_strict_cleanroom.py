"""Strict clean room (EGV spec amendment EXP-0017 §보안 불변식, PITFALLS#측정-7): fail-closed parsing and room shape."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from evaluation.harnesses.egv import strict_room as sr

STARTUP = {"type": "item.completed", "item": {"id": "i0", "type": "error", "message": "Code Mode is unavailable"}}


def _stream(*events, completed=True) -> str:
    evs = [{"type": "thread.started"}, STARTUP, {"type": "turn.started"}, *events]
    if completed:
        evs.append({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 2}})
    return "\n".join(json.dumps(e) for e in evs)


MSG = {"type": "item.completed", "item": {"type": "agent_message", "text": '{"ok": true}'}}


def test_clean_stream_is_ok_and_startup_notice_is_benign():
    r = sr.parse_events(_stream(MSG), "", 0)
    assert r.ok and r.text == '{"ok": true}' and r.tokens == 12


def test_tool_item_counts_at_first_appearance():
    started = {"type": "item.started", "item": {"type": "command_execution", "command": "ls"}}
    r = sr.parse_events(_stream(started, MSG), "", 0)
    assert not r.ok and r.error == "TOOL_USE_DETECTED"


def test_in_turn_error_item_is_a_tool_attempt():
    err = {"type": "item.completed", "item": {"type": "error", "message": "code-mode host is disabled"}}
    assert sr.parse_events(_stream(err, MSG), "", 0).error == "TOOL_USE_DETECTED"


def test_router_line_in_stderr_is_a_tool_attempt():
    r = sr.parse_events(_stream(MSG), "ERROR codex_core::tools::router: error=x", 0)
    assert r.error == "TOOL_USE_DETECTED"


@pytest.mark.parametrize("stdout", [_stream(MSG, completed=False), _stream(MSG) + "\nnot json", _stream()])
def test_incomplete_malformed_or_empty_streams_fail(stdout):
    assert not sr.parse_events(stdout, "", 0).ok


def test_unknown_usage_stays_unknown():
    evs = [{"type": "turn.started"}, MSG, {"type": "turn.completed", "usage": {}}]
    assert sr.parse_events("\n".join(json.dumps(e) for e in evs), "", 0).tokens is None


def test_codex_args_disable_tools_and_user_config():
    args = sr.codex_args("m", "low")
    disabled = {args[i + 1] for i, a in enumerate(args) if a == "--disable"}
    assert {"shell_tool", "unified_exec", "code_mode_host", "hooks", "plugins"} <= disabled
    assert "--json" in args and "--ignore-user-config" in args and "--ignore-rules" in args


def test_room_requires_masks_and_existing_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, "codex_release_dir", lambda: tmp_path)
    with pytest.raises(sr.StrictRoomError):
        sr.room_argv(tmp_path / "c1", ())
    with pytest.raises(sr.StrictRoomError):
        sr.room_argv(tmp_path / "c2", (str(tmp_path / "missing"),))


def test_room_hides_home_and_uses_fresh_codex_home(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, "codex_release_dir", lambda: tmp_path / "rel")
    auth = tmp_path / "ch" / "auth.json"
    auth.parent.mkdir()
    auth.write_text("{}")
    monkeypatch.setenv("CODEX_HOME", str(auth.parent))
    argv, env = sr.room_argv(tmp_path / "call", (str(tmp_path),))
    joined = " ".join(argv)
    assert f"--tmpfs {Path.home()}" in joined and env["CODEX_HOME"].endswith(sr.ISO_NAME)
    assert f"--bind {auth} " in joined + " "
    with pytest.raises(sr.StrictRoomError):
        sr.room_argv(tmp_path / "call", (str(tmp_path),))  # call_dir must be fresh


def test_audit_rollout_flags_injection_and_forbidden_tools(tmp_path):
    d = tmp_path / "sessions" / "x"
    d.mkdir(parents=True)
    rows = [{"type": "world_state", "payload": {"state": {"agents_md": {"text": "AUTONOMOUS"}}}},
            {"type": "response_item", "payload": {"type": "additional_tools",
                                                  "tools": [{"name": "functions", "tools": [{"name": "exec_command"}]}]}}]
    (d / "r.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    assert sr.audit_rollout(tmp_path) == ["AGENTS_MD_INJECTED", "TOOL_OFFERED:exec_command"]
    assert sr.audit_rollout(tmp_path / "none") == ["ROLLOUT_COUNT=0"]


def test_prompt_goes_via_stdin_not_argv(tmp_path, monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"], seen["input"] = argv, kwargs.get("input")
        return subprocess.CompletedProcess(argv, 0, _stream(MSG), "")

    monkeypatch.setattr(sr, "room_argv", lambda call_dir, masks: (["bwrap"], {}))
    monkeypatch.setattr(sr, "audit_rollout", lambda call_dir: [])
    monkeypatch.setattr(subprocess, "run", fake_run)
    big = "x" * 300_000
    reply = sr.strict_llm(big, tmp_path / "c", ("/m",))
    assert reply.ok and seen["input"] == big and big not in seen["argv"] and seen["argv"][-1] == "-"


@pytest.mark.skipif(os.environ.get("EGV_CLEANROOM") != "1", reason="opt-in: EGV_CLEANROOM=1")
def test_preflight_canary_live(tmp_path):
    secret = Path.home() / f".egv-strict-probe-{os.getpid()}"
    secret.mkdir()
    (secret / "labels.json").write_text("{}")
    try:
        sr.preflight(tmp_path / "pre", (str(secret),))
        argv, env = sr.room_argv(tmp_path / "c", (str(secret),))
        assert subprocess.run([*argv, "ls", "-A", str(secret)], env=env, capture_output=True, check=False).returncode != 0
    finally:
        (secret / "labels.json").unlink()
        secret.rmdir()
