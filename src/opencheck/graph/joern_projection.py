"""L0 2b Joern projection (static-domain-analysis spec §5 L0 저장소 지도): snapshot → CPG → RepoMapV1 graph fields.

The gated upstream of :func:`~opencheck.graph.repo_graph.build_repo_map`. It builds the unit-2a
:class:`~opencheck.core.repo_map.RepoInventoryV1`, stages exactly the served Python files (bytes
re-checked against the inventory ``content_hash``), builds one CPG with ``pysrc2cpg`` and runs ONE fact-extraction
script through an injected Joern ``executor`` (the ``parse``/``query`` shape of
:class:`opencheck.graph.cpg.runner.JoernExecutor`, used by the EGV ``run.build_cpg`` / ``witness.run_witness``
pattern; network-isolated in production, faked in unit tests).

Split of responsibility (so the rules are unit-testable without Joern):

* The Joern script emits only raw, rule-free **facts**: files, methods (+ params), decorator chains, non-operator
  calls (receiver, ``methodFullName``; per-argument references for registration calls), imports, ``__main__``
  guards, config-like index/field accesses and class bases. Only the bounded vocab sets it filters on are injected from this module.
* :func:`project_facts` applies **framework-general** rules (Flask/FastAPI/Django/Starlette routes, WSGI/ASGI app
  objects and callables, CLI mains/commands, task and event-handler decorators; generic sink / auth-check /
  config-read sites) and returns the typed ``entry_points`` / ``call_edges`` / ``security_context``. No rule names a
  target project (hard security invariant; asserted by the tests).

Fail-closed: no Joern, a parse/query failure, a breached resource cap, a missing completion line, a record count
that disagrees with the script's own tally, a malformed record, a CPG whose file set differs from the staged set,
a fact naming an unknown file/method (or a file other than its method's), a staged file Python's own parser
rejects, a staged file whose module body or any ``def`` is absent from the CPG (pysrc2cpg recovers from a syntax
error silently, keeping the FILE node), or a projected path containing ``"::"`` (it would make a ``"file::symbol"``
reference ambiguous; checked before Joern runs and before any reference is emitted) raises
:class:`JoernProjectionError` — never a partial or empty map.
Projection scope is the served ``lang == "python"`` files; other served files stay in ``input_inventory`` (their
``lang`` is explicit there) but carry no graph facts. A repository with no served Python file raises.

Optionality (amendment cl. 11b — "Joern = optional precision tool"): the projection still raises a *typed* error,
but the caller decides. :func:`project_graph_or_gap` applies the contract: a tool/coverage-gap failure
(:data:`TOOL_FAILURE_CODES` / :attr:`JoernProjectionError.is_tool_failure` — no executor, a parse/query failure,
an incomplete or malformed CPG, no projectable file, an ambiguous path) becomes a recorded :class:`GraphGap` and
the pipeline continues with file tools, the graph obligation partial; only a snapshot/access-boundary failure
(:data:`BOUNDARY_FAILURE_CODES` — ``SNAPSHOT_CHANGED``) is re-raised for a whole-run fail-closed.

Call-edge callee policy: Joern resolves method calls by NAME, so an in-repo callee is trusted only for a
receiver-less call or a ``self``/``cls`` call into the caller's own class (then ``"file::qualname"``); otherwise
the callee is the external module path (``subprocess.run``) or the textual ``receiver.name``.

Known M1 precision limits (bounded: each can MISS or mis-bind an endpoint/handler; none bypasses fail-closed):

* imports are resolved file-wide, not lexically (a function-local import or a later rebinding is not scoped);
* Joern drops the dot of a relative import, so ``from . import x`` is tried package-relative first and may bind a
  same-named absolute module instead;
* an unresolved positional aiohttp-style ``add_route(method, path, handler)`` whose first argument is not an HTTP-method
  literal is read with the starlette signature (argument 2, not 3);
* wrapped callbacks (``partial(view)``, ``csrf_exempt(V.as_view())``) are not claimed — only the callback argument
  itself, or its own top-level ``as_view`` factory call, names an endpoint.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import tempfile
import warnings
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TypeVar

from opencheck.core.repo_map import (
    DEFAULT_MAX_SERVED_BYTES,
    RepoInventoryV1,
    build_repo_inventory,
)
from opencheck.graph.cpg.discovery import collect_inventory, is_vendor_path
from opencheck.graph.repo_graph import (
    CallEdgeV1,
    EntryPointV1,
    RepoMapV1,
    SecurityContextV1,
    build_repo_map,
)

FRONTEND = "pysrc2cpg"
PROJECTED_LANGUAGE = "python"
OUT_PREFIX = "SDAJSON "
PARSE_TIMEOUT_S = 1800
QUERY_TIMEOUT_S = 1800
MAX_MEMORY_MB = 6144
_MODULE = ":<module>"
_PSEUDO_FILES = frozenset({"", "N/A", "<unknown>", "<empty>"})


class JoernProjectionError(RuntimeError):
    """Fail-closed projection error. ``code`` is one of :data:`ERROR_CODES`."""

    def __init__(self, code: str, detail: str = "") -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown Joern projection error code: {code}")
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail

    @property
    def is_tool_failure(self) -> bool:
        """True if this is a Joern tool/coverage-gap failure a caller continues past (cl. 11b); False only for a
        snapshot/access-boundary violation (:data:`BOUNDARY_FAILURE_CODES`), which warrants a whole-run fail-closed."""
        return self.code not in BOUNDARY_FAILURE_CODES


ERROR_CODES = frozenset({
    "JOERN_UNAVAILABLE",        # no executor / runtime not usable (incl. no network isolation)
    "NO_PROJECTABLE_FILES",     # the snapshot serves no Python file: no CPG can be built
    "SNAPSHOT_CHANGED",         # staged bytes differ from the inventory content_hash
    "JOERN_PARSE_FAILED",       # joern-parse failed / timed out / breached a cap / wrote no CPG
    "JOERN_QUERY_FAILED",       # the fact query failed / timed out / breached a cap
    "JOERN_OUTPUT_INCOMPLETE",  # completion line missing or record counts disagree (truncation)
    "JOERN_OUTPUT_MALFORMED",   # a prefixed line is not a well-formed fact record
    "CPG_FILE_MISMATCH",        # the CPG's file set differs from the staged file set
    "CPG_REFERENCE_UNKNOWN",    # a fact names a file or method outside the staged CPG
    "SOURCE_UNPARSEABLE",       # Python's own parser rejects a staged file (pysrc2cpg would recover partially)
    "CPG_COVERAGE_GAP",         # a staged file's module or a def in it is absent from the CPG
    "AMBIGUOUS_FILE_PATH",      # a projected path contains the "file::symbol" separator "::"
})

# Amendment cl. 11b — "Joern = optional precision tool". Only a snapshot/access-boundary violation warrants a
# whole-run fail-closed; every other code is a tool/coverage-gap failure a caller continues past (Analysis falls
# back to file tools). SNAPSHOT_CHANGED is the integrity boundary — the staged bytes no longer match the inventory
# the run committed to. Everything else means Joern itself could not produce a faithful CPG, not that the snapshot
# or access boundary was violated.
BOUNDARY_FAILURE_CODES = frozenset({"SNAPSHOT_CHANGED"})
TOOL_FAILURE_CODES = ERROR_CODES - BOUNDARY_FAILURE_CODES

_T = TypeVar("_T")


@dataclass(frozen=True)
class GraphGap:
    """A recorded Joern coverage gap (cl. 11b): Joern could not project, so the graph obligation is partial and
    Analysis continues with file tools. Carries the typed code + detail. Never produced for a boundary failure."""

    code: str
    detail: str


def project_graph_or_gap(project: Callable[[], _T]) -> tuple[_T | None, GraphGap | None]:
    """Run an optional Joern projection and apply the cl. 11b contract. On a tool/coverage-gap failure, return
    ``(None, gap)`` so the caller records the gap and continues with file tools; a snapshot/access-boundary failure
    is re-raised (whole-run fail-closed). On success, ``(result, None)``."""
    try:
        return project(), None
    except JoernProjectionError as err:
        if err.is_tool_failure:
            return None, GraphGap(err.code, err.detail)
        raise


_REF_SEPARATOR = "::"  # RepoMapV1 "file::symbol" references split at the FIRST occurrence

# --------------------------------------------------------------------------------------------------------------
# Framework-general rule vocabulary (single source; nothing here names a target project).
# --------------------------------------------------------------------------------------------------------------

ROUTE_DECORATOR_VERBS = frozenset({
    "route", "get", "post", "put", "patch", "delete", "head", "options", "trace", "api_route", "websocket",
    "websocket_route",
})
VIEW_DECORATORS = frozenset({"api_view", "require_http_methods", "require_GET", "require_POST", "require_safe"})
CLI_COMMAND_DECORATORS = frozenset({"command", "group"})
TASK_DECORATORS = frozenset({"task", "shared_task", "periodic_task", "actor", "scheduled_job"})
EVENT_DECORATORS = frozenset({"receiver", "on_event", "listens_for", "subscriber"})
EVENT_ATTR_DECORATORS = frozenset({"on", "event"})  # attribute form only: @sio.on("x"), @sio.event
HTTP_HOOK_DECORATORS = frozenset({
    "before_request", "after_request", "before_app_request", "after_app_request", "teardown_request",
    "teardown_appcontext", "before_first_request", "errorhandler", "app_errorhandler", "exception_handler",
    "middleware",
})
AUTH_DECORATORS = frozenset({
    "user_passes_test", "requires_auth", "requires_login", "auth_required", "permission_classes",
    "authentication_classes",
})
_AUTH_REQUIRED = re.compile(
    r"^(?:[a-z0-9]+_)*(?:login|auth|authenticated|authorization|permission|permissions|perm|perms|role|roles|admin|"
    r"staff|superuser|access|jwt|token)_required$")
CSRF_EXEMPT_DECORATORS = frozenset({"csrf_exempt"})
AUTH_CALLS = frozenset({
    "authenticate", "check_password", "check_password_hash", "verify_password", "has_perm", "has_perms",
    "has_permission", "has_object_permission", "check_permissions", "check_object_permissions",
    "verify_jwt_in_request", "login_user", "user_passes_test",
})

HTTP_VERB_METHODS = frozenset({
    "get", "post", "put", "patch", "delete", "head", "options", "trace", "dispatch", "list", "create", "retrieve",
    "update", "partial_update", "destroy",
})
VIEW_BASE_CLASSES = frozenset({"Resource", "HTTPEndpoint", "RequestHandler"})
VIEW_BASE_SUFFIXES = ("View", "ViewSet")
CLASS_VIEW_FACTORIES = frozenset({"as_view"})


@dataclass(frozen=True)
class RegistrationRule:
    """A route-registration API. Only its CALLBACK argument (positional ``indices`` — Joern ``argumentIndex``,
    receiver = 0 — or a keyword in ``keywords``) names the endpoint; other arguments (kwargs dicts, names) never do.
    ``method_first``: the signature used instead when the call is the method-first form (its first positional
    argument is an HTTP-method literal, or the API resolves to aiohttp)."""

    rule_id: str
    indices: frozenset[int]
    keywords: frozenset[str]
    method_first: RegistrationRule | None = None


_URLCONF = RegistrationRule("registration.urlconf", frozenset({2}), frozenset({"view"}))
REGISTRATION_CALLS: dict[str, RegistrationRule] = {
    "path": _URLCONF, "re_path": _URLCONF, "url": _URLCONF,                                   # path(route, view, ...)
    "add_url_rule": RegistrationRule("registration.add_route", frozenset({3}), frozenset({"view_func"})),
    "add_api_route": RegistrationRule("registration.add_route", frozenset({2}), frozenset({"endpoint"})),
    "add_api_websocket_route": RegistrationRule("registration.add_route", frozenset({2}), frozenset({"endpoint"})),
    "add_websocket_route": RegistrationRule("registration.add_route", frozenset({2}), frozenset({"route", "endpoint"})),
    # starlette add_route(path, route, methods) | aiohttp add_route(method, path, handler) (method-first form)
    "add_route": RegistrationRule(
        "registration.add_route", frozenset({2}), frozenset({"route"}),
        method_first=RegistrationRule("registration.add_route", frozenset({3}), frozenset({"handler"}))),
}
METHOD_FIRST_APIS = frozenset({"aiohttp"})
_HTTP_METHOD_LITERAL = re.compile(
    r"""^[rRbBuU]*(['"])(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|\*)\1$""", re.IGNORECASE)
WSGI_APP_NAMES = frozenset({"Flask", "Bottle", "get_wsgi_application", "make_wsgi_app"})
WSGI_APP_DOTTED = frozenset({"falcon.App", "falcon.API"})
ASGI_APP_NAMES = frozenset({"FastAPI", "Starlette", "Quart", "Sanic", "Litestar", "get_asgi_application"})
ASGI_APP_DOTTED = frozenset({"falcon.asgi.App", "web.Application"})
ARGPARSE_CALLS = frozenset({"parse_args", "parse_known_args"})
_MAIN_GUARD = re.compile(r"""^\s*(?:__name__\s*==\s*(['"])__main__\1|(['"])__main__\2\s*==\s*__name__)\s*$""")
WSGI_SIGNATURE = ("environ", "start_response")
ASGI_SIGNATURE = ("scope", "receive", "send")

CONFIG_ACCESS_ROOTS = frozenset({"environ", "config", "settings", "conf"})
CONFIG_GETTERS = frozenset({"get", "getint", "getfloat", "getboolean", "setdefault"})
CONFIG_CALLS = frozenset({"getenv", "getenvb"})


@dataclass(frozen=True)
class SinkRule:
    """``dotted``: the normalized callee equals it or ends with ``"." + it``; ``names``: any call of that name;
    ``bare``: a receiver-less call of that name only (``eval(x)`` but not ``re.compile(x)``)."""

    kind: str
    dotted: frozenset[str] = frozenset()
    names: frozenset[str] = frozenset()
    bare: frozenset[str] = frozenset()


SINK_RULES: tuple[SinkRule, ...] = (
    SinkRule("sink.sql", dotted=frozenset({"sqlalchemy.text"}),
             names=frozenset({"execute", "executemany", "executescript", "mogrify", "raw"})),
    SinkRule("sink.command",
             dotted=frozenset({
                 "os.system", "os.popen", "subprocess.run", "subprocess.call", "subprocess.Popen",
                 "subprocess.check_output", "subprocess.check_call", "subprocess.getoutput",
                 "subprocess.getstatusoutput", "os.execl", "os.execle", "os.execlp", "os.execlpe", "os.execv",
                 "os.execve", "os.execvp", "os.execvpe", "os.spawnl", "os.spawnle", "os.spawnlp", "os.spawnv",
                 "os.spawnve", "os.spawnvp", "pty.spawn", "commands.getoutput"}),
             names=frozenset({"system", "popen", "Popen", "check_output", "check_call", "getoutput"})),
    SinkRule("sink.code_eval", dotted=frozenset({"importlib.import_module", "builtins.eval", "builtins.exec"}),
             bare=frozenset({"eval", "exec", "compile", "__import__"})),
    SinkRule("sink.deserialization",
             dotted=frozenset({
                 "pickle.loads", "pickle.load", "cPickle.loads", "cPickle.load", "_pickle.loads", "marshal.loads",
                 "marshal.load", "yaml.load", "yaml.unsafe_load", "yaml.load_all", "jsonpickle.decode",
                 "dill.loads", "dill.load", "shelve.open"})),
    SinkRule("sink.template", dotted=frozenset({"jinja2.Template", "mako.template.Template"}),
             names=frozenset({"render_template_string", "from_string", "mark_safe", "Markup"})),
    SinkRule("sink.file_path", dotted=frozenset({"os.open", "io.open", "codecs.open"}),
             names=frozenset({"send_file", "send_from_directory", "FileResponse"}), bare=frozenset({"open"})),
    SinkRule("sink.http_request",
             dotted=frozenset({
                 "requests.get", "requests.post", "requests.put", "requests.patch", "requests.delete",
                 "requests.head", "requests.request", "httpx.get", "httpx.post", "httpx.request",
                 "urllib.request.urlopen", "urllib.request.Request"}),
             names=frozenset({"urlopen"})),
    SinkRule("sink.redirect", names=frozenset({"redirect", "HttpResponseRedirect", "RedirectResponse"})),
    SinkRule("sink.ldap", names=frozenset({"search_s", "search_ext_s"})),
    SinkRule("sink.xpath", names=frozenset({"xpath"})),
)

# --------------------------------------------------------------------------------------------------------------
# Joern fact-extraction script (embedded so it ships with the package; placeholders __X__ filled by build_script).
# --------------------------------------------------------------------------------------------------------------

_SCRIPT_TEMPLATE = r'''// OpenCheck static_domain L0 2b fact extraction (joern_projection.py). Rule-free: emits raw facts only.
import io.shiftleft.codepropertygraph.generated.nodes._

def esc(s: String): String = {
  val sb = new StringBuilder
  s.foreach {
    case '"' => sb.append("\\\""); case '\\' => sb.append("\\\\"); case '\n' => sb.append("\\n")
    case '\r' => sb.append("\\r"); case '\t' => sb.append("\\t")
    case c if c < ' ' => sb.append(f"\\u${c.toInt}%04x")
    case c => sb.append(c)
  }
  sb.toString
}
def q(s: String): String = "\"" + esc(if (s == null) "" else s) + "\""
def qo(o: Option[String]): String = o.map(q).getOrElse("null")
def ln(n: AstNode): Int = n.lineNumber.map(_.toInt).getOrElse(-1)
def qs(xs: Seq[String]): String = xs.map(q).mkString("[", ",", "]")
def synthetic(name: String): Boolean = name.contains("<metaClass") || name.contains("<fakeNew>")
def lastSeg(s: String): String = s.split('.').last
val dotted = "^[A-Za-z_][A-Za-z0-9_.]*$"
// whether no non-operator call other than x itself encloses x within root (x must lie in root's AST)
def topIn(x: AstNode, root: AstNode): Boolean = {
  var cur: AstNode = x
  var top = true
  while (top && cur.id != root.id) {
    cur = cur.astParent
    cur match { case p: Call if !p.name.startsWith("<operator>") => top = false; case _ => }
  }
  top
}

importCpg(__CPG__)
val regCalls: Set[String] = Set(__REG_CALLS__)
val viewFactories: Set[String] = Set(__VIEW_FACTORIES__)
val accessRoots: Set[String] = Set(__ACCESS_ROOTS__)
val counts = scala.collection.mutable.Map[String, Int]()
def emit(t: String, body: String): Unit = {
  counts(t) = counts.getOrElse(t, 0) + 1
  println("__PREFIX__{\"t\":" + q(t) + "," + body + "}")
}

cpg.file.name.l.distinct.sorted.foreach(f => emit("file", s""""name":${q(f)}"""))

val methods = cpg.method.filterNot(_.isExternal).filterNot(m => synthetic(m.name)).l.sortBy(_.fullName)
methods.foreach { m =>
  emit("method", s""""file":${q(m.filename)},"full":${q(m.fullName)},"name":${q(m.name)},"line":${ln(m)},""" +
    s""""params":${qs(m.parameter.l.sortBy(_.index).map(_.name))}""")
}

// A decorated def lowers to nested application calls around its METHOD_REF: d1(d2(def f(...))). Climb while the
// parent call's code is exactly <decorator>(<inner>); the decorator text is that code minus "(<inner>)".
cpg.methodRef.l.filter(r => r.code.startsWith("def ") && !lastSeg(r.methodFullName).startsWith("<"))
  .sortBy(r => (r.methodFullName, ln(r))).foreach { r =>
  var cur: AstNode = r
  var decs = List.empty[String]
  var go = true
  while (go) {
    cur.astParent match {
      case p: Call if !p.name.startsWith("<operator>") && p.code.length > cur.code.length + 2 &&
          p.code.endsWith("(" + cur.code + ")") =>
        decs = s"""{"code":${q(p.code.dropRight(cur.code.length + 2))},"line":${ln(p)}}""" :: decs
        cur = p
      case _ => go = false
    }
  }
  if (decs.nonEmpty)
    emit("decorated", s""""file":${q(r.method.filename)},"full":${q(r.methodFullName)},"decorators":[${decs.mkString(",")}]""")
}

cpg.call.filterNot(c => c.name.isEmpty || c.name.startsWith("<")).filterNot(c => synthetic(c.method.name)).l
  .sortBy(c => (c.method.filename, ln(c), c.method.fullName, c.name, c.code)).foreach { c =>
  val recv = c.argument.argumentIndex(0).headOption.map(_.code)
  // registration calls: per-argument position/keyword, code, function refs and class-view factory receivers in that
  // argument, each with "top" = no other non-operator call encloses the factory call inside the argument
  // (pysrc2cpg appends a callback's METHOD_REF as an extra argument carrying the callback's code)
  val args = if (!regCalls.contains(c.name) && !regCalls.contains(lastSeg(c.methodFullName))) Nil else c.argument.l.sortBy(a => (a.argumentIndex, a.code)).map { a =>
    val refs = a match { case r: MethodRef => List(r.methodFullName); case _ => Nil }  // the argument itself only
    val views = a.ast.isCall.filter(x => viewFactories.contains(x.name)).l
      .flatMap(x => x.argument.argumentIndex(0).code.headOption.map(r => (r, topIn(x, a)))).distinct.sorted
      .map { case (r, top) => s"""{"recv":${q(r)},"top":$top}""" }
    s"""{"idx":${a.argumentIndex},"name":${qo(a.argumentName)},"code":${q(a.code)},"refs":${qs(refs)},"views":[${views.mkString(",")}]}"""
  }
  emit("call", s""""file":${q(c.method.filename)},"caller":${q(c.method.fullName)},"line":${ln(c)},""" +
    s""""name":${q(c.name)},"recv":${qo(recv)},"mfn":${q(c.methodFullName)},"args":[${args.mkString(",")}]""")
}

cpg.imports.l.flatMap(i => i.file.name.headOption.map(f => (f, i.importedEntity.getOrElse(""), i.importedAs.getOrElse(""))))
  .distinct.sorted.foreach { case (f, entity, alias) =>
  emit("import", s""""file":${q(f)},"entity":${q(entity)},"as":${q(alias)}""")
}

cpg.controlStructure.filter(_.controlStructureType == "IF").filter(_.method.name == "<module>").l
  .sortBy(cs => (cs.method.filename, ln(cs))).foreach { cs =>
  val cond = cs.condition.code.headOption.getOrElse("")
  if (cond.contains("__main__"))
    emit("guard", s""""file":${q(cs.method.filename)},"line":${ln(cs)},"cond":${q(cond.take(200))}""")
}

cpg.call.filter(c => c.name == "<operator>.indexAccess" || c.name == "<operator>.fieldAccess")
  .filterNot(c => synthetic(c.method.name)).l.sortBy(c => (c.method.filename, ln(c), c.code)).foreach { c =>
  c.argument.argumentIndex(1).headOption.foreach { b =>
    // os.environ["K"], app.config["K"], settings.X, django.conf.settings.X: the base's last segment is a config root
    if (b.code.matches(dotted) && accessRoots.contains(lastSeg(b.code))) {
      val store = c.astParent match {
        case p: Call => p.name.startsWith("<operator>.assignment") && c.argumentIndex == 1
        case _ => false
      }
      emit("access", s""""file":${q(c.method.filename)},"caller":${q(c.method.fullName)},"line":${ln(c)},""" +
        s""""code":${q(c.code.take(200))},"base":${q(b.code.take(200))},"store":$store""")
    }
  }
}

val methodFulls: Set[String] = cpg.method.fullName.l.toSet
cpg.typeDecl.filterNot(_.isExternal).filterNot(_.name.contains("<")).filter(_.fullName.contains(":<module>"))
  .filterNot(t => methodFulls.contains(t.fullName))
  .l.sortBy(_.fullName).foreach { t =>
  emit("class", s""""file":${q(t.filename)},"full":${q(t.fullName)},"bases":${qs(t.inheritsFromTypeFullName.toList)}""")
}

println("__PREFIX__{\"t\":\"done\",\"counts\":{" + counts.toList.sorted.map { case (k, v) => q(k) + ":" + v }.mkString(",") + "}}")
'''


def _s(value: str) -> str:
    """Scala string literal (JSON escaping is valid Scala escaping; ASCII-only) — the EGV ``_s`` convention."""
    return json.dumps(value, ensure_ascii=True)


_PLACEHOLDER = re.compile(r"__(CPG|REG_CALLS|VIEW_FACTORIES|ACCESS_ROOTS|PREFIX)__")


def build_script(cpg_path: Path) -> str:
    """Fill the template in ONE pass, so an inserted value (e.g. a path containing ``__PREFIX__``) is never
    re-substituted."""
    values = {
        "CPG": _s(str(cpg_path)),
        "REG_CALLS": ", ".join(_s(n) for n in sorted(REGISTRATION_CALLS)),
        "VIEW_FACTORIES": ", ".join(_s(n) for n in sorted(CLASS_VIEW_FACTORIES)),
        "ACCESS_ROOTS": ", ".join(_s(n) for n in sorted(CONFIG_ACCESS_ROOTS)),
        "PREFIX": OUT_PREFIX,
    }
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], _SCRIPT_TEMPLATE)


