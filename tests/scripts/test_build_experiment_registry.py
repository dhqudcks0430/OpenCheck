"""The experiment registry is generated from its units, stays current, and rejects malformed units."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/build_experiment_registry.py"
UNITS = ROOT / "docs/development/experiments/units"
_SPEC = importlib.util.spec_from_file_location("build_experiment_registry_under_test", SCRIPT)
builder = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = builder
_SPEC.loader.exec_module(builder)

LEGACY = "# E2E experiment comparison\n\n## Legacy table\n\n| Status | Run ID |\n| --- | --- |\n| TERMINAL | old-r1 |\n"
FIELDS = {
    "id": "EXP-0001", "title": "synthetic unit", "status": "TERMINAL", "date": "2026-11-12",
    "target": "vulnpy", "run_ids": "[vulnpy-synthetic-r1]", "impl_revision": "0123abcd",
    "baseline": "null", "changed_vars": "[example_variable]", "unchanged": "[target commit]",
    "model_roles": "{analysis: gpt-5.6-luna@medium}", "raw_path": "results/vulnpy/synthetic-r1/",
    "spec": "null", "generalization": "exploratory", "verdict": "PASS", "supersedes": "null", "lessons": "[]",
}
BODY = "\n## 가설\n\nh\n\n## 결과\n\nr\n\n## 결론\n\nc\n"


def _run(root: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        (sys.executable, str(SCRIPT), "--root", str(root), *arguments),
        capture_output=True, text=True, timeout=60, check=False)


def unit_text(body: str = BODY, drop: tuple[str, ...] = (), extra: str = "", **overrides: str) -> str:
    fields = {**FIELDS, **overrides}
    lines = [f"{key}: {value}" for key, value in fields.items() if key not in drop]
    return "---\n" + "\n".join(lines) + (f"\n{extra}" if extra else "") + "\n---\n" + body


def write_unit(root: Path, name: str, text: str) -> None:
    (root / "docs/development/experiments/units" / name).write_text(text, encoding="utf-8")


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A private repository with the real schema, a legacy README and one valid unit."""
    (tmp_path / "schemas").mkdir()
    shutil.copy(ROOT / "schemas/experiment-registry.schema.json", tmp_path / "schemas")
    (tmp_path / "docs/development/experiments/units").mkdir(parents=True)
    (tmp_path / "docs/development/experiments/README.md").write_text(LEGACY, encoding="utf-8")
    shutil.copy(UNITS / "_TEMPLATE.md", tmp_path / "docs/development/experiments/units/_TEMPLATE.md")
    for raw in ("results/vulnpy/synthetic-r1", "results/vulnpy/synthetic-r2", "results/vulnpy/synthetic-r3"):
        (tmp_path / raw).mkdir(parents=True)
    write_unit(tmp_path, "EXP-0001-synthetic.md", unit_text())
    return tmp_path


