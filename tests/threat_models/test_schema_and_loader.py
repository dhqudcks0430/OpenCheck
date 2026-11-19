"""§11-1 schema/loader, §11-2 no duplicate class text, §11-6 I3 forbidden overrides."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from opencheck.core.cwe_view1003_classes import (
    SOURCE_REVIEW_V7_CLASS_IDS,
)
from opencheck.threat_models import (
    POLICIES_DIR,
    RECIPES_DIR,
    PolicyAuthorityV1,
    PolicyError,
    RecipeCatalog,
    ThreatRecipeV1,
    ThreatTargetPolicyV1,
    compile_cpgql,
    load_recipes,
    load_target_policy,
    resolve,
)
from tests.threat_models.conftest import (
    CPG,
    REPO_ROOT,
    composition_root_authority,
    read_json,
    sink_recipe,
    target_policy,
    write_json,
)

WAVE1_CLASSES = {
    "command-injection": "CWE-78",
    "sql-injection": "CWE-89",
    "code-injection": "CWE-94",
    "insecure-deserialization": "CWE-502",
    "open-redirect": "CWE-601",
    "dynamic-dispatch": None,
}


def _code(excinfo: pytest.ExceptionInfo[PolicyError]) -> str:
    return excinfo.value.code


def test_shipped_recipes_and_targets_load(catalog: RecipeCatalog) -> None:
    assert {name: catalog[name].cwe for name in catalog} == WAVE1_CLASSES
    for name in ("dvna-baseline", "dvna-extended"):
        target = load_target_policy(POLICIES_DIR / f"{name}.json", catalog)
        assert target.name == name


def test_composition_root_authority_equals_v7_constant(authority: PolicyAuthorityV1) -> None:
    assert authority.known_cwes == frozenset(SOURCE_REVIEW_V7_CLASS_IDS)
    assert authority.safe_demo_capable == frozenset()


def test_authority_is_required_and_typed() -> None:
    with pytest.raises(TypeError):
        load_recipes(RECIPES_DIR)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        load_recipes(RECIPES_DIR, None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PolicyAuthorityV1(set(), frozenset(), frozenset())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        RecipeCatalog({}, composition_root_authority())


def test_empty_authority_fails_closed() -> None:
    no_cwes = PolicyAuthorityV1(frozenset(), frozenset({"javascript", "python"}), frozenset())
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(RECIPES_DIR, no_cwes)
    assert _code(excinfo) == "RECIPE_CWE_UNKNOWN"
    no_languages = PolicyAuthorityV1(frozenset(SOURCE_REVIEW_V7_CLASS_IDS), frozenset(), frozenset())
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(RECIPES_DIR, no_languages)
    assert _code(excinfo) == "POLICY_LANGUAGE_UNSUPPORTED"


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda r: r.update(description="prose"), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update({"class": "Bad_Slug"}), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(cwe="CWE-99999"), "RECIPE_CWE_UNKNOWN"),
        (lambda r: r.update(cwe="cwe-89"), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(cwe=None), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(confirmed_meaning="proven"), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(oracle_mode="guess"), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(languages={}), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(languages={"cobol": r["languages"]["javascript"]}), "POLICY_LANGUAGE_UNSUPPORTED"),
        (lambda r: r["languages"]["javascript"].update(sink_idioms=[]), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r["languages"]["javascript"].update(static_discovery=False), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r["languages"]["javascript"].update(bonus=1), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r["languages"]["javascript"].update(sink_idioms=[f"s{i}" for i in range(33)]),
         "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(poc_template_ref="/etc/passwd"), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(poc_template_ref="recipes/poc/../x"), "RECIPE_SCHEMA_INVALID"),
        (lambda r: r.update(schema_version="opencheck.threat-recipe.v2"), "RECIPE_SCHEMA_INVALID"),
    ],
)
def test_invalid_recipes_raise_typed_errors(tmp_path: Path, authority: PolicyAuthorityV1, mutate, code) -> None:
    recipe = sink_recipe()
    mutate(recipe)
    write_json(tmp_path / "test-ssrf.json", recipe)
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    assert _code(excinfo) == code


def test_dispatch_shape_is_enforced(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    base = read_json(RECIPES_DIR / "dynamic-dispatch.json")
    for mutate in (
        lambda r: r.update(cwe="CWE-94"),
        lambda r: r.update(confirmed_meaning="tainted_reaches_sink"),
        lambda r: r["languages"]["javascript"].update(expected_sink="vm"),
        lambda r: r["languages"]["javascript"].update(source_idioms=["req\\.body"]),
    ):
        recipe = json.loads(json.dumps(base))
        mutate(recipe)
        write_json(tmp_path / "dynamic-dispatch.json", recipe)
        with pytest.raises(PolicyError) as excinfo:
            load_recipes(tmp_path, authority)
        assert _code(excinfo) == "RECIPE_SCHEMA_INVALID"


def test_oversize_and_duplicate_and_bad_json(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    text = json.dumps(sink_recipe(), indent=1) + "\n" * 40
    (tmp_path / "a.json").write_text(text, "utf-8")
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    assert _code(excinfo) == "RECIPE_TOO_LARGE"
    (tmp_path / "a.json").write_text(json.dumps(sink_recipe()), "utf-8")
    (tmp_path / "b.json").write_text(json.dumps(sink_recipe()), "utf-8")
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    assert _code(excinfo) == "RECIPE_DUPLICATE_CLASS"
    (tmp_path / "b.json").write_text('{"kind": "sink", "kind": "dispatch"}', "utf-8")
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    assert _code(excinfo) == "RECIPE_SCHEMA_INVALID"


def test_too_many_recipes(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    for i in range(65):
        write_json(tmp_path / f"r{i:02d}.json", sink_recipe(name=f"class-{i:02d}"))
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    assert _code(excinfo) == "RECIPE_TOO_LARGE"


def test_notes_and_subdirectories_are_ignored(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    write_json(tmp_path / "test-ssrf.json", sink_recipe())
    (tmp_path / "test-ssrf.notes.md").write_text("# non-normative\n" * 100, "utf-8")
    (tmp_path / "poc").mkdir()
    (tmp_path / "poc" / "x.json").write_text("not json", "utf-8")
    before = load_recipes(tmp_path, authority)
    (tmp_path / "test-ssrf.notes.md").write_text("changed\n", "utf-8")
    assert list(load_recipes(tmp_path, authority)) == list(before) == ["test-ssrf"]


def test_oracle_only_entry_is_served_but_never_compiled(catalog: RecipeCatalog) -> None:
    entry = catalog["sql-injection"].languages["python"]
    assert entry.static_discovery is False and entry.sink_idioms == ()
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(classes=("sql-injection",))))
    with pytest.raises(PolicyError) as excinfo:
        resolve(catalog, target, "python")
    assert _code(excinfo) == "POLICY_EMPTY_FOR_LANGUAGE"
    mixed = load_target_policy(POLICIES_DIR / "dvna-extended.json", catalog)
    resolved = resolve(catalog, mixed, "javascript")
    assert "sql-injection" in [c.vuln_class for c in resolved.classes]
    view = catalog.recipe_view("sql-injection", "python")
    assert view is not None and view.expected_sink == "sqlite3.Cursor"


def test_oracle_only_entry_lands_in_oracle_only_classes(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    write_json(tmp_path / "test-ssrf.json", sink_recipe(entry={"source_idioms": [], "sink_idioms": [],
                                                               "static_discovery": False}))
    write_json(tmp_path / "test-xss.json", sink_recipe(name="test-xss", cwe="CWE-79"))
    catalog = load_recipes(tmp_path, authority)
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(
        target_policy(classes=("test-ssrf", "test-xss"))))
    resolved = resolve(catalog, target, "javascript")
    assert resolved.oracle_only_classes == ("test-ssrf",)
    assert resolved.skipped_classes == ()
    assert [c.vuln_class for c in resolved.classes] == ["test-xss"]
    assert "test-ssrf" not in compile_cpgql(resolved, CPG).cpgql
    assert catalog.recipe_view("test-ssrf", "javascript") is not None


def test_class_without_language_entry_is_skipped(catalog: RecipeCatalog) -> None:
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(
        target_policy(classes=("command-injection", "sql-injection"))))
    with pytest.raises(PolicyError) as excinfo:
        resolve(catalog, target, "python")
    assert _code(excinfo) == "POLICY_EMPTY_FOR_LANGUAGE"
    with pytest.raises(PolicyError) as excinfo:
        resolve(catalog, target, "cobol")
    assert _code(excinfo) == "POLICY_LANGUAGE_UNSUPPORTED"


def test_no_sources_at_resolve(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    write_json(tmp_path / "test-ssrf.json", sink_recipe(entry={"source_idioms": []}))
    catalog = load_recipes(tmp_path, authority)
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(classes=("test-ssrf",))))
    with pytest.raises(PolicyError) as excinfo:
        resolve(catalog, target, "javascript")
    assert _code(excinfo) == "RECIPE_NO_SOURCES"
    widened = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(
        classes=("test-ssrf",), overrides={"javascript": {"extra_sources": ["req\\.headers"]}})))
    assert resolve(catalog, widened, "javascript").classes[0].source_regexes == ("req\\.headers",)


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (target_policy(description="prose"), "POLICY_SCHEMA_INVALID"),
        (target_policy(name="Bad Name"), "POLICY_SCHEMA_INVALID"),
        (target_policy(classes=()), "POLICY_SCHEMA_INVALID"),
        (target_policy(classes=("sql-injection", "sql-injection")), "POLICY_SCHEMA_INVALID"),
        (target_policy(classes=("no-such-class",)), "POLICY_UNKNOWN_CLASS"),
        (target_policy(overrides={"cobol": {}}), "POLICY_LANGUAGE_UNSUPPORTED"),
        (target_policy(overrides={"javascript": {"extra_sink_idioms": {"code-injection": ["x"]}}}),
         "POLICY_UNKNOWN_CLASS"),
        (target_policy(overrides={"python": {"extra_sink_idioms": {"sql-injection": ["execute"]}}}),
         "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(confirmed_meaning="working_exploit"), "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(overrides={"javascript": {"confirmed_meaning": "working_exploit"}}),
         "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(overrides={"javascript": {"oracle_mode": "timing"}}), "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(overrides={"javascript": {"expected_sink": "x"}}), "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(poc_template_ref="recipes/poc/x"), "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(cwe="CWE-89"), "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(overrides={"javascript": {"sink_idioms": []}}), "POLICY_OVERRIDE_FORBIDDEN"),
        (target_policy(overrides={"javascript": {"remove_sink_idioms": {"sql-injection": ["query"]}}}),
         "POLICY_OVERRIDE_FORBIDDEN"),
    ],
)
def test_invalid_targets_raise_typed_errors(tmp_path: Path, catalog: RecipeCatalog, payload, code) -> None:
    path = write_json(tmp_path / "t.json", payload)
    with pytest.raises(PolicyError) as excinfo:
        load_target_policy(path, catalog)
    assert _code(excinfo) == code


def test_resolve_revalidates_directly_built_targets(catalog: RecipeCatalog) -> None:
    target = ThreatTargetPolicyV1.model_validate_json(json.dumps(target_policy(classes=("no-such-class",))))
    with pytest.raises(PolicyError) as excinfo:
        resolve(catalog, target, "javascript")
    assert _code(excinfo) == "POLICY_UNKNOWN_CLASS"
    with pytest.raises(TypeError):
        resolve(dict(catalog), target, "javascript")


def test_error_messages_are_bounded_and_carry_no_contents(tmp_path: Path, authority: PolicyAuthorityV1) -> None:
    secret = "SECRET-" + "x" * 500
    write_json(tmp_path / "test-ssrf.json", sink_recipe(entry={"source_idioms": [secret + '"']}))
    with pytest.raises(PolicyError) as excinfo:
        load_recipes(tmp_path, authority)
    assert "SECRET" not in str(excinfo.value) and len(str(excinfo.value)) <= 200


def test_registered_json_schemas_match_models() -> None:
    for name, model in (("threat-recipe", ThreatRecipeV1), ("threat-target-policy", ThreatTargetPolicyV1)):
        checked_in = json.loads((REPO_ROOT / "schemas" / "v2" / f"{name}.schema.json").read_text("utf-8"))
        assert checked_in == model.model_json_schema()
        assert checked_in["additionalProperties"] is False


# §11-2 — class facts live once; targets carry scope only.
def test_no_duplicate_class_text_in_data_tree(catalog: RecipeCatalog) -> None:
    data_files = sorted(RECIPES_DIR.glob("*.json")) + sorted(POLICIES_DIR.glob("*.json"))
    texts = {path: path.read_text("utf-8") for path in data_files}
    for name, recipe in catalog.items():
        if recipe.cwe is not None:
            hits = [p for p, text in texts.items() if f'"{recipe.cwe}"' in text]
            assert hits == [RECIPES_DIR / f"{name}.json"], name
        sinks = json.dumps(list(recipe.languages["javascript"].sink_idioms))
        hits = [p for p, text in texts.items() if f'"sink_idioms": {sinks}' in text]
        assert hits == [RECIPES_DIR / f"{name}.json"], name
    for path in sorted(POLICIES_DIR.glob("*.json")):
        text = texts[path]
        assert not re.search(r'"(cwe|sink_idioms|source_idioms|confirmed_meaning|oracle_mode|expected_sink)"', text)
        load_target_policy(path, catalog)