# --------------------------------------------------------------------------------------------------------------
# Facts (strictly parsed script output)
# --------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MethodFact:
    file: str
    full: str
    name: str
    line: int
    params: tuple[str, ...]


@dataclass(frozen=True)
class DecoratorFact:
    code: str
    line: int


@dataclass(frozen=True)
class DecoratedFact:
    file: str
    full: str
    decorators: tuple[DecoratorFact, ...]  # source order: outermost (top) first


@dataclass(frozen=True)
class ViewFact:
    """A class-view factory call (``Cls.as_view(...)``) inside a registration argument: its receiver text and
    ``top`` — no other non-operator call encloses it inside the argument (``Endpoint.as_view(formatter=
    Helper.as_view())``: ``Endpoint`` is top, ``Helper`` is not; neither is ``V`` in ``wrap(V.as_view())``)."""

    recv: str
    top: bool


@dataclass(frozen=True)
class ArgFact:
    """One argument of a registration call: Joern ``argumentIndex`` (keyword args: -1), keyword name, full code,
    ``refs`` — the function the argument itself references when it IS a ``METHOD_REF`` (never references nested
    inside it, e.g. a helper bound by ``partial(view, fmt=helper)``) — and the class-view factory calls inside it."""

    idx: int
    name: str | None
    code: str
    refs: tuple[str, ...]
    views: tuple[ViewFact, ...]


