"""Evidence-Graded Verification harness (spec docs/design/infra/egv-harness.md §9).

Offline: no network, no provider, no Joern (a fake executor stands in). The real-Joern fixture test runs only with
``EGV_JOERN=1``; the bubblewrap clean-room test only with ``EGV_CLEANROOM=1``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from evaluation.harnesses.egv import bench_dev, checkers, run, witness
from evaluation.harnesses.egv.contracts import (
    Check,
    Claim,
    Sink,
    Source,
    Vote,
    Witness,
    validate_claim,
)
from evaluation.harnesses.egv.decide import decide, majority
from evaluation.harnesses.egv.export import scorer_rows, semgrep_json
from evaluation.harnesses.egv.llm import LlmReply, last_json

HARNESS = Path(__file__).resolve().parents[2] / "evaluation" / "harnesses" / "egv"

APP = '''import hashlib
import os
import random as rnd
import re
from hashlib import sha1

PATTERN = r"((a)+)+"


def handler(user_input):
    os.system("ls " + user_input)
    return hashlib.md5(user_input.encode()).hexdigest()


def other(user_input):
    h = sha1(b"x", usedforsecurity=False)
    return rnd.randint(0, 9), h
'''


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "app.py").write_text(APP)
    return tmp_path


def _raw(**kw):
    base = {"file": "pkg/app.py", "line": 12, "function": "handler", "cwe": "CWE-78", "vuln_class": "cmdi",
            "source": {"kind": "PARAM", "text": "user_input"},
            "sink": {"code": 'os.system("ls " + user_input)', "callee": "system", "arg_index": 0, "arg_role": "command"}}
    base.update(kw)
    return base


def _claim(cwe="CWE-1333", callee="fullmatch", idx=1) -> Claim:
    return Claim("c1", "pkg/app.py", 12, "handler", cwe, "x", Source("PARAM", "user_input", "handler", "pkg/app.py"),
                 Sink(f"re.{callee}(PATTERN, user_input)", callee, idx, "data"))


# --- contracts ----------------------------------------------------------------------------
def test_valid_claim_and_source_defaults(repo):
    c, why = validate_claim(_raw(), repo, "c0")
    assert why == "" and c.source == Source("PARAM", "user_input", "handler", "pkg/app.py") and c.sink.arg_index == 0


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"file": "../outside.py"}, "bad_file"),
        ({"file": "pkg/missing.py"}, "file_not_found"),
        ({"line": 999}, "line_out_of_range"),
        ({"cwe": "not-a-cwe"}, "bad_cwe"),
        ({"source": {"kind": "PARAM", "text": "a.b"}}, "bad_source"),
        ({"function": "not valid"}, "bad_function"),
        ({"sink": {"code": "", "callee": ""}}, "bad_sink"),
    ],
)
def test_invalid_claims_are_dropped_with_reason(repo, override, reason):
    assert validate_claim(_raw(**override), repo, "c0") == (None, reason)


def test_symlinked_file_escaping_repo_is_dropped(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "x.py"
    outside.write_text("x = 1\n" * 20)
    (repo / "pkg" / "link.py").symlink_to(outside)
    assert validate_claim(_raw(file="pkg/link.py", line=1), repo, "c0") == (None, "file_not_found")


def test_dot_prefixed_paths_are_not_mangled(repo):
    (repo / ".hidden").mkdir()
    (repo / ".hidden" / "m.py").write_text(APP)
    c, _ = validate_claim(_raw(file="./.hidden/m.py"), repo, "c0")
    assert c.file == ".hidden/m.py"


def test_keyword_arg_and_string_source(repo):
    c, _ = validate_claim(_raw(source="user_input", sink={"code": "f(x=user_input)", "callee": "f", "arg_name": "x"}),
                          repo, "c0")
    assert c.sink.arg_name == "x" and c.sink.arg_index is None and c.source.kind == "PARAM"


# --- decision rule --------------------------------------------------------------------------
V = Vote


@pytest.mark.parametrize(
    ("votes", "expected"),
    [
        ([V("CONFIRMED"), V("CONFIRMED"), V("REFUTED")], "CONFIRMED"),
        ([V("CONFIRMED"), V("REFUTED"), V("UNCERTAIN")], "UNCERTAIN"),
        ([V("CONFIRMED"), V("MISSING"), V("MISSING")], "MISSING"),
        ([V("REFUTED"), V("REFUTED"), V("MISSING")], "REFUTED"),
        ([V("CONFIRMED"), V("REFUTED"), V("MISSING")], "UNCERTAIN"),
        ([V("REFUTED")], "REFUTED"),
        ([V("MISSING")], "MISSING"),
    ],
)
def test_majority(votes, expected):
    assert majority(votes) == expected


def test_decide_grades_and_checker_can_only_confirm():
    votes = [V("REFUTED")] * 3
    assert decide([], votes, Witness("ROLE_FLOW")) == ("REFUTED", "WITNESSED", "llm:k=3")
    assert decide([], votes, Witness("NO_FLOW")) == ("REFUTED", "LLM_ONLY", "llm:k=3")
    assert decide([Check("redos", "CONFIRMED")], votes, Witness("ROLE_FLOW")) == ("CONFIRMED", "CHECKED", "checker:redos")
    assert decide([Check("weak_primitive", "UNRESOLVED")], votes, Witness("ROLE_FLOW"))[0] == "REFUTED"
    # only the ReDoS checker is authorized to decide (spec §5)
    assert decide([Check("weak_primitive", "CONFIRMED")], votes, Witness("ROLE_FLOW"))[0] == "REFUTED"
    # egv_nochecks ablation = same votes with the checker rule ignored
    assert decide([], [V("UNCERTAIN")] * 3, Witness("ROLE_FLOW"))[0] == "UNCERTAIN"


def test_exports():
    rows = [{"claim": _claim().to_json(), "verdict": "CONFIRMED", "evidence_grade": "CHECKED"},
            {"claim": _claim().to_json(), "verdict": "REFUTED", "evidence_grade": "LLM_ONLY"}]
    sg = semgrep_json(rows, tool="egv")
    assert len(sg["results"]) == 1 and sg["results"][0]["extra"]["metadata"]["cwe"] == ["CWE-1333"]
    assert sg["results"][0]["path"] == "pkg/app.py" and sg["results"][0]["start"]["line"] == 12
    assert scorer_rows(rows)["results"][1] == {"method": "handler", "loc": "pkg/app.py:12", "verdict": "REFUTED"}


def test_last_json_picks_last_value_of_type():
    assert last_json('noise {"a": 1} [1] {"verdict": "REFUTED"} tail', dict) == {"verdict": "REFUTED"}
    assert last_json("no json here", list) is None


# --- witness script ---------------------------------------------------------------------------
def test_witness_script_escapes_and_parses():
    c = Claim('c"1', "pkg/a.py", 3, "f", "CWE-78", "x", Source("EXPR", 'request.args.get("q")\n', "f", "pkg/a.py"),
              Sink('os.system(a + "b")', "system", 0, "command"))
    script = witness.build_script(Path("/cpg/cpg.bin"), [c])
    assert '"c\\"1"' in script and '"request.args.get(\\"q\\")\\n"' in script
    for placeholder in ("__CPG__", "__CLAIMS__", "__FOLLOW_SINKS__", "__SLACK__", "__TIMEOUT__", "__PREFIX__"):
        assert placeholder not in script
    out = witness.OUT_PREFIX + json.dumps({"id": 'c"1', "status": "ROLE_FLOW", "n_paths": 2, "path": [], "sink_call": {}})
    other = _claim()
    parsed = witness.parse_output("noise\n" + out + "\n", [c, other])
    assert parsed['c"1'].status == "ROLE_FLOW" and parsed['c"1'].n_paths == 2
    assert parsed["c1"].status == "QUERY_FAILED"  # no output line is never NO_FLOW


# --- checkers ---------------------------------------------------------------------------------
def _w(status="ROLE_FLOW", code="re.fullmatch(PATTERN, user_input)", patterns=('r"((a)+)+"',), form="module", **extra):
    return Witness(status, 1, (), {"code": code, "callee_external": True, "arg_codes": [], "pattern_codes": list(patterns),
                                   "flag_codes": [], "regex_form": form, **extra})


def test_redos_fullmatch_nested_quantifier_confirmed_only_with_role_flow():
    ok = checkers.redos(_claim(), _w())
    assert ok.outcome == "CONFIRMED" and ok.evidence["observation"] == "super-linear matching time"
    no_flow = checkers.redos(_claim(), _w(status="NO_FLOW"))
    assert no_flow.outcome == "UNRESOLVED" and "attacker input" in no_flow.evidence["why"]


def test_redos_prefix_accepting_search_is_observation_not_refutation():
    ch = checkers.redos(_claim(callee="search", idx=0), _w(code="p.search(user_input)", form="compiled"))
    assert ch.outcome == "UNRESOLVED" and "accepted at the attack position" in ch.evidence["observation"]


def test_redos_requires_stdlib_identity_and_matched_subject():
    assert checkers.redos(_claim(), _w(form="unknown")).outcome == "UNRESOLVED"  # custom fullmatch(): not re
    # re.sub(pattern, repl, string): flow into the replacement (index 1) is not the matched subject (index 2)
    sub = checkers.redos(_claim(callee="sub", idx=1), _w(code="re.sub(PATTERN, user_input, s)"))
    assert sub.outcome == "UNRESOLVED"
    assert checkers.subject_index("sub", "module") == 2 and checkers.subject_index("sub", "compiled") == 1
    assert checkers.subject_index("match", "compiled") == 0 and checkers.subject_index("match", None) is None


def test_redos_unresolvable_or_unisolated(monkeypatch):
    assert checkers.redos(_claim(), _w(patterns=("PATTERN",))).outcome == "UNRESOLVED"
    assert checkers.redos(_claim(), _w(patterns=('r"("',))).outcome == "UNRESOLVED"  # does not compile
    monkeypatch.setattr(checkers, "_unshare_prefix", lambda: None)
    ch = checkers.redos(_claim(), _w())
    assert ch.outcome == "UNRESOLVED" and "isolation" in ch.evidence["why"]


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ({"timings": [[8, 1e-5], [16, 2e-5]] + [[n, 1e-4] for n in checkers.NS[2:]], "timed_out": False, "complete": True}, "LINEAR"),
        ({"timings": [[8, 0.001], [16, 0.002], [32, 0.6], [64, 2.0]], "timed_out": True, "complete": False}, "SUPERLINEAR"),
        ({"timings": [[8, 0.0001]], "timed_out": True, "complete": False}, "SUPERLINEAR"),  # killed at n=16 <= 128
        ({"timings": [[n, 1e-4] for n in checkers.NS[:8]], "timed_out": True, "complete": False}, "INCONCLUSIVE"),
        ({"timings": [[8, 0.4], [16, 0.45]] + [[n, 0.45] for n in checkers.NS[2:]], "timed_out": False, "complete": True}, "LINEAR"),
        ({"timings": [[8, 1e-5]], "timed_out": False, "complete": False}, "INCONCLUSIVE"),
    ],
)
def test_classify(result, expected):
    assert checkers.classify(result) == expected


def test_weak_primitive_observations(repo):
    md5 = Claim("c", "pkg/app.py", 13, "handler", "CWE-328", "hash", Source("PARAM", "user_input", "handler", "pkg/app.py"),
                Sink("hashlib.md5(user_input.encode())", "md5", 0, "data"))
    ch = checkers.weak_primitive(md5, _w(code="hashlib.md5(user_input.encode())"), repo)
    assert ch.outcome == "UNRESOLVED" and ch.evidence["observation"] == "stdlib weak primitive call"
    sha = Claim("c", "pkg/app.py", 17, "other", "CWE-328", "hash", Source("PARAM", "user_input", "other", "pkg/app.py"),
                Sink('sha1(b"x", usedforsecurity=False)', "sha1", 0, "data"))
    assert "usedforsecurity" in checkers.weak_primitive(sha, _w(code='sha1(b"x", usedforsecurity=False)'), repo).evidence["observation"]
    rnd = Claim("c", "pkg/app.py", 18, "other", "CWE-338", "rand", Source("PARAM", "user_input", "other", "pkg/app.py"),
                Sink("rnd.randint(0, 9)", "randint", 0, "data"))
    assert checkers.weak_primitive(rnd, _w(code="rnd.randint(0, 9)"), repo).evidence["observation"] == "stdlib weak primitive call"
    fake = checkers.weak_primitive(rnd, _w(code="mylib.randint(0, 9)"), repo)
    assert fake.evidence["observation"] == "not a tabled stdlib weak primitive"
    assert checkers.weak_primitive(rnd, Witness("SINK_UNRESOLVED"), repo).outcome == "UNRESOLVED"


def test_effect_followup_is_never_decisive():
    for flag in (True, False, None):
        assert checkers.effect_followup(_w(followup_exec=flag)).outcome == "UNRESOLVED"


# --- static boundary ------------------------------------------------------------------------
def test_no_target_tokens_in_analysis_harness():
    for path in sorted(HARNESS.glob("*.py")) + sorted(HARNESS.glob("*.sc")):
        if path.name == "bench_dev.py":  # the dev-set scorer, not part of the analysis path
            continue
        lowered = path.read_text().lower()
        for token in ("vulnpy", "pygoat", "dvna", "djangoat", "dvpwa", "dvga", "benchmark", "do_"):
            assert token not in lowered, (path.name, token)


# --- bench dev scorer -------------------------------------------------------------------------
def test_bench_sample_is_stratified_and_deterministic(tmp_path):
    (tmp_path / "testcode").mkdir()
    rows = ["# test name, category, real vulnerability, cwe"]
    for i in range(30):
        cat = ("sqli", "xss", "hash")[i % 3]
        name = f"BenchmarkTest{i:05d}"
        (tmp_path / "testcode" / f"{name}.py").write_text(f"@app.route('/benchmark/{cat}-00/{name}')\n")
        rows.append(f"{name},{cat},{'true' if i % 2 else 'false'},{ {'sqli': 89, 'xss': 79, 'hash': 328}[cat]}")
    (tmp_path / "expectedresults-0.1.csv").write_text("\n".join(rows) + "\n")
    s1, s2 = bench_dev.sample(tmp_path), bench_dev.sample(tmp_path)
    assert s1 == s2 and len(s1) == 30  # 10 per category, 3 categories
    pick = "testcode/BenchmarkTest00001.py"  # real, xss (79)
    neg = "testcode/BenchmarkTest00000.py"  # not real, sqli
    res = [{"claim": {"file": pick, "cwe": "CWE-80"}, "verdict": "CONFIRMED"},
           {"claim": {"file": neg, "cwe": "CWE-89"}, "verdict": "CONFIRMED"}]
    m = bench_dev.score(tmp_path, [pick, neg, "testcode/BenchmarkTest00003.py"], res)
    assert (m["TP"], m["FP"], m["FN"], m["TN"]) == (1, 1, 1, 0) and m["precision"] == 0.5


# --- runner with fakes ----------------------------------------------------------------------
class FakeExecutor:
    def parse(self, frontend, input_dir, out_cpg, timeout_s, *, max_memory_mb):
        assert input_dir.is_absolute() and out_cpg.is_absolute()  # the real executor changes cwd
        out_cpg.write_bytes(b"cpg")
        return type("R", (), {"returncode": 0, "stderr_tail": ""})()

    def query(self, script, workdir, timeout_s, *, max_memory_mb):
        line = witness.OUT_PREFIX + json.dumps({"id": "d0000", "status": "ROLE_FLOW", "n_paths": 1, "path": [],
                                                "sink_call": {"code": "os.system(x)", "callee_external": True}})
        return type("R", (), {"stdout": line + "\n", "returncode": 0})()


def test_runner_end_to_end_with_fakes(repo, tmp_path):
    calls = {"n": 0}

    def llm(prompt: str) -> LlmReply:
        calls["n"] += 1
        if prompt.startswith("You are a white-box"):
            return LlmReply(json.dumps([_raw()]), 10, True)
        verdict = "REFUTED" if "DETERMINISTIC GRAPH WITNESS" in prompt else "CONFIRMED"
        return LlmReply(json.dumps({"verdict": verdict, "reason": "r"}), 5, True)

    out = tmp_path / "out"
    meta = run.run(repo, out, ["pkg/app.py"], llm=llm, executor=FakeExecutor(), arms=run.ALL_ARMS, k=3, workers=2,
                   claims_path=None)
    assert meta["n_claims"] == 1 and calls["n"] == 1 + 1 + 3 + 3
    assert meta["verdicts"] == {"armB": {"CONFIRMED": 1}, "nograph_k3": {"CONFIRMED": 1}, "egv": {"REFUTED": 1},
                                "egv_nochecks": {"REFUTED": 1}}
    assert meta["tokens"]["verify_egv"] == 15 and meta["witness_status"] == {"ROLE_FLOW": 1}
    for name in ("claims.json", "witness.json", "checks.json", "results_egv.json", "semgrep_armB.json", "summary.json"):
        assert (out / name).is_file(), name
    egv_prompt = json.loads((out / "votes_egv.jsonl").read_text().splitlines()[0])["prompt"]
    nog_prompt = json.loads((out / "votes_nograph_k3.jsonl").read_text().splitlines()[0])["prompt"]
    assert egv_prompt.split("CODE SLICE:")[1] == nog_prompt.split("CODE SLICE:")[1]  # same slice (spec §4.4)
    # shared discovery can be reused
    meta2 = run.run(repo, tmp_path / "out2", ["pkg/app.py"], llm=llm, executor=FakeExecutor(), arms=("armB",), k=3,
                    workers=1, claims_path=out / "claims.json")
    assert meta2["discovery"] == {"reused": str(out / "claims.json")} and meta2["n_claims"] == 1


# --- opt-in integrations ------------------------------------------------------------------------
@pytest.mark.skipif(os.environ.get("EGV_CLEANROOM") != "1", reason="opt-in: EGV_CLEANROOM=1")
def test_cleanroom_masks_label_locations():
    import subprocess

    from evaluation.harnesses.egv.llm import (
        CLEANROOM_MASKS,
        cleanroom_prefix,
    )

    room = cleanroom_prefix()
    assert room is not None
    for mask in CLEANROOM_MASKS:
        assert subprocess.run([*room, "ls", "-A", mask], capture_output=True, text=True, check=True).stdout == ""


FIXTURE = '''import os
import re
import http.client

PATTERN = r"((a)+)+"


def ssrf_dest(user_input):
    c = http.client.HTTPConnection(user_input)
    c.request("GET", "/")


def ssrf_path(user_input):
    c = http.client.HTTPConnection("example.com")
    c.request("GET", user_input)


def comp(code):
    compile(code, "x", "exec")


def comp_exec(code):
    exec(compile(code, "x", "exec"))


def redos_full(user_input):
    return re.fullmatch(PATTERN, user_input)
'''


@pytest.mark.skipif(os.environ.get("EGV_JOERN") != "1", reason="opt-in: EGV_JOERN=1 (real Joern)")
def test_real_joern_role_aware_witness(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    (tmp_path / "repo" / "pkg").mkdir(parents=True)
    (tmp_path / "repo" / "pkg" / "app.py").write_text(FIXTURE)
    ex = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    assert ex.joern_version is not None
    work = tmp_path / "work"
    work.mkdir()
    assert ex.parse("pysrc2cpg", tmp_path / "repo", work / "cpg.bin", 600, max_memory_mb=4096).returncode == 0

    def c(cid, fn, line, callee, idx, cwe, code, src="user_input"):
        return Claim(cid, "pkg/app.py", line, fn, cwe, "x", Source("PARAM", src, fn, "pkg/app.py"), Sink(code, callee, idx, "r"))

    claims = [c("a", "ssrf_dest", 9, "HTTPConnection", 0, "CWE-918", "http.client.HTTPConnection(user_input)"),
              c("b", "ssrf_path", 15, "request", 0, "CWE-918", 'c.request("GET", user_input)'),
              c("c", "ssrf_path", 14, "HTTPConnection", 0, "CWE-918", 'http.client.HTTPConnection("example.com")'),
              c("d", "comp", 19, "compile", 0, "CWE-95", 'compile(code, "x", "exec")', "code"),
              c("e", "comp_exec", 23, "compile", 0, "CWE-95", 'compile(code, "x", "exec")', "code"),
              c("f", "redos_full", 27, "fullmatch", 1, "CWE-1333", "re.fullmatch(PATTERN, user_input)")]
    w = witness.run_witness(ex, work / "cpg.bin", claims, work)
    assert [w[x].status for x in "abc"] == ["ROLE_FLOW", "OTHER_ARG_FLOW", "NO_FLOW"]
    assert w["d"].sink_call["followup_exec"] is False and w["e"].sink_call["followup_exec"] is True
    assert checkers.redos(claims[5], w["f"]).outcome == "CONFIRMED"


def test_paired_bootstrap_is_deterministic_and_paired():
    from evaluation.harnesses.egv.bootstrap import paired

    units = [(True, True, True)] * 8 + [(False, True, False)] * 4 + [(True, False, False)] * 2
    r1, r2 = paired(units, n=500), paired(units, n=500)
    assert r1 == r2
    assert (r1["precision_a"], r1["precision_b"], r1["d_recall"]) == (8 / 12, 1.0, 0.0)
    assert r1["d_precision_ci95"][0] > 0 and r1["d_recall_ci95"] == [0.0, 0.0]


# --- discovery-supplement modes (D0p small batches, D1 graph_scope units, D2 union) ----------------------------
from evaluation.harnesses.egv import discover as disc
from evaluation.harnesses.egv import scope


def _files(repo: Path, sizes: list[int]) -> list[str]:
    out = []
    for i, n in enumerate(sizes):
        rel = f"pkg/m{i:02d}.py"
        (repo / rel).write_text("x = 1\n" + "#" * max(0, n - 7) + "\n")
        assert (repo / rel).stat().st_size == n
        out.append(rel)
    return out


def _counting_llm(reply="[]"):
    prompts: list[str] = []

    def llm(prompt: str) -> LlmReply:
        prompts.append(prompt)
        return LlmReply(reply, 7, True)

    return llm, prompts


def test_small_batches_cap_files_and_bytes(repo):
    files = _files(repo, [5_000, 5_000, 1_000, 1_000, 1_000, 11_000, 13_000, 100])
    small = disc.batches(repo, files, disc.SMALL_MAX_BYTES, disc.SMALL_MAX_FILES)
    assert small == [files[0:3], files[3:5], [files[5]], [files[6]], [files[7]]]
    assert [f for b in small for f in b] == files  # every file sent exactly once: none dropped
    oversized = [b for b in small if sum((repo / f).stat().st_size for f in b) > 12_000]
    assert oversized == [[files[6]]]  # the only batch over the cap is the 13_000-byte file sent ALONE
    assert all(len(b) <= 3 for b in small)
    assert disc.oversized_single_file_batches(repo, small, disc.SMALL_MAX_BYTES) == 1
    assert disc.batches(repo, files) == [files]  # D0 default: 40_000 bytes, no file cap (37_100 bytes total)
    llm, prompts = _counting_llm()
    d = disc.discover(repo, llm, files, max_bytes=disc.SMALL_MAX_BYTES, max_files=disc.SMALL_MAX_FILES)
    assert d["calls"] == len(prompts) == 5 and d["tokens"] == 35 and [b["files"] for b in d["batches"]] == small
    assert d["oversized_single_file_batches"] == 1 and files[6] in prompts[3]
    assert all(p.startswith(disc.PROMPT) for p in prompts)
    llm0, prompts0 = _counting_llm()
    assert disc.discover(repo, llm0, files)["calls"] == 1 == len(prompts0)
    big = _files(repo, [13_000, 25_000, 100])  # overwrites m00..m02: two oversized files in a row, each alone
    assert disc.batches(repo, big, disc.SMALL_MAX_BYTES, disc.SMALL_MAX_FILES) == [[big[0]], [big[1]], [big[2]]]


UNIT_APP = '''import os
from flask import Flask, request

PATTERN = r"((a)+)+"
LIMITS = {"a": 1, "b": (2, -3)}
app = Flask(__name__)
counter = 0


def first(cmd):
    os.system("echo " + cmd)


def second():
    return 1


def third(q):
    return eval(q)
'''


def test_render_units_shows_imports_constants_and_only_the_units(repo):
    (repo / "pkg" / "u.py").write_text(UNIT_APP)
    text = disc.render_units(repo, [("pkg/u.py", 10, 11), ("pkg/u.py", 18, 19)])
    lines = text.splitlines()
    assert lines[0] == "=== pkg/u.py ==="
    for want in ("1: import os", "2: from flask import Flask, request", '4: PATTERN = r"((a)+)+"',
                 '5: LIMITS = {"a": 1, "b": (2, -3)}', "7: counter = 0", "10: def first(cmd):",
                 '11:     os.system("echo " + cmd)', "18: def third(q):", "19:     return eval(q)"):
        assert want in lines, want
    assert not any(ln.startswith(("6:", "14:", "15:")) for ln in lines)  # app = Flask(...), second()
    assert "..." in lines
    assert disc.context_lines("def broken(:\nimport os\nX = 1\ny = 2\n") == {2, 3}  # unparsable: column-0 fallback


def test_discover_units_three_per_call_same_prompt_validation_and_dedup(repo):
    (repo / "pkg" / "u.py").write_text(UNIT_APP)
    raw = _raw(file="pkg/u.py", line=11, function="first",
               sink={"code": 'os.system("echo " + cmd)', "callee": "system", "arg_index": 0, "arg_role": "command"},
               source={"kind": "PARAM", "text": "cmd"})
    llm, prompts = _counting_llm(json.dumps([raw, raw, _raw(file="pkg/missing.py")]))
    units = [("pkg/u.py", 10, 11), ("pkg/u.py", 14, 15), ("pkg/u.py", 18, 19), ("pkg/app.py", 11, 13)]
    d = disc.discover_units(repo, llm, units)
    assert d["calls"] == 2 == len(prompts) and [len(b["units"]) for b in d["batches"]] == [3, 1]
    assert d["batches"][1]["files"] == ["pkg/app.py"] and all(p.startswith(disc.PROMPT) for p in prompts)
    assert "=== pkg/app.py ===" in prompts[1] and "pkg/u.py" not in prompts[1]
    assert set(d) == {"claims", "dropped", "batches", "tokens", "failed_batches", "calls"}
    assert set(disc.discover(repo, _counting_llm()[0], ["pkg/app.py"])) == set(d) | {"oversized_single_file_batches"}
    assert [c.claim_id for c in d["claims"]] == ["g0000"] and d["claims"][0].file == "pkg/u.py"
    assert d["dropped"] == {"duplicate": 3, "file_not_found": 2}


def test_union_dedups_by_claim_key_and_records_origin(repo):
    a, _ = validate_claim(_raw(), repo, "d0000")
    b, _ = validate_claim(_raw(cwe="CWE-328", line=13), repo, "d0001")
    a2, _ = validate_claim(_raw(source={"kind": "EXPR", "text": "user_input + 1"}), repo, "g0000")  # same key as a
    c, _ = validate_claim(_raw(line=13), repo, "g0001")
    claims, origin = disc.union_claims([a, b], [a2, c])
    assert [x.claim_id for x in claims] == ["d0000", "d0001", "g0001"]
    assert origin == {"d0000": ["d0000", "g0000"], "d0001": ["d0001"], "g0001": ["g0001"]}
    with pytest.raises(ValueError):
        disc.union_claims([a], [c.__class__(**{**c.__dict__, "claim_id": "d0000", "line": 14})])


def test_scope_script_and_output_parsing_with_timeouts():
    script = scope.build_script(Path("/w/cpg.bin"), ["pkg/a.py", 'pkg/"q".py'])
    for placeholder in ("__CPG__", "__FILES__", "__TIMEOUT__", "__PREFIX__"):
        assert placeholder not in script
    assert '"pkg/\\"q\\".py"' in script and scope.OUT_PREFIX in script
    p = scope.OUT_PREFIX
    stdout = "\n".join([
        "noise",
        p + json.dumps({"file": "pkg/a.py", "method": "f", "start": 3, "end": 6, "calls": ["os.system(x)"],
                        "timed_out": False, "errored": False}),
        p + "{not json",
        p + json.dumps({"file": "pkg/a.py", "method": "g", "start": 8, "end": 20, "calls": [], "timed_out": True,
                        "errored": False, "detail": "TimeoutException"}),
        p + json.dumps({"file": "pkg/a.py", "method": "h", "start": 22, "end": 30, "calls": [], "timed_out": False,
                        "errored": True, "detail": "StackOverflowError"}),
        p + json.dumps({"done": True, "n_methods": 5}),
    ])
    functions, n = scope.parse_output(stdout)
    assert n == 5 and functions == [
        {"file": "pkg/a.py", "method": "f", "start": 3, "end": 6, "calls": ["os.system(x)"], "timed_out": False,
         "errored": False},
        {"file": "pkg/a.py", "method": "g", "start": 8, "end": 20, "calls": [], "timed_out": True, "errored": False},
        {"file": "pkg/a.py", "method": "h", "start": 22, "end": 30, "calls": [], "timed_out": False, "errored": True}]
    assert "TimeoutException" in script and '"errored":true' in script  # timeouts and errors reported apart
    assert scope.parse_output(stdout.rsplit("\n", 1)[0])[1] is None


class _ScopeExecutor:
    def __init__(self, stdout: str):
        self.stdout, self.scripts = stdout, []

    def query(self, script, workdir, timeout_s, *, max_memory_mb):
        self.scripts.append(script)
        return type("R", (), {"stdout": self.stdout, "returncode": 0, "stderr_tail": "boom"})()


def test_run_scope_excludes_test_files_and_refuses_incomplete_output(tmp_path):
    done = scope.OUT_PREFIX + json.dumps({"done": True, "n_methods": 0})
    ex, stats = _ScopeExecutor(done), {}
    files = ["pkg/a.py", "pkg/test_a.py", "tests/b.py", "pkg/c_test.py", "conftest.py"]
    assert scope.run_scope(ex, tmp_path / "cpg.bin", files, tmp_path, stats=stats) == []
    assert '"pkg/a.py"' in ex.scripts[0] and "test_a" not in ex.scripts[0] and "tests/b.py" not in ex.scripts[0]
    assert stats == {"n_files": 1, "n_methods": 0}
    assert scope.run_scope(ex, tmp_path / "cpg.bin", ["tests/x.py"], tmp_path) == [] and len(ex.scripts) == 1
    with pytest.raises(RuntimeError, match="SCOPE_QUERY_INCOMPLETE"):
        scope.run_scope(_ScopeExecutor("killed"), tmp_path / "cpg.bin", ["pkg/a.py"], tmp_path)


def test_to_units_sorts_dedups_nested_and_fails_open_on_unknown_end(repo):
    fns = [{"file": "pkg/app.py", "start": 10, "end": 20}, {"file": "pkg/app.py", "start": 12, "end": 14},
           {"file": "pkg/app.py", "start": 10, "end": 20}, {"file": "pkg/a.py", "start": 2, "end": 1},
           {"file": "pkg/app.py", "start": -1, "end": -1}]
    (repo / "pkg" / "a.py").write_text("a\nb\nc\n")
    stats: dict = {}
    assert scope.to_units(fns, repo, stats) == [("pkg/a.py", 2, 3), ("pkg/app.py", 10, 20)]
    assert stats == {"n_unknown_end": 1, "n_unlocatable": 1}


class _GraphExecutor(FakeExecutor):
    """FakeExecutor that also answers the scope query: handler (lines 11-13 of APP) is a scope function."""

    def __init__(self):
        self.queries = 0

    def query(self, script, workdir, timeout_s, *, max_memory_mb):
        self.queries += 1
        if scope.OUT_PREFIX not in script:
            return super().query(script, workdir, timeout_s, max_memory_mb=max_memory_mb)
        lines = [scope.OUT_PREFIX + json.dumps({"file": "pkg/app.py", "method": "handler", "start": 11, "end": 13,
                                                "calls": ['os.system("ls " + user_input)'], "timed_out": False}),
                 scope.OUT_PREFIX + json.dumps({"file": "pkg/app.py", "method": "other", "start": 16, "end": 18,
                                                "calls": [], "timed_out": True}),
                 scope.OUT_PREFIX + json.dumps({"file": "pkg/app.py", "method": "lost", "start": -1, "end": -1,
                                                "calls": [], "timed_out": False, "errored": True}),
                 scope.OUT_PREFIX + json.dumps({"done": True, "n_methods": 3})]
        return type("R", (), {"stdout": "\n".join(lines) + "\n", "returncode": 0})()


def _mode_llm():
    seen: list[str] = []

    def llm(prompt: str) -> LlmReply:
        seen.append(prompt)
        if prompt.startswith(disc.PROMPT):
            if "\n...\n" in prompt and "1: import hashlib" in prompt:  # a D1 unit call (excerpt with gaps)
                return LlmReply(json.dumps([_raw(), _raw(cwe="CWE-338", line=17, function="other",
                                                         sink={"code": "rnd.randint(0, 9)", "callee": "randint"})]),
                                11, True)
            return LlmReply(json.dumps([_raw()]), 10, True)
        return LlmReply(json.dumps({"verdict": "CONFIRMED", "reason": "r"}), 5, True)

    return llm, seen


def test_runner_default_discovery_mode_is_small_and_batch_stays_reproducible(repo, tmp_path, monkeypatch):
    llm, seen = _mode_llm()
    default = run.run(repo, tmp_path / "s", ["pkg/app.py"], llm=llm, executor=None, arms=("armB",), k=1, workers=1,
                      claims_path=None)
    assert default["discovery"]["mode"] == "small"  # EXP-0015: small batches recover the discovery misses
    seen.clear()
    meta = run.run(repo, tmp_path / "o", ["pkg/app.py"], llm=llm, executor=None, arms=("armB",), k=1, workers=1,
                   claims_path=None, discovery_mode="batch")
    d = meta["discovery"]
    assert d["mode"] == "batch" and d["n_batches"] == 1 and d["failed_batches"] == [] and d["dropped"] == {}
    assert d["modes"]["batch"]["calls"] == 1 and meta["tokens"]["discovery"] == 10 and len(seen) == 2
    assert (tmp_path / "o" / "discovery_raw.json").is_file() and not (tmp_path / "o" / "scope.json").exists()
    assert json.loads((tmp_path / "o" / "claims.json").read_text())["claims"][0]["claim_id"] == "d0000"
    captured = {}

    class _Joern:
        joern_version = "x"

        def __init__(self, *a, **kw):
            pass

    monkeypatch.setattr("opencheck.graph.cpg.runner.JoernExecutor", _Joern)
    monkeypatch.setattr(run, "run", lambda *a, **kw: captured.update(kw) or {})
    assert run.main(["--repo", str(repo), "--out", str(tmp_path / "m"), "--arms", "armB"]) == 0
    assert captured["discovery_mode"] == "small" and captured["arms"] == ("armB",)
    with pytest.raises(SystemExit):
        run.main(["--repo", str(repo), "--out", str(tmp_path / "m"), "--discovery-mode", "nope"])


def test_runner_small_mode_uses_small_batches(repo, tmp_path):
    files = ["pkg/app.py", *_files(repo, [5_000, 5_000, 5_000])]
    llm, _ = _mode_llm()
    meta = run.run(repo, tmp_path / "o", files, llm=llm, executor=None, arms=("armB",), k=1, workers=1,
                   claims_path=None, discovery_mode="small")
    s = meta["discovery"]["modes"]["small"]
    assert meta["discovery"]["mode"] == "small" and s["n_batches"] == 2 and s["calls"] == 2 and s["tokens"] == 20
    assert s["oversized_single_file_batches"] == 0
    assert meta["n_claims"] == 1  # the same claim from two batches is de-duplicated


def test_runner_graph_scope_and_union_record_per_mode_stats(repo, tmp_path):
    llm, _ = _mode_llm()
    ex = _GraphExecutor()
    meta = run.run(repo, tmp_path / "g", ["pkg/app.py"], llm=llm, executor=ex, arms=("armB",), k=1, workers=1,
                   claims_path=None, discovery_mode="graph_scope")
    g = meta["discovery"]["modes"]["graph_scope"]
    assert (g["n_scope_functions"], g["n_timed_out_methods"], g["n_errored_methods"], g["n_methods"], g["n_units"],
            g["n_unlocatable"], g["n_unknown_end"]) == (3, 1, 1, 3, 2, 1, 0)
    assert g["calls"] == 1 and g["tokens"] == 11 and meta["n_claims"] == 2 and "batch" not in meta["discovery"]["modes"]
    assert [c["claim_id"] for c in json.loads((tmp_path / "g" / "claims.json").read_text())["claims"]] == ["g0000", "g0001"]
    assert len(json.loads((tmp_path / "g" / "scope.json").read_text())) == 3 and meta["cpg"]["cpg_bytes"] == 3

    meta = run.run(repo, tmp_path / "u", ["pkg/app.py"], llm=llm, executor=_GraphExecutor(), arms=("armB",), k=1,
                   workers=1, claims_path=None, discovery_mode="union")
    m = meta["discovery"]
    assert set(m["modes"]) == {"batch", "graph_scope"} and m["modes"]["batch"]["calls"] == 1
    assert m["union"] == {"n_claims": 2, "n_batch": 1, "n_graph_scope_new": 1, "n_graph_scope_duplicate": 1}
    assert meta["tokens"]["discovery"] == 21 and meta["n_claims"] == 2
    origin = json.loads((tmp_path / "u" / "discovery_origin.json").read_text())
    assert origin == {"d0000": ["d0000", "g0000"], "g0001": ["g0001"]}
    for name in ("claims_batch.json", "claims_graph_scope.json", "discovery_raw_batch.json",
                 "discovery_raw_graph_scope.json", "scope.json", "votes_armB.jsonl"):
        assert (tmp_path / "u" / name).is_file(), name


def test_graph_modes_refuse_without_joern(repo, tmp_path, monkeypatch):
    llm, seen = _mode_llm()
    for mode in run.GRAPH_MODES:
        with pytest.raises(RuntimeError, match="JOERN_UNAVAILABLE"):
            run.run(repo, tmp_path / mode, ["pkg/app.py"], llm=llm, executor=None, arms=("armB",), k=1, workers=1,
                    claims_path=None, discovery_mode=mode)
    assert seen == []

    class _NoJoern:
        joern_version = None

        def __init__(self, *a, **kw):
            pass

    monkeypatch.setattr("opencheck.graph.cpg.runner.JoernExecutor", _NoJoern)
    monkeypatch.setattr(run, "run", lambda *a, **kw: pytest.fail("must refuse before running"))
    for mode in run.GRAPH_MODES:
        assert run.main(["--repo", str(repo), "--out", str(tmp_path / "m"), "--arms", "armB",
                         "--discovery-mode", mode]) == 2


def _bench(tmp_path: Path, n: int) -> Path:
    (tmp_path / "testcode").mkdir(parents=True)
    rows = ["# test name, category, real vulnerability, cwe"]
    for i in range(n):
        cat = ("sqli", "xss", "hash")[i % 3]
        name = f"BenchmarkTest{i:05d}"
        (tmp_path / "testcode" / f"{name}.py").write_text(f"@app.route('/benchmark/{cat}-00/{name}')\n")
        rows.append(f"{name},{cat},{'true' if i % 2 else 'false'},{ {'sqli': 89, 'xss': 79, 'hash': 328}[cat]}")
    (tmp_path / "expectedresults-0.1.csv").write_text("\n".join(rows) + "\n")
    return tmp_path


def test_bench_second_sample_is_disjoint_and_deterministic(tmp_path):
    bench = _bench(tmp_path / "b", 75)  # 25 per category
    first = bench_dev.sample(bench)
    assert first == bench_dev.sample(bench, bench_dev.SEED, set())  # default seed unchanged
    second = bench_dev.sample(bench, "egv-disc-20261115", set(first))
    assert second == bench_dev.sample(bench, "egv-disc-20261115", set(first)) and len(second) == 30
    assert not set(first) & set(second)
    assert bench_dev.sample(bench, "egv-disc-20261115") != second  # exclusion changes the draw
    (tmp_path / "first.txt").write_text("\n".join(first) + "\n")
    out = tmp_path / "second.txt"
    assert bench_dev.main(["sample", "--bench", str(bench), "--out", str(out), "--seed", "egv-disc-20261115",
                           "--exclude", str(tmp_path / "first.txt")]) == 0
    assert out.read_text().split() == second


SCOPE_FIXTURE = '''import os
from flask import request

CMD = "ls"


def run_cmd(cmd):
    os.system("echo " + cmd)


def constant_only():
    os.system("ls")


def constant_with_param(x):
    os.system(CMD)
    return x


def view():
    q = request.args.get("q")
    return os.popen(q).read()


def helper(z):
    return z + 1


def internal_only(a):
    return helper(a)


def invoke(connection):
    connection.execute()


def accessor():
    os.system(request.args.get("c"))


def form_accessor():
    os.system(request.form["c"])


def const_helper(r):
    return "ls"


def neg_helper():
    os.system(const_helper(request))


def pass_helper(r):
    return r.args.get("c")


def pos_helper():
    os.system(pass_helper(request))


def run_query(cur):
    cur.execute("SELECT 1")


def no_args_external():
    os.getcwd()
'''


@pytest.mark.skipif(os.environ.get("EGV_JOERN") != "1", reason="opt-in: EGV_JOERN=1 (real Joern)")
def test_real_joern_scope_functions(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    (tmp_path / "repo" / "pkg").mkdir(parents=True)
    (tmp_path / "repo" / "pkg" / "app.py").write_text(SCOPE_FIXTURE)
    (tmp_path / "repo" / "pkg" / "test_app.py").write_text("import os\n\n\ndef test_x(a):\n    os.system(a)\n")
    ex = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    assert ex.joern_version is not None
    work = tmp_path / "work"
    work.mkdir()
    assert ex.parse("pysrc2cpg", tmp_path / "repo", work / "cpg.bin", 600, max_memory_mb=4096).returncode == 0
    stats: dict = {}
    fns = scope.run_scope(ex, work / "cpg.bin", ["pkg/app.py", "pkg/test_app.py"], work, stats=stats,
                          repo=tmp_path / "repo")
    by_name = {f["method"]: f for f in fns}
    # receiver-only (C2): invoke (no explicit argument) and run_query (fixed explicit argument, parameter receiver).
    # request accessors (C4, bounded rule): accessor / form_accessor / view. pass_helper: parameter receiver chain.
    assert set(by_name) == {"run_cmd", "view", "invoke", "accessor", "form_accessor", "pass_helper", "run_query"}, fns
    assert by_name["run_cmd"]["calls"] == ['os.system("echo " + cmd)'] and by_name["run_cmd"]["start"] == 7
    assert by_name["invoke"]["calls"] == ["connection.execute()"]
    assert by_name["run_query"]["calls"] == ['cur.execute("SELECT 1")']
    assert 'os.system(request.args.get("c"))' in by_name["accessor"]["calls"]
    assert by_name["form_accessor"]["calls"] == ['os.system(request.form["c"])']
    assert "os.popen(q)" in by_name["view"]["calls"]
    # NOT scope: neg_helper passes request to an internal helper that returns a CONSTANT, so os.system's argument
    # carries no request data; pos_helper's helper does return request data, but only through another method, and
    # the predicate is intraprocedural. constant_with_param / internal_only / no_args_external: no reachable argument
    # of an external call.
    for name in ("neg_helper", "pos_helper", "constant_only", "constant_with_param", "internal_only",
                 "no_args_external", "helper", "const_helper"):
        assert name not in by_name, name
    assert not any(f["timed_out"] or f["errored"] for f in fns) and stats["n_methods"] >= 15


# --- C1: D2 from the two STORED claim files, no discovery call ------------------------------------------------------
def _changing_llm():
    """Every discovery call returns a NEW claim (plus one fixed claim), so any re-discovery changes the key set."""
    state = {"discovery": 0}

    def llm(prompt: str) -> LlmReply:
        if prompt.startswith(disc.PROMPT):
            state["discovery"] += 1
            return LlmReply(json.dumps([_raw(), _raw(cwe=f"CWE-{1000 + state['discovery']}")]), 3, True)
        return LlmReply(json.dumps({"verdict": "CONFIRMED", "reason": "r"}), 1, True)

    return llm, state


def _keys(path: Path) -> set[tuple]:
    return {disc.claim_key(run.claim_from_json(d)) for d in json.loads(path.read_text())["claims"]}


def test_union_from_stored_claims_makes_no_discovery_call(repo, tmp_path, monkeypatch):
    import hashlib

    llm, state = _changing_llm()
    run.run(repo, tmp_path / "d0", ["pkg/app.py"], llm=llm, executor=None, arms=("armB",), k=1, workers=1,
            claims_path=None, discovery_mode="batch")
    run.run(repo, tmp_path / "d1", ["pkg/app.py"], llm=llm, executor=_GraphExecutor(), arms=("armB",), k=1,
            workers=1, claims_path=None, discovery_mode="graph_scope")
    a, b = tmp_path / "d0" / "claims.json", tmp_path / "d1" / "claims.json"
    before = state["discovery"]
    assert before == 2 and _keys(a) != _keys(b) and _keys(a) & _keys(b)  # overlapping, not equal
    meta = run.run(repo, tmp_path / "d2", ["pkg/app.py"], llm=llm, executor=None, arms=("armB",), k=1, workers=1,
                   claims_path=None, union_from=(a, b))
    assert state["discovery"] == before  # ZERO discovery calls
    out = tmp_path / "d2" / "claims.json"
    assert _keys(out) == _keys(a) | _keys(b) and meta["n_claims"] == len(_keys(a) | _keys(b)) == 3
    ids = [c["claim_id"] for c in json.loads(out.read_text())["claims"]]
    assert ids == ["d0000", "d0001", "g0001"]  # ids kept as stored (g0000 duplicates d0000's key)
    summary = json.loads((tmp_path / "d2" / "summary.json").read_text())
    assert summary["discovery"]["mode"] == "union" and summary["tokens"]["discovery"] == 0
    assert [x["sha256"] for x in summary["discovery"]["union_from"]] == [
        hashlib.sha256(a.read_bytes()).hexdigest(), hashlib.sha256(b.read_bytes()).hexdigest()]
    assert summary["discovery"]["union"] == {"n_claims": 3, "n_batch": 2, "n_graph_scope_new": 1,
                                             "n_graph_scope_duplicate": 1}
    assert json.loads((tmp_path / "d2" / "discovery_origin.json").read_text())["d0000"] == ["d0000", "g0000"]
    assert len((tmp_path / "d2" / "votes_armB.jsonl").read_text().splitlines()) == 3  # verified as usual
    with pytest.raises(ValueError):
        run.run(repo, tmp_path / "x", ["pkg/app.py"], llm=llm, executor=None, arms=("armB",), k=1, workers=1,
                claims_path=a, union_from=(a, b))

    class _NoJoern:  # --union-from needs no Joern (no scope query, no discovery)
        joern_version = None

        def __init__(self, *a, **kw):
            pass

    captured = {}
    monkeypatch.setattr("opencheck.graph.cpg.runner.JoernExecutor", _NoJoern)
    monkeypatch.setattr(run, "run", lambda *a_, **kw: captured.update(kw) or {})
    assert run.main(["--repo", str(repo), "--out", str(tmp_path / "m"), "--arms", "armB",
                     "--union-from", f"{a},{b}"]) == 0
    assert captured["union_from"] == (a, b)
    for bad in (["--union-from", str(a)], ["--union-from", f"{a},{b}", "--claims", str(a)]):
        with pytest.raises(SystemExit):
            run.main(["--repo", str(repo), "--out", str(tmp_path / "m"), "--arms", "armB", *bad])


# --- discovery-supplement gate report ---------------------------------------------------------------------------
from fractions import Fraction


def _m(recall, f1):
    return {"recall": None if recall is None else Fraction(recall), "f1": None if f1 is None else Fraction(f1)}


@pytest.mark.parametrize("d1,d2,verdict,passing", [
    (_m("3/4", "1/2"), _m("7/10", "1/2"), "SUPPLEMENT_PASS", ["D1"]),       # exactly +0.05 and equal F1 pass
    (_m("749/1000", "1/2"), _m("7/10", "1/2"), "SUPPLEMENT_FAIL", []),      # +0.049
    (_m("9/10", "2/5"), _m("37/50", "3/5"), "SUPPLEMENT_FAIL", []),         # D1 recall, D2 F1: no mixing
    (_m("7/10", "1/2"), _m("4/5", "11/20"), "SUPPLEMENT_PASS", ["D2"]),
    (_m("4/5", "3/5"), _m("4/5", "3/5"), "SUPPLEMENT_PASS", ["D1", "D2"]),
    (_m(None, None), _m("4/5", None), "SUPPLEMENT_FAIL", []),               # undefined metrics never pass
])
def test_gate_verdict_requires_one_mode_satisfying_both_conditions(d1, d2, verdict, passing):
    g = bench_dev.gate_verdict({"D0": _m("3/5", "2/5"), "D0p": _m("7/10", "1/2"), "D1": d1, "D2": d2})
    assert g["verdict"] == verdict and g["passing_modes"] == passing
    assert g["batching_effect_d_recall"] == 0.1
    for mode in ("D1", "D2"):
        assert g["per_mode"][mode]["pass"] == (mode in passing)


def test_gate_verdict_refuses_missing_arms():
    with pytest.raises(ValueError):
        bench_dev.gate_verdict({"D0p": _m("1/2", "1/2"), "D1": _m("1", "1")})


def test_gate_report_metrics_split_discovery_recall_and_cli(tmp_path, capsys):
    bench = _bench(tmp_path / "b", 12)  # real: 1 xss, 3 sqli, 5 hash, 7 xss, 9 sqli, 11 hash
    files = sorted(f"testcode/BenchmarkTest{i:05d}.py" for i in range(12))
    cwe = {"sqli": "CWE-89", "xss": "CWE-79", "hash": "CWE-328"}

    def rows(ids, verdict="CONFIRMED"):
        return [{"claim": {"file": f"testcode/BenchmarkTest{i:05d}.py", "cwe": cwe[("sqli", "xss", "hash")[i % 3]]},
                 "verdict": verdict} for i in ids]

    arms = {"D0": rows([1]), "D0p": rows([1, 3]), "D1": rows([1, 3, 5]) + rows([7], "REJECTED"),
            "D2": rows([0, 1, 3, 5])}
    claims = {"D1": [r["claim"] for r in rows([1, 3, 5, 7])]}
    rep = bench_dev.gate_report(bench, files, arms, claims)
    d1 = rep["arms"]["D1"]
    assert {k: d1["all"][k] for k in ("TP", "FP", "FN", "TN")} == {"TP": 3, "FP": 0, "FN": 3, "TN": 6}
    assert (d1["all"]["precision"], d1["all"]["recall"], d1["all"]["f1"]) == (1.0, 0.5, 0.667)
    assert (d1["nonflow"]["TP"], d1["nonflow"]["FN"], d1["taint"]["TP"], d1["taint"]["FN"]) == (1, 1, 2, 2)
    assert d1["discovery_recall"] == {"all": {"hits": 4, "real": 6, "recall": 0.667},
                                      "taint": {"hits": 3, "real": 4, "recall": 0.75},
                                      "nonflow": {"hits": 1, "real": 2, "recall": 0.5}}
    assert "discovery_recall" not in rep["arms"]["D0"]
    assert rep["arms"]["D2"]["all"]["FP"] == 1 and rep["arms"]["D2"]["all"]["f1"] == 0.6
    assert set(rep["comparisons"]) == {"D1-D0p", "D2-D0p", "D0p-D0"}
    assert rep["comparisons"]["D1-D0p"]["units"] == 12 and rep["comparisons"]["D1-D0p"]["d_recall"] == 0.167
    assert rep["gate"]["verdict"] == "SUPPLEMENT_PASS" and rep["gate"]["passing_modes"] == ["D1", "D2"]
    assert rep["gate"]["batching_effect_d_recall"] == 0.167

    (tmp_path / "files.txt").write_text("\n".join(files) + "\n")
    args = ["gate", "--bench", str(bench), "--files", str(tmp_path / "files.txt")]
    for name, r in arms.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(r))
        args += ["--arm", f"{name}={tmp_path / f'{name}.json'}"]
    (tmp_path / "c1.json").write_text(json.dumps({"claims": claims["D1"]}))
    out = tmp_path / "gate.json"
    assert bench_dev.main([*args, "--claims", f"D1={tmp_path / 'c1.json'}", "--out", str(out)]) == 0
    assert json.loads(out.read_text()) == json.loads(json.dumps(rep))
    assert "SUPPLEMENT_PASS" in capsys.readouterr().out
    with pytest.raises(SystemExit):  # all four arms are required
        bench_dev.main(args[:-2])
