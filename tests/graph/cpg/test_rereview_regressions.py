"""Regression locks for the independent Codex *re*-review of WI-10 (after 342a643b).

H1  memory cap: the adoption decision rests on the kernel-tracked peak RSS of the Joern process tree, so a
    breach between two watchdog polls, or through mmap pages that RLIMIT_DATA does not cover, still fails
    the build closed (and the parent interpreter's RSS is never counted against the target).
H2  max_loc / max_cpg_bytes: a configured positive cap is enforced (never "set but ignored").
D   determinism: a malformed or varying *intermediate* FLOWHOP record never changes flow adoption,
    flow_id, gaps or projection_id (endpoints-only contract); a malformed endpoint excludes only its flow.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

from opencheck.graph.cpg import (
    PROVISIONAL_LIMITS,
    build_envelope_from_inventory,
    build_stage_i_view,
    projection_bytes,
)
from opencheck.graph.cpg import runner as runner_module
from opencheck.graph.cpg.projection import endpoint_flows
from opencheck.graph.cpg.queries import flow_query
from opencheck.graph.cpg.runner import ProcessResult, _run
from tests.graph.cpg.support import (
    PY_CLASS,
    FakeExecutor,
    mutate,
    policies,
    python_policy,
    rejection,
)

SRC = {"a.py": b"a\nrequest.args\nx = q\nexecute(x)\ny = q\n"}          # 5 LOC
MIXED = {"svc/pyproject.toml": b"[x]\n", "svc/a.py": b"x\ny\n", "web/package.json": b"{}\n", "web/a.js": b"x\ny\n"}
MMAP_READ = ("import mmap, sys\nf = open(sys.argv[1], 'rb')\nm = mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ)\n"
             "print(sum(m[i] for i in range(0, len(m), 4096)))")


@pytest.fixture
def workdir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("w")


@pytest.fixture
def blob(tmp_path: Path) -> Path:
    path = tmp_path / "blob"
    path.write_bytes(b"\x01" * (150 * 1024 * 1024))   # file pages: outside RLIMIT_DATA, inside RSS
    return path


@pytest.fixture
def blind_watchdog(monkeypatch: pytest.MonkeyPatch) -> None:
    """The watchdog never sees the breach (it falls between two polls)."""
    monkeypatch.setattr(runner_module, "_RSS_POLL_S", 3600.0)
    monkeypatch.setattr(runner_module, "_tree_rss_kib", lambda root: 0)


def emit(*paths: list[str]):
    def flows(src: Path, cls: str) -> str:
        lines = ["SRCN|0|1"]
        for flow, path in enumerate(paths):
            lines += [f"FLOWHOP|{cls}|{flow}|{hop}|{rec}|code{hop}" for hop, rec in enumerate(path)]
        return "\n".join(lines + ["OCDONE|flow"]) + "\n"
    return flows


def envelope(workdir: Path, inventory=SRC, executor=None, **limits):
    return build_envelope_from_inventory(
        inventory, policies=policies(), executor=executor or FakeExecutor(), workdir_base=workdir,
        limits=PROVISIONAL_LIMITS.model_copy(update=limits))


# ----------------------------------------------------------------------------------- H1 kernel peak RSS

def test_mmap_breach_that_exits_between_polls_is_limit_exceeded(tmp_path: Path, blob: Path, blind_watchdog) -> None:
    """Re-review repro: 64 MiB cap, 150 MiB mmap read, exit 0 before the next poll => was adopted."""
    uncapped = _run([sys.executable, "-c", MMAP_READ, str(blob)], cwd=tmp_path, env={}, timeout_s=60)
    assert (uncapped.returncode, uncapped.limit_exceeded) == (0, None) and uncapped.peak_rss_mb > 150
    capped = _run([sys.executable, "-c", MMAP_READ, str(blob)], cwd=tmp_path, env={}, timeout_s=60, max_memory_mb=64)
    assert capped.limit_exceeded == "max_memory_mb" and capped.returncode is None and not capped.timed_out
    assert capped.peak_rss_mb > 64


def test_shared_anonymous_mmap_breach_in_a_descendant_is_limit_exceeded(tmp_path: Path, blind_watchdog) -> None:
    # 96 MiB of shared anonymous pages (not RLIMIT_DATA) in a reaped grandchild; everything exits 0 before a poll
    script = ("import mmap, os\nif os.fork() == 0:\n    m = mmap.mmap(-1, 96 * 1024 * 1024)\n"
              "    for i in range(0, len(m), 4096): m[i] = 1\n    os._exit(0)\nos.wait()")
    uncapped = _run([sys.executable, "-c", script], cwd=tmp_path, env={}, timeout_s=60)
    assert (uncapped.returncode, uncapped.limit_exceeded) == (0, None)
    result = _run([sys.executable, "-c", script], cwd=tmp_path, env={}, timeout_s=60, max_memory_mb=64)
    assert result.limit_exceeded == "max_memory_mb" and result.returncode is None


def test_parent_rss_is_not_counted_against_the_target(tmp_path: Path) -> None:
    ballast = b"x" * (256 * 1024 * 1024)   # a fork child would inherit this as its ru_maxrss
    result = _run(["true"], cwd=tmp_path, env={}, timeout_s=30, max_memory_mb=64)
    assert len(ballast) == 256 * 1024 * 1024
    assert (result.returncode, result.limit_exceeded) == (0, None) and result.peak_rss_mb < 64


def test_unreadable_kernel_peak_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner_module, "_read_peak_report", lambda fd: None)
    capped = _run(["true"], cwd=tmp_path, env={}, timeout_s=30, max_memory_mb=512)
    assert (capped.returncode, capped.limit_exceeded) == (None, "max_memory_mb")
    uncapped = _run(["true"], cwd=tmp_path, env={}, timeout_s=30)
    assert (uncapped.returncode, uncapped.limit_exceeded, uncapped.peak_rss_mb) == (0, None, None)  # NOT_MEASURED


def test_target_exit_status_passes_through_the_measuring_parent(tmp_path: Path) -> None:
    assert _run(["sh", "-c", "exit 3"], cwd=tmp_path, env={"PATH": "/usr/bin:/bin"}, timeout_s=30).returncode == 3
    killed = _run(["sh", "-c", "kill -9 $$"], cwd=tmp_path, env={"PATH": "/usr/bin:/bin"}, timeout_s=30)
    assert killed.returncode not in (0, None)


class _MmapParseExecutor(FakeExecutor):
    """``joern-parse`` stand-in that really runs: reads ``blob`` via mmap, writes a CPG and exits 0."""

    def __init__(self, blob: Path) -> None:
        super().__init__()
        self.blob = blob

    def parse(self, frontend: str, input_dir: Path, out_cpg: Path, timeout_s: int, *,
              max_memory_mb: int | None) -> ProcessResult:
        self._current = (frontend, input_dir)
        self.memory_caps.append(max_memory_mb)
        script = MMAP_READ + f"\nopen({str(out_cpg)!r}, 'wb').write(b'cpg')"
        return _run([sys.executable, "-c", script, str(self.blob)], cwd=out_cpg.parent, env={}, timeout_s=timeout_s,
                    max_memory_mb=max_memory_mb)


def test_kernel_peak_breach_fails_the_module_build_closed(workdir: Path, blob: Path, blind_watchdog) -> None:
    env = envelope(workdir, MIXED, _MmapParseExecutor(blob), max_memory_mb=64)
    mods = {m.module_root: m for m in env.projection.modules}
    tele = {t.module_id: t for t in env.telemetry}
    assert (mods["svc"].build.build_outcome, mods["svc"].substrate, mods["svc"].fallback_reason) == (
        "BUILD_ERROR", "PYTHON_AST_FALLBACK", "CPG_BUILD_FAILED")
    assert (mods["web"].build.build_outcome, mods["web"].substrate, mods["web"].fallback_reason) == (
        "BUILD_ERROR", "NONE", None)
    assert all(tele[m.module_id].limit_exceeded == "max_memory_mb" for m in mods.values())
    assert build_stage_i_view(env.projection).candidates == ()


# ----------------------------------------------------------------------------------- H2 max_loc / max_cpg_bytes

def test_re_review_repro_max_loc_and_max_cpg_bytes_are_enforced(workdir: Path) -> None:
    """Re-review repro: max_loc=1, max_cpg_bytes=1, LOC 5 gave OK/CPG and 1 candidate."""
    baseline = envelope(workdir, executor=FakeExecutor(flows=emit(["a.py|2", "a.py|4"])))
    assert (baseline.projection.modules[0].build.status, len(build_stage_i_view(baseline.projection).candidates)) == ("OK", 1)
    env = envelope(workdir, executor=FakeExecutor(flows=emit(["a.py|2", "a.py|4"])), max_loc=1, max_cpg_bytes=1)
    (module,) = env.projection.modules
    assert (module.build.loc, module.build.status, module.substrate) == (5, "FAILED", "PYTHON_AST_FALLBACK")
    assert module.flows == () and build_stage_i_view(env.projection).candidates == ()


def test_max_loc_is_enforced_before_joern_runs(workdir: Path) -> None:
    executor = FakeExecutor()
    env = envelope(workdir, MIXED, executor, max_loc=1)
    assert executor.parses == 0 and executor.scripts == []          # nothing over the cap is handed to Joern
    mods = {m.module_root: m for m in env.projection.modules}
    tele = {t.module_id: t for t in env.telemetry}
    assert (mods["svc"].build.build_outcome, mods["svc"].substrate, mods["svc"].fallback_reason) == (
        "BUILD_ERROR", "PYTHON_AST_FALLBACK", "CPG_BUILD_FAILED")
    assert (mods["web"].build.build_outcome, mods["web"].substrate) == ("BUILD_ERROR", "NONE")
    assert all(tele[m.module_id].limit_exceeded == "max_loc" for m in mods.values())
    assert all(t.host_limits["max_loc"] == 1 for t in env.telemetry)
    assert all(not m.symbols and not m.calls and not m.flows for m in mods.values())


def test_max_loc_at_the_boundary_builds(workdir: Path) -> None:
    env = envelope(workdir, max_loc=5)
    assert (env.projection.modules[0].build.status, env.telemetry[0].limit_exceeded) == ("OK", None)


def test_max_cpg_bytes_stops_the_build_before_any_query(workdir: Path) -> None:
    executor = FakeExecutor()                     # its joern-parse writes a 3-byte CPG
    env = envelope(workdir, MIXED, executor, max_cpg_bytes=2)
    assert executor.parses == 2 and executor.scripts == []
    mods = {m.module_root: m for m in env.projection.modules}
    tele = {t.module_id: t for t in env.telemetry}
    assert (mods["svc"].substrate, mods["web"].substrate) == ("PYTHON_AST_FALLBACK", "NONE")
    assert all(tele[m.module_id].limit_exceeded == "max_cpg_bytes" for m in mods.values())
    assert all(tele[m.module_id].cpg_bytes == 3 and tele[m.module_id].host_limits["max_cpg_bytes"] == 2
               for m in mods.values())
    within = envelope(workdir, MIXED, FakeExecutor(), max_cpg_bytes=3)
    assert {m.build.status for m in within.projection.modules} == {"OK"}


def test_unset_caps_are_reported_as_not_applied(workdir: Path) -> None:
    env = envelope(workdir)
    assert (env.telemetry[0].host_limits["max_loc"], env.telemetry[0].host_limits["max_cpg_bytes"]) == (None, None)


def test_projection_claiming_a_build_over_max_loc_is_rejected(workdir: Path) -> None:
    projection = envelope(workdir).projection
    forged = mutate(projection, lambda d: d["limits"].__setitem__("max_loc", 1))
    assert "max_loc" in rejection(forged)


# ----------------------------------------------------------------------------------- D malformed intermediate hops

INTERMEDIATE_VARIANTS = [
    ["a.py|2", "a.py|4"],
    ["a.py|2", "a.py|bogus", "a.py|4"],            # re-review repro: BAD_LINE intermediate
    ["a.py|2", "a.py|3|extra|pipes", "a.py|4"],    # wrong arity intermediate
    ["a.py|2", "a.py", "a.py|4"],                  # too few fields
    ["a.py|2", "a.py|3", "a.py|bogus", "a.py|4"],
]


def test_malformed_intermediate_hop_never_changes_adoption_or_identity(workdir: Path) -> None:
    results = [envelope(workdir, executor=FakeExecutor(flows=emit(route))).projection for route in INTERMEDIATE_VARIANTS]
    assert all(len(p.modules[0].flows) == 1 for p in results)
    assert len({p.projection_id for p in results}) == 1
    assert len({projection_bytes(p) for p in results}) == 1
    assert {g.kind for g in results[1].modules[0].coverage.gaps} == {"FLOW_ROUTE_NOT_PROJECTED"}


def test_missing_or_duplicated_intermediate_hop_never_changes_identity(workdir: Path) -> None:
    def gap_and_dup(src: Path, cls: str) -> str:
        return "\n".join(["SRCN|0|1", f"FLOWHOP|{cls}|0|0|a.py|2|s", f"FLOWHOP|{cls}|0|3|a.py|4|k",   # hops 1-2 absent
                          f"FLOWHOP|{cls}|1|0|a.py|2|s", f"FLOWHOP|{cls}|1|1|a.py|3|m", f"FLOWHOP|{cls}|1|1|a.py|3|m",
                          f"FLOWHOP|{cls}|1|2|a.py|4|k", "OCDONE|flow"]) + "\n"
    plain = envelope(workdir, executor=FakeExecutor(flows=emit(["a.py|2", "a.py|4"]))).projection
    noisy = envelope(workdir, executor=FakeExecutor(flows=gap_and_dup)).projection
    assert noisy.projection_id == plain.projection_id


@pytest.mark.parametrize("bad", [["a.py|2", "a.py|3", "a.py|bogus"], ["a.py|bogus", "a.py|3", "a.py|4"],
                                 ["a.py|2", "a.py|3", "a.py|4|extra"]])
def test_malformed_endpoint_excludes_only_that_flow(workdir: Path, bad: list[str]) -> None:
    (module,) = envelope(workdir, executor=FakeExecutor(flows=emit(["a.py|2", "a.py|4"], bad))).projection.modules
    assert len(module.flows) == 1
    assert {g.kind: g.count for g in module.coverage.gaps} == {"FLOW_ROUTE_NOT_PROJECTED": 1, "MALFORMED_FLOW_RECORD": 1}


def _compiled():
    return flow_query(python_policy(), "/tmp/cpg.bin")[0]


def test_endpoint_reader_rejects_undeterminable_endpoints() -> None:
    lines = [
        f"FLOWHOP|{PY_CLASS}|0|1|a.py|3|m", f"FLOWHOP|{PY_CLASS}|0|2|a.py|4|k",           # hop 0 missing
        f"FLOWHOP|{PY_CLASS}|1|0|a.py|2|s", f"FLOWHOP|{PY_CLASS}|1|x|a.py|9|?",            # unplaceable hop
        f"FLOWHOP|{PY_CLASS}|1|1|a.py|4|k",
        f"FLOWHOP|{PY_CLASS}|2|0|a.py|2|s", f"FLOWHOP|{PY_CLASS}|2|0|a.py|3|s",            # two sources
        f"FLOWHOP|{PY_CLASS}|2|1|a.py|4|k",
        "FLOWHOP|not-compiled|3|0|a.py|2|s",                                                # unattributable
        f"FLOWHOP|{PY_CLASS}|4|0|a.py|2|s", f"FLOWHOP|{PY_CLASS}|4|1|a.py|-1|m", f"FLOWHOP|{PY_CLASS}|4|2|a.py|4|k",
    ]
    flows, malformed = endpoint_flows("\n".join(lines), _compiled())
    assert [(f.source.line, f.sink.line) for f in flows] == [(2, 4)] and malformed == 4


def test_endpoint_reader_is_order_insensitive() -> None:
    lines = [f"FLOWHOP|{PY_CLASS}|{fi}|{hi}|a.py|{line}|c" for fi, path in enumerate([[2, 3, 4], [2, 5], [4]])
             for hi, line in enumerate(path)]
    expected = endpoint_flows("\n".join(lines), _compiled())
    rng = random.Random(7)
    for _ in range(5):
        rng.shuffle(lines)
        flows, malformed = endpoint_flows("\n".join(lines), _compiled())
        assert sorted(flows, key=repr) == sorted(expected[0], key=repr) and malformed == expected[1] == 0