def test_repository_output_is_current() -> None:
    completed = subprocess.run(
        (sys.executable, str(SCRIPT), "--check"), capture_output=True, text=True, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr


def test_repository_units_validate() -> None:
    completed = _run(ROOT, "validate")
    assert completed.returncode == 0, completed.stderr


BACKFILL_IDS = ("EXP-0001", "EXP-0002", "EXP-0003", "EXP-0004", "EXP-0005")


def _assert_backfill_and_index(root: Path) -> list[Path]:
    """The five backfilled units exist as terminal bounded records and the registry indexes every unit.

    There is deliberately no cap on the total number of units: every new experiment adds one.
    """
    units = sorted((root / "docs/development/experiments/units").glob("EXP-*.md"))
    by_id = {path.name[:8]: path for path in units}
    assert set(BACKFILL_IDS) <= set(by_id), f"missing backfilled units: {set(BACKFILL_IDS) - set(by_id)}"
    backfill = [builder.parse_unit(by_id[unit_id].read_text(encoding="utf-8"), unit_id)[0] for unit_id in BACKFILL_IDS]
    for unit_id, fields in zip(BACKFILL_IDS, backfill):
        assert fields["id"] == unit_id
        assert fields["status"] == "TERMINAL" and fields["verdict"] in builder.TERMINAL_VERDICTS
        assert len(by_id[unit_id].read_text(encoding="utf-8").splitlines()) <= builder.MAX_UNIT_LINES
    assert {fields["generalization"] for fields in backfill} == {"exploratory", "held-out"}
    registry = json.loads((root / "docs/development/experiments/registry.json").read_text(encoding="utf-8"))
    assert [entry["unit"] for entry in registry["units"]] == [
        f"docs/development/experiments/units/{path.name}" for path in units]
    return units


def test_backfilled_units_are_terminal_bounded_records() -> None:
    _assert_backfill_and_index(ROOT)


def test_a_new_unit_after_the_backfill_builds_checks_and_validates(tmp_path: Path) -> None:
    """Regression: registering one more ordinary experiment must not trip any repository-level test."""
    for relative in ("schemas/experiment-registry.schema.json", "docs/development/experiments/README.md"):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / relative, tmp_path / relative)
    shutil.copytree(UNITS, tmp_path / "docs/development/experiments/units")
    for path in sorted(UNITS.glob("EXP-*.md")):
        fields, _ = builder.parse_unit(path.read_text(encoding="utf-8"), path.name)
        raw = (tmp_path / fields["raw_path"].rstrip("/"))
        if (ROOT / fields["raw_path"].rstrip("/")).is_dir() or fields["raw_path"].endswith("/"):
            raw.mkdir(parents=True, exist_ok=True)
        else:
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.touch()
        if fields["spec"]:
            (tmp_path / fields["spec"]).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / fields["spec"]).touch()
    existing = sorted(UNITS.glob("EXP-*.md"))
    next_id = f"EXP-{int(existing[-1].name[4:8]) + 1:04d}"  # the next free id, whatever is registered today
    write_unit(tmp_path, f"{next_id}-next-experiment.md", unit_text(
        id=next_id, title="next ordinary unit", status="PLANNED", verdict="PLANNED",
        run_ids="[registry-regression-r1]", changed_vars="[registry_regression_variable]",
        raw_path="results/vulnpy/registry-regression-r1/", baseline="EXP-0005"))
    for arguments in (("build",), ("--check",), ("validate",)):
        completed = _run(tmp_path, *arguments)
        assert completed.returncode == 0, (arguments, completed.stderr)
    units = _assert_backfill_and_index(tmp_path)
    assert len(units) == len(existing) + 1 and units[-1].name == f"{next_id}-next-experiment.md"


def test_build_inserts_block_after_title_and_keeps_legacy_bytes(tree: Path) -> None:
    assert _run(tree, "build").returncode == 0
    readme = (tree / "docs/development/experiments/README.md").read_text(encoding="utf-8")
    assert readme.startswith("# E2E experiment comparison\n\n" + builder.BEGIN)
    assert readme.split(builder.END, 1)[1] == "\n" + LEGACY.split("\n", 1)[1]
    assert "[EXP-0001](units/EXP-0001-synthetic.md)" in readme
    registry = json.loads((tree / "docs/development/experiments/registry.json").read_text(encoding="utf-8"))
    assert registry["_generated"].startswith("GENERATED") and registry["units"][0]["superseded_by"] is None
    assert _run(tree, "--check").returncode == 0
    assert _run(tree, "build").returncode == 0
    assert (tree / "docs/development/experiments/README.md").read_text(encoding="utf-8") == readme


@pytest.mark.parametrize("target", ["registry.json", "README.md"])
def test_check_reports_hand_edits_of_generated_output(tree: Path, target: str) -> None:
    assert _run(tree, "build").returncode == 0
    path = tree / "docs/development/experiments" / target
    path.write_text(path.read_text(encoding="utf-8").replace("synthetic unit", "edited by hand"), encoding="utf-8")
    completed = _run(tree, "--check")
    assert completed.returncode == 1
    assert f"differs: docs/development/experiments/{target}" in completed.stderr


def test_check_reports_a_unit_changed_without_rebuilding(tree: Path) -> None:
    assert _run(tree, "build").returncode == 0
    write_unit(tree, "EXP-0001-synthetic.md", unit_text(verdict="FAIL"))
    assert _run(tree, "check").returncode == 1


BAD_UNITS = {
    "unknown status": (unit_text(status="DONE"), "is not one of"),
    "zero instead of NOT_MEASURED": (unit_text(verdict="0"), "is not one of"),
    "generalization outside the enum": (unit_text(generalization="tuning"), "is not one of"),
    "missing required field": (unit_text(drop=("baseline",)), "missing required field baseline"),
    "hand-written superseded_by": (unit_text(extra="superseded_by: null"), "unknown field superseded_by"),
    "terminal unit still PLANNED": (unit_text(verdict="PLANNED"), "TERMINAL unit needs"),
    "planned unit with a verdict": (unit_text(status="PLANNED"), "verdict PLANNED until"),
    "raw path missing for a terminal unit": (unit_text(raw_path="results/vulnpy/absent-r1/"), "does not exist"),
    "raw path outside results": (unit_text(raw_path="docs/x/"), "does not match"),
    "raw path escaping": (unit_text(raw_path="results/../docs/"), "normalized repository path"),
    "impossible date": (unit_text(date="2026-02-30"), "not a calendar date"),
    "short revision placeholder": (unit_text(impl_revision="HEAD"), "does not match"),
    "id differs from file name": (unit_text(id="EXP-0009"), "does not match the file name"),
    "missing body section": (unit_text(body="\n## 가설\n\nh\n\n## 결론\n\nc\n"), "body needs the sections"),
    "over sixty lines": (unit_text(body=BODY + "x\n" * 60), "a unit is at most 60"),
    "baseline to an unknown unit": (unit_text(baseline="EXP-0042"), "must name another existing unit"),
    "model role without effort": (unit_text(model_roles="{analysis: gpt-5.6-luna}"), "does not match"),
    "unparseable line": (unit_text(extra="not a field"), "expected 'key: value'"),
}


