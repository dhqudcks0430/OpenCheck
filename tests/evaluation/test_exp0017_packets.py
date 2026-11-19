"""EXP-0017 H/R candidate packets (EGV spec amendment "blind cross-file navigation pilot", 암 계약)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from evaluation.harnesses.crossfile import graph_index, retriever
from evaluation.harnesses.crossfile.budget import Budget, Evidence, RepoView
from evaluation.harnesses.crossfile.packets import (
    MENU,
    Candidate,
    FunctionTable,
    dedup,
    index_items,
    make_tools,
    slice_items,
)
from evaluation.harnesses.crossfile.session import TASK


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


ROUTES = '''from flask import Blueprint, request

import svc.worker as w
from svc.worker import go as launch
from svc import helpers

bp = Blueprint("x", __name__)


@bp.route("/a")
def handle_a():
    return w.go(request.args.get("h"))


@bp.route("/b")
def handle_b():
    return launch(request.args.get("h"))


@bp.route("/c")
def handle_c():
    return helpers.tidy(request.args.get("h"))
'''

WORKER = '''import subprocess


def go(h):
    cmd = "ping " + h
    return subprocess.check_output(cmd, shell=True)


def fixed():
    return subprocess.check_output("uptime")
'''

HELPERS = '''def tidy(v):
    return v.strip()
'''


def _app(tmp_path) -> Path:
    return _write(tmp_path / "app", {"web/__init__.py": "", "web/routes.py": ROUTES, "svc/__init__.py": "",
                                     "svc/worker.py": WORKER, "svc/helpers.py": HELPERS})


def _cand(methods, sink, path=()):
    return Candidate(tuple(methods), sink, tuple(path))


# --- packets ------------------------------------------------------------------------------------------------------
def test_dedup_caps_three_distinct_shortest_first_and_orders():
    s = ("b.py", 9, "run")
    group = [_cand([("a.py", "e"), ("m.py", f"x{i}"), ("b.py", "s")], s) for i in range(4)]
    group += [_cand([("a.py", "e"), ("b.py", "s")], s), _cand([("a.py", "e"), ("b.py", "s")], s)]  # duplicate
    other = _cand([("a.py", "e2"), ("b.py", "s")], ("b.py", 2, "run"))
    out = dedup(group + [other])
    same = [c for c in out if c.entry_method == ("a.py", "e")]
    assert len(same) == 3 and len({c.methods for c in same}) == 3
    assert len(same[0].methods) == 2 and same[1].methods[1] == ("m.py", "x0")
    keys = [(len(c.methods), c.sink[0], c.sink[1], c.methods) for c in out]
    assert keys == sorted(keys) and out[0] is other


def test_index_rows_are_facts_charged_once(tmp_path):
    view = RepoView(_app(tmp_path), Budget(10_000))
    c = _cand([("web/routes.py", "handle_a"), ("svc/worker.py", "go")], ("svc/worker.py", 6, "check_output"))
    rows = index_items([c])
    assert rows == [Evidence("fact", key="cand:1",
                             text="[1] web/routes.py:handle_a -> svc/worker.py:go -> svc/worker.py:6 (check_output)",
                             paths=("web/routes.py", "svc/worker.py"))]
    tools, _ = make_tools(view, [c])
    first = view.render(tools["candidates"]({}))
    spent = view.budget.spent
    assert view.render(tools["candidates"]({})) == first and view.budget.spent == spent > 0
    assert sum(1 for k, _ in view.budget.ledger if k == ("fact", "cand:1")) == 1


def test_slice_whole_body_and_imports(tmp_path):
    view = RepoView(_app(tmp_path), Budget(10_000))
    table = FunctionTable(view)
    c = _cand([("web/routes.py", "handle_a"), ("svc/worker.py", "go")], ("svc/worker.py", 6, "check_output"),
              [("web/routes.py", 12), ("svc/worker.py", 6)])
    items = slice_items(table, c)
    assert {it.kind for it in items} == {"line"}
    got = [(it.rel, it.n) for it in items]
    assert got == [("web/routes.py", n) for n in (1, 3, 4, 5, 10, 11, 12)] + [("svc/worker.py", n) for n in (1, 4, 5, 6)]


def test_slice_long_function_uses_path_context_and_control_lines(tmp_path):
    body = "".join(f"    x{i} = {i}\n" for i in range(100))
    src = ("import os\n\n\n@deco\ndef big(v):\n" + body[:2000] + "    if v:\n        pass\n" + body
           + "    return os.system(v)\n")
    view = RepoView(_write(tmp_path / "app", {"m.py": src}), Budget(10**6))
    table = FunctionTable(view)
    fn = table.get("m.py", "big")
    assert fn.start == 4 and fn.def_line == 5 and fn.end - fn.start + 1 > 80
    sink_line = fn.end
    if_line = next(n for n, t in enumerate(view.lines("m.py"), 1) if t.strip() == "if v:")
    lines = [it.n for it in slice_items(table, _cand([("m.py", "big")], ("m.py", sink_line, "system"),
                                                      [("m.py", sink_line)]))]
    assert lines == sorted(set(lines))
    assert {1, 4, 5, if_line, sink_line, sink_line - 3} <= set(lines) and sink_line - 4 not in lines
    assert len(lines) < 20


def test_tools_identical_across_producers_and_neutral_menu(tmp_path):
    view = RepoView(_app(tmp_path), Budget(10_000))
    r_cands, _ = retriever.candidates(view)
    h_cands = graph_index.flows_to_candidates([], FunctionTable(view), view.root)
    (rt, rm), (ht, hm) = make_tools(view, r_cands), make_tools(view, h_cands)
    assert set(rt) == set(ht) == {"candidates", "open_candidate"} and rm == hm == MENU
    lowered = MENU.lower()
    for word in ("vuln", "sink", "graph", "retriev", "taint", "inject", "danger", "exploit", "flow"):
        assert word not in lowered, word
    assert "%" not in MENU and TASK % {"extra_menu": MENU}
    assert ht["open_candidate"]({"i": 1}) == "error: no such candidate"
    assert rt["open_candidate"]({"i": "x"}) == "error: no such candidate"
    assert all(isinstance(e, Evidence) for e in rt["open_candidate"]({"i": 1}))


# --- retriever ----------------------------------------------------------------------------------------------------
def test_retriever_resolves_import_aliases_and_skips_constant_args(tmp_path):
    view = RepoView(_app(tmp_path), Budget(10_000))
    cands, stats = retriever.candidates(view)
    entries = {c.entry_method for c in cands}
    assert ("web/routes.py", "handle_a") in entries      # import svc.worker as w; w.go(...)
    assert ("web/routes.py", "handle_b") in entries      # from svc.worker import go as launch
    assert ("web/routes.py", "handle_c") not in entries  # never reaches a catalog call
    assert {c.sink for c in cands} == {("svc/worker.py", 6, "check_output")}
    assert stats["n_sink_sites"] == 1 and view.budget.spent == 0
    a = next(c for c in cands if c.entry_method == ("web/routes.py", "handle_a"))
    assert a.path_lines == (("web/routes.py", 12), ("svc/worker.py", 6))


def test_retriever_from_package_import_module_and_attribute_fallback(tmp_path):
    root = _write(tmp_path / "app", {
        "web.py": "from flask import Flask, request\nfrom lib import tools\n\napp = Flask(__name__)\n\n\n"
                  "@app.route('/x')\ndef x():\n    return tools.mk(request.args['v'])\n\n\n"
                  "@app.route('/y')\ndef y():\n    return Store().put(request.args['v'])\n",
        "lib/__init__.py": "",
        "lib/tools.py": "def mk(v):\n    return open(v)\n",
        "store.py": "import sqlite3\n\n\nclass Store:\n    def put(self, q):\n        return sqlite3.connect('d').execute(q)\n",
    })
    cands, _ = retriever.candidates(RepoView(root, Budget(10_000)))
    got = {(c.entry_method, c.sink) for c in cands}
    assert (("web.py", "x"), ("lib/tools.py", 2, "open")) in got
    assert (("web.py", "y"), ("store.py", 6, "execute")) in got


@pytest.mark.parametrize(("hops", "found"), [(10, True), (11, False)])
def test_retriever_hop_limit(tmp_path, hops, found):
    files = {"r.py": "from flask import Flask\napp = Flask(__name__)\n\n\n@app.route('/')\ndef entry(v):\n"
                     "    return f1(v)\n"}
    src = files["r.py"]
    for i in range(1, hops):
        src += f"\n\ndef f{i}(v):\n    return f{i + 1}(v)\n"
    src += f"\n\ndef f{hops}(v):\n    import os\n    return os.system(v)\n"
    files["r.py"] = src
    cands, _ = retriever.candidates(RepoView(_write(tmp_path / f"app{hops}", files), Budget(10**6)))
    assert bool(cands) is found
    if found:
        assert len(cands[0].methods) == hops + 1 and cands[0].entry_method == ("r.py", "entry")


# --- graph index --------------------------------------------------------------------------------------------------
def test_parse_output_fails_closed_without_done_line():
    p = graph_index.OUT_PREFIX
    body = f'{p}{{"n_src":1,"n_sink":1}}\n{p}{{"sink":null,"steps":[]}}\n'
    with pytest.raises(RuntimeError, match="INCOMPLETE"):
        graph_index.parse_output(body)
    flows, stats = graph_index.parse_output(body + f'{p}{{"done":true,"n_flows":1}}\nnoise\n')
    assert len(flows) == 1 and stats == {"n_src": 1, "n_sink": 1, "n_flows": 1}


def test_flows_to_candidates_collapses_methods_and_drops_synthetic(tmp_path):
    view = RepoView(_app(tmp_path), Budget(10_000))
    root = str(view.root)
    step = lambda f, m, n: {"file": f, "method": m, "mline": -1, "line": n}
    flow = {"sink": {"file": "svc/worker.py", "method": "go", "line": 6, "name": "check_output", "code": ""},
            "steps": [step("web/routes.py", "<module>", 1), step(f"{root}/web/routes.py", "handle_a", 12),
                      step("web/routes.py", "handle_a", 12), step("svc/worker.py", "<lambda>0", 5),
                      step("svc/worker.py", "go", 5), step("svc/worker.py", "go", 6)]}
    (c,) = graph_index.flows_to_candidates([flow], FunctionTable(view), view.root)
    assert c.methods == (("web/routes.py", "handle_a"), ("svc/worker.py", "go"))
    assert c.entry_method == ("web/routes.py", "handle_a") and c.sink == ("svc/worker.py", 6, "check_output")
    assert c.path_lines == (("web/routes.py", 1), ("web/routes.py", 12), ("svc/worker.py", 5), ("svc/worker.py", 6))


def test_build_script_fills_every_placeholder(tmp_path):
    script = graph_index.build_script(tmp_path / "x.cpg.bin")
    assert not any(ph in script for ph in ("__CPG__", "__CATALOG__", "__PREFIX__"))
    assert '"execute"' in script and graph_index.OUT_PREFIX in script and str(tmp_path / "x.cpg.bin") in script


@pytest.mark.skipif(os.environ.get("EXP0017_JOERN") != "1", reason="set EXP0017_JOERN=1 to run real Joern")
def test_graph_index_real_joern(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    executor = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    if executor.joern_version is None:
        pytest.skip("Joern unavailable or not network-isolated")
    view = RepoView(_app(tmp_path), Budget(10_000))
    cands, stats = graph_index.candidates(executor, view, tmp_path / "work")
    assert len(cands) >= 1 and stats["n_flows"] >= 1
    assert ("svc/worker.py", 6, "check_output") in {c.sink for c in cands}