@dataclass(frozen=True)
class CallFact:
    file: str
    caller: str
    line: int
    name: str
    recv: str | None
    mfn: str
    args: tuple[ArgFact, ...]  # registration calls only


@dataclass(frozen=True)
class ImportFact:
    file: str
    entity: str
    alias: str


@dataclass(frozen=True)
class GuardFact:
    file: str
    line: int
    cond: str


@dataclass(frozen=True)
class AccessFact:
    file: str
    caller: str
    line: int
    code: str
    base: str
    store: bool


@dataclass(frozen=True)
class ClassFact:
    file: str
    full: str
    bases: tuple[str, ...]


@dataclass(frozen=True)
class JoernFacts:
    files: tuple[str, ...]
    methods: tuple[MethodFact, ...]
    decorated: tuple[DecoratedFact, ...]
    calls: tuple[CallFact, ...]
    imports: tuple[ImportFact, ...]
    guards: tuple[GuardFact, ...]
    accesses: tuple[AccessFact, ...]
    classes: tuple[ClassFact, ...]


_RECORD_TYPES = ("file", "method", "decorated", "call", "import", "guard", "access", "class")


def _bad(detail: str) -> JoernProjectionError:
    return JoernProjectionError("JOERN_OUTPUT_MALFORMED", detail)


