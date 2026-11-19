"""§11-3 parity + flow goldens and adversarial field injection, §11-4 policy swap, §11-9 determinism."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from opencheck.threat_models import (
    POLICIES_DIR,
    RECIPES_DIR,
    CompiledQueryV1,
    RecipeCatalog,
    ThreatTargetPolicyV1,
    compile_cpgql,
    load_recipes,
    load_target_policy,
    parse_flow_output,
    resolve,
)
from tests.threat_models.conftest import (
    CPG,
    FIXTURES,
    POC_DIR,
    composition_root_authority,
    target_policy,
)

TARGETS = ("dvna-baseline", "dvna-extended")


def _compiled(catalog: RecipeCatalog, name: str, emit: str) -> CompiledQueryV1:
    target = load_target_policy(POLICIES_DIR / f"{name}.json", catalog)
    return compile_cpgql(resolve(catalog, target, "javascript"), CPG, emit=emit)  # type: ignore[arg-type]


@pytest.mark.parametrize("name", TARGETS)
def test_parity_emit_is_byte_equal_to_poc_golden(catalog: RecipeCatalog, name: str) -> None:
    golden = (FIXTURES / "parity" / f"{name}.javascript.sc").read_bytes()
    compiled = _compiled(catalog, name, "parity")
    assert compiled.cpgql.encode("utf-8") == golden
    assert compiled.emit_version == "opencheck.cpgql-emit.parity.v1"


@pytest.mark.skipif(not (POC_DIR / "policy_engine.py").is_file(), reason="PoC raw evidence absent")
@pytest.mark.parametrize(("name", "poc"), [("dvna-baseline", "baseline"), ("dvna-extended", "extended")])
def test_parity_golden_was_captured_from_the_poc(name: str, poc: str) -> None:
    """Re-derive the frozen golden from the immutable PoC (read-only import; compile only, no run)."""
    spec = importlib.util.spec_from_file_location("_poc_policy_engine", POC_DIR / "policy_engine.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    policy = json.loads((POC_DIR / f"threat-policy-{poc}.json").read_text("utf-8"))
    assert module.compile_cpgql(policy, "javascript", CPG) == (
        FIXTURES / "parity" / f"{name}.javascript.sc").read_text("utf-8")


def test_flow_emit_matches_its_own_golden(catalog: RecipeCatalog) -> None:
    compiled = _compiled(catalog, "dvna-extended", "flow")
    assert compiled.cpgql == (FIXTURES / "flow" / "dvna-extended.javascript.sc").read_text("utf-8")
    assert compiled.emit_version == "opencheck.cpgql-emit.flow.v2"
    assert compiled.classes == ("command-injection", "sql-injection", "code-injection",
                                "insecure-deserialization", "open-redirect", "dynamic-dispatch")
    assert compile_cpgql(resolve(catalog, load_target_policy(POLICIES_DIR / "dvna-extended.json", catalog),
                                 "javascript"), CPG).emit == "flow"  # flow is the default


def test_both_modes_search_the_same_sinks_and_sources(catalog: RecipeCatalog) -> None:
    for name in TARGETS:
        parity, flow = _compiled(catalog, name, "parity"), _compiled(catalog, name, "flow")
        assert re.findall(r'cpg\.call\.name\("([^"]+)"\)', parity.cpgql) == \
            re.findall(r'cpg\.call\.name\("([^"]+)"\)', flow.cpgql)
        assert re.findall(r'cpg\.call\.code\("([^"]+)"\)', parity.cpgql) == \
            re.findall(r'cpg\.call\.code\("([^"]+)"\)', flow.cpgql)


def test_flow_emitter_neutralizes_every_repository_field(catalog: RecipeCatalog) -> None:
    script = _compiled(catalog, "dvna-extended", "flow").cpgql
    hop_lines = [line for line in script.split("\n") if "FLOWHOP|" in line]
    assert len(hop_lines) == 6
    for line in hop_lines:
        assert "ocClean(e.location.filename)" in line and "ocClean(e.code).take(80)" in line
        stripped = line.replace("ocClean(e.location.filename)", "").replace("ocClean(e.code)", "")
        assert "e.location.filename" not in stripped and "e.code" not in stripped
    assert 'replace("\\n", " ").replace("\\r", " ").replace("|", " ")' in script


def test_canned_joern_stdout_parses_to_ordered_hops(catalog: RecipeCatalog) -> None:
    compiled = _compiled(catalog, "dvna-extended", "flow")
    stdout = (FIXTURES / "flow" / "dvna-extended.joern-stdout.txt").read_text("utf-8")
    result = parse_flow_output(stdout, compiled)
    assert result.malformed == ()
    assert result.source_counts == {0: 268}
    assert [f.vuln_class for f in result.flows] == [
        "command-injection", "sql-injection", "code-injection", "insecure-deserialization", "open-redirect"]
    cmdi = result.flows[0]
    assert [h.line for h in cmdi.hops] == [38, 39, 39]
    assert cmdi.hops[0].code == "req.body.address"  # hop 0 = source
    assert cmdi.hops[-1].code.startswith("exec(")  # last = sink
    assert result.flows[2].hops[-1].line is None  # -1 ⇒ absent
    # (class, source hop, sink hop) dedup collapsed the duplicate sql-injection flow 1.
    assert sum(f.vuln_class == "sql-injection" for f in result.flows) == 1


def _oc_clean(value: str) -> str:
    """Python twin of the emitted Scala ``ocClean`` (§6.1.1 neutralization)."""
    return value.replace("\n", " ").replace("\r", " ").replace("|", " ")


def _hop(name: str, fi: int, hi: int, file: str, line: int, code: str, clean: bool) -> str:
    f, c = (_oc_clean(file), _oc_clean(code)[:80]) if clean else (file, code)
    return f"FLOWHOP|{name}|{fi}|{hi}|{f}|{line}|{c}"


ADVERSARIAL_PATH = "core/evil\n|x|9|9|forged.js|1|\r.js"
FORGING_PATH = "x.js\nFLOWHOP|sql-injection|7|0|/fake.js|1|forged"


@pytest.mark.parametrize("path", [ADVERSARIAL_PATH, FORGING_PATH, "a|b.js", "a\rb.js"])
def test_adversarial_filename_is_neutralized_by_the_emitter(catalog: RecipeCatalog, path: str) -> None:
    compiled = _compiled(catalog, "dvna-extended", "flow")
    stdout = "\n".join([
        "SRCN|0|3",
        _hop("command-injection", 0, 0, path, 38, "req.body.address|x\ny", clean=True),
        _hop("command-injection", 0, 1, "core/appHandler.js", 39, "exec(x)", clean=True),
    ])
    result = parse_flow_output(stdout, compiled)
    assert result.malformed == ()
    assert len(result.flows) == 1 and result.flows[0].vuln_class == "command-injection"
    source = result.flows[0].hops[0]
    assert source.file == _oc_clean(path) and "|" not in source.file and "\n" not in source.file
    assert source.code == "req.body.address x y"


@pytest.mark.parametrize("path", [ADVERSARIAL_PATH, FORGING_PATH, "a|b.js"])
def test_parser_rejects_wrong_arity_records(catalog: RecipeCatalog, path: str) -> None:
    """Un-neutralized hostile output: the attributable flow is dropped, never parsed into a flow."""
    compiled = _compiled(catalog, "dvna-extended", "flow")
    stdout = "\n".join([
        "SRCN|0|3",
        _hop("command-injection", 0, 0, path, 38, "req.body.address", clean=False),
        _hop("command-injection", 0, 1, "core/appHandler.js", 39, "exec(x)", clean=False),
        _hop("sql-injection", 0, 0, "core/appHandler.js", 9, "req.body.login", clean=False),
        _hop("sql-injection", 0, 1, "core/appHandler.js", 11, "query", clean=False),
    ])
    result = parse_flow_output(stdout, compiled)
    assert result.malformed and {m.code for m in result.malformed} == {"FLOW_RECORD_MALFORMED"}
    assert all(f.vuln_class != "command-injection" for f in result.flows)
    assert all("forged" not in h.code and "fake" not in h.file for f in result.flows for h in f.hops)
    assert all(not hasattr(m, "file") and not hasattr(m, "content") for m in result.malformed)


@pytest.mark.parametrize(
    "record",
    [
        "SRCN|0",
        "SRCN|0|1|2",
        "SRCN|x|1",
        "SRCN|5|1",
        "FLOWHOP|command-injection|0|0|a.js|1",
        "FLOWHOP|command-injection|0|0|a.js|1|c|extra",
        "FLOWHOP|no-such-class|0|0|a.js|1|c",
        "FLOWHOP|command-injection|-1|0|a.js|1|c",
        "FLOWHOP|command-injection|0|01|a.js|1|c",
        "FLOWHOP|command-injection|0|0|a.js|-5|c",
        "FLOWHOP|command-injection|0|0|a.js|x|c",
    ],
)
def test_malformed_records_never_become_flows(catalog: RecipeCatalog, record: str) -> None:
    compiled = _compiled(catalog, "dvna-extended", "flow")
    result = parse_flow_output(record, compiled)
    assert result.flows == ()
    assert [m.code for m in result.malformed] == ["FLOW_RECORD_MALFORMED"]


def test_duplicate_and_gapped_hops_drop_the_flow(catalog: RecipeCatalog) -> None:
    compiled = _compiled(catalog, "dvna-extended", "flow")
    dup = ("FLOWHOP|open-redirect|0|0|a.js|1|s\nFLOWHOP|open-redirect|0|0|b.js|1|s\n"
           "FLOWHOP|open-redirect|0|1|a.js|2|k")
    gap = "FLOWHOP|open-redirect|0|0|a.js|1|s\nFLOWHOP|open-redirect|0|2|a.js|2|k"
    for stdout in (dup, gap):
        result = parse_flow_output(stdout, compiled)
        assert result.flows == () and result.malformed


def test_parity_output_cannot_be_parsed_into_flows(catalog: RecipeCatalog) -> None:
    with pytest.raises(ValueError):
        parse_flow_output("FINDING|CWE-78|command-injection|a.js:1|x", _compiled(catalog, "dvna-baseline", "parity"))


# §11-4 — engine unchanged, policy swapped.
def test_dvna_policy_swap_moves_resolved_classes_3_to_5(catalog: RecipeCatalog) -> None:
    baseline = load_target_policy(POLICIES_DIR / "dvna-baseline.json", catalog)
    extended = load_target_policy(POLICIES_DIR / "dvna-extended.json", catalog)
    rb, re_ = resolve(catalog, baseline, "javascript"), resolve(catalog, extended, "javascript")
    sinks = lambda r: [c.vuln_class for c in r.classes if c.kind == "sink"]
    assert len(sinks(rb)) == 3 and len(sinks(re_)) == 5
    assert [c.vuln_class for c in rb.classes if c.kind == "dispatch"] == ["dynamic-dispatch"]
    assert [c.vuln_class for c in re_.classes if c.kind == "dispatch"] == ["dynamic-dispatch"]
    assert set(sinks(re_)) - set(sinks(rb)) == {"insecure-deserialization", "open-redirect"}
    assert rb.recipe_digest != re_.recipe_digest  # two more recipes enabled
    b, e = baseline.model_dump(mode="json"), extended.model_dump(mode="json")
    assert set(e["enabled_classes"]) - set(b["enabled_classes"]) == {"insecure-deserialization", "open-redirect"}
    assert e["overrides"]["javascript"]["extra_sources"] == ["req\\.files"]
    assert b["overrides"]["javascript"]["extra_sources"] == []
    b.pop("name"), e.pop("name")
    for d in (b, e):
        d.pop("enabled_classes")
        d["overrides"]["javascript"].pop("extra_sources")
    assert b == e  # nothing else differs


@pytest.mark.skip(reason="opt-in live integration: needs ~/joern and the DVNA CPG (design ⑤ adapter); not run in WI-03")
def test_live_joern_reproduces_findings_3_to_5() -> None:  # pragma: no cover
    raise AssertionError("recorded against results/threat-model-policy-poc-20261109-r1/result-*.json")


def test_multiple_source_sets_use_indexed_names(catalog: RecipeCatalog) -> None:
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(classes=("sql-injection",))))
    resolved = resolve(catalog, target, "javascript")
    widened = resolved.model_copy(update={"classes": (
        resolved.classes[0],
        resolved.classes[0].model_copy(update={"vuln_class": "open-redirect",
                                               "source_regexes": ("req\\.query",)}),
    )})
    parity = compile_cpgql(widened, CPG, emit="parity").cpgql
    assert "val src0 = " in parity and "val src1 = " in parity
    assert 'println("SRCN|0|"+src0.size)' in parity and 'println("SRCN|1|"+src1.size)' in parity
    assert "reachableByFlows(src1.iterator)" in parity
    assert compile_cpgql(widened, CPG, emit="flow").source_set_count == 2


# §11-9 — determinism.
def test_compile_is_deterministic_and_key_order_independent(tmp_path: Path, catalog: RecipeCatalog) -> None:
    first, second = _compiled(catalog, "dvna-extended", "flow"), _compiled(catalog, "dvna-extended", "flow")
    assert first == second
    permuted = tmp_path / "recipes"
    permuted.mkdir()
    for path in RECIPES_DIR.glob("*.json"):
        payload = json.loads(path.read_text("utf-8"))
        reordered = {key: payload[key] for key in reversed(list(payload))}
        for lang, entry in reordered["languages"].items():
            reordered["languages"][lang] = {key: entry[key] for key in reversed(list(entry))}
        (permuted / path.name).write_text(json.dumps(reordered), "utf-8")
    other = load_recipes(permuted, composition_root_authority())
    assert _compiled(other, "dvna-extended", "flow") == first
    assert _compiled(other, "dvna-baseline", "parity") == _compiled(catalog, "dvna-baseline", "parity")