@pytest.mark.parametrize("case", sorted(BAD_UNITS))
def test_validate_rejects_a_malformed_unit(tree: Path, case: str) -> None:
    text, message = BAD_UNITS[case]
    write_unit(tree, "EXP-0001-synthetic.md", text)
    completed = _run(tree, "validate")
    assert completed.returncode == 1
    assert message in completed.stderr
    assert _run(tree, "build").returncode == 2
    assert not (tree / "docs/development/experiments/registry.json").exists()


UNHASHABLE_FIELDS = {
    "id as a list": ({"id": "[EXP-0001]"}, "id: expected string, got list"),
    "id as a map": ({"id": "{a: b}"}, "id: expected string, got dict"),
    "supersedes as a list": ({"supersedes": "[EXP-0002]"}, "supersedes: expected string or null, got list"),
    "baseline as a map": ({"baseline": "{a: b}"}, "baseline: expected string or null, got dict"),
    "status as a list": ({"status": "[TERMINAL]"}, "is not one of"),
}


@pytest.mark.parametrize("case", sorted(UNHASHABLE_FIELDS))
def test_non_string_keys_are_reported_instead_of_crashing(tree: Path, case: str) -> None:
    """Regression: a non-string id/baseline/supersedes/status is a schema problem, never a TypeError."""
    overrides, message = UNHASHABLE_FIELDS[case]
    write_unit(tree, "EXP-0001-synthetic.md", unit_text(**overrides))
    write_unit(tree, "EXP-0002-follow.md", unit_text(
        id="EXP-0002", supersedes="EXP-0001", changed_vars="[other]", run_ids="[vulnpy-synthetic-r2]",
        raw_path="results/vulnpy/synthetic-r2/"))
    completed = _run(tree, "validate")
    assert completed.returncode == 1 and "Traceback" not in completed.stderr, completed.stderr
    assert message in completed.stderr
    built = _run(tree, "build")
    assert built.returncode == 2 and "Traceback" not in built.stderr, built.stderr
    assert "invalid units" in built.stderr and message in built.stderr
    assert not (tree / "docs/development/experiments/registry.json").exists()


def test_validate_rejects_a_badly_named_unit_file(tree: Path) -> None:
    write_unit(tree, "exp-2-notes.md", unit_text())
    completed = _run(tree, "validate")
    assert completed.returncode == 1 and "must be named EXP-" in completed.stderr


def test_same_precedent_must_join_the_lineage_instead_of_forking(tree: Path) -> None:
    write_unit(tree, "EXP-0002-fork.md", unit_text(id="EXP-0002", run_ids="[vulnpy-synthetic-r2]",
                                                   raw_path="results/vulnpy/synthetic-r2/"))
    completed = _run(tree, "validate")
    assert completed.returncode == 1 and "instead of forking" in completed.stderr
    write_unit(tree, "EXP-0002-fork.md", unit_text(id="EXP-0002", run_ids="[vulnpy-synthetic-r2]",
                                                   raw_path="results/vulnpy/synthetic-r2/", supersedes="EXP-0001"))
    assert _run(tree, "validate").returncode == 0
    assert _run(tree, "build").returncode == 0
    registry = json.loads((tree / "docs/development/experiments/registry.json").read_text(encoding="utf-8"))
    assert [entry["superseded_by"] for entry in registry["units"]] == ["EXP-0002", None]


def test_lineage_rules_reject_branching_cycles_and_shared_run_ids(tree: Path) -> None:
    write_unit(tree, "EXP-0001-synthetic.md", unit_text(supersedes="EXP-0002"))
    write_unit(tree, "EXP-0002-loop.md", unit_text(
        id="EXP-0002", supersedes="EXP-0001", changed_vars="[other]", raw_path="results/vulnpy/synthetic-r2/"))
    write_unit(tree, "EXP-0003-branch.md", unit_text(
        id="EXP-0003", supersedes="EXP-0001", changed_vars="[third]", run_ids="[vulnpy-synthetic-r3]",
        raw_path="results/vulnpy/synthetic-r3/"))
    stderr = _run(tree, "validate").stderr
    assert "forms a cycle" in stderr
    assert "already superseded by" in stderr
    assert "run id vulnpy-synthetic-r1 already belongs to EXP-0001" in stderr