def _str(j: dict, key: str) -> str:
    v = j.get(key)
    if not isinstance(v, str):
        raise _bad(f"{j.get('t')!r} record field {key!r} is not a string")
    return v


def _opt_str(j: dict, key: str) -> str | None:
    if key not in j:
        raise _bad(f"{j.get('t')!r} record lacks field {key!r}")
    return None if j[key] is None else _str(j, key)


def _int(j: dict, key: str) -> int:
    v = j.get(key)
    if not isinstance(v, int) or isinstance(v, bool):
        raise _bad(f"{j.get('t')!r} record field {key!r} is not an integer")
    return v


def _strs(j: dict, key: str) -> tuple[str, ...]:
    v = j.get(key)
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise _bad(f"{j.get('t')!r} record field {key!r} is not a list of strings")
    return tuple(v)


def _bool(j: dict, key: str) -> bool:
    v = j.get(key)
    if not isinstance(v, bool):
        raise _bad(f"{j.get('t')!r} record field {key!r} is not a boolean")
    return v


def _objs(j: dict, key: str) -> list[dict]:
    v = j.get(key)
    if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
        raise _bad(f"{j.get('t')!r} record field {key!r} is not a list of objects")
    return v


def _rel(path: str, root: str | None) -> str:
    if root and path.startswith(root.rstrip("/") + "/"):
        path = path[len(root.rstrip("/")) + 1:]
    while path.startswith("./"):
        path = path[2:]
    return path


def _rel_full(full: str, root: str | None) -> str:
    """Normalize the file prefix of a ``<file>:<module>...`` full name; other names are returned unchanged."""
    idx = full.find(_MODULE)
    return full if idx <= 0 else _rel(full[:idx], root) + full[idx:]


def _record(t: str, j: dict, root: str | None):
    if t == "file":
        return _rel(_str(j, "name"), root)
    rel = _rel(_str(j, "file"), root)
    if t == "method":
        return MethodFact(rel, _rel_full(_str(j, "full"), root), _str(j, "name"), _int(j, "line"), _strs(j, "params"))
    if t == "decorated":
        decs = _objs(j, "decorators")
        if not decs:
            raise _bad("decorated record has no decorators")
        return DecoratedFact(rel, _rel_full(_str(j, "full"), root),
                             tuple(DecoratorFact(_str(d, "code"), _int(d, "line")) for d in decs))
    if t == "call":
        args = tuple(ArgFact(_int(a, "idx"), _opt_str(a, "name"), _str(a, "code"),
                             tuple(_rel_full(r, root) for r in _strs(a, "refs")),
                             tuple(ViewFact(_str(v, "recv"), _bool(v, "top")) for v in _objs(a, "views")))
                     for a in _objs(j, "args"))
        return CallFact(rel, _rel_full(_str(j, "caller"), root), _int(j, "line"), _str(j, "name"),
                        _opt_str(j, "recv"), _rel_full(_str(j, "mfn"), root), args)
    if t == "import":
        return ImportFact(rel, _str(j, "entity"), _str(j, "as"))
    if t == "guard":
        return GuardFact(rel, _int(j, "line"), _str(j, "cond"))
    if t == "access":
        return AccessFact(rel, _rel_full(_str(j, "caller"), root), _int(j, "line"), _str(j, "code"),
                          _str(j, "base"), _bool(j, "store"))
    return ClassFact(rel, _rel_full(_str(j, "full"), root), tuple(_rel_full(b, root) for b in _strs(j, "bases")))


