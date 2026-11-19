"""Regression locks for the second independent Codex re-review of WI-10 (after 9628ea18).

H   memory cap: ``ru_maxrss`` is a per-process peak, so two concurrent children of 53 MiB each passed a
    64 MiB cap although the tree held > 96 MiB. The adoption decision now rests on the *tree aggregate*
    (gate 1, sampled every 50 ms), with ``ru_maxrss`` kept only as a per-process lower bound (gate 2), and
    — where a delegated cgroup v2 subtree exists — on the kernel's gap-free scope accounting (gate 3).
D   endpoint boundary: a record with a readable ``hop_idx`` between the endpoints has no effect whatever its
    payload; a record whose ``hop_idx`` is absent or unreadable makes that flow's endpoints undeterminable,
    so exactly that flow is excluded (one ``MALFORMED_FLOW_RECORD``).
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from opencheck.graph.cpg import (
    PROVISIONAL_LIMITS,
    build_envelope_from_inventory,
)
from opencheck.graph.cpg import runner as runner_module
from opencheck.graph.cpg.runner import (
    JoernExecutor,
    _memory_breached,
    _PeakReport,
    _run,
)
from tests.graph.cpg.support import FakeExecutor, policies

# Re-review repro: two children, each touching 48 MiB of shared anonymous pages, alive together for 0.15 s.
TWO_CHILDREN = (
    "import mmap, os, time\npids = []\nfor _ in range(2):\n    pid = os.fork()\n    if pid == 0:\n"
    "        m = mmap.mmap(-1, 48 * 1024 * 1024)\n        for i in range(0, len(m), 4096): m[i] = 1\n"
    "        time.sleep(0.15)\n        os._exit(0)\n    pids.append(pid)\nfor pid in pids: os.waitpid(pid, 0)\n")
MIB = 1024


def run(script: str, tmp_path: Path, **kwargs):
    return _run([sys.executable, "-c", script], cwd=tmp_path, env={}, timeout_s=60, **kwargs)


@pytest.fixture
def blind_tree_watchdog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner_module, "_tree_rss_kib", lambda root: 0)


@pytest.fixture(scope="module")
def memory_cgroup() -> str:
    found = runner_module._memory_cgroup_runner()
    if found is None:
        pytest.skip("no delegated cgroup v2 subtree on this host (gate 3 unavailable; gates 1-2 still tested)")
    return found


# ----------------------------------------------------------------------------------- gate 1 tree aggregate

def test_rereview_repro_concurrent_children_over_the_cap_are_limit_exceeded(tmp_path: Path) -> None:
    uncapped = run(TWO_CHILDREN, tmp_path)
    # uncapped: no sampling, so peak_rss_mb is the per-process ru_maxrss — under the cap, as in the repro
    assert (uncapped.returncode, uncapped.limit_exceeded) == (0, None) and uncapped.peak_rss_mb < 64
    capped = run(TWO_CHILDREN, tmp_path, max_memory_mb=64)
    assert (capped.returncode, capped.limit_exceeded, capped.timed_out) == (None, "max_memory_mb", False)
    assert capped.peak_rss_mb > 64            # the tree aggregate that decided (killed as soon as it crossed)


def test_tree_within_the_cap_is_adopted(tmp_path: Path) -> None:
    result = run(TWO_CHILDREN, tmp_path, max_memory_mb=256)
    assert (result.returncode, result.limit_exceeded) == (0, None)
    assert 96 < result.peak_rss_mb <= 256     # telemetry reports the concurrent aggregate


def test_polling_interval_is_dense_enough_for_a_150ms_spike() -> None:
    assert runner_module._RSS_POLL_S <= 0.1   # was 0.5 s: a 0.15 s two-child spike fell between polls


def test_per_process_peak_alone_misses_the_concurrent_breach(tmp_path: Path, blind_tree_watchdog) -> None:
    """Documents why gate 1 exists: without the tree sample (and without gate 3) the repro is adopted."""
    result = run(TWO_CHILDREN, tmp_path, max_memory_mb=64)
    assert (result.returncode, result.limit_exceeded) == (0, None)


def _spawn_tree(tmp_path: Path) -> subprocess.Popen:
    """A group leader with two 48 MiB children; the second leaves the process group (``setsid``)."""
    ready = tmp_path / "ready"
    script = ("import mmap, os, sys, time\nfor leave in (False, True):\n    if os.fork() == 0:\n"
              "        if leave: os.setsid()\n        m = mmap.mmap(-1, 48 * 1024 * 1024)\n"
              "        for i in range(0, len(m), 4096): m[i] = 1\n"
              "        open(sys.argv[1] + str(int(leave)), 'w').close()\n        time.sleep(60)\n"
              "time.sleep(60)\n")
    proc = subprocess.Popen([sys.executable, "-c", script, str(ready)], start_new_session=True)
    deadline = time.monotonic() + 30
    while not (Path(f"{ready}0").exists() and Path(f"{ready}1").exists()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return proc


def test_tree_sample_sums_concurrent_members_including_a_descendant_that_left_the_group(tmp_path: Path) -> None:
    proc = _spawn_tree(tmp_path)
    try:
        assert runner_module._tree_rss_kib(proc.pid) > 96 * MIB
    finally:
        for pid in [int(p) for p in os.listdir("/proc") if p.isdigit()]:
            try:
                with open(f"/proc/{pid}/stat", "rb") as handle:
                    fields = handle.read().rsplit(b")", 1)[1].split()
                if int(fields[1]) == proc.pid:
                    os.kill(pid, signal.SIGKILL)
            except (OSError, ValueError):
                pass
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def test_tree_sample_of_a_vanished_root_is_zero_not_an_error() -> None:
    proc = subprocess.Popen(["true"])
    proc.wait()
    assert runner_module._tree_rss_kib(proc.pid) == 0


# ----------------------------------------------------------------------------------- gates 2-3 decision

@pytest.mark.parametrize(("report", "cgroup", "breached"), [
    (None, False, True),                                     # unreadable report: fail closed
    (_PeakReport(65 * MIB, None, None), False, True),        # gate 2: one process over the cap
    (_PeakReport(10 * MIB, None, None), False, False),
    (_PeakReport(10 * MIB, None, None), True, True),         # cgroup mode but scope unreadable: fail closed
    (_PeakReport(10 * MIB, 20 * MIB, None), True, True),
    (_PeakReport(10 * MIB, 20 * MIB, 1), True, True),        # gate 3: the kernel OOM-killed in the scope
    (_PeakReport(10 * MIB, 65 * MIB, 0), True, True),        # gate 3: scope peak over the cap
    (_PeakReport(10 * MIB, 64 * MIB, 0), True, False),       # at the cap is within it
])
def test_post_exit_memory_gates(report, cgroup: bool, breached: bool) -> None:
    assert _memory_breached(report, 64, cgroup) is breached


def test_cgroup_probe_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner_module.shutil, "which", lambda name: None)
    assert runner_module._memory_cgroup_runner() is None
    monkeypatch.setattr(runner_module.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(runner_module.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, b"max 0\n", b""))   # cap not applied
    assert runner_module._memory_cgroup_runner() is None


def test_host_limits_name_the_memory_gates_actually_applied(tmp_path: Path) -> None:
    executor = JoernExecutor(tmp_path / "missing", tmp_path / "jdk", isolate_network=False)
    limits = executor.host_limits(512)
    assert (limits["rss_watchdog_mb"], limits["rss_watchdog_poll_ms"], limits["cgroup_memory_max_mb"]) == (512, 50, None)
    executor._memory_cgroup = "/usr/bin/systemd-run"
    assert executor.host_limits(512)["cgroup_memory_max_mb"] == 512
    unset = executor.host_limits(None)                      # no cap => nothing applied => None, never 0
    assert (unset["rss_watchdog_mb"], unset["rss_watchdog_poll_ms"], unset["cgroup_memory_max_mb"]) == (None,) * 3


# ----------------------------------------------------------------------------------- gate 3 cgroup v2 (host-dependent)

def test_cgroup_scope_catches_the_repro_without_any_sampling(tmp_path: Path, memory_cgroup: str,
                                                             blind_tree_watchdog) -> None:
    result = run(TWO_CHILDREN, tmp_path, max_memory_mb=64, memory_cgroup=memory_cgroup)
    assert (result.returncode, result.limit_exceeded) == (None, "max_memory_mb")


def test_cgroup_scope_adopts_a_tree_within_the_cap(tmp_path: Path, memory_cgroup: str) -> None:
    result = run(TWO_CHILDREN, tmp_path, max_memory_mb=256, memory_cgroup=memory_cgroup)
    assert (result.returncode, result.limit_exceeded) == (0, None)


def test_cgroup_scope_keys_never_reach_the_target(tmp_path: Path, memory_cgroup: str) -> None:
    result = _run(["sh", "-c", "env"], cwd=tmp_path, env={"PATH": "/usr/bin:/bin"}, timeout_s=60,
                  max_memory_mb=64, memory_cgroup=memory_cgroup)
    assert result.returncode == 0 and "PATH=/usr/bin:/bin" in result.stdout
    assert not any(key in result.stdout for key in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "INVOCATION_ID"))


def test_cgroup_scope_needs_a_cap(tmp_path: Path, memory_cgroup: str) -> None:
    result = _run(["sh", "-c", "cat /proc/self/cgroup"], cwd=tmp_path, env={"PATH": "/usr/bin:/bin"}, timeout_s=60,
                  memory_cgroup=memory_cgroup)
    assert result.returncode == 0 and ".scope" not in result.stdout   # no cap => no scope, no gate 3


# ----------------------------------------------------------------------------------- D endpoint boundary

GOOD = ["a.py|2|s", "a.py|3|m", "a.py|4|k"]


def _envelope(workdir: Path, second: list[str]):
    def flows(src: Path, cls: str) -> str:
        lines = ["SRCN|0|1"] + [f"FLOWHOP|{cls}|0|{hop}|{rec}" for hop, rec in enumerate(GOOD)]
        lines += [f"FLOWHOP|{cls}|1|{rec}" for rec in second]
        return "\n".join(lines + ["OCDONE|flow"]) + "\n"
    return build_envelope_from_inventory(
        {"a.py": b"a\nrequest.args\nx = q\nexecute(x)\ny = q\n"}, policies=policies(),
        executor=FakeExecutor(flows=flows), workdir_base=workdir, limits=PROVISIONAL_LIMITS)


def _flows_and_gaps(workdir: Path, second: list[str]):
    (module,) = _envelope(workdir, second).projection.modules
    return module, {g.kind: g.count for g in module.coverage.gaps}


@pytest.mark.parametrize("middle", ["1|a.py|bogus", "1|a.py|3|extra|pipes", "1|a.py", "1|", "1|a.py|-3|m",
                                    "1|other.py|3|m"])
def test_readable_intermediate_hop_has_no_effect_whatever_its_payload(tmp_path: Path, middle: str) -> None:
    clean = _envelope(tmp_path, ["0|a.py|2|s", "1|a.py|3|m", "2|a.py|4|k"]).projection
    noisy = _envelope(tmp_path, ["0|a.py|2|s", middle, "2|a.py|4|k"]).projection
    assert noisy.projection_id == clean.projection_id
    assert "MALFORMED_FLOW_RECORD" not in {g.kind for g in noisy.modules[0].coverage.gaps}


@pytest.mark.parametrize("broken", ["x|a.py|3|m", "-1|a.py|3|m", "01|a.py|3|m", "|a.py|3|m", "1x|a.py|3|m"])
def test_unreadable_hop_index_excludes_exactly_that_flow(tmp_path: Path, broken: str) -> None:
    module, gaps = _flows_and_gaps(tmp_path, ["0|a.py|2|s", broken, "2|a.py|4|k"])
    assert len(module.flows) == 1 and gaps["MALFORMED_FLOW_RECORD"] == 1   # flow 0 kept, flow 1 out


def test_absent_hop_index_makes_that_flow_undeterminable(tmp_path: Path) -> None:
    """``FLOWHOP|<class>|0`` names flow 0 but no hop: it might be the sink, so flow 0 is not adopted.

    (Previously such a line was counted as unattributable and the flow was still adopted from its other
    records — inconsistent with an unreadable ``hop_idx``, which excluded it.)"""
    def flows(src: Path, cls: str) -> str:
        lines = ["SRCN|0|1"] + [f"FLOWHOP|{cls}|0|{hop}|{rec}" for hop, rec in enumerate(GOOD)]
        return "\n".join([*lines, f"FLOWHOP|{cls}|0", "OCDONE|flow"]) + "\n"
    env = build_envelope_from_inventory(
        {"a.py": b"a\nrequest.args\nx = q\nexecute(x)\ny = q\n"}, policies=policies(),
        executor=FakeExecutor(flows=flows), workdir_base=tmp_path, limits=PROVISIONAL_LIMITS)
    (module,) = env.projection.modules
    assert module.flows == () and {g.kind: g.count for g in module.coverage.gaps}["MALFORMED_FLOW_RECORD"] == 1


@pytest.mark.parametrize("broken_endpoint", [["0|a.py|bogus", "1|a.py|3|m", "2|a.py|4|k"],
                                             ["0|a.py|2|s", "1|a.py|3|m", "2|a.py|bogus"],
                                             ["1|a.py|3|m", "2|a.py|4|k"]])
def test_damaged_endpoint_excludes_exactly_that_flow(tmp_path: Path, broken_endpoint: list[str]) -> None:
    module, gaps = _flows_and_gaps(tmp_path, broken_endpoint)
    assert len(module.flows) == 1 and gaps["MALFORMED_FLOW_RECORD"] == 1
