"""Offline projection contract tests: T4, T5, T7, T9, T12, T14 (cross-validation), limits."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from opencheck.graph.cpg import (
    PROVISIONAL_LIMITS,
    CpgProjectionEnvelopeV1,
    CpgSubstrateError,
    build_envelope_from_inventory,
    build_stage_i_view,
    load_envelope,
    load_projection,
    projection_bytes,
)
from opencheck.graph.cpg.contracts import (
    ModuleProjectionV1,
)
from tests.graph.cpg.support import FakeExecutor, mutate, policies, rejection

PY = {"app/views.py": b"import x\nq = request.args\nx = q\ncur.execute(x)  # SINK\n", "app/util.py": b"def f():\n    return 1\n"}
JS = {"web/package.json": b'{"name":"w"}\n', "web/server.js": b"const a = 1;\nreq.query.c\nexec(c) // SINK\n"}


@pytest.fixture
def workdir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("w")


def run(inventory: dict[str, bytes], workdir: Path, executor: FakeExecutor | None = None, **kw) -> CpgProjectionEnvelopeV1:
    return build_envelope_from_inventory(inventory, policies=policies(),
                                         executor=FakeExecutor() if executor is None else executor,
                                         workdir_base=workdir, **kw)


def by_root(env: CpgProjectionEnvelopeV1) -> dict[str, ModuleProjectionV1]:
    return {m.module_root: m for m in env.projection.modules}


# ----------------------------------------------------------------------------------- happy path + T9

def test_monorepo_modules_are_independent_and_cpg_adopted(workdir: Path) -> None:
    env = run({**PY, **JS}, workdir)
    mods = by_root(env)
    assert set(mods) == {".", "web"}
    py, js = mods["."], mods["web"]
    assert (py.language, py.substrate, py.build.status, py.build.frontend) == ("python", "CPG", "OK", "pysrc2cpg")
    assert (js.language, js.substrate, js.build.status, js.build.frontend) == ("javascript", "CPG", "OK", "jssrc2cpg")
    assert py.coverage.parse_ratio == "2/2" and len(py.flows) == 1 and len(js.flows) == 1
    assert all(f.provenance == "OBSERVED" for m in mods.values() for f in m.flows)
    # no flow crosses modules: every hop file belongs to its own module
    for module in mods.values():
        own = {n.file_id for n in module.files}
        assert all(h.file_id in own for f in module.flows for h in f.hops)
    # the synthetic "<unknown>" file is not a module file; externals never become symbols
    assert all(not n.path.startswith("<") for m in mods.values() for n in m.files)
    assert load_envelope(env.model_dump_json()) == env


def test_one_module_failure_does_not_change_the_other_module(workdir: Path) -> None:
    healthy = by_root(run({**PY, **JS}, workdir))
    broken = by_root(run({**PY, **JS}, workdir, FakeExecutor(modes={"jssrc2cpg": "build_error"})))
    assert broken["."] == healthy["."]
    assert (broken["web"].build.status, broken["web"].substrate, broken["web"].fallback_reason) == ("FAILED", "NONE", None)
    assert broken["web"].flows == () and broken["web"].symbols == ()


def test_cross_module_hop_is_a_gap_never_a_flow(workdir: Path) -> None:
    def flows(src: Path, cls: str) -> str:
        return (f"FLOWHOP|{cls}|0|0|views.py|2|a\nFLOWHOP|{cls}|0|1|../web/server.js|3|b\n"
                f"FLOWHOP|{cls}|1|0|views.py|2|a\nFLOWHOP|{cls}|1|1|node_modules/x.js|3|b\nOCDONE|flow\n")
    inv = {"svc/pyproject.toml": b"[x]\n", "svc/views.py": b"a\nb\nc\n", **JS}
    svc = by_root(run(inv, workdir, FakeExecutor(flows=flows)))["svc"]
    assert svc.flows == ()
    assert {g.kind: g.count for g in svc.coverage.gaps} == {"UNMAPPED_FLOW_HOP": 2}


# ----------------------------------------------------------------------------------- T4 unsupported / provisional

@pytest.mark.parametrize(("files", "language"), [
    ({"go.mod": b"module x\n", "main.go": b"package main\n", "util.go": b"package main\n"}, "go"),
    ({"pom.xml": b"<p/>\n", "src/A.java": b"class A {}\n"}, "java"),
])
def test_unsupported_and_provisional_languages_terminate_explicitly(workdir: Path, files: dict, language: str) -> None:
    executor = FakeExecutor()
    module = by_root(run(files, workdir, executor))["."]
    assert (module.detected_language, module.language, module.build.status) == (language, "unknown", "UNSUPPORTED")
    assert (module.substrate, module.fallback_reason, module.build.frontend, module.build.frontend_version) == ("NONE", None, None, None)
    assert module.build.failure_code == "UNSUPPORTED_LANGUAGE" and module.coverage.files_parsed == 0
    assert module.coverage.files_total >= 1
    assert all(f.status == "SKIPPED_UNSUPPORTED" and f.failure_code == "UNSUPPORTED_LANGUAGE" for f in module.coverage.files)
    assert executor.scripts == []  # no build attempted, no frontend guessed
    view = build_stage_i_view(run(files, workdir).projection)
    assert view.candidates == () and view.modules[0].candidate_path == "NONE"


def test_java_smoke_flag_enables_provisional_frontend_only_explicitly(workdir: Path) -> None:
    from opencheck.threat_models import ResolvedPolicyV1
    java_policy = ResolvedPolicyV1.model_validate_json(policies()["python"].model_copy(update={"language": "java"}).model_dump_json(by_alias=True))
    env = build_envelope_from_inventory({"pom.xml": b"<p/>\n", "A.java": b"class A {}\n"}, policies={"java": java_policy},
                                        executor=FakeExecutor(), provisional_smoke=True, workdir_base=workdir)
    module = env.projection.modules[0]
    assert (module.language, module.build.frontend, module.build.provisional_smoke) == ("java", "javasrc2cpg", True)


def test_discovery_failure_is_recorded_not_an_empty_success(workdir: Path) -> None:
    tie = {"a.py": b"x\n", "b.js": b"y\n"}   # no manifest, one file each: a tie is not guessed
    module = by_root(run(tie, workdir))["."]
    assert (module.discovery, module.detected_language, module.build.status) == ("FAILED", None, "DISCOVERY_FAILED")
    assert module.substrate == "NONE" and module.coverage.files_total == 2
    empty = run({"README": b""}, workdir).projection.modules
    assert len(empty) == 1 and empty[0].build.status == "DISCOVERY_FAILED" and empty[0].coverage.files_total == 0


# ----------------------------------------------------------------------------------- T5 fallback

@pytest.mark.parametrize(("mode", "status", "reason"), [
    ("build_error", "FAILED", "CPG_BUILD_FAILED"),
    ("parse_timeout", "TIMEOUT", "CPG_BUILD_TIMEOUT"),
    ("structure_timeout", "TIMEOUT", "CPG_BUILD_TIMEOUT"),
    ("query_timeout", "TIMEOUT", "CPG_BUILD_TIMEOUT"),
    ("structure_error", "FAILED", "CPG_BUILD_FAILED"),
    ("query_error", "FAILED", "CPG_BUILD_FAILED"),
])
def test_python_build_failures_fall_back_visibly_and_js_terminates(workdir: Path, mode: str, status: str, reason: str) -> None:
    mods = by_root(run({**PY, **JS}, workdir, FakeExecutor(modes={"pysrc2cpg": mode, "jssrc2cpg": mode})))
    py, js = mods["."], mods["web"]
    assert (py.build.status, py.substrate, py.fallback_reason) == (status, "PYTHON_AST_FALLBACK", reason)
    assert (js.build.status, js.substrate, js.fallback_reason) == (status, "NONE", None)
    for module in (py, js):
        assert module.symbols == module.calls == module.flows == ()
    view = build_stage_i_view(run({**PY, **JS}, workdir, FakeExecutor(modes={"pysrc2cpg": mode, "jssrc2cpg": mode})).projection)
    assert view.candidates == ()
    assert {m.module_root: (m.candidate_path, m.fallback_reason) for m in view.modules} == {
        ".": ("PYTHON_AST", reason), "web": ("NONE", None)}


def test_query_error_after_full_parse_is_failed_not_ok(workdir: Path) -> None:
    py = by_root(run(PY, workdir, FakeExecutor(modes={"pysrc2cpg": "query_error"})))["."]
    assert py.coverage.parse_ratio == "2/2" and py.build.build_outcome == "QUERY_ERROR"
    assert (py.build.status, py.build.failure_code, py.substrate) == ("FAILED", "CPG_QUERY_FAILED", "PYTHON_AST_FALLBACK")
    assert {g.kind for g in py.coverage.gaps} == {"NON_ADOPTED_CPG_RESULTS"}


def test_joern_unavailable_falls_back_for_python_only(workdir: Path) -> None:
    for executor in (None, FakeExecutor(version=None)):
        env = build_envelope_from_inventory({**PY, **JS}, policies=policies(), executor=executor, workdir_base=workdir)
        mods = by_root(env)
        assert (mods["."].build.status, mods["."].substrate, mods["."].fallback_reason) == ("UNAVAILABLE", "PYTHON_AST_FALLBACK", "JOERN_UNAVAILABLE")
        assert (mods["web"].build.status, mods["web"].substrate, mods["web"].fallback_reason) == ("UNAVAILABLE", "NONE", None)
        assert mods["."].build.joern_version is None and mods["."].build.frontend is None
        assert all(t.wall_ms is None and t.peak_rss_mb is None for t in env.telemetry)  # NOT_MEASURED, never 0


def test_low_parse_coverage_partial_falls_back_and_adequate_partial_is_adopted(workdir: Path) -> None:
    def drop(names: set[str]):
        def structure(src: Path) -> str:
            from tests.graph.cpg.support import default_structure
            return "\n".join(l for l in default_structure(src).split("\n") if not any(n in l for n in names))
        return structure
    many = {f"m{i}.py": b"a\nb\nc\nd\n" for i in range(10)} | {"m0.py": b"a\nrequest.args\nb\nexecute  # SINK\n"}
    low = by_root(run(many, workdir, FakeExecutor(structure=drop({"m1.py", "m2.py", "m3.py"}))))["."]
    assert (low.build.status, low.coverage.parse_ratio, low.substrate, low.fallback_reason) == ("PARTIAL", "7/10", "PYTHON_AST_FALLBACK", "CPG_PARTIAL")
    ok = by_root(run(many, workdir, FakeExecutor(structure=drop({"m1.py", "m2.py"}))))["."]
    assert (ok.build.status, ok.coverage.parse_ratio, ok.substrate, ok.fallback_reason) == ("PARTIAL", "8/10", "CPG", None)
    assert {f.failure_code for f in ok.coverage.files if f.status != "PARSED"} == {"FILE_NOT_IN_CPG"}


def test_zero_flows_is_not_a_fallback_trigger(workdir: Path) -> None:
    py = by_root(run({"a.py": b"x = 1\n"}, workdir))["."]
    assert (py.build.status, py.substrate, py.flows) == ("OK", "CPG", ())


# ----------------------------------------------------------------------------------- limits (never silent)

@pytest.mark.parametrize(("limit", "code"), [
    ({"max_files_per_module": 1}, "FILE_LIMIT"), ({"max_symbols": 3}, "SYMBOL_LIMIT"), ({"max_calls": 3}, "CALL_LIMIT"),
    ({"max_flows": 1}, "FLOW_LIMIT"),  # HOP_LIMIT cannot fire: witnesses are endpoints-only (test_review_regressions)
])
def test_limit_overflow_is_recorded_and_fail_closed(workdir: Path, limit: dict, code: str) -> None:
    inv = {"a.py": b"x\nrequest.args\ny\nexecute  # SINK\n", "b.py": b"x\nrequest.args\ny\nexecute  # SINK\n"}
    limits = PROVISIONAL_LIMITS.model_copy(update=limit)
    js_inv = {"package.json": b"{}\n", "a.js": inv["a.py"], "b.js": inv["b.py"]}
    py = run(inv, workdir, limits=limits).projection.modules[0]
    js = run(js_inv, workdir, limits=limits).projection.modules[0]
    for module, substrate in ((py, "PYTHON_AST_FALLBACK"), (js, "NONE")):
        assert code in module.coverage.truncations
        assert (module.build.status, module.substrate) == ("PARTIAL", substrate)
        assert module.flows == () and module.symbols == ()
        assert "NON_ADOPTED_CPG_RESULTS" in {g.kind for g in module.coverage.gaps}
    if code == "FILE_LIMIT":
        assert sum(f.status == "SKIPPED_LIMIT" for f in py.coverage.files) == 1


def test_module_count_over_limit_is_limit_exceeded(workdir: Path) -> None:
    inv = {f"m{i}/package.json": b"{}\n" for i in range(3)} | {f"m{i}/a.js": b"x\n" for i in range(3)}
    with pytest.raises(CpgSubstrateError) as caught:
        run(inv, workdir, limits=PROVISIONAL_LIMITS.model_copy(update={"max_modules": 2}))
    assert caught.value.code == "LIMIT_EXCEEDED"


# ----------------------------------------------------------------------------------- T7 determinism

def test_projection_bytes_are_deterministic_and_telemetry_is_outside_identity(workdir: Path) -> None:
    first = run({**PY, **JS}, workdir, FakeExecutor(wall_ms=5, rss=10))
    second = run({**PY, **JS}, workdir, FakeExecutor(wall_ms=999, rss=777))
    assert projection_bytes(first.projection) == projection_bytes(second.projection)
    assert first.projection.projection_id == second.projection.projection_id
    assert first.telemetry != second.telemetry
    assert b"wall_ms" not in projection_bytes(first.projection) and b"peak_rss" not in projection_bytes(first.projection)
    # inputs that DO change identity: one source byte, the query set, the limits
    changed_src = run({**PY, "app/util.py": PY["app/util.py"] + b" "} | JS, workdir)
    assert changed_src.projection.projection_id != first.projection.projection_id
    changed_limits = run({**PY, **JS}, workdir, limits=PROVISIONAL_LIMITS.model_copy(update={"max_flows": 9999}))
    assert changed_limits.projection.projection_id != first.projection.projection_id
    other = policies()
    other["python"] = other["python"].model_copy(update={"target_digest": "other"})
    changed_q = build_envelope_from_inventory({**PY, **JS}, policies=other, executor=FakeExecutor(), workdir_base=workdir)
    assert changed_q.projection.query_set_hash != first.projection.query_set_hash
    assert changed_q.projection.projection_id != first.projection.projection_id




# ----------------------------------------------------------------------------------- T12 provenance

def test_non_observed_flow_is_rejected(workdir: Path) -> None:
    projection = run(PY, workdir).projection
    for value in ("AGENT_PROPOSED", "INFERRED", None):
        text = mutate(projection, lambda d, v=value: d["modules"][0]["flows"][0].__setitem__("provenance", v))
        assert "provenance" in rejection(text)


# ----------------------------------------------------------------------------------- T14 cross-validation

def _module(d: dict) -> dict:
    return d["modules"][0]


@pytest.mark.parametrize(("edit", "phrase"), [
    (lambda d: _module(d)["build"].__setitem__("status", "PARTIAL"), "recorded status differs"),
    (lambda d: _module(d)["build"].__setitem__("failure_code", "CPG_PARTIAL"), "failure_code is not bound"),
    (lambda d: _module(d).__setitem__("substrate", "PYTHON_AST_FALLBACK"), "only a CPG-substrate module"),
    (lambda d: _module(d).__setitem__("fallback_reason", "CPG_PARTIAL"), "fallback_reason does not match"),
    (lambda d: _module(d)["coverage"].__setitem__("files_parsed", 1), "files_parsed must equal"),
    (lambda d: _module(d)["coverage"].__setitem__("parse_ratio", "1/1"), "parse_ratio"),
    (lambda d: _module(d)["symbols"][0].__setitem__("file_id", "sha256:" + "a" * 64), "unknown file_id"),
    (lambda d: _module(d)["flows"][0]["hops"][0].__setitem__("file_id", "sha256:" + "b" * 64), "source/sink must equal"),
    (lambda d: _module(d)["flows"][0].__setitem__("truncated", True), "truncated flow requires"),
    (lambda d: _module(d)["build"].__setitem__("frontend", "jssrc2cpg"), "frontend must be"),
    (lambda d: _module(d).__setitem__("language", "javascript"), "language bucket"),
    (lambda d: _module(d)["calls"][0].__setitem__("resolved", not _module(d)["calls"][0]["resolved"]), "resolved must equal"),
    (lambda d: _module(d)["files"][0].__setitem__("path", "../escape.py"), "repository-relative"),
    (lambda d: _module(d).__setitem__("unexpected", 1), "Extra inputs"),
])
def test_integrity_violations_are_projection_schema_invalid(workdir: Path, edit, phrase: str) -> None:
    assert phrase in rejection(mutate(run(PY, workdir).projection, edit))


def test_projection_id_tampering_is_rejected(workdir: Path) -> None:
    projection = run(PY, workdir).projection
    text = mutate(projection, lambda d: d["limits"].__setitem__("max_flows", 1), rehash=False)
    assert "projection_id does not match" in rejection(text)


def test_truncated_partial_recorded_as_cpg_is_rejected(workdir: Path) -> None:
    js = run({"package.json": b"{}\n", "a.js": b"x\nreq\ny\nexec  // SINK\n"}, workdir).projection
    def to_truncated_cpg(d: dict) -> None:
        m = _module(d)
        m["build"].update(status="PARTIAL", failure_code="CPG_PARTIAL")
        m["coverage"]["truncations"] = ["SYMBOL_LIMIT"]
    assert "substrate CPG is not allowed for status PARTIAL" in rejection(mutate(js, to_truncated_cpg))


def test_failed_module_disguised_as_cpg_success_is_rejected(workdir: Path) -> None:
    projection = run(PY, workdir).projection
    def query_error_but_cpg(d: dict) -> None:
        _module(d)["build"].update(build_outcome="QUERY_ERROR", status="FAILED", failure_code="CPG_QUERY_FAILED")
    assert "not allowed for status FAILED" in rejection(mutate(projection, query_error_but_cpg))


def test_discovery_failed_disguised_as_empty_success_is_rejected(workdir: Path) -> None:
    projection = run({"README": b""}, workdir).projection
    def empty_ok(d: dict) -> None:
        m = _module(d)
        m.update(discovery="IDENTIFIED", detected_language="python", language="python", substrate="CPG")
        m["build"].update(build_outcome="PARSED", status="OK", failure_code=None, frontend="pysrc2cpg",
                          frontend_version="4.0.677", joern_available=True, joern_version="4.0.677")
    assert "files_total==0 requires discovery FAILED" in rejection(mutate(projection, empty_ok))


def test_not_attempted_module_with_parse_products_is_rejected(workdir: Path) -> None:
    env = build_envelope_from_inventory(PY, policies=policies(), executor=None, workdir_base=workdir)
    def bogus_parse(d: dict) -> None:
        f = _module(d)["coverage"]["files"][0]
        f.update(status="PARSED", failure_code=None)
        _module(d)["coverage"].update(files_parsed=1, parse_ratio="1/2")
    assert "carries no parse/build products" in rejection(mutate(env.projection, bogus_parse))
    def bogus_trunc(d: dict) -> None:
        _module(d)["coverage"]["truncations"] = ["FLOW_LIMIT"]
    assert "carries no parse/build products" in rejection(mutate(env.projection, bogus_trunc))


def test_fallback_reason_on_non_python_module_is_rejected(workdir: Path) -> None:
    projection = run(JS, workdir, FakeExecutor(modes={"jssrc2cpg": "build_error"})).projection
    def js_fallback(d: dict) -> None:
        _module(d).update(substrate="PYTHON_AST_FALLBACK", fallback_reason="CPG_BUILD_FAILED")
    assert "fallback_reason is only valid for python" in rejection(mutate(projection, js_fallback))


def test_envelope_telemetry_must_reference_its_projection(workdir: Path) -> None:
    env = run(PY, workdir)
    data = json.loads(env.model_dump_json())
    data["telemetry"][0]["projection_id"] = "sha256:" + "c" * 64
    with pytest.raises(CpgSubstrateError) as caught:
        load_envelope(json.dumps(data))
    assert caught.value.code == "PROJECTION_SCHEMA_INVALID"
    with pytest.raises(CpgSubstrateError):
        load_projection(b"{}")


def test_flow_path_order_from_joern_does_not_change_the_projection(workdir: Path) -> None:
    """Joern may print alternative paths for the same (source, sink) in any order (found on PyGoat)."""
    paths = [
        ["a.py|2|request.args", "a.py|3|x = q", "a.py|4|execute(x)"],
        ["a.py|2|request.args", "a.py|5|y = q", "a.py|4|execute(x)"],
        ["a.py|2|request.args", "a.py|4|execute(x)"],
    ]

    def emitter(order: list[int]):
        def flows(src: Path, cls: str) -> str:
            lines = ["SRCN|0|1"]
            for flow, which in enumerate(order):
                lines += [f"FLOWHOP|{cls}|{flow}|{hop}|{rec}" for hop, rec in enumerate(paths[which])]
            return "\n".join(lines + ["OCDONE|flow"]) + "\n"
        return flows

    inventory = {"a.py": b"a\nrequest.args\nx = q\nexecute(x)\ny = q\n"}
    results = [run(inventory, workdir, FakeExecutor(flows=emitter(order))).projection for order in ([0, 1, 2], [2, 1, 0], [1, 2, 0])]
    assert len({projection_bytes(p) for p in results}) == 1
    (flow,) = results[0].modules[0].flows
    assert [h.span.start_line for h in flow.hops] == [2, 4]  # reproducible endpoints only


def test_joern_route_variance_does_not_change_the_projection(workdir: Path) -> None:
    """Joern's pysrc2cpg build is not deterministic: same endpoints, different intermediate routes (PyGoat)."""
    variants = [["2", "3", "3", "4"], ["2", "2", "3", "4", "4", "4"], ["2", "3", "4"], ["2", "5", "3", "4"]]

    def emitter(lines: list[str]):
        def flows(src: Path, cls: str) -> str:
            hops = [f"FLOWHOP|{cls}|0|{i}|a.py|{n}|elem{i}" for i, n in enumerate(lines)]
            return "\n".join(["SRCN|0|1", *hops, "OCDONE|flow"]) + "\n"
        return flows

    inventory = {"a.py": b"a\nrequest.args\nx = q\nexecute(x)\ny = q\n"}
    results = [run(inventory, workdir, FakeExecutor(flows=emitter(v))).projection for v in variants]
    assert len({projection_bytes(p) for p in results}) == 1
    (flow,) = results[0].modules[0].flows
    from opencheck.contracts.serialization import sha256_bytes

    assert [h.code_digest for h in flow.hops] == [sha256_bytes(x) for x in (b"request.args", b"execute(x)")]
    beyond = run(inventory, workdir, FakeExecutor(flows=emitter(["2", "99"]))).projection.modules[0]
    assert beyond.flows == () and {g.kind: g.count for g in beyond.coverage.gaps} == {"UNLOCATED_RECORD": 1}