def parse_output(stdout: str, *, staged_root: str | None = None) -> JoernFacts:
    """Strictly parse the script's ``OUT_PREFIX`` lines. Raises unless the completion tally matches every record."""
    seen: Counter[str] = Counter()
    out: dict[str, list] = {t: [] for t in _RECORD_TYPES}
    done: dict | None = None
    for line in stdout.splitlines():
        if not line.startswith(OUT_PREFIX):
            continue  # Joern banner / log noise
        try:
            j = json.loads(line[len(OUT_PREFIX):])
        except json.JSONDecodeError as exc:
            raise _bad(f"undecodable record: {exc.msg}") from exc
        if not isinstance(j, dict) or not isinstance(j.get("t"), str):
            raise _bad("record is not an object with a string 't'")
        t = j["t"]
        if done is not None:
            raise _bad(f"record {t!r} after the completion line")
        if t == "done":
            counts = j.get("counts")
            if not isinstance(counts, dict) or not all(
                    isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) for k, v in counts.items()):
                raise _bad("completion line has no integer counts")
            done = counts
            continue
        if t not in out:
            raise _bad(f"unknown record type {t!r}")
        seen[t] += 1
        out[t].append(_record(t, j, staged_root))
    if done is None:
        raise JoernProjectionError("JOERN_OUTPUT_INCOMPLETE", "completion line missing")
    for t in set(done) | set(seen):
        if t not in out:
            raise _bad(f"completion tally names unknown record type {t!r}")
        if done.get(t, 0) != seen[t]:
            raise JoernProjectionError("JOERN_OUTPUT_INCOMPLETE",
                                       f"{t}: script emitted {done.get(t, 0)}, parsed {seen[t]}")
    return JoernFacts(*(tuple(out[t]) for t in _RECORD_TYPES))


# --------------------------------------------------------------------------------------------------------------
# Source-side completeness evidence (pysrc2cpg recovers from a syntax error silently, keeping the FILE node)
# --------------------------------------------------------------------------------------------------------------


def source_definitions(path: str, data: bytes) -> frozenset[str]:
    """Qualified names of every ``def`` / ``async def`` in ``data`` (Joern's scoping: ``Cls.m``, ``f.inner``,
    ``f.Cls.m``). Raises ``SOURCE_UNPARSEABLE`` when Python's own parser rejects the file."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(data, filename=path)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise JoernProjectionError("SOURCE_UNPARSEABLE", f"{path}: {type(exc).__name__}") from exc
    out: set[str] = set()
    stack: list[tuple[ast.AST, str]] = [(tree, "")]
    while stack:
        node, prefix = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.add(prefix + child.name)
                stack.append((child, f"{prefix}{child.name}."))
            elif isinstance(child, ast.ClassDef):
                stack.append((child, f"{prefix}{child.name}."))
            else:
                stack.append((child, prefix))
    return frozenset(out)


# --------------------------------------------------------------------------------------------------------------
# Projection (pure): facts → typed RepoMapV1 graph fields
# --------------------------------------------------------------------------------------------------------------

_DECORATOR_HEAD = re.compile(r"^\s*([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)*)\s*(\()?")
_DOTTED = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
_EXTERNAL_MFN = re.compile(r"^(?P<mod>[^:<>]+?)\.py:<module>(?:\.(?P<rest>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*))?$")
_BUILTIN_PREFIX = "__builtin."
_LOWERING_TEMP = re.compile(r"^tmp\d+$")  # pysrc2cpg temporaries for chained calls


def _split_full(full: str) -> tuple[str, str]:
    """``"pkg/a.py:<module>.Cls.m"`` → ``("pkg/a.py", "Cls.m")``; the module body is ``"<module>"``."""
    idx = full.find(_MODULE)
    if idx <= 0:
        raise _bad(f"not an in-repo method full name: {full!r}")
    rest = full[idx + len(_MODULE):]
    if rest == "":
        return full[:idx], "<module>"
    if not rest.startswith(".") or len(rest) == 1:
        raise _bad(f"malformed method full name: {full!r}")
    return full[:idx], rest[1:]


def _func(qual: str) -> str | None:
    return None if qual == "<module>" else qual


def _module_of(file: str) -> str:
    """``"pkg/sub/__init__.py"`` → ``"pkg.sub"``; ``"pkg/views.py"`` → ``"pkg.views"``."""
    return file.removesuffix(".py").replace("/", ".").removesuffix(".__init__")


def _module_matches(module: str, dotted: str) -> bool:
    """Whether the served file's ``module`` path IS the import path ``dotted``, allowing only extra leading
    source-root segments on the file side (``src.pkg.views`` is ``pkg.views``; ``views`` is NOT
    ``third_party.views``)."""
    return module == dotted or module.endswith("." + dotted)


def _package_of(file: str) -> str:
    """The package an import in ``file`` is relative to (``pkg/sub/urls.py`` → ``pkg.sub``)."""
    module = _module_of(file)
    return module if file.endswith("/__init__.py") or file == "__init__.py" else module.rpartition(".")[0]


def _decorator_head(code: str) -> tuple[str, bool] | None:
    """``'app.route("/x")'`` → ``("app.route", True)``; ``"login_required"`` → ``("login_required", False)``."""
    m = _DECORATOR_HEAD.match(code)
    if m is None:
        return None
    return re.sub(r"\s+", "", m.group(1)), m.group(2) is not None


def _decorator_entry(dotted: str, is_call: bool, alias: str | None = None) -> tuple[str, str] | None:
    """(kind, rule_id) for an entry-point decorator, else None. ``alias``: the imported name a bare decorator
    stands for (its attribute/call form is the written one)."""
    last, attr = alias or dotted.rsplit(".", 1)[-1], "." in dotted
    if last in ROUTE_DECORATOR_VERBS and is_call and (attr or last == "route"):
        return "http_route", "decorator.http_route"
    if last in VIEW_DECORATORS:
        return "http_view", "decorator.http_view"
    if last in CLI_COMMAND_DECORATORS and is_call:
        return "cli_command", "decorator.cli_command"
    if last in TASK_DECORATORS:
        return "task", "decorator.task"
    if last in EVENT_DECORATORS or (attr and last in EVENT_ATTR_DECORATORS):
        return "event_handler", "decorator.event_handler"
    if attr and last in HTTP_HOOK_DECORATORS:
        return "http_hook", "decorator.http_hook"
    return None


def _decorator_site(dotted: str, alias: str | None = None) -> str | None:
    last = alias or dotted.rsplit(".", 1)[-1]
    if last in CSRF_EXEMPT_DECORATORS:
        return "csrf_exempt"
    if last in AUTH_DECORATORS or _AUTH_REQUIRED.match(last):
        return "auth_check"
    return None


class _Resolver:
    """In-repo lookups over the staged facts. Every record must name a staged file, and a record anchored to a
    method must sit in that method's file (no cross-file mis-attribution)."""

    def __init__(self, facts: JoernFacts, projected: frozenset[str]) -> None:
        self.projected = projected
        self.methods: dict[str, MethodFact] = {}
        for m in facts.methods:
            self.anchor(m.file, m.full, "method")
            self.methods[m.full] = m
        self.classes: dict[str, ClassFact] = {}
        for c in facts.classes:
            self.anchor(c.file, c.full, "class")
            self.classes[c.full] = c
        self.imports: dict[str, dict[str, set[str]]] = {}
        for i in facts.imports:
            self.file(i.file)
            if i.alias and i.entity:
                self.imports.setdefault(i.file, {}).setdefault(i.alias, set()).add(i.entity)

    def file(self, file: str) -> str:
        if file not in self.projected:
            raise JoernProjectionError("CPG_REFERENCE_UNKNOWN", f"fact names a non-staged file {file!r}")
        return file

    def anchor(self, file: str, full: str, what: str) -> None:
        self.file(file)
        if _split_full(full)[0] != file:
            raise JoernProjectionError("CPG_REFERENCE_UNKNOWN", f"{what} {full!r} is not in its record's file {file!r}")

    def method(self, full: str, file: str | None = None) -> MethodFact:
        m = self.methods.get(full)
        if m is None:
            raise JoernProjectionError("CPG_REFERENCE_UNKNOWN", f"fact names an unknown method {full!r}")
        if file is not None and m.file != file:
            raise JoernProjectionError("CPG_REFERENCE_UNKNOWN", f"record in {file!r} anchored to {full!r}")
        return m

    def is_internal_mfn(self, mfn: str) -> bool:
        idx = mfn.find(_MODULE)
        return idx > 0 and mfn[:idx] in self.projected

    def ref(self, full: str) -> str:
        file, qual = _split_full(full)
        return f"{self.file(file)}::{qual}"

    def _classes_at(self, dotted: str, *, exact: bool) -> list[ClassFact]:
        hits = []
        for c in self.classes.values():
            c_file, qual = _split_full(c.full)
            if not dotted.endswith("." + qual):
                continue
            mod = dotted[: -len(qual) - 1]
            if (_module_of(c_file) == mod) if exact else _module_matches(_module_of(c_file), mod):
                hits.append(c)
        return hits

    def resolve_class(self, expr: str, file: str) -> ClassFact | None:
        """Scoped resolution of a class expression used in ``file`` (``views.ItemView``, an imported alias, or a
        class of ``file`` itself) to exactly one in-repo class; an external / ambiguous reference resolves to None.
        A relative import (``.views.Widget``) resolves against ``file``'s package; a dot-less import entity is tried
        package-relative first (Joern drops the dot of ``from . import views``), then as an absolute path."""
        if not _DOTTED.match(expr):
            return None
        head, _, rest = expr.partition(".")
        entities = self.imports.get(file, {}).get(head)
        if not entities:
            if any(_split_full(c.full) == (file, expr) for c in self.classes.values()):
                hits = self._classes_at(f"{_module_of(file)}.{expr}", exact=True)
                return hits[0] if len(hits) == 1 else None
            return None
        if len(entities) != 1:
            return None
        entity = next(iter(entities))
        tail = f".{rest}" if rest else ""
        level = len(entity) - len(entity.lstrip("."))
        if level:
            package = _package_of(file)
            for _ in range(level - 1):
                package = package.rpartition(".")[0]
            dotted = ".".join(x for x in (package, entity[level:]) if x) + tail
            hits = self._classes_at(dotted, exact=True)  # relative to a known package: fully determined
            return hits[0] if len(hits) == 1 else None
        # dot-less: absolute (exact) → package-relative (exact; Joern drops the dot of `from . import x`) →
        # absolute under one source-root prefix. The first non-empty candidate set decides; >1 hit is ambiguous.
        package = _package_of(file)
        candidates = [self._classes_at(f"{entity}{tail}", exact=True)]
        if package:
            candidates.append(self._classes_at(f"{package}.{entity}{tail}", exact=True))
        candidates.append(self._classes_at(f"{entity}{tail}", exact=False))
        for hits in candidates:
            if hits:
                return hits[0] if len(hits) == 1 else None
        return None

    def alias_last(self, file: str, name: str) -> str | None:
        """The imported name a bare alias stands for (``from x import login_required as lr`` → ``login_required``)."""
        entities = self.imports.get(file, {}).get(name)
        if not entities or len(entities) != 1:
            return None
        return next(iter(entities)).lstrip(".").rsplit(".", 1)[-1] or None


