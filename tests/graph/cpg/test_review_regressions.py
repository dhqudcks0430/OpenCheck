"""Regression locks for the independent Codex review of WI-10 (High 1-4, Medium).

H1  witness honesty: an endpoints-only witness never poses as the complete observed path.
H2  determinism: the non-reproducible intermediate route never reaches status / identity (§4.0, T7).
H3  sandbox fail-closed: no network isolation => Joern is never run, and telemetry says so (§7, §8).
H4  resource caps: max_memory_mb is enforced (ulimit -d + RSS watchdog), output is bounded (LIMIT_EXCEEDED).
M   provisional_smoke is scoped to Java modules (mixed monorepo smoke does not abort).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from opencheck.graph.cpg import (
    PROVISIONAL_LIMITS,
    CpgSubstrateError,
    build_envelope_from_inventory,
    build_stage_i_view,
    projection_bytes,
)
from opencheck.graph.cpg import runner as runner_module
from opencheck.graph.cpg.runner import (
    STDERR_TAIL_BYTES,
    JoernExecutor,
    _run,
    build_module,
)
from opencheck.threat_models import ResolvedPolicyV1
from tests.graph.cpg.support import (
    FakeExecutor,
    mutate,
    policies,
    python_policy,
    rejection,
)

SRC = {"a.py": b"a\nrequest.args\nx = q\nexecute(x)\ny = q\n"}


@pytest.fixture
def workdir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("w")


def emit(*paths: list[str]):
    """Fake ``FLOWHOP`` output: one Joern path per argument, each a list of ``file|line`` hops."""
    def flows(src: Path, cls: str) -> str:
        lines = ["SRCN|0|1"]
        for flow, path in enumerate(paths):
            lines += [f"FLOWHOP|{cls}|{flow}|{hop}|{rec}|code{hop}" for hop, rec in enumerate(path)]
        return "\n".join(lines + ["OCDONE|flow"]) + "\n"
    return flows


def project(workdir: Path, flows, *, inventory=SRC, **kw):
    return build_envelope_from_inventory(inventory, policies=policies(), executor=FakeExecutor(flows=flows),
                                         workdir_base=workdir, **kw).projection


# ----------------------------------------------------------------------------------- H1 honest witness

def test_three_hop_path_is_an_explicit_endpoints_only_witness(workdir: Path) -> None:
    projection = project(workdir, emit(["a.py|2", "a.py|3", "a.py|4"]))
    module = projection.modules[0]
    (flow,) = module.flows
    assert flow.route_projection == "ENDPOINTS_ONLY" and flow.truncated is False
    assert [h.span.start_line for h in flow.hops] == [2, 4]          # what was projected, nothing more
    assert {g.kind: g.count for g in module.coverage.gaps}["FLOW_ROUTE_NOT_PROJECTED"] == 1  # elision visible
    (candidate,) = build_stage_i_view(projection).candidates
    assert (candidate.route_projection, candidate.projected_hop_count) == ("ENDPOINTS_ONLY", 2)
    assert "hop_count" not in candidate.model_dump()                  # no field claims Joern's path length


def test_same_line_source_and_sink_is_a_single_hop_witness(workdir: Path) -> None:
    for path in (["a.py|4", "a.py|4"], ["a.py|4", "a.py|3", "a.py|4"]):
        (flow,) = project(workdir, emit(path)).modules[0].flows
        assert len(flow.hops) == 1 and flow.source == flow.sink


@pytest.mark.parametrize(("edit", "phrase"), [
    # forge a "complete" 3-hop witness by inserting an intermediate hop
    (lambda f: f.__setitem__("hops", [f["hops"][0], f["hops"][0] | {"span": {**f["hops"][0]["span"], "start_line": 3,
                                                                            "end_line": 3}}, f["hops"][1]]),
     "at most 2 items"),
    (lambda f: f.__setitem__("route_projection", "COMPLETE"), "route_projection"),
    (lambda f: f.__setitem__("hops", [f["hops"][0], f["hops"][0]]), "source/sink must equal"),
])
def test_forged_complete_witness_is_rejected(workdir: Path, edit, phrase: str) -> None:
    projection = project(workdir, emit(["a.py|2", "a.py|3", "a.py|4"]))
    assert phrase in rejection(mutate(projection, lambda d: edit(d["modules"][0]["flows"][0])))


def test_hiding_the_route_elision_gap_is_rejected(workdir: Path) -> None:
    projection = project(workdir, emit(["a.py|2", "a.py|3", "a.py|4"]))
    assert "FLOW_ROUTE_NOT_PROJECTED" in rejection(
        mutate(projection, lambda d: d["modules"][0]["coverage"].__setitem__("gaps", [])))


# ----------------------------------------------------------------------------------- H2 determinism

def test_intermediate_route_never_changes_status_or_projection_id(workdir: Path) -> None:
    """Review repro: max_hops=2 gave [2,4]=OK/CPG but [2,3,4]=PARTIAL/FALLBACK with a different projection_id."""
    limits = PROVISIONAL_LIMITS.model_copy(update={"max_hops": 2})
    routes = [
        ["a.py|2", "a.py|4"],
        ["a.py|2", "a.py|3", "a.py|4"],
        ["a.py|2", "a.py|3", "a.py|5", "a.py|3", "a.py|4"],
        ["a.py|2", "<unknown>|9", "a.py|4"],            # library/stub hop: not an endpoint, not a gap
        ["a.py|2", "a.py|-1", "a.py|4"],                # unlocated intermediate: same
    ]
    results = [project(workdir, emit(route), limits=limits) for route in routes]
    assert {(m.build.status, m.substrate, m.coverage.truncations) for p in results for m in p.modules} == {("OK", "CPG", ())}
    assert len({p.projection_id for p in results}) == 1
    assert len({projection_bytes(p) for p in results}) == 1


def test_endpoint_facts_still_gate_admission(workdir: Path) -> None:
    unmapped_sink = project(workdir, emit(["a.py|2", "a.py|3", "<unknown>|4"])).modules[0]
    unlocated_source = project(workdir, emit(["a.py|99", "a.py|3", "a.py|4"])).modules[0]
    assert unmapped_sink.flows == () and {g.kind: g.count for g in unmapped_sink.coverage.gaps} == {"UNMAPPED_FLOW_HOP": 1}
    assert unlocated_source.flows == () and {g.kind: g.count for g in unlocated_source.coverage.gaps} == {"UNLOCATED_RECORD": 1}


# ----------------------------------------------------------------------------------- H3 sandbox fail-closed

def _fake_joern(tmp_path: Path) -> tuple[Path, Path, Path]:
    home = tmp_path / "joern-cli"
    (home / "lib").mkdir(parents=True)
    (home / "lib" / "io.joern.joern-cli-4.0.677.jar").write_bytes(b"")
    marker = tmp_path / "joern-ran"
    for name in ("joern", "joern-parse"):
        (home / name).write_text(f"#!/bin/sh\ntouch {marker}\n")
        (home / name).chmod(0o755)
    (tmp_path / "jdk" / "bin").mkdir(parents=True)
    (tmp_path / "jdk" / "bin" / "java").write_text("")
    return home, tmp_path / "jdk", marker


@pytest.mark.parametrize("how", ["isolate_network_false", "unshare_unavailable"])
def test_executor_without_network_isolation_refuses_to_run_joern(tmp_path: Path, monkeypatch, how: str) -> None:
    home, jdk, marker = _fake_joern(tmp_path)
    if how == "unshare_unavailable":
        monkeypatch.setattr(runner_module, "_network_namespace_available", lambda: False)
        executor = JoernExecutor(home, jdk)
    else:
        executor = JoernExecutor(home, jdk, isolate_network=False)
    assert executor.runtime_version == "4.0.677"
    assert (executor.network_isolated, executor.joern_version) == (False, None)
    limits = executor.host_limits(512)
    assert (limits["network_isolated"], limits["sandbox_refused"]) == (0, 1)
    out = tmp_path / "out"
    out.mkdir()
    for call in (lambda: executor.parse("pysrc2cpg", out, out / "cpg.bin", 5, max_memory_mb=None),
                 lambda: executor.query("x", out, 5, max_memory_mb=None)):
        with pytest.raises(CpgSubstrateError) as caught:
            call()
        assert caught.value.code == "JOERN_UNAVAILABLE"
    assert not marker.exists() and list(out.iterdir()) == []  # nothing ran, no script written
    # through the pipeline: modules are UNAVAILABLE (Python visibly falls back), and nothing is executed
    inventory = {"svc/pyproject.toml": b"[x]\n", "svc/a.py": b"x\n", "web/package.json": b"{}\n", "web/a.js": b"x\n"}
    env = build_envelope_from_inventory(inventory, policies=policies(), executor=executor, workdir_base=tmp_path)
    assert {m.module_root: (m.build.status, m.substrate, m.fallback_reason) for m in env.projection.modules} == {
        "svc": ("UNAVAILABLE", "PYTHON_AST_FALLBACK", "JOERN_UNAVAILABLE"), "web": ("UNAVAILABLE", "NONE", None)}
    assert all(t.host_limits["network_isolated"] == 0 and t.host_limits["sandbox_refused"] == 1 for t in env.telemetry)
    assert not marker.exists()


def test_pipeline_gate_does_not_trust_an_executor_that_is_not_isolated(workdir: Path) -> None:
    class Legacy(FakeExecutor):
        def __getattribute__(self, name: str):
            if name == "network_isolated":
                raise AttributeError(name)               # executor that does not declare isolation
            return super().__getattribute__(name)

        def host_limits(self, max_memory_mb: int | None) -> dict[str, int | None]:
            return {}

    for executor in (FakeExecutor(network_isolated=False), Legacy()):
        env = build_envelope_from_inventory(SRC, policies=policies(), executor=executor, workdir_base=workdir)
        (module,) = env.projection.modules
        assert (module.build.status, module.build.joern_available, module.build.joern_version) == ("UNAVAILABLE", False, None)
        assert executor.parses == 0 and executor.scripts == []


# ----------------------------------------------------------------------------------- H4 resource caps

def test_stdout_over_the_cap_is_limit_exceeded_and_not_kept(tmp_path: Path) -> None:
    script = "import sys\nfor _ in range(64): sys.stdout.write('x' * 65536)\nsys.stdout.flush()\nimport time; time.sleep(30)"
    result = _run([sys.executable, "-c", script], cwd=tmp_path, env={}, timeout_s=60, max_output_bytes=1024 * 1024)
    assert result.limit_exceeded == "max_output_bytes" and result.returncode is None and not result.timed_out
    assert result.stdout == "" and result.wall_ms < 30000   # killed on breach, nothing partial is handed on


def test_stderr_is_a_bounded_tail(tmp_path: Path) -> None:
    script = "import sys\nsys.stderr.write('e' * (4 * 1024 * 1024) + 'END')"
    result = _run([sys.executable, "-c", script], cwd=tmp_path, env={}, timeout_s=60)
    assert result.returncode == 0 and len(result.stderr_tail.encode()) <= STDERR_TAIL_BYTES
    assert result.stderr_tail.endswith("END")


def test_max_memory_mb_is_applied_as_ulimit_data(tmp_path: Path) -> None:
    probe = "import resource; print(resource.getrlimit(resource.RLIMIT_DATA)[0] // (1024 * 1024))"
    capped = _run([sys.executable, "-c", probe], cwd=tmp_path, env={}, timeout_s=30, max_memory_mb=1500)
    assert (capped.returncode, capped.stdout.strip()) == (0, "1500")
    hog = _run([sys.executable, "-c", "b = b'x' * (400 * 1024 * 1024)"], cwd=tmp_path, env={}, timeout_s=60,
               max_memory_mb=200)
    assert hog.returncode not in (0, None) or hog.limit_exceeded == "max_memory_mb"  # never a silent success


def test_process_group_rss_over_the_cap_is_limit_exceeded(tmp_path: Path) -> None:
    # two processes of ~70 MiB each: each under the per-process ulimit, together over the 100 MiB cap
    script = ("import os, time\nos.fork()\nb = b'x' * (64 * 1024 * 1024)\ntime.sleep(30)")
    result = _run([sys.executable, "-c", script], cwd=tmp_path, env={}, timeout_s=60, max_memory_mb=100)
    assert result.limit_exceeded == "max_memory_mb" and result.returncode is None and result.wall_ms < 30000


@pytest.mark.parametrize(("mode", "outcome", "stage", "exceeded"), [
    ("parse_memory", "BUILD_ERROR", "parse", "max_memory_mb"),
    ("structure_memory", "QUERY_ERROR", "structure", "max_memory_mb"),
    ("flow_output", "QUERY_ERROR", "flow", "max_output_bytes"),
])
def test_breached_cap_fails_the_build_closed(tmp_path: Path, mode: str, outcome: str, stage: str, exceeded: str) -> None:
    run = build_module(FakeExecutor(modes={"pysrc2cpg": mode}), frontend="pysrc2cpg", files={"a.py": b"x\n"},
                       policy=python_policy(), parse_timeout_s=5, query_timeout_s=5, max_memory_mb=64,
                       workdir_base=tmp_path)
    assert (run.build_outcome, run.stage, run.limit_exceeded, run.flow_stdout) == (outcome, stage, exceeded, None)


def test_pipeline_enforces_max_memory_mb_and_records_the_breach(workdir: Path) -> None:
    limits = PROVISIONAL_LIMITS.model_copy(update={"max_memory_mb": 512})
    executor = FakeExecutor(modes={"pysrc2cpg": "parse_memory"})
    inventory = {"svc/pyproject.toml": b"[x]\n", "svc/a.py": b"x\n", "web/package.json": b"{}\n", "web/a.js": b"x\n"}
    env = build_envelope_from_inventory(inventory, policies=policies(), executor=executor, limits=limits,
                                        workdir_base=workdir)
    assert executor.memory_caps and set(executor.memory_caps) == {512}   # the limit reaches every Joern process
    mods = {m.module_root: m for m in env.projection.modules}
    tele = {t.module_id: t for t in env.telemetry}
    assert (mods["svc"].build.status, mods["svc"].substrate, mods["svc"].fallback_reason) == (
        "FAILED", "PYTHON_AST_FALLBACK", "CPG_BUILD_FAILED")
    assert tele[mods["svc"].module_id].limit_exceeded == "max_memory_mb"
    assert (mods["web"].build.status, tele[mods["web"].module_id].limit_exceeded) == ("OK", None)
    assert all(t.host_limits["rlimit_data_mb"] == 512 for t in env.telemetry)
    unset = build_envelope_from_inventory(inventory, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    assert all(t.host_limits["rlimit_data_mb"] is None for t in unset.telemetry)  # not applied => None, never 0


# ----------------------------------------------------------------------------------- Medium smoke scope

def test_provisional_smoke_applies_to_java_modules_only(workdir: Path) -> None:
    java = ResolvedPolicyV1.model_validate_json(
        policies()["python"].model_copy(update={"language": "java"}).model_dump_json(by_alias=True))
    inventory = {"svc/pyproject.toml": b"[x]\n", "svc/a.py": b"x\n", "web/package.json": b"{}\n", "web/a.js": b"x\n",
                 "jv/pom.xml": b"<p/>\n", "jv/A.java": b"class A {}\n"}
    env = build_envelope_from_inventory(inventory, policies={**policies(), "java": java}, executor=FakeExecutor(),
                                        provisional_smoke=True, workdir_base=workdir)
    got = {m.module_root: (m.language, m.build.frontend, m.build.provisional_smoke, m.build.status)
           for m in env.projection.modules}
    assert got == {"jv": ("java", "javasrc2cpg", True, "OK"), "svc": ("python", "pysrc2cpg", False, "OK"),
                   "web": ("javascript", "jssrc2cpg", False, "OK")}
    plain = build_envelope_from_inventory(inventory, policies={**policies(), "java": java}, executor=FakeExecutor(),
                                          workdir_base=workdir)
    smoke_modules = {m.module_root: m for m in env.projection.modules}
    plain_modules = {m.module_root: m for m in plain.projection.modules}
    assert plain_modules["jv"].build.status == "UNSUPPORTED"          # without the flag Java stays PROVISIONAL
    for root in ("svc", "web"):   # non-Java modules are byte-identical with and without the flag
        assert json.dumps(plain_modules[root].model_dump(mode="json")) == json.dumps(
            smoke_modules[root].model_dump(mode="json"))
