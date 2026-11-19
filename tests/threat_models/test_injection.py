"""§11-5 I4/I7 script-injection safety (recipe and target fields, cpg_path, literal property test)."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from opencheck.threat_models import (
    PolicyAuthorityV1,
    PolicyError,
    ThreatTargetPolicyV1,
    compile_cpgql,
    load_recipes,
    load_target_policy,
    resolve,
    validate_cpg_path,
)
from tests.threat_models.conftest import CPG, sink_recipe, target_policy, write_json

SCALA_PAYLOADS = [
    'req"); System.exit(1); ("',
    "req\nprintln(1)",
    "req; sys.exit",
    'a"b',
    "a;b",
    "tab\there",
    "nul\x00",
    "café",
    "x" * 129,
    "",
]
IDENTIFIER_PAYLOADS = ['exec"', "exec;x", "exec\nx", "ex ec", "1exec", "ex.ec", "ex|ec", "", "e" * 129]


def _recipe_error(tmp_path: Path, authority: PolicyAuthorityV1, **entry: object) -> str:
    write_json(tmp_path / "test-ssrf.json", sink_recipe(entry=entry))
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    return excinfo.value.code


@pytest.mark.parametrize("payload", SCALA_PAYLOADS)
def test_recipe_source_idiom_payloads_rejected_at_load(tmp_path: Path, authority, payload: str) -> None:
    assert _recipe_error(tmp_path, authority, source_idioms=[payload]) == "RECIPE_IDIOM_UNSAFE"


@pytest.mark.parametrize("payload", IDENTIFIER_PAYLOADS)
def test_recipe_sink_and_sanitizer_payloads_rejected_at_load(tmp_path: Path, authority, payload: str) -> None:
    assert _recipe_error(tmp_path, authority, sink_idioms=[payload]) == "RECIPE_IDIOM_UNSAFE"
    assert _recipe_error(tmp_path, authority, sanitizers=[payload]) == "RECIPE_IDIOM_UNSAFE"


@pytest.mark.parametrize("payload", SCALA_PAYLOADS)
def test_target_extra_sources_payloads_rejected(tmp_path: Path, catalog, payload: str) -> None:
    path = write_json(tmp_path / "t.json", target_policy(overrides={"javascript": {"extra_sources": [payload]}}))
    with pytest.raises(PolicyError) as excinfo:
        load_target_policy(path, catalog)
    assert excinfo.value.code == "POLICY_IDIOM_UNSAFE"


@pytest.mark.parametrize("payload", IDENTIFIER_PAYLOADS)
def test_target_extra_sink_idiom_payloads_rejected(tmp_path: Path, catalog, payload: str) -> None:
    path = write_json(tmp_path / "t.json", target_policy(
        overrides={"javascript": {"extra_sink_idioms": {"sql-injection": [payload]}}}))
    with pytest.raises(PolicyError) as excinfo:
        load_target_policy(path, catalog)
    assert excinfo.value.code == "POLICY_IDIOM_UNSAFE"


def test_semicolon_must_be_written_as_hex_escape(tmp_path: Path, authority) -> None:
    write_json(tmp_path / "test-ssrf.json", sink_recipe(entry={"source_idioms": ["a\\x3bb"]}))
    catalog = load_recipes(tmp_path, authority)
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(classes=("test-ssrf",))))
    script = compile_cpgql(resolve(catalog, target, "javascript"), CPG).cpgql
    literals = [lit for line in script.split("\n") for lit in scala_literals(line)[1]]
    assert ".*(a\\x3bb).*" in literals
    assert not any(";" in lit for lit in literals)


@pytest.mark.parametrize("idiom", ["req\\.body\\", "\\\\", "a\\\\\\", "\\u0022", "\\x22"])
def test_backslash_round_trip(tmp_path: Path, authority, idiom: str) -> None:
    write_json(tmp_path / "test-ssrf.json", sink_recipe(entry={"source_idioms": [idiom]}))
    catalog = load_recipes(tmp_path, authority)
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(classes=("test-ssrf",))))
    for emit in ("parity", "flow"):
        script = compile_cpgql(resolve(catalog, target, "javascript"), CPG, emit=emit).cpgql  # type: ignore[arg-type]
        literals = [lit for line in script.split("\n") for lit in scala_literals(line)[1]]
        assert f".*({idiom}).*" in literals


@pytest.mark.parametrize(
    "path",
    [
        '/t"); os.exit; ("',
        "/var/tmp/a\nb.bin",
        "/var/tmp/a;b.bin",
        "/var/tmp/$HOME.bin",
        "/var/tmp/a b.bin",
        "/var/tmp/../etc/cpg.bin",
        "relative/cpg.bin",
        "/var/tmp/a\x00.bin",
        "/var/tmp/café.bin",
        "/var//tmp/cpg.bin",
        "/var/tmp/a\\b.bin",
        "/" + "a" * 512,
        "/",
        "",
    ],
)
def test_cpg_path_attacks_rejected(catalog, path: str) -> None:
    target = load_target_policy(Path(__file__).resolve().parents[2] / "src/opencheck/threat_models/data/policies/dvna-baseline.json", catalog)
    resolved = resolve(catalog, target, "javascript")
    with pytest.raises(PolicyError) as excinfo:
        compile_cpgql(resolved, path)
    assert excinfo.value.code == "POLICY_CPG_PATH_UNSAFE"


def test_safe_cpg_paths_accepted() -> None:
    for path in ("/var/tmp/opencheck/dvna/cpg.bin", "/a", "/x/y_z-1.2+3/cpg.bin", "/a/./b"):
        assert validate_cpg_path(path) == path


# ---------------------------------------------------------------------------
# Property test: no accepted input can break out of the intended string literals.
# ---------------------------------------------------------------------------
_ESCAPES = {"\\": "\\", '"': '"', "n": "\n", "r": "\r", "t": "\t"}


def scala_literals(line: str) -> tuple[str, list[str]]:
    """Tokenize a Scala line: return (code skeleton with literals as ``""``, decoded literals)."""
    skeleton: list[str] = []
    literals: list[str] = []
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch != '"':
            skeleton.append(ch)
            i += 1
            continue
        i += 1
        buf: list[str] = []
        while True:
            assert i < n, "unterminated literal"
            ch = line[i]
            if ch == "\\":
                nxt = line[i + 1]
                assert nxt in _ESCAPES, f"invalid escape \\{nxt}"
                buf.append(_ESCAPES[nxt])
                i += 2
                continue
            if ch == '"':
                i += 1
                break
            buf.append(ch)
            i += 1
        skeleton.append('""')
        literals.append("".join(buf))
    return "".join(skeleton), literals


_REGEX_ALPHABET = [chr(c) for c in range(0x20, 0x7F) if chr(c) not in '";'] + ["\\"] * 8


def _random_regex_idiom(rng: random.Random) -> str:
    return "".join(rng.choice(_REGEX_ALPHABET) for _ in range(rng.randint(1, 24)))


def _skeleton(script: str) -> list[str]:
    return [scala_literals(line)[0] for line in script.split("\n")]


def test_property_no_literal_breakout(tmp_path: Path, authority) -> None:
    rng = random.Random(20261113)
    benign_dir = tmp_path / "benign"
    benign_dir.mkdir()
    write_json(benign_dir / "test-ssrf.json", sink_recipe(entry={"source_idioms": ["a", "a"]}))
    benign_catalog = load_recipes(benign_dir, authority)
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(
        classes=("test-ssrf",), overrides={"javascript": {"extra_sources": ["a"]}})))
    expected = {emit: _skeleton(compile_cpgql(resolve(benign_catalog, target, "javascript"), CPG, emit=emit).cpgql)
                for emit in ("parity", "flow")}
    for trial in range(300):
        sources = [_random_regex_idiom(rng), _random_regex_idiom(rng)]
        extra = [_random_regex_idiom(rng)]
        trial_dir = tmp_path / f"t{trial}"
        trial_dir.mkdir()
        write_json(trial_dir / "test-ssrf.json", sink_recipe(entry={"source_idioms": sources}))
        catalog = load_recipes(trial_dir, authority)
        fuzzed = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(
            classes=("test-ssrf",), overrides={"javascript": {"extra_sources": extra}})))
        for emit in ("parity", "flow"):
            script = compile_cpgql(resolve(catalog, fuzzed, "javascript"), CPG, emit=emit).cpgql  # type: ignore[arg-type]
            assert _skeleton(script) == expected[emit]
            literals = [lit for line in script.split("\n") for lit in scala_literals(line)[1]]
            assert ".*(" + "|".join(sources + extra) + ").*" in literals