def _external_name(mfn: str) -> str | None:
    """``"subprocess.py:<module>.run"`` → ``"subprocess.run"``; ``"__builtin.eval"`` → ``"eval"``; else None."""
    if mfn.startswith(_BUILTIN_PREFIX) and _DOTTED.match(mfn[len(_BUILTIN_PREFIX):]):
        return mfn[len(_BUILTIN_PREFIX):]
    m = _EXTERNAL_MFN.match(mfn)
    if m is None:
        return None
    mod = m.group("mod").replace("/", ".").removesuffix(".__init__")
    if not _DOTTED.match(mod):
        return None
    name = f"{mod}.{m.group('rest')}" if m.group("rest") else mod
    return name.removesuffix(".__init__")  # a constructor call names its class (flask.Flask, falcon.App)


def _textual(call: CallFact) -> str:
    """The receiver-qualified call text (``os.environ.get``), or the bare name."""
    if call.recv is not None and _DOTTED.match(call.recv) and not _LOWERING_TEMP.match(call.recv):
        return f"{call.recv}.{call.name}"
    return call.name


def _callee(call: CallFact, res: _Resolver) -> str:
    if res.is_internal_mfn(call.mfn):
        target = res.methods.get(call.mfn)
        if target is not None:
            if call.recv is None:
                return res.ref(target.full)
            if call.recv in ("self", "cls") and call.mfn.rsplit(".", 1)[0] == call.caller.rsplit(".", 1)[0]:
                return res.ref(target.full)
        return _textual(call)  # name-resolved in-repo binding is not trusted for an arbitrary receiver
    return _external_name(call.mfn) or _textual(call)


def _dotted_match(name: str, dotted: frozenset[str]) -> bool:
    return any(name == d or name.endswith("." + d) for d in dotted)


def _builtin_name(call: CallFact, resolved: str | None) -> str | None:
    """The builtin a call resolves to (``__builtin.eval`` / ``builtins.compile`` — also through an alias such as
    ``from builtins import compile as C``), else None. ``re.compile`` is not a builtin."""
    if call.mfn.startswith(_BUILTIN_PREFIX):
        return call.mfn[len(_BUILTIN_PREFIX):]
    if resolved is not None and resolved.startswith("builtins.") and resolved.count(".") == 1:
        return resolved.split(".", 1)[1]
    return None


def _call_kind(call: CallFact, normalized: str, resolved: str | None = None, *, unresolved: bool = True) -> str | None:
    """A known external identity (``resolved``) names the API, over the written (possibly aliased) call name. The
    receiver-less bare-name fallback (``eval(x)``) applies only to an UNRESOLVED callee: a call Joern bound to a
    non-builtin (``from re import compile``) or to an in-repo function is classified by that identity instead."""
    builtin = _builtin_name(call, resolved)
    names = {resolved.rsplit(".", 1)[-1]} if resolved else {call.name}
    bare = builtin if builtin is not None else (call.name if unresolved and call.recv is None else None)
    for rule in SINK_RULES:
        if _dotted_match(normalized, rule.dotted) or names & rule.names or bare in rule.bare:
            return rule.kind
    if names & AUTH_CALLS:
        return "auth_check"
    if names & CONFIG_CALLS or (
            call.recv is not None and _DOTTED.match(call.recv) and call.recv.rsplit(".", 1)[-1] in CONFIG_ACCESS_ROOTS
            and call.name in CONFIG_GETTERS):
        return "config_read"
    return None


