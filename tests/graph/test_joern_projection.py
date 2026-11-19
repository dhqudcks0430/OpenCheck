"""L0 2b Joern projection (spec §5 L0 저장소 지도): CPG facts → RepoMapV1 graph fields.

Offline: the Joern boundary is a fake executor; the pure facts → EntryPointV1/CallEdgeV1/SecurityContextV1
projection is driven by (a) ``fixtures/joern_projection_facts.txt`` — the verbatim fact stream real Joern 4.0.677
emitted for ``fixtures/joern_projection_repo`` — and (b) synthetic fact records per rule. The real-Joern run is
opt-in: ``SDA_JOERN=1``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from pathlib import Path

import pytest

from opencheck.graph import joern_projection as jp
from opencheck.graph.cpg.runner import ProcessResult
from opencheck.graph.joern_projection import (
    JoernProjectionError,
    build_repo_map_with_joern,
    build_script,
    parse_output,
    project_facts,
    source_definitions,
)
from opencheck.graph.repo_graph import (
    CallEdgeV1,
    EntryPointV1,
    SecurityContextV1,
)

FIXTURES = Path(__file__).with_name("fixtures")
REPO = FIXTURES / "joern_projection_repo"
REAL_FACTS = (FIXTURES / "joern_projection_facts.txt").read_text(encoding="utf-8")
PROJECTED = frozenset({"webapp/__init__.py", "webapp/app.py", "webapp/db.py", "webapp/tasks.py", "webapp/urls.py",
                       "webapp/views.py"})
REAL_DEFS = {p: source_definitions(p, (REPO / p).read_bytes()) for p in PROJECTED}

EXPECTED_ENTRIES = {
    ("webapp/app.py", None, "cli_main", "python.main_guard"),
    ("webapp/app.py", None, "wsgi_app", "app_object.wsgi"),
    ("webapp/app.py", "items", "http_route", "decorator.http_route"),
    ("webapp/app.py", "run_cmd", "http_route", "decorator.http_route"),
    ("webapp/db.py", "application", "wsgi_callable", "signature.wsgi"),
    ("webapp/tasks.py", "asgi_app", "asgi_callable", "signature.asgi"),
    ("webapp/tasks.py", "cli", "cli_command", "decorator.cli_command"),
    ("webapp/tasks.py", "job", "task", "decorator.task"),
    ("webapp/tasks.py", "main", "cli_main", "cli.argparse"),
    ("webapp/tasks.py", "read_a", "http_route", "decorator.http_route"),
    ("webapp/views.py", "ItemView.get", "http_view_method", "class_base.view"),
    ("webapp/views.py", "ItemView.get", "http_view_method", "registration.class_view"),
    ("webapp/views.py", "index", "http_route", "registration.urlconf"),
    ("webapp/views.py", "index", "http_view", "convention.django_view_module"),
}
EXPECTED_SITES = {
    ("webapp/app.py", 9, "config_read"),       # os.environ.get(...)
    ("webapp/app.py", 9, "config_write"),      # app.config["SECRET_KEY"] = ...
    ("webapp/app.py", 17, "auth_check"),       # @login_required
    ("webapp/app.py", 25, "sink.command"),     # subprocess.run
    ("webapp/app.py", 26, "config_read"),      # os.getenv
    ("webapp/app.py", 34, "sink.code_eval"),   # eval
    ("webapp/db.py", 7, "sink.sql"),           # cur.execute
    ("webapp/tasks.py", 13, "sink.deserialization"),  # pickle.loads
    ("webapp/views.py", 6, "config_read"),     # settings.DEBUG
    ("webapp/views.py", 19, "config_read"),    # django.conf.settings.ALLOWED_HOSTS (dotted base)
}
EXPECTED_EDGES_SUBSET = {
    ("webapp/app.py::items", "webapp/db.py::run_query"),              # receiver-less, import-resolved
    ("webapp/app.py::Report.render", "webapp/app.py::Report.evaluate"),  # self call, same class
    ("webapp/views.py::ItemView.get", "webapp/views.py::ItemView.load"),
    ("webapp/app.py::run_cmd", "subprocess.run"),
    ("webapp/app.py::<module>", "os.environ.get"),
    ("webapp/app.py::<module>", "flask.Flask"),
    ("webapp/app.py::Report.evaluate", "eval"),
    ("webapp/db.py::run_query", "cur.execute"),
    ("webapp/tasks.py::main", "parse_args"),
}
TARGET_TOKENS = ("vulnpy", "pygoat", "dvna", "djangoat", "dvpwa", "benchmarkpython", "repopairbench")


def _ok(stdout: str = "") -> ProcessResult:
    return ProcessResult(0, stdout, "", False, 1, None)


class FakeExecutor:
    """JoernExecutor-shaped fake: records the staged input and the script; returns canned results."""

    joern_version = "fake-4.0"

    def __init__(self, stdout: str = REAL_FACTS, *, parse: ProcessResult | None = None,
                 query: ProcessResult | None = None, write_cpg: bool = True) -> None:
        self.stdout, self._parse, self._query, self.write_cpg = stdout, parse, query, write_cpg
        self.staged: list[str] | None = None
        self.script: str | None = None
        self.calls: list[str] = []

    def parse(self, frontend, input_dir, out_cpg, timeout_s, *, max_memory_mb):
        self.calls.append(f"parse:{frontend}")
        self.staged = sorted(p.relative_to(input_dir).as_posix() for p in input_dir.rglob("*") if p.is_file())
        self.staged_bytes = {p: (input_dir / p).read_bytes() for p in self.staged}
        if self.write_cpg:
            out_cpg.write_bytes(b"cpg")
        return self._parse or _ok()

    def query(self, script, workdir, timeout_s, *, max_memory_mb):
        self.calls.append("query")
        self.script = script
        return self._query or _ok(self.stdout)


def _facts(*records: dict, files: tuple[str, ...] = ("pkg/a.py",), counts_delta: dict | None = None) -> str:
    """Synthetic fact stream: file records + ``records`` + a matching completion tally."""
    rows = [{"t": "file", "name": f} for f in files] + list(records)
    tally = Counter(r["t"] for r in rows)
    for k, v in (counts_delta or {}).items():
        tally[k] += v
    rows.append({"t": "done", "counts": dict(tally)})
    return "\n".join("SDAJSON " + json.dumps(r) for r in rows) + "\n"


def _m(name: str, params: tuple[str, ...] = (), file: str = "pkg/a.py", line: int = 1) -> dict:
    full = f"{file}:<module>" if name == "<module>" else f"{file}:<module>.{name}"
    return {"t": "method", "file": file, "full": full, "name": name.rsplit(".", 1)[-1], "line": line,
            "params": list(params)}


def _call(caller: str, name: str, *, recv: str | None = None, mfn: str = "<unknownFullName>", line: int = 5,
          file: str = "pkg/a.py", args: tuple[dict, ...] = ()) -> dict:
    full = f"{file}:<module>" if caller == "<module>" else f"{file}:<module>.{caller}"
    return {"t": "call", "file": file, "caller": full, "line": line, "name": name, "recv": recv, "mfn": mfn,
            "args": list(args)}


def _arg(idx: int, code: str, *, name: str | None = None, refs: tuple[str, ...] = (),
         views: tuple[str, ...] = (), nested: tuple[str, ...] = ()) -> dict:
    """``views``: top-level factory receivers; ``nested``: receivers of factory calls enclosed by another call."""
    return {"idx": idx, "name": name, "code": code, "refs": list(refs),
            "views": sorted([{"recv": v, "top": True} for v in views] + [{"recv": v, "top": False} for v in nested],
                            key=lambda v: (v["recv"], v["top"]))}


def _imp(alias: str, entity: str, file: str = "pkg/a.py") -> dict:
    return {"t": "import", "file": file, "entity": entity, "as": alias}


def _dec(name: str, *codes: str, file: str = "pkg/a.py", line: int = 3) -> dict:
    return {"t": "decorated", "file": file, "full": f"{file}:<module>.{name}",
            "decorators": [{"code": c, "line": line + i} for i, c in enumerate(codes)]}


def _project(stdout: str, projected: frozenset[str] = frozenset({"pkg/a.py"}), defs: dict | None = None):
    return project_facts(parse_output(stdout), projected, defs or {f: frozenset() for f in projected})


def _ep(entries) -> set[tuple]:
    return {(e.file, e.func, e.kind, e.rule_id) for e in entries}


def _sites(sites) -> set[tuple]:
    return {(s.file, s.line, s.kind) for s in sites}


def _edges(edges) -> set[tuple]:
    return {(e.caller, e.callee) for e in edges}


# --- assembly over the real fact stream (fake Joern) ------------------------------------------------------------


def test_real_fact_stream_projects_to_validated_repo_map(tmp_path):
    ex = FakeExecutor()
    m = build_repo_map_with_joern(REPO, repo_label="fixture", revision="r1", executor=ex, workdir_base=tmp_path)
    assert _ep(m.entry_points) == EXPECTED_ENTRIES
    assert _sites(m.security_context) == EXPECTED_SITES
    assert EXPECTED_EDGES_SUBSET <= _edges(m.call_edges)
    assert all(isinstance(e, CallEdgeV1) for e in m.call_edges)
    assert m.snapshot.repo == "fixture" and m.snapshot.revision == "r1"
    assert m.stats.entry_point_count == len(m.entry_points) == len(EXPECTED_ENTRIES)
    assert m.stats.security_context_count == len(EXPECTED_SITES)
    # the JS file is inventoried + served but never staged into the Python CPG (and carries no graph facts)
    js = next(e for e in m.input_inventory if e.path == "static/site.js")
    assert js.served and js.lang == "javascript"
    assert ex.staged == sorted(PROJECTED)
    assert all(ex.staged_bytes[p] == (REPO / p).read_bytes() for p in PROJECTED)
    assert ex.calls == ["parse:pysrc2cpg", "query"]
    assert not list(tmp_path.iterdir())  # private workdir removed


def test_real_fact_stream_parse_is_strict_and_complete():
    facts = parse_output(REAL_FACTS)
    assert set(facts.files) - {"N/A"} == PROJECTED
    assert len(facts.calls) == 31 and len(facts.decorated) == 5 and len(facts.classes) == 2
    assert {(i.alias, i.entity) for i in facts.imports if i.file == "webapp/urls.py"} >= {("views", "webapp.views")}
    items = next(d for d in facts.decorated if d.full.endswith(".items"))
    assert [(d.code, d.line) for d in items.decorators] == [('app.route("/items")', 16), ("login_required", 17)]


def test_projection_is_deterministic_and_sorted(tmp_path):
    a = build_repo_map_with_joern(REPO, repo_label="fixture", executor=FakeExecutor(), workdir_base=tmp_path)
    b = build_repo_map_with_joern(REPO, repo_label="fixture", executor=FakeExecutor(), workdir_base=tmp_path)
    assert a == b
    assert list(a.call_edges) == sorted(a.call_edges, key=lambda e: (e.caller, e.callee))
    assert list(a.security_context) == sorted(a.security_context, key=lambda s: (s.file, s.line, s.kind))


def test_staged_paths_are_relativized_when_joern_reports_absolute_files():
    root = "/w/src"
    absolute = REAL_FACTS.replace('"webapp/', f'"{root}/webapp/')
    facts = parse_output(absolute, staged_root=root)
    entries, _, sites = project_facts(facts, PROJECTED, REAL_DEFS)
    assert _ep(entries) == EXPECTED_ENTRIES and _sites(sites) == EXPECTED_SITES


# --- entry-point rules -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("codes", "expected"), [
    (('app.route("/x")',), {("http_route", "decorator.http_route")}),
    (('bp.get("/x")',), {("http_route", "decorator.http_route")}),
    (('route("/x")',), {("http_route", "decorator.http_route")}),          # bottle-style bare route
    (("app.get",), set()),                                                # attribute without a call: not a route
    (('get("/x")',), set()),                                              # bare verb is not a route
    (("api_view(['GET'])",), {("http_view", "decorator.http_view")}),
    (("require_POST",), {("http_view", "decorator.http_view")}),
    (("click.command()",), {("cli_command", "decorator.cli_command")}),
    (("cli.group()",), {("cli_command", "decorator.cli_command")}),
    (("click.command",), set()),
    (("app.task(bind=True)",), {("task", "decorator.task")}),
    (("shared_task",), {("task", "decorator.task")}),
    (("receiver(post_save)",), {("event_handler", "decorator.event_handler")}),
    (('sio.on("msg")',), {("event_handler", "decorator.event_handler")}),
    (('on("msg")',), set()),                                              # bare `on` is too generic
    (("app.errorhandler(404)",), {("http_hook", "decorator.http_hook")}),
    (("before_request",), set()),                                         # hooks need the attribute form
    (("staticmethod",), set()),
    (("property", "functools.lru_cache()"), set()),
])
def test_decorator_entry_rules(codes, expected):
    entries, _, _ = _project(_facts(_m("<module>"), _m("f"), _dec("f", *codes)))
    assert {(e.kind, e.rule_id) for e in entries} == expected
    assert all(e.func == "f" and e.file == "pkg/a.py" for e in entries)


@pytest.mark.parametrize(("params", "kind"), [
    (("environ", "start_response"), "wsgi_callable"),
    (("self", "environ", "start_response"), "wsgi_callable"),
    (("scope", "receive", "send"), "asgi_callable"),
    (("environ",), None),
    (("scope", "receive"), None),
])
def test_signature_rules(params, kind):
    entries, _, _ = _project(_facts(_m("<module>"), _m("h", params)))
    assert {e.kind for e in entries} == ({kind} if kind else set())


@pytest.mark.parametrize(("file", "name", "params", "hit"), [
    ("pkg/views.py", "index", ("request",), True),
    ("pkg/views/user.py", "show", ("request", "pk"), True),
    ("pkg/views.py", "helper", ("x",), False),                 # first parameter is not `request`
    ("pkg/views.py", "Cls.get", ("request",), False),          # not a top-level function
    ("pkg/utils.py", "index", ("request",), False),            # not a views module
])
def test_django_view_module_convention(file, name, params, hit):
    entries, _, _ = _project(_facts(_m("<module>", file=file), _m(name, params, file=file), files=(file,)),
                             frozenset({file}))
    assert (("http_view", "convention.django_view_module") in {(e.kind, e.rule_id) for e in entries}) is hit


def test_class_base_view_methods_only_for_view_bases():
    cls_v = {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.V", "bases": ["rest.py:<module>.APIView"]}
    cls_r = {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.R", "bases": ["x.py:<module>.Resource"]}
    cls_n = {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.N", "bases": ["x.py:<module>.Base"]}
    entries, _, _ = _project(_facts(_m("<module>"), _m("V.get"), _m("V.helper"), _m("R.post"), _m("N.get"),
                                    cls_v, cls_r, cls_n))
    assert _ep(entries) == {("pkg/a.py", "V.get", "http_view_method", "class_base.view"),
                            ("pkg/a.py", "R.post", "http_view_method", "class_base.view")}


def test_registration_takes_refs_only_from_the_callback_argument():
    idx_ref, fmt_ref = "pkg/a.py:<module>.index", "pkg/a.py:<module>.formatter"
    stdout = _facts(
        _m("<module>"), _m("index", ("request",)), _m("formatter", ("x",)),
        # path("a/", views.index, {"formatter": views.formatter}) — pysrc2cpg appends the callback METHOD_REF
        _call("<module>", "path", args=(_arg(1, '"a/"'), _arg(2, "views.index"),
                                        _arg(3, "tmp0 = {}", refs=(fmt_ref,)), _arg(4, "views.index", refs=(idx_ref,)))),
        # path("c/", view=index, name="c")
        _call("<module>", "path", line=6, args=(_arg(1, '"c/"'), _arg(-1, "index", name="view"),
                                                _arg(-1, '"c"', name="name"), _arg(4, "index", refs=(idx_ref,)))),
        # app.add_url_rule("/e", "e", view_func=views.index) — endpoint name "e" is not the callback
        _call("<module>", "add_url_rule", recv="app", line=7,
              args=(_arg(0, "app"), _arg(1, '"/e"'), _arg(2, '"e"'), _arg(-1, "views.index", name="view_func"),
                    _arg(5, "views.index", refs=(idx_ref,)))),
        # path("x/", "external.view") with an external ref: not an in-repo entry
        _call("<module>", "path", line=8, args=(_arg(1, '"x/"'), _arg(2, "admin.urls",
                                                                     refs=("django/contrib.py:<module>.urls",)))))
    entries, _, _ = _project(stdout)
    assert _ep(entries) == {("pkg/a.py", "index", "http_route", "registration.urlconf"),
                            ("pkg/a.py", "index", "http_route", "registration.add_route")}


def test_class_view_registration_resolves_through_scoped_imports_only():
    files = ("pkg/urls.py", "pkg/views.py", "pkg/other.py")
    cls = {"t": "class", "file": "pkg/views.py", "full": "pkg/views.py:<module>.Item", "bases": []}
    w1 = {"t": "class", "file": "pkg/views.py", "full": "pkg/views.py:<module>.Widget", "bases": []}
    w2 = {"t": "class", "file": "pkg/other.py", "full": "pkg/other.py:<module>.Widget", "bases": []}
    local = {"t": "class", "file": "pkg/urls.py", "full": "pkg/urls.py:<module>.Local", "bases": []}

    def reg(view: str, line: int) -> dict:
        return _call("<module>", "path", file="pkg/urls.py", line=line,
                     args=(_arg(1, '"r/"'), _arg(2, f"{view}.as_view()", views=(view,))))

    stdout = _facts(
        _m("<module>", file="pkg/urls.py"), _m("<module>", file="pkg/views.py"), _m("<module>", file="pkg/other.py"),
        _m("Item.get", file="pkg/views.py"), _m("Widget.post", file="pkg/views.py"),
        _m("Widget.put", file="pkg/other.py"), _m("Local.delete", file="pkg/urls.py"), cls, w1, w2, local,
        _imp("views", "pkg.views", "pkg/urls.py"), _imp("IV", "pkg.views.Item", "pkg/urls.py"),
        _imp("third_party", "third_party", "pkg/urls.py"), _imp("other", ".other", "pkg/urls.py"),
        reg("views.Item", 1), reg("IV", 2), reg("third_party.Widget", 3), reg("views.Widget", 4),
        reg("other.Widget", 5), reg("Local", 6), reg("Unimported", 7), files=files)
    entries, _, _ = _project(stdout, frozenset(files))
    assert _ep(entries) == {
        ("pkg/views.py", "Item.get", "http_view_method", "registration.class_view"),    # views.Item and IV alias
        ("pkg/views.py", "Widget.post", "http_view_method", "registration.class_view"),  # module-qualified
        ("pkg/other.py", "Widget.put", "http_view_method", "registration.class_view"),   # relative import
        ("pkg/urls.py", "Local.delete", "http_view_method", "registration.class_view"),  # same-file class
    }  # third_party.Widget (external) and Unimported bind nothing


def test_inherited_handlers_and_framework_only_views():
    stdout = _facts(
        _m("<module>"), _m("Base.get"), _m("Child.post"),
        {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.Base", "bases": ["dj.py:<module>.View"]},
        {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.Child", "bases": ["pkg/a.py:<module>.Base"]},
        {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.ReportList",
         "bases": ["dj/generic.py:<module>.ListView"]},
        {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.Loop1", "bases": ["pkg/a.py:<module>.Loop2"]},
        {"t": "class", "file": "pkg/a.py", "full": "pkg/a.py:<module>.Loop2", "bases": ["pkg/a.py:<module>.Loop1"]})
    entries, _, _ = _project(stdout)
    assert _ep(entries) == {
        ("pkg/a.py", "Base.get", "http_view_method", "class_base.view"),
        ("pkg/a.py", "Child.post", "http_view_method", "class_base.view"),   # Child is a view via its served base
        ("pkg/a.py", "ReportList", "http_view_class", "class_base.view"),    # no served handler: class-level entry
    }  # inherited Base.get is reported once, on its served definition; base cycles terminate


def test_app_objects_argparse_and_main_guards():
    stdout = _facts(
        _m("<module>"), _m("create_app"), _m("main"),
        _call("create_app", "Flask", mfn="flask.py:<module>.Flask.__init__"),
        _call("<module>", "App", recv="falcon", mfn="falcon.py:<module>.App.__init__", line=6),
        _call("<module>", "FastAPI", mfn="fastapi.py:<module>.FastAPI.__init__", line=7),
        _call("main", "parse_args", recv="tmp0", line=8),
        _call("<module>", "App", recv="other", line=9),                        # a non-framework `App` is nothing
        {"t": "guard", "file": "pkg/a.py", "line": 20, "cond": "'__main__' == __name__"},
        {"t": "guard", "file": "pkg/a.py", "line": 30, "cond": '"__main__" in sys.argv'})
    entries, _, _ = _project(stdout)
    assert _ep(entries) == {("pkg/a.py", "create_app", "wsgi_app", "app_object.wsgi"),
                            ("pkg/a.py", None, "wsgi_app", "app_object.wsgi"),
                            ("pkg/a.py", None, "asgi_app", "app_object.asgi"),
                            ("pkg/a.py", "main", "cli_main", "cli.argparse"),
                            ("pkg/a.py", None, "cli_main", "python.main_guard")}


# --- call-edge callee policy -------------------------------------------------------------------------------------


def test_callee_trusts_in_repo_binding_only_for_receiverless_or_own_class_self_calls():
    stdout = _facts(
        _m("<module>"), _m("f"), _m("g"), _m("A.run"), _m("A.step"), _m("B.step"), _m("Handler.get"),
        _call("f", "g", mfn="pkg/a.py:<module>.g"),
        _call("A.run", "step", recv="self", mfn="pkg/a.py:<module>.A.step", line=6),
        _call("A.run", "step", recv="self", mfn="pkg/a.py:<module>.B.step", line=7),      # other class
        _call("f", "get", recv="os.environ", mfn="pkg/a.py:<module>.Handler.get", line=8),  # Joern name-binding
        _call("f", "run", recv="subprocess", mfn="subprocess.py:<module>.run", line=9),
        _call("f", "urlopen", mfn="urllib/request.py:<module>.urlopen", line=10),
        _call("f", "eval", mfn="__builtin.eval", line=11),
        _call("f", "cursor", recv="conn", mfn="sqlite3.py:<module>.connect.<returnValue>.cursor", line=12),
        _call("f", "send", line=13),
        _call("f", "load", recv="get_obj()", line=14),
        _call("f", "x", mfn="pkg/a.py:<module>.missing", line=15),                 # in-repo but unknown method
        _call("f", "execute", recv="__newInstance_cur", line=16))               # an ordinary name is kept
    _, edges, _ = _project(stdout)
    assert _edges(edges) == {
        ("pkg/a.py::f", "pkg/a.py::g"),
        ("pkg/a.py::A.run", "pkg/a.py::A.step"),
        ("pkg/a.py::A.run", "self.step"),
        ("pkg/a.py::f", "os.environ.get"),
        ("pkg/a.py::f", "subprocess.run"),
        ("pkg/a.py::f", "urllib.request.urlopen"),
        ("pkg/a.py::f", "eval"),
        ("pkg/a.py::f", "conn.cursor"),
        ("pkg/a.py::f", "send"),
        ("pkg/a.py::f", "load"),
        ("pkg/a.py::f", "x"),
        ("pkg/a.py::f", "__newInstance_cur.execute"),
    }
    assert all(e.caller_file == "pkg/a.py" for e in edges)


# --- security-context rules --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("call", "kind"), [
    (_call("f", "execute", recv="cur"), "sink.sql"),
    (_call("f", "text", mfn="sqlalchemy.py:<module>.text"), "sink.sql"),
    (_call("f", "system", recv="os", mfn="os.py:<module>.system"), "sink.command"),
    (_call("f", "run", recv="subprocess", mfn="subprocess.py:<module>.run"), "sink.command"),
    (_call("f", "run", recv="app", mfn="flask.py:<module>.Flask.run"), None),
    (_call("f", "eval", mfn="__builtin.eval"), "sink.code_eval"),
    (_call("f", "compile", recv="re", mfn="re.py:<module>.compile"), None),       # re.compile is not code eval
    (_call("f", "loads", recv="pickle", mfn="pickle.py:<module>.loads"), "sink.deserialization"),
    (_call("f", "loads", recv="json", mfn="json.py:<module>.loads"), None),
    (_call("f", "render_template_string"), "sink.template"),
    (_call("f", "open", mfn="__builtin.open"), "sink.file_path"),
    (_call("f", "get", recv="requests", mfn="requests.py:<module>.get"), "sink.http_request"),
    (_call("f", "redirect"), "sink.redirect"),
    (_call("f", "check_password", recv="user"), "auth_check"),
    (_call("f", "getenv", recv="os", mfn="os.py:<module>.getenv"), "config_read"),
    (_call("f", "get", recv="app.config"), "config_read"),
    (_call("f", "get", recv="request.args"), None),
])
def test_call_site_kinds(call, kind):
    _, _, sites = _project(_facts(_m("<module>"), _m("f"), call))
    assert _sites(sites) == ({("pkg/a.py", 5, kind)} if kind else set())


def test_decorator_and_access_sites():
    stdout = _facts(
        _m("<module>"), _m("v"), _m("w"),
        _dec("v", 'app.route("/v")', "login_required", "csrf_exempt", line=3),
        _dec("w", "permission_required('x')", "admin_only", line=10),
        {"t": "access", "file": "pkg/a.py", "caller": "pkg/a.py:<module>", "line": 20, "code": "os.environ['K']",
         "base": "os.environ", "store": False},
        {"t": "access", "file": "pkg/a.py", "caller": "pkg/a.py:<module>.v", "line": 21, "code": "app.config['K']",
         "base": "app.config", "store": True})
    _, _, sites = _project(stdout)
    assert _sites(sites) == {("pkg/a.py", 4, "auth_check"), ("pkg/a.py", 5, "csrf_exempt"),
                             ("pkg/a.py", 10, "auth_check"), ("pkg/a.py", 20, "config_read"),
                             ("pkg/a.py", 21, "config_write")}
    assert all(isinstance(s, SecurityContextV1) for s in sites)


# --- fail-closed -------------------------------------------------------------------------------------------------


class _NoJoern(FakeExecutor):
    joern_version = None


@pytest.mark.parametrize("executor", [None, _NoJoern()])
def test_joern_unavailable_refuses_before_any_work(executor, tmp_path):
    with pytest.raises(JoernProjectionError) as exc:
        build_repo_map_with_joern(REPO, repo_label="fixture", executor=executor, workdir_base=tmp_path)
    assert exc.value.code == "JOERN_UNAVAILABLE"
    assert executor is None or executor.calls == []


def test_no_served_python_fails_closed(tmp_path):
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / "a.js").write_text("x\n")
    with pytest.raises(JoernProjectionError) as exc:
        build_repo_map_with_joern(tmp_path / "repo", repo_label="r", executor=FakeExecutor())
    assert exc.value.code == "NO_PROJECTABLE_FILES"


@pytest.mark.parametrize(("kwargs", "code"), [
    ({"parse": ProcessResult(1, "", "boom", False, 1, None)}, "JOERN_PARSE_FAILED"),
    ({"parse": ProcessResult(None, "", "", True, 1, None)}, "JOERN_PARSE_FAILED"),
    ({"parse": ProcessResult(None, "", "", False, 1, None, "max_memory_mb")}, "JOERN_PARSE_FAILED"),
    ({"write_cpg": False}, "JOERN_PARSE_FAILED"),
    ({"query": ProcessResult(1, REAL_FACTS, "err", False, 1, None)}, "JOERN_QUERY_FAILED"),
    ({"query": ProcessResult(None, REAL_FACTS, "", True, 1, None)}, "JOERN_QUERY_FAILED"),
    ({"query": ProcessResult(None, "", "", False, 1, None, "max_output_bytes")}, "JOERN_QUERY_FAILED"),
    ({"stdout": ""}, "JOERN_OUTPUT_INCOMPLETE"),
    ({"stdout": REAL_FACTS.rsplit("SDAJSON ", 1)[0]}, "JOERN_OUTPUT_INCOMPLETE"),    # completion line cut off
])
def test_joern_failures_fail_closed_and_clean_up(kwargs, code, tmp_path):
    with pytest.raises(JoernProjectionError) as exc:
        build_repo_map_with_joern(REPO, repo_label="fixture", executor=FakeExecutor(**kwargs), workdir_base=tmp_path)
    assert exc.value.code == code
    assert not list(tmp_path.iterdir())


def test_dropped_record_is_detected_by_the_completion_tally():
    lines = REAL_FACTS.splitlines()
    victim = next(i for i, ln in enumerate(lines) if '"t":"call"' in ln)
    with pytest.raises(JoernProjectionError) as exc:
        parse_output("\n".join(lines[:victim] + lines[victim + 1:]))
    assert exc.value.code == "JOERN_OUTPUT_INCOMPLETE"


@pytest.mark.parametrize("stdout", [
    "SDAJSON {not json\n",
    "SDAJSON [1, 2]\n",
    _facts({"t": "mystery"}),
    _facts(_m("<module>")) + "SDAJSON " + json.dumps({"t": "file", "name": "late.py"}) + "\n",
    _facts({"t": "method", "file": "pkg/a.py", "full": "pkg/a.py:<module>", "name": "<module>", "line": "1",
            "params": []}),
    _facts({"t": "call", "file": "pkg/a.py", "caller": "pkg/a.py:<module>", "line": 1, "name": "f", "mfn": "x",
            "args": []}),                                                                      # recv key missing
    _facts({"t": "call", "file": "pkg/a.py", "caller": "pkg/a.py:<module>", "line": 1, "name": "f", "recv": None,
            "mfn": "x", "args": [{"idx": "2", "name": None, "code": "c", "refs": [], "views": []}]}),
    _facts({"t": "call", "file": "pkg/a.py", "caller": "pkg/a.py:<module>", "line": 1, "name": "f", "recv": None,
            "mfn": "x", "args": [{"idx": 2, "name": None, "code": "c", "refs": [], "views": ["V"]}]}),  # bare view
    _facts({"t": "call", "file": "pkg/a.py", "caller": "pkg/a.py:<module>", "line": 1, "name": "f", "recv": None,
            "mfn": "x", "args": [{"idx": 2, "name": None, "code": "c", "refs": [],
                                  "views": [{"recv": "V", "top": "yes"}]}]}),
    _facts({"t": "decorated", "file": "pkg/a.py", "full": "pkg/a.py:<module>.f", "decorators": []}),
    _facts({"t": "access", "file": "pkg/a.py", "caller": "pkg/a.py:<module>", "line": 1, "code": "c", "base": "b",
            "store": "yes"}),
    "SDAJSON " + json.dumps({"t": "done", "counts": {"file": True}}) + "\n",
])
def test_malformed_records_fail_closed(stdout):
    with pytest.raises(JoernProjectionError) as exc:
        parse_output(stdout)
    assert exc.value.code == "JOERN_OUTPUT_MALFORMED"


@pytest.mark.parametrize("files", [("pkg/a.py",), ("pkg/a.py", "pkg/b.py", "pkg/extra.py")])
def test_cpg_file_set_must_equal_the_staged_set(files):
    with pytest.raises(JoernProjectionError) as exc:
        _project(_facts(_m("<module>"), files=files), frozenset({"pkg/a.py", "pkg/b.py"}))
    assert exc.value.code == "CPG_FILE_MISMATCH"


@pytest.mark.parametrize("records", [
    (_m("<module>"), _m("f", file="pkg/other.py")),                               # method in a non-staged file
    (_m("<module>"), _call("ghost", "g")),                                         # caller is not a known method
    (_m("<module>"), _dec("ghost", "app.task")),                                   # decorated unknown method
    (_m("<module>"), {"t": "guard", "file": "pkg/zz.py", "line": 3, "cond": "__name__ == '__main__'"}),
    (_m("<module>"), {"t": "method", "file": "pkg/a.py", "full": "pkg/b.py:<module>.f", "name": "f", "line": 1,
                      "params": []}),                                               # full name / file disagree
])
def test_facts_naming_unknown_files_or_methods_fail_closed(records):
    with pytest.raises(JoernProjectionError) as exc:
        _project(_facts(*records))
    assert exc.value.code == "CPG_REFERENCE_UNKNOWN"


def test_site_without_source_line_fails_closed():
    with pytest.raises(JoernProjectionError) as exc:
        _project(_facts(_m("<module>"), _m("f"), _call("f", "eval", mfn="__builtin.eval", line=-1)))
    assert exc.value.code == "JOERN_OUTPUT_MALFORMED"


def test_snapshot_change_between_inventory_and_staging_fails_closed(tmp_path, monkeypatch):
    real = jp.collect_inventory

    def tampered(root, **kwargs):
        inv = real(root, **kwargs)
        inv["webapp/db.py"] = inv["webapp/db.py"] + b"\n# changed\n"
        return inv

    monkeypatch.setattr(jp, "collect_inventory", tampered)
    ex = FakeExecutor()
    with pytest.raises(JoernProjectionError) as exc:
        build_repo_map_with_joern(REPO, repo_label="fixture", executor=ex, workdir_base=tmp_path)
    assert exc.value.code == "SNAPSHOT_CHANGED" and ex.calls == []
    assert not list(tmp_path.iterdir())


def test_unknown_error_code_is_rejected():
    with pytest.raises(ValueError):
        JoernProjectionError("NOT_A_CODE")


# --- script + invariants -----------------------------------------------------------------------------------------


def test_script_fills_every_placeholder_and_quotes_the_cpg_path():
    script = build_script(Path('/w/odd "dir"/cpg.bin'))
    assert not re.search(r"__[A-Z_]+__", script.replace("__main__", "").replace("__name__", ""))
    assert 'importCpg("/w/odd \\"dir\\"/cpg.bin")' in script
    assert '"as_view"' in script and '"environ"' in script and '"path"' in script
    assert "println(\"SDAJSON " in script or "SDAJSON {" in script


def test_rules_and_script_carry_no_target_tokens():
    sources = [Path(jp.__file__).read_text(encoding="utf-8").lower(), build_script(Path("/c.bin")).lower()]
    sources += [p.read_text(encoding="utf-8").lower() for p in REPO.rglob("*") if p.is_file()]
    for token in TARGET_TOKENS:
        assert all(token not in s for s in sources), token


def test_entry_point_records_are_typed():
    entries, _, _ = _project(_facts(_m("<module>"), _m("f"), _dec("f", 'app.route("/")')))
    assert all(isinstance(e, EntryPointV1) for e in entries)


# --- real Joern (opt-in) -----------------------------------------------------------------------------------------


@pytest.mark.skipif(os.environ.get("SDA_JOERN") != "1", reason="opt-in: SDA_JOERN=1 (real Joern)")
def test_real_joern_projection_matches_the_recorded_fact_stream(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    ex = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    assert ex.joern_version is not None
    m = build_repo_map_with_joern(REPO, repo_label="fixture", executor=ex, workdir_base=tmp_path)
    assert _ep(m.entry_points) == EXPECTED_ENTRIES
    assert _sites(m.security_context) == EXPECTED_SITES
    assert EXPECTED_EDGES_SUBSET <= _edges(m.call_edges)
    assert m == build_repo_map_with_joern(REPO, repo_label="fixture", executor=FakeExecutor(), workdir_base=tmp_path)
    assert not list(tmp_path.iterdir())


# --- review r1 regressions: completeness, aliasing, attribution ----------------------------------------------------


def test_source_definitions_follow_joern_scoping_and_reject_unparseable_files():
    src = (b"def f():\n    def inner(): pass\n    class C:\n        def m(self): pass\n"
           b"class K:\n    async def a(self): pass\n    class N:\n        def n(self): pass\nlam = lambda: 1\n")
    assert source_definitions("x.py", src) == {"f", "f.inner", "f.C.m", "K.a", "K.N.n"}
    for bad in (b'print "py2"\n', b"def broken(:\n  pass\n", b"x = 1\x00\n"):
        with pytest.raises(JoernProjectionError) as exc:
            source_definitions("bad.py", bad)
        assert exc.value.code == "SOURCE_UNPARSEABLE"


@pytest.mark.parametrize(("records", "defs"), [
    ((), {"pkg/a.py": frozenset()}),                                   # file node only: no module body
    ((_m("<module>"), _m("f")), {"pkg/a.py": frozenset({"f", "g"})}),  # Joern dropped `def g`
])
def test_cpg_missing_module_or_def_fails_closed(records, defs):
    with pytest.raises(JoernProjectionError) as exc:
        _project(_facts(*records), defs=defs)
    assert exc.value.code == "CPG_COVERAGE_GAP"


def test_real_fact_stream_satisfies_the_source_definition_check():
    project_facts(parse_output(REAL_FACTS), PROJECTED, REAL_DEFS)
    gap = {**REAL_DEFS, "webapp/db.py": REAL_DEFS["webapp/db.py"] | {"vanished"}}
    with pytest.raises(JoernProjectionError) as exc:
        project_facts(parse_output(REAL_FACTS), PROJECTED, gap)
    assert exc.value.code == "CPG_COVERAGE_GAP"


def test_unparseable_served_file_fails_before_joern(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(REPO, repo)
    (repo / "webapp" / "legacy.py").write_text('print "py2"\n')
    (tmp_path / "w").mkdir()
    ex = FakeExecutor()
    with pytest.raises(JoernProjectionError) as exc:
        build_repo_map_with_joern(repo, repo_label="fixture", executor=ex, workdir_base=tmp_path / "w")
    assert exc.value.code == "SOURCE_UNPARSEABLE" and ex.calls == []
    assert not list((tmp_path / "w").iterdir())


def test_aliased_framework_constructors_are_app_objects():
    stdout = _facts(_m("<module>"),
                    _call("<module>", "F", mfn="flask.py:<module>.Flask.__init__"),
                    _call("<module>", "API", mfn="fastapi.py:<module>.FastAPI.__init__", line=6))
    entries, edges, _ = _project(stdout)
    assert {(e.kind, e.rule_id) for e in entries} == {("wsgi_app", "app_object.wsgi"), ("asgi_app", "app_object.asgi")}
    assert {e.callee for e in edges} == {"flask.Flask", "fastapi.FastAPI"}


@pytest.mark.parametrize("record", [
    _call("f", "eval", file="pkg/b.py") | {"caller": "pkg/a.py:<module>.f"},          # call filed under b.py
    {"t": "access", "file": "pkg/b.py", "caller": "pkg/a.py:<module>.f", "line": 2, "code": "c", "base": "settings",
     "store": False},
    {"t": "decorated", "file": "pkg/b.py", "full": "pkg/a.py:<module>.f",
     "decorators": [{"code": "app.task", "line": 1}]},
])
def test_record_file_must_match_its_method_file(record):
    stdout = _facts(_m("<module>"), _m("f"), _m("<module>", file="pkg/b.py"), record, files=("pkg/a.py", "pkg/b.py"))
    with pytest.raises(JoernProjectionError) as exc:
        _project(stdout, frozenset({"pkg/a.py", "pkg/b.py"}))
    assert exc.value.code == "CPG_REFERENCE_UNKNOWN"


def test_expected_defs_must_cover_exactly_the_projected_files():
    with pytest.raises(ValueError):
        _project(_facts(_m("<module>")), defs={"pkg/zz.py": frozenset()})


# --- review r2 regressions -------------------------------------------------------------------------------------


def _cls(full: str, *bases: str) -> dict:
    return {"t": "class", "file": full.split(":<module>")[0], "full": full, "bases": list(bases)}


def _reg_view(view: str, line: int, file: str) -> dict:
    return _call("<module>", "path", file=file, line=line, args=(_arg(1, '"r/"'), _arg(2, f"{view}.as_view()",
                                                                                        views=(view,))))


def test_class_resolution_uses_package_relative_and_canonical_module_identity():
    files = ("pkg/__init__.py", "pkg/urls.py", "pkg/views.py", "other/views.py", "views.py")
    mods = tuple(_m("<module>", file=f) for f in files)
    stdout = _facts(
        *mods, _m("Widget.get", file="pkg/views.py"), _m("Widget.post", file="other/views.py"),
        _m("Solo.put", file="views.py"),
        _cls("pkg/views.py:<module>.Widget"), _cls("other/views.py:<module>.Widget"), _cls("views.py:<module>.Solo"),
        _imp("Widget", ".views.Widget", "pkg/urls.py"),           # from .views import Widget
        _imp("views", "views", "pkg/urls.py"),                    # from . import views (Joern drops the dot)
        _imp("Solo", "third_party.views.Solo", "pkg/urls.py"),    # external package with a same-named module
        _reg_view("Widget", 1, "pkg/urls.py"), _reg_view("views.Widget", 2, "pkg/urls.py"),
        _reg_view("Solo", 3, "pkg/urls.py"), files=files)
    entries, _, _ = _project(stdout, frozenset(files))
    assert _ep(entries) == {("pkg/views.py", "Widget.get", "http_view_method", "registration.class_view")}


@pytest.mark.parametrize(("args", "mfn", "expected"), [
    # starlette app.add_route(path, route, methods=...) — a ref inside `methods` is not an endpoint
    ((_arg(0, "app"), _arg(1, '"/s"'), _arg(2, "h", refs=("pkg/a.py:<module>.h",)),
      _arg(3, "pick()", refs=("pkg/a.py:<module>.pick",))), "<unknownFullName>", {"h"}),
    # aiohttp router.add_route(method, path, handler) — the method-first form
    ((_arg(0, "router"), _arg(1, '"GET"'), _arg(2, '"/a"'), _arg(3, "h", refs=("pkg/a.py:<module>.h",))),
     "<unknownFullName>", {"h"}),
    ((_arg(0, "router"), _arg(1, "method"), _arg(2, "path"), _arg(3, "h", refs=("pkg/a.py:<module>.h",))),
     "aiohttp/web_urldispatcher.py:<module>.UrlDispatcher.add_route", {"h"}),
])
def test_add_route_selects_the_framework_signature(args, mfn, expected):
    stdout = _facts(_m("<module>"), _m("h"), _m("pick"), _call("<module>", "add_route", recv="app", mfn=mfn,
                                                              args=args))
    entries, _, _ = _project(stdout)
    assert {e.func for e in entries} == expected


def test_inherited_handler_follows_python_mro():
    stdout = _facts(
        _m("<module>"), _m("X.get"), _m("B.get"),
        _cls("pkg/a.py:<module>.X", "dj.py:<module>.View"), _cls("pkg/a.py:<module>.A", "pkg/a.py:<module>.X"),
        _cls("pkg/a.py:<module>.B"), _cls("pkg/a.py:<module>.Child", "pkg/a.py:<module>.A", "pkg/a.py:<module>.B"),
        _reg_view("Child", 9, "pkg/a.py"))
    entries, _, _ = _project(stdout)
    registered = {e.func for e in entries if e.rule_id == "registration.class_view"}
    assert registered == {"X.get"}  # Child -> A -> X -> View -> B: X.get wins, not B.get


def test_absolute_class_bases_are_normalized_with_the_staging_root():
    root = "/w/src"
    stdout = _facts(_m("<module>"), _m("Base.get"), _m("Child.post"),
                    _cls("pkg/a.py:<module>.Base", "dj.py:<module>.View"),
                    _cls("pkg/a.py:<module>.Child", "pkg/a.py:<module>.Base")).replace('"pkg/', f'"{root}/pkg/')
    entries, _, _ = project_facts(parse_output(stdout, staged_root=root), frozenset({"pkg/a.py"}),
                                  {"pkg/a.py": frozenset()})
    assert {e.func for e in entries} == {"Base.get", "Child.post"}


@pytest.mark.parametrize(("call", "kind"), [
    (_call("f", "C", mfn="builtins.py:<module>.compile"), "sink.code_eval"),   # from builtins import compile as C
    (_call("f", "E", mfn="__builtin.eval"), "sink.code_eval"),
    (_call("f", "compile", recv="re", mfn="re.py:<module>.compile"), None),
])
def test_resolved_builtin_aliases_keep_code_eval_sites(call, kind):
    _, _, sites = _project(_facts(_m("<module>"), _m("f"), call))
    assert {s.kind for s in sites} == ({kind} if kind else set())


def test_dangling_in_repo_callback_reference_fails_closed():
    stdout = _facts(_m("<module>"), _call("<module>", "path", args=(
        _arg(1, '"g/"'), _arg(2, "ghost", refs=("pkg/a.py:<module>.ghost",)))))
    with pytest.raises(JoernProjectionError) as exc:
        _project(stdout)
    assert exc.value.code == "CPG_REFERENCE_UNKNOWN"


def test_placeholder_tokens_inside_the_cpg_path_are_not_resubstituted():
    script = build_script(Path("/tmp/__REG_CALLS__/__PREFIX__/cpg.bin"))
    assert 'importCpg("/tmp/__REG_CALLS__/__PREFIX__/cpg.bin")' in script


# --- review r3 regressions -------------------------------------------------------------------------------------


def test_module_identity_prefers_exact_paths_over_source_root_suffixes():
    files = ("pkg/__init__.py", "pkg/urls.py", "pkg/views.py", "other/pkg/views.py", "views.py")
    stdout = _facts(
        *(_m("<module>", file=f) for f in files),
        _m("Widget.get", file="pkg/views.py"), _m("Widget.put", file="other/pkg/views.py"),
        _m("Solo.post", file="views.py"), _m("Solo.delete", file="pkg/views.py"),
        _cls("pkg/views.py:<module>.Widget"), _cls("other/pkg/views.py:<module>.Widget"),
        _cls("views.py:<module>.Solo"), _cls("pkg/views.py:<module>.Solo"),
        _imp("Widget", ".views.Widget", "pkg/urls.py"),       # relative: exactly pkg.views
        _imp("views", "views", "pkg/urls.py"),                # `import views`: the exact absolute module wins
        _reg_view("Widget", 1, "pkg/urls.py"), _reg_view("views.Solo", 2, "pkg/urls.py"), files=files)
    entries, _, _ = _project(stdout, frozenset(files))
    assert _ep(entries) == {("pkg/views.py", "Widget.get", "http_view_method", "registration.class_view"),
                            ("views.py", "Solo.post", "http_view_method", "registration.class_view")}


def test_add_route_handler_keyword_selects_the_method_first_signature():
    stdout = _facts(_m("<module>"), _m("h"), _call("<module>", "add_route", recv="router", args=(
        _arg(0, "router"), _arg(1, "method"), _arg(2, "path"), _arg(-1, "h", name="handler",
                                                                     refs=("pkg/a.py:<module>.h",)))))
    entries, _, _ = _project(stdout)
    assert {e.func for e in entries} == {"h"}


def test_external_base_earlier_in_the_mro_blocks_claiming_a_later_served_handler():
    stdout = _facts(
        _m("<module>"), _m("Local.get"),
        _cls("pkg/a.py:<module>.Local"),
        _cls("pkg/a.py:<module>.Child", "dj/generic.py:<module>.ListView", "pkg/a.py:<module>.Local"),
        _reg_view("Child", 9, "pkg/a.py"))
    entries, _, _ = _project(stdout)
    assert _ep(entries) == {("pkg/a.py", "Child", "http_view_class", "class_base.view"),
                            ("pkg/a.py", "Child", "http_view_class", "registration.class_view")}


def test_import_aliased_apis_keep_their_rules():
    idx = "pkg/a.py:<module>.index"
    stdout = _facts(
        _m("<module>"), _m("index", ("request",)), _m("f"),
        _imp("lr", "django.contrib.auth.decorators.login_required"), _imp("cmd", "click.command"),
        _dec("f", "lr", "cmd()", line=3),
        _call("<module>", "route", mfn="django/urls.py:<module>.path", line=20,
              args=(_arg(1, '"i/"'), _arg(2, "index"), _arg(3, "index", refs=(idx,)))),
        _call("f", "auth_fn", mfn="django/contrib/auth.py:<module>.authenticate", line=21),
        _call("f", "ge", mfn="os.py:<module>.getenv", line=22),
        _call("f", "render", mfn="flask.py:<module>.render_template_string", line=23))
    entries, _, sites = _project(stdout)
    assert {(e.func, e.kind, e.rule_id) for e in entries} == {
        ("index", "http_route", "registration.urlconf"), ("f", "cli_command", "decorator.cli_command")}
    assert _sites(sites) == {("pkg/a.py", 3, "auth_check"), ("pkg/a.py", 21, "auth_check"),
                             ("pkg/a.py", 22, "config_read"), ("pkg/a.py", 23, "sink.template")}


def test_callback_identity_uses_full_argument_text():
    long_a, long_b = "x" * 210 + ".index", "x" * 210 + ".other"
    stdout = _facts(_m("<module>"), _m("index"), _m("other"), _call("<module>", "path", args=(
        _arg(1, '"r/"'), _arg(2, long_a), _arg(3, long_a, refs=("pkg/a.py:<module>.index",)),
        _arg(4, long_b, refs=("pkg/a.py:<module>.other",)))))
    entries, _, _ = _project(stdout)
    assert {e.func for e in entries} == {"index"}


# --- review r4 regressions -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("call", "kinds"), [
    (_call("f", "raw", mfn="pickle.py:<module>.loads"), {"sink.deserialization"}),   # loads as raw: not SQL
    (_call("f", "Flask", mfn="fastapi.py:<module>.FastAPI.__init__"), {"asgi_app"}),  # FastAPI as Flask
])
def test_known_identity_wins_over_a_colliding_alias(call, kinds):
    entries, _, sites = _project(_facts(_m("<module>"), _m("f"), call))
    assert {s.kind for s in sites} | {e.kind for e in entries} == kinds


def test_aliased_registration_uses_the_resolved_api_signature():
    stdout = _facts(_m("<module>"), _m("index"), _m("helper"), _call(
        "<module>", "add_url_rule", mfn="django/urls.py:<module>.path",          # path as add_url_rule
        args=(_arg(1, '"r/"'), _arg(2, "index", refs=("pkg/a.py:<module>.index",)),
              _arg(3, "kw", refs=("pkg/a.py:<module>.helper",)))))
    entries, _, _ = _project(stdout)
    assert _ep(entries) == {("pkg/a.py", "index", "http_route", "registration.urlconf")}


def test_long_receivers_stay_distinct_callees():
    a, b = "r" * 210 + "a", "r" * 210 + "b"
    _, edges, _ = _project(_facts(_m("<module>"), _m("f"), _call("f", "execute", recv=a),
                                  _call("f", "execute", recv=b, line=6)))
    assert {e.callee for e in edges} == {f"{a}.execute", f"{b}.execute"}


# --- review r5 regressions -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("call", "kinds"), [
    (_call("f", "compile", mfn="re.py:<module>.compile"), set()),                     # from re import compile
    (_call("f", "eval", mfn="pickle.py:<module>.loads"), {"sink.deserialization"}),   # loads as eval
    (_call("f", "eval", mfn="pkg/a.py:<module>.eval"), set()),                        # an in-repo function
    (_call("f", "eval"), {"sink.code_eval"}),                                        # unresolved: bare fallback
])
def test_bare_name_fallback_only_for_unresolved_callees(call, kinds):
    _, _, sites = _project(_facts(_m("<module>"), _m("f"), _m("eval"), call))
    assert {s.kind for s in sites} == kinds


def test_references_nested_in_a_callback_expression_are_not_endpoints():
    view, fmt = "pkg/a.py:<module>.view", "pkg/a.py:<module>.formatter"
    stdout = _facts(_m("<module>"), _m("view"), _m("formatter"), _call("<module>", "path", args=(
        _arg(1, '"x/"'), _arg(2, "partial(view, formatter = formatter)"),
        _arg(3, "view", refs=(view,)), _arg(4, "formatter", refs=(fmt,)))))
    entries, _, _ = _project(stdout)
    assert entries == ()  # a wrapped callable is not claimed (omission), and its bound helper never is


# --- review r6 regressions -------------------------------------------------------------------------------------


def _nested_factory_facts() -> str:
    """``path("x/", views.Endpoint.as_view(formatter=views.Helper.as_view()))`` and
    ``path("w/", views.wrap(views.Wrapped.as_view()))``, as the embedded script emits them (real Joern 4.0.677)."""
    files = ("pkg/urls.py", "pkg/views.py")
    return _facts(
        _m("<module>", file="pkg/urls.py"), _m("<module>", file="pkg/views.py"),
        *(_m(f"{c}.{v}", file="pkg/views.py") for c, v in (("Endpoint", "get"), ("Helper", "get"),
                                                           ("Wrapped", "post"))),
        *(_cls(f"pkg/views.py:<module>.{c}") for c in ("Endpoint", "Helper", "Wrapped")),
        _imp("views", "pkg.views", "pkg/urls.py"),
        _call("<module>", "path", file="pkg/urls.py", line=6, args=(
            _arg(1, '"x/"'), _arg(2, "views.Endpoint.as_view(formatter = views.Helper.as_view())",
                                  views=("views.Endpoint",), nested=("views.Helper",)))),
        _call("<module>", "path", file="pkg/urls.py", line=7, args=(
            _arg(1, '"w/"'), _arg(2, "views.wrap(views.Wrapped.as_view())", nested=("views.Wrapped",)))),
        files=files)


def test_nested_class_view_factories_are_not_endpoints():
    entries, _, _ = _project(_nested_factory_facts(), frozenset({"pkg/urls.py", "pkg/views.py"}))
    # only the registered callable's own top-level factory: not the factory in its argument nor a wrapped one
    assert _ep(entries) == {("pkg/views.py", "Endpoint.get", "http_view_method", "registration.class_view")}


def test_script_marks_factory_nesting_within_the_argument():
    script = build_script(Path("/w/cpg.bin"))
    assert "topIn(x, a)" in script and '"top":$top' in script


@pytest.mark.skipif(os.environ.get("SDA_JOERN") != "1", reason="opt-in: SDA_JOERN=1 (real Joern)")
def test_real_joern_claims_only_the_outer_class_view_factory(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg/__init__.py").write_text("")
    (repo / "pkg/views.py").write_text("".join(
        f"class {c}:\n    @classmethod\n    def as_view(cls, **kw):\n        return cls\n\n"
        f"    def {v}(self, request):\n        return 1\n\n\n"
        for c, v in (("Endpoint", "get"), ("Helper", "get"), ("Wrapped", "post"))) + "def wrap(f):\n    return f\n")
    (repo / "pkg/urls.py").write_text(
        "from django.urls import path\n\nfrom pkg import views\n\nurlpatterns = [\n"
        '    path("x/", views.Endpoint.as_view(formatter=views.Helper.as_view())),\n'
        '    path("w/", views.wrap(views.Wrapped.as_view())),\n]\n')
    ex = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    work = tmp_path / "work"
    work.mkdir()
    m = build_repo_map_with_joern(repo, repo_label="nested", executor=ex, workdir_base=work)
    assert _ep(m.entry_points) == {("pkg/views.py", "Endpoint.get", "http_view_method", "registration.class_view")}


def test_projected_path_with_the_reference_separator_fails_closed():
    with pytest.raises(JoernProjectionError) as exc:
        _project(_facts(_m("<module>", file="a::b.py"), files=("a::b.py",)), frozenset({"a::b.py"}))
    assert exc.value.code == "AMBIGUOUS_FILE_PATH"


def test_driver_rejects_a_separator_path_before_joern_runs(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ok.py").write_text("x = 1\n")
    (repo / "a::b.py").write_text("print(1)\n")
    ex = FakeExecutor(_facts(_m("<module>", file="a::b.py"), _m("<module>", file="ok.py"),
                             files=("a::b.py", "ok.py")))
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(JoernProjectionError) as exc:
        build_repo_map_with_joern(repo, repo_label="sep", executor=ex, workdir_base=work)
    assert exc.value.code == "AMBIGUOUS_FILE_PATH" and ex.calls == []
    assert not list(work.iterdir())


# --- amendment cl. 11b: Joern = optional precision tool (failure classification + gap wrapper) ---

def test_joern_optional_tool_vs_boundary_and_gap_wrapper() -> None:
    # Only a snapshot/access-boundary violation is fail-closed; every other code is a tool/coverage gap the caller
    # continues past. The two sets partition ERROR_CODES.
    assert jp.BOUNDARY_FAILURE_CODES == frozenset({"SNAPSHOT_CHANGED"})
    assert jp.TOOL_FAILURE_CODES | jp.BOUNDARY_FAILURE_CODES == jp.ERROR_CODES
    assert not (jp.TOOL_FAILURE_CODES & jp.BOUNDARY_FAILURE_CODES)
    assert JoernProjectionError("SNAPSHOT_CHANGED").is_tool_failure is False
    for code in ("JOERN_UNAVAILABLE", "NO_PROJECTABLE_FILES", "JOERN_PARSE_FAILED", "CPG_COVERAGE_GAP"):
        assert JoernProjectionError(code).is_tool_failure is True

    # project_graph_or_gap: a tool failure becomes a recorded gap (caller continues); a boundary failure re-raises;
    # a success passes the value through.
    def _tool() -> str:
        raise JoernProjectionError("JOERN_PARSE_FAILED", "boom")

    res, gap = jp.project_graph_or_gap(_tool)
    assert res is None and gap is not None and gap.code == "JOERN_PARSE_FAILED" and gap.detail == "boom"

    def _boundary() -> str:
        raise JoernProjectionError("SNAPSHOT_CHANGED", "tampered")

    with pytest.raises(JoernProjectionError) as exc:
        jp.project_graph_or_gap(_boundary)
    assert exc.value.code == "SNAPSHOT_CHANGED"

    ok, nogap = jp.project_graph_or_gap(lambda: "repo-map")
    assert ok == "repo-map" and nogap is None