def test_terminal_unit_raw_path_may_be_an_indexed_unpublished_archive(tree: Path) -> None:
    write_unit(tree, "EXP-0002-unpublished.md", unit_text(
        id="EXP-0002", run_ids="[unpublished-r1]", changed_vars="[unpublished_archive_variable]",
        raw_path="results/vulnpy/unpublished-r1/"))
    missing = "raw_path results/vulnpy/unpublished-r1/ does not exist"
    assert missing in _run(tree, "validate").stderr
    (tree / "results").mkdir(exist_ok=True)
    (tree / "results/INDEX.json").write_text(
        json.dumps({"unpublished_raw_paths": [{"path": "results/vulnpy/unpublished-r1"}]}), encoding="utf-8")
    completed = _run(tree, "validate")
    assert missing not in completed.stderr
    assert completed.returncode == 0, completed.stderr


def test_unpublished_index_rejects_non_results_paths(tree: Path) -> None:
    (tree / "results").mkdir(exist_ok=True)
    (tree / "results/INDEX.json").write_text(
        json.dumps({"unpublished_raw_paths": [{"path": "docs/x"}]}), encoding="utf-8")
    assert "INDEX.json: entries must be normalized results/ paths" in _run(tree, "validate").stderr


def test_planned_unit_may_name_a_raw_path_that_does_not_exist_yet(tree: Path) -> None:
    write_unit(tree, "EXP-0002-planned.md", unit_text(
        id="EXP-0002", status="PLANNED", verdict="PLANNED", changed_vars="[next]", run_ids="[vulnpy-next-r1]",
        raw_path="results/vulnpy/next-r1/", baseline="EXP-0001"))
    assert _run(tree, "validate").returncode == 0


def test_query_filters_registry_by_target_and_variable(tree: Path) -> None:
    write_unit(tree, "EXP-0002-multi.md", unit_text(
        id="EXP-0002", target="[pygoat, dvna]", changed_vars="[example_variable, other]",
        run_ids="[multi-r2]", raw_path="results/vulnpy/synthetic-r2/", generalization="held-out", verdict="FAIL"))
    assert _run(tree, "build").returncode == 0
    completed = _run(tree, "query", "--target", "dvna", "--var", "example_variable", "--json")
    assert completed.returncode == 0
    assert [entry["id"] for entry in json.loads(completed.stdout)] == ["EXP-0002"]
    assert [entry["id"] for entry in json.loads(_run(tree, "query", "--var", "example_variable", "--json").stdout)] \
        == ["EXP-0001", "EXP-0002"]
    assert _run(tree, "query", "--target", "juice-shop").stdout.strip() == "no precedent"


def test_query_enforces_the_schema_when_loading_the_registry(tree: Path) -> None:
    assert _run(tree, "build").returncode == 0
    path = tree / "docs/development/experiments/registry.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["units"][0]["verdict"] = "WIN"
    path.write_text(json.dumps(document), encoding="utf-8")
    completed = _run(tree, "query", "--target", "vulnpy")
    assert completed.returncode == 2 and "violates the schema" in completed.stderr


def test_schema_keyword_the_validator_does_not_implement_is_refused(tree: Path) -> None:
    path = tree / "schemas/experiment-registry.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["$defs"]["date"]["format"] = "date"
    path.write_text(json.dumps(schema), encoding="utf-8")
    completed = _run(tree, "validate")
    assert completed.returncode == 2 and "unsupported keyword" in completed.stderr


def test_registry_and_units_agree_with_a_reference_json_schema_validator() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "schemas/experiment-registry.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    registry = json.loads((ROOT / "docs/development/experiments/registry.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(registry)
    frontmatter = jsonschema.Draft202012Validator(
        {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/unit_frontmatter"})
    for path in sorted(UNITS.glob("EXP-*.md")):
        frontmatter.validate(builder.parse_unit(path.read_text(encoding="utf-8"), path.name)[0])
    bad = builder.parse_unit(unit_text(verdict="0"), "bad")[0]
    assert not frontmatter.is_valid(bad)


def test_agents_registry_rule_lives_only_in_the_experiment_record_section() -> None:
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    section = text.split("## E2E experiment comparison record", 1)[1].split("\n## ", 1)[0]
    assert "### Experiment registry (unit + generated index)" in section
    assert "Every E2E or performance experiment must update `docs/development/experiments/README.md`" in section
    assert text.count("Experiment registry (unit + generated index)") == 1