def _app_kind(call: CallFact, resolved: str | None, normalized: str) -> tuple[str, str] | None:
    """WSGI/ASGI application objects, by call name, by the resolved constructor identity (aliased imports:
    ``from flask import Flask as F``) or by a dotted framework path."""
    names = {resolved.rsplit(".", 1)[-1]} if resolved else {call.name}
    if names & WSGI_APP_NAMES or _dotted_match(normalized, WSGI_APP_DOTTED):
        return "wsgi_app", "app_object.wsgi"
    if names & ASGI_APP_NAMES or _dotted_match(normalized, ASGI_APP_DOTTED):
        return "asgi_app", "app_object.asgi"
    return None


def _site(file: str, line: int, kind: str) -> SecurityContextV1:
    if line < 1:
        raise _bad(f"security site {kind!r} in {file!r} has no source line")
    return SecurityContextV1(file=file, line=line, kind=kind)


def _check_coverage(facts: JoernFacts, projected: frozenset[str], expected_defs: Mapping[str, frozenset[str]],
                    res: _Resolver) -> None:
    cpg_files = {f for f in facts.files if f not in _PSEUDO_FILES}
    if cpg_files != set(projected):
        missing, extra = sorted(set(projected) - cpg_files), sorted(cpg_files - set(projected))
        raise JoernProjectionError("CPG_FILE_MISMATCH", f"missing={missing[:10]} extra={extra[:10]}")
    if set(expected_defs) != set(projected):
        raise ValueError("expected_defs must cover exactly the projected files")
    quals: dict[str, set[str]] = {f: set() for f in projected}
    for m in res.methods.values():
        quals[m.file].add(_split_full(m.full)[1])
    for f in sorted(projected):
        absent = sorted(({"<module>"} | expected_defs[f]) - quals[f])
        if absent:
            raise JoernProjectionError("CPG_COVERAGE_GAP", f"{f}: not in the CPG: {absent[:10]}")


def check_projected_paths(projected: frozenset[str]) -> None:
    """Reject a projected path containing ``"::"``: ``a::b.py`` would emit ``a::b.py::<module>``, which the
    ``"file::symbol"`` consumers split as file ``a``."""
    bad = sorted(p for p in projected if _REF_SEPARATOR in p)
    if bad:
        raise JoernProjectionError("AMBIGUOUS_FILE_PATH", f"paths contain {_REF_SEPARATOR!r}: {bad[:10]}")


def project_facts(
    facts: JoernFacts, projected: frozenset[str], expected_defs: Mapping[str, frozenset[str]],
) -> tuple[tuple[EntryPointV1, ...], tuple[CallEdgeV1, ...], tuple[SecurityContextV1, ...]]:
    """Apply the framework-general rules to the facts. Deterministic (sorted, de-duplicated) and fail-closed:
    the CPG must hold exactly the staged files, every staged file's module body and every ``def`` in
    ``expected_defs`` (from :func:`source_definitions`), and every fact must name a staged file / known method."""
    check_projected_paths(projected)
    res = _Resolver(facts, projected)
    _check_coverage(facts, projected, expected_defs, res)
    entries: set[EntryPointV1] = set()
    edges: set[CallEdgeV1] = set()
    sites: set[SecurityContextV1] = set()

    def entry(full: str, kind: str, rule_id: str) -> None:
        m = res.method(full)
        entries.add(EntryPointV1(file=m.file, func=_func(_split_full(full)[1]), kind=kind, rule_id=rule_id))

    mro_memo: dict[str, tuple[str, ...]] = {}

    def mro(name: str, active: tuple[str, ...] = ()) -> tuple[str, ...]:
        """Python's C3 linearization over the served classes; an external base is opaque (its own MRO is itself).
        A cycle or an inconsistent hierarchy (which Python itself rejects) falls back to a stable merge order."""
        if name not in res.classes or name in active:
            return (name,)
        if name in mro_memo:
            return mro_memo[name]
        bases = list(res.classes[name].bases)
        seqs = [list(mro(b, (*active, name))) for b in bases] + [bases]
        seqs = [q for q in seqs if q]
        out = [name]
        while seqs:
            head = next((q[0] for q in seqs if not any(q[0] in t[1:] for t in seqs)), None)
            if head is None:  # inconsistent: keep the remaining order, de-duplicated
                for q in seqs:
                    for x in q:
                        if x not in out:
                            out.append(x)
                break
            if head not in out:
                out.append(head)
            seqs = [t for t in ([x for x in q if x != head] for q in seqs) if t]
        mro_memo[name] = tuple(out)
        return mro_memo[name]

    def is_view_class(cls: ClassFact) -> bool:
        return any(n.rsplit(".", 1)[-1] in VIEW_BASE_CLASSES or n.rsplit(".", 1)[-1].endswith(VIEW_BASE_SUFFIXES)
                   for n in mro(cls.full)[1:])

    def view_entries(cls: ClassFact, rule_id: str) -> None:
        """Each HTTP verb handler the class defines or inherits from a served class (the MRO's first definer, when
        no opaque external base precedes it); a view class with no claimable served handler (inherited from the
        framework, or possibly shadowed by an earlier external base) is also a class-level entry point."""
        found = blocked = False
        for verb in sorted(HTTP_VERB_METHODS):
            external_before = False
            for name in mro(cls.full):
                if name not in res.classes:
                    external_before = True  # opaque framework base: it may supply this verb first
                    continue
                if f"{name}.{verb}" in res.methods:
                    if external_before:
                        blocked = True  # the runtime handler may be the framework's, not this served one
                    else:
                        entry(f"{name}.{verb}", "http_view_method", rule_id)
                        found = True
                    break
        if blocked or not found:
            entries.add(EntryPointV1(file=cls.file, func=_split_full(cls.full)[1], kind="http_view_class",
                                     rule_id=rule_id))

    # method-shape rules: WSGI/ASGI callables, Django function views
    for m in facts.methods:
        params = m.params[1:] if m.params[:1] in (("self",), ("cls",)) else m.params
        if params == WSGI_SIGNATURE:
            entry(m.full, "wsgi_callable", "signature.wsgi")
        elif params == ASGI_SIGNATURE:
            entry(m.full, "asgi_callable", "signature.asgi")
        qual = _split_full(m.full)[1]
        path = PurePosixPath(m.file)
        if ("." not in qual and not qual.startswith("<") and m.params[:1] == ("request",)
                and (path.name == "views.py" or "views" in path.parts[:-1])):
            entry(m.full, "http_view", "convention.django_view_module")

    # decorator rules (entry kinds + auth/csrf sites at the decorator line)
    for d in facts.decorated:
        res.anchor(d.file, d.full, "decorated method")
        res.method(d.full)
        for dec in d.decorators:
            head = _decorator_head(dec.code)
            if head is None:
                continue
            alias = None if "." in head[0] else res.alias_last(d.file, head[0])
            hit = _decorator_entry(*head, alias)  # an import-resolved name wins over the written alias
            if hit is not None:
                entry(d.full, *hit)
            kind = _decorator_site(head[0], alias)
            if kind is not None:
                sites.add(_site(d.file, dec.line, kind))

    # class-based views (by framework view base, transitively through served bases)
    for cls in facts.classes:
        if is_view_class(cls):
            view_entries(cls, "class_base.view")

    # calls: edges, sinks/auth/config sites, app objects, argparse mains, route registrations
    for c in facts.calls:
        caller = res.method(c.caller, c.file)
        edges.add(CallEdgeV1(caller=res.ref(caller.full), callee=_callee(c, res)))
        resolved = None if res.is_internal_mfn(c.mfn) else _external_name(c.mfn)
        normalized = resolved or _textual(c)
        kind = _call_kind(c, normalized, resolved,
                          unresolved=resolved is None and not res.is_internal_mfn(c.mfn) and not c.mfn.startswith(_BUILTIN_PREFIX))
        if kind is not None:
            sites.add(_site(c.file, c.line, kind))
        app = _app_kind(c, resolved, normalized)
        if app is not None:
            entry(caller.full, *app)
        api = resolved.rsplit(".", 1)[-1] if resolved else c.name  # known identity over the written alias
        if api in ARGPARSE_CALLS:
            entry(caller.full, "cli_main", "cli.argparse")
        rule = REGISTRATION_CALLS.get(api)
        if rule is not None and rule.method_first is not None:
            first = next((a for a in sorted(c.args, key=lambda a: a.idx) if a.name is None and a.idx >= 1), None)
            if ((resolved or "").split(".", 1)[0] in METHOD_FIRST_APIS
                    or any(a.name in rule.method_first.keywords for a in c.args)
                    or (first is not None and first.idx == 1 and _HTTP_METHOD_LITERAL.match(first.code))):
                rule = rule.method_first
        if rule is not None:
            callbacks = [a for a in c.args if (a.name is None and a.idx in rule.indices) or a.name in rule.keywords]
            codes = {a.code for a in callbacks}
            refs = {r for a in callbacks for r in a.refs}
            # the METHOD_REF pysrc2cpg appends for a callback carries the callback's code
            refs |= {r for a in c.args if a.name is None and a.code in codes for r in a.refs}
            for ref in sorted(refs):
                if res.is_internal_mfn(ref):  # an in-repo callback must be a known method (res.method raises)
                    res.method(ref)
                    entry(ref, "http_route", rule.rule_id)
            # only the callback's OWN top-level factory call is registered; a factory nested in its arguments
            # (``Endpoint.as_view(formatter=Helper.as_view())``) or in a wrapper call is not an endpoint
            for view in sorted({v.recv for a in callbacks for v in a.views if v.top}):
                cls = res.resolve_class(view, c.file)
                if cls is not None:  # an external / ambiguous class names no served file
                    view_entries(cls, "registration.class_view")

    for g in facts.guards:
        res.file(g.file)
        if _MAIN_GUARD.match(g.cond):
            entries.add(EntryPointV1(file=g.file, func=None, kind="cli_main", rule_id="python.main_guard"))

    for a in facts.accesses:
        res.method(a.caller, a.file)
        sites.add(_site(a.file, a.line, "config_write" if a.store else "config_read"))

    def ep_key(e: EntryPointV1) -> tuple:
        return e.file, e.func or "", e.kind, e.rule_id

    return (tuple(sorted(entries, key=ep_key)),
            tuple(sorted(edges, key=lambda e: (e.caller, e.callee))),
            tuple(sorted(sites, key=lambda s: (s.file, s.line, s.kind))))


# --------------------------------------------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------------------------------------------


def projected_files(inventory: RepoInventoryV1) -> frozenset[str]:
    """The served **first-party** Python files: exactly what the CPG is built from. Vendored Python (cl. 11a: now
    served and floor-obligated so Analysis may read it) is deliberately NOT projected — Joern must not ingest
    node_modules, and a vendor file is graph context at most via file tools, not a CPG node."""
    return frozenset(
        e.path for e in inventory.entries
        if e.served and e.lang == PROJECTED_LANGUAGE and not is_vendor_path(e.path)
    )


def _require_ok(result, code: str, stage: str) -> None:
    exceeded = getattr(result, "limit_exceeded", None)
    if exceeded is not None:
        raise JoernProjectionError(code, f"{stage} breached {exceeded}")
    if getattr(result, "timed_out", False):
        raise JoernProjectionError(code, f"{stage} timed out")
    if getattr(result, "returncode", None) != 0:
        tail = str(getattr(result, "stderr_tail", "") or "")[-400:]
        raise JoernProjectionError(code, f"{stage} rc={getattr(result, 'returncode', None)} {tail}")


def _stage(repo_root: Path, inventory: RepoInventoryV1, projected: frozenset[str], dest: Path) -> dict[str, bytes]:
    """Write the served Python files' bytes (re-read via the symlink-rejecting inventory reader and checked against
    the inventory ``content_hash``) into ``dest`` — the CPG is built from exactly the inventoried snapshot."""
    # Re-read with complete=True to match the complete L0 inventory (cl. 11a): a committed source file under a
    # generated-named dir (e.g. ``src/venv/module.py``) is in the inventory and may be projected, so the staging
    # re-read must see it too, or it would falsely read as SNAPSHOT_CHANGED (a boundary failure that aborts).
    contents = collect_inventory(repo_root, complete=True)
    expected = {e.path: e.content_hash for e in inventory.entries if e.path in projected}
    root = dest.resolve()
    staged: dict[str, bytes] = {}
    for path in sorted(expected):
        data = contents.get(path)
        if data is None or hashlib.sha256(data).hexdigest() != expected[path]:
            raise JoernProjectionError("SNAPSHOT_CHANGED", f"{path} changed after the inventory was taken")
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise JoernProjectionError("SNAPSHOT_CHANGED", f"{path} escapes the staging root")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        staged[path] = data
    return staged


def build_repo_map_with_joern(
    repo_root: Path,
    *,
    repo_label: str,
    revision: str | None = None,
    executor,
    workdir_base: Path | None = None,
    max_served_bytes: int = DEFAULT_MAX_SERVED_BYTES,
    parse_timeout_s: int = PARSE_TIMEOUT_S,
    query_timeout_s: int = QUERY_TIMEOUT_S,
    max_memory_mb: int | None = MAX_MEMORY_MB,
) -> RepoMapV1:
    """Inventory → staged served-Python CPG → fact query → framework-general projection → validated RepoMapV1.

    ``executor`` has the JoernExecutor shape (``joern_version``, ``parse(frontend, input_dir, out_cpg, timeout_s,
    *, max_memory_mb)``, ``query(script, workdir, timeout_s, *, max_memory_mb)``). Every failure raises
    :class:`JoernProjectionError`; reference integrity is re-enforced by :func:`build_repo_map`."""
    if executor is None or getattr(executor, "joern_version", None) is None:
        raise JoernProjectionError("JOERN_UNAVAILABLE", "refusing to build a repo map without Joern")
    repo_root = Path(repo_root)
    inventory = build_repo_inventory(repo_root, repo_label=repo_label, revision=revision,
                                     max_served_bytes=max_served_bytes)
    projected = projected_files(inventory)
    if not projected:
        raise JoernProjectionError("NO_PROJECTABLE_FILES", "the snapshot serves no Python file")
    check_projected_paths(projected)
    workdir = Path(tempfile.mkdtemp(prefix="sda-joern-", dir=workdir_base)).resolve()
    try:
        source_dir = workdir / "src"
        source_dir.mkdir()
        staged = _stage(repo_root, inventory, projected, source_dir)
        expected_defs = {path: source_definitions(path, data) for path, data in staged.items()}
        cpg_path = workdir / "cpg.bin"
        parsed = executor.parse(FRONTEND, source_dir, cpg_path, parse_timeout_s, max_memory_mb=max_memory_mb)
        _require_ok(parsed, "JOERN_PARSE_FAILED", "parse")
        if not cpg_path.is_file() or cpg_path.stat().st_size == 0:
            raise JoernProjectionError("JOERN_PARSE_FAILED", "joern-parse wrote no CPG")
        result = executor.query(build_script(cpg_path), workdir, query_timeout_s, max_memory_mb=max_memory_mb)
        _require_ok(result, "JOERN_QUERY_FAILED", "query")
        facts = parse_output(getattr(result, "stdout", "") or "", staged_root=str(source_dir))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    entry_points, call_edges, security_context = project_facts(facts, projected, expected_defs)
    return build_repo_map(inventory=inventory, entry_points=entry_points, call_edges=call_edges,
                          security_context=security_context)
