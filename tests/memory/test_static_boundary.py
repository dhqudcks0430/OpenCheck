"""Static authority boundaries — T-B12 and T-B14 (spec §7 S-B1, S-B3, S-B10; §10-3: the separation is
enforced by tests, not by documents). stdlib ``ast`` only (import-linter is not a dependency)."""

from __future__ import annotations

import ast
import configparser
import re
from pathlib import Path

import pytest

from opencheck.memory import applier
from opencheck.memory.consolidation import CONSOLIDATOR_INSTRUCTIONS
from opencheck.memory.schemas import (
    SCHEMA_DIR_NAME,
    load_registered_schemas,
)
from tests.support.imports import imports_of

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
PACKAGE_DIR = SRC / "opencheck" / "memory"
PACKAGE = "opencheck.memory"
MODULES = sorted(PACKAGE_DIR.glob("*.py"))

FORBIDDEN_FOR_SELF_EVOLUTION = (
    "opencheck.stage_ii.openai_provider",
    "opencheck.stage_ii.codex_subscription_provider",
    "opencheck.stage_ii.opencode_subscription_provider",
    "opencheck.stage_ii.model_boundary",
    "opencheck.stage_ii.prompting",
    "opencheck.stage_ii.runtime_loop",
    "opencheck.stage_ii.evaluation",
    "opencheck.stage_i.model.factory",
    "opencheck.stage_i.model.openai_adapter",
    "openai",
    "httpx",
)
FORBIDDEN_EXTERNAL = frozenset({"anthropic", "requests", "socket", "urllib.request", "http.client", "pickle",
                                "marshal", "shutil"})
# Modules allowed to contain a filesystem write primitive, and what they may write:
WRITERS = {
    "applier.py": "authority paths (trusted promotion executor only; disabled for git checkouts, §10-8)",
    "store.py": "docs/development/wiki-proposals/WP-<id>/ only",
    "heldout.py": "heldout-manifests/*.disclosure.jsonl only (launcher append)",
    "dryrun.py": "a fresh temporary directory only",
    "schemas.py": "schemas/self-evolution/ export only",
}
WRITE_ATTRS = frozenset({"write_bytes", "write_text", "mkdir", "unlink", "rmdir", "rename", "replace",
                         "touch", "symlink_to", "hardlink_to", "chmod", "rmtree", "copyfile", "copytree"})
AUTHORITY_LITERALS = ("threat_models/data", "policy/data", "PITFALLS.md", "experiments/units", "experiments/registry.json",
                      "experiments/README.md")
AUTHORITY_CONSTANTS = frozenset({"AUTHORITY_RECIPES_DIR", "AUTHORITY_PITFALLS", "AUTHORITY_UNITS_DIR",
                                 "AUTHORITY_GENERATED", "is_authority_path"})
# Consolidator, bundler, gate and store side: never import or reach the applier (§5.8-4).
NON_APPLIER = [m for m in MODULES if m.name != "applier.py"]


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text("utf-8"), filename=str(path))


def _writes(path: Path) -> list[str]:
    found = []
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Attribute) and node.attr in WRITE_ATTRS:
            found.append(node.attr)
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) == "open":
            modes = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            modes += [k.value.value for k in node.keywords if k.arg == "mode" and isinstance(k.value, ast.Constant)]
            if any(set(m) & set("wax+") for m in modes):
                found.append("open-write")
    return found


def _names(path: Path) -> set[str]:
    return {n.id for n in ast.walk(_tree(path)) if isinstance(n, ast.Name)} | {
        a.name for n in ast.walk(_tree(path)) if isinstance(n, ast.ImportFrom) for a in n.names}


# --- T-B12 ---------------------------------------------------------------------------------
@pytest.mark.parametrize("module", MODULES, ids=lambda p: p.name)
def test_t_b12_only_sanctioned_modules_write(module):
    writes = _writes(module)
    if module.name not in WRITERS:
        assert writes == [], (module.name, writes)


@pytest.mark.parametrize("name", sorted(set(WRITERS) - {"applier.py"}))
def test_t_b12_isolated_writers_never_name_authority_paths(name):
    path = PACKAGE_DIR / name
    text = path.read_text("utf-8")
    assert not any(literal in text for literal in AUTHORITY_LITERALS), name
    assert not (_names(path) & AUTHORITY_CONSTANTS), name


def test_t_b12_authority_path_constants_only_feed_readers_and_the_applier():
    readers = {"paths.py", "authority.py", "wiki_view.py", "render.py", "gate.py", "promotion.py", "applier.py"}
    for module in MODULES:
        if _names(module) & AUTHORITY_CONSTANTS or any(lit in module.read_text("utf-8") for lit in AUTHORITY_LITERALS):
            assert module.name in readers, module.name
            if module.name != "applier.py":
                assert _writes(module) == [], module.name


@pytest.mark.parametrize("module", NON_APPLIER, ids=lambda p: p.name)
def test_t_b12_no_module_imports_or_calls_the_applier(module):
    imported = imports_of(module, PACKAGE)
    assert f"{PACKAGE}.applier" not in imported, module.name
    assert "apply_promotion" not in module.read_text("utf-8").replace('"apply_promotion"', ""), module.name


def test_t_b12_applier_is_not_reachable_from_tools_or_any_other_src_module():
    for path in SRC.rglob("*.py"):
        if PACKAGE_DIR in path.parents:
            continue
        text = path.read_text("utf-8")
        assert "opencheck.memory" not in text and "opencheck/memory" not in text, path
        assert "self_evolution" not in text and "apply_promotion" not in text, path
    tools = SRC / "opencheck" / "tools"
    assert not any("applier" in p.read_text("utf-8") for p in tools.rglob("*.py"))


def test_t_b12_policy_loader_never_reads_wiki_proposals():
    for path in (SRC / "opencheck" / "threat_models").rglob("*.py"):
        assert "wiki-proposals" not in path.read_text("utf-8"), path
    from opencheck.threat_models.loader import DATA_DIR

    assert DATA_DIR.name == "data" and DATA_DIR.parent.name == "threat_models"


@pytest.mark.parametrize("module", MODULES, ids=lambda p: p.name)
def test_t_b12_no_provider_network_or_unsafe_import(module):
    imported = imports_of(module, PACKAGE)
    assert not any(i == f or i.startswith(f + ".") for i in imported for f in FORBIDDEN_FOR_SELF_EVOLUTION)
    assert not {i.split(".")[0] for i in imported} & {"tests", "evaluation", "results", "scripts"}
    assert not (imported & FORBIDDEN_EXTERNAL), (module.name, imported & FORBIDDEN_EXTERNAL)
    text = module.read_text("utf-8")
    assert "eval(" not in text and "exec(" not in text, module.name
    assert ("subprocess" in imported) == (module.name == "gitport.py"), module.name


def test_t_b12_gitport_runs_read_only_git_commands():
    text = (PACKAGE_DIR / "gitport.py").read_text("utf-8")
    commands = set(re.findall(r'self\._run\(\s*"([a-z-]+)"', text))
    assert commands == {"merge-base", "log", "show", "status", "for-each-ref", "rev-parse"}
    # the one streaming read: cat-file --batch (blob bytes by object id, read-only)
    assert re.findall(r"subprocess\.Popen\(\(\s*\*_GIT, \"-C\", str\(self\._root\), \"([a-z-]+)\", \"([a-z-]+)\"", text) == [
        ("cat-file", "--batch")]
    # every git process (reads, cat-file and the committer) runs through the overlay-free prefix
    assert '"git"' not in text.replace('_GIT = ("git", "--no-replace-objects")', "")
    assert text.count("*_GIT,") == 2 and text.count("subprocess.run(") == 1 and text.count("subprocess.Popen(") == 1


def test_t_b12_gitport_only_write_commits_one_disclosure_log():
    """The single git write (§5.10 launcher record) is add+commit of one disclosure path, path-guarded."""
    text = (PACKAGE_DIR / "gitport.py").read_text("utf-8")
    assert set(re.findall(r'self\._write\(\s*"([a-z-]+)"', text)) == {"add", "commit"}
    assert text.count("self._write(") == 2 and '"--only"' in text
    assert not re.search(r'"(push|reset|rebase|update-ref|tag|branch|checkout|stash|gc|reflog)"', text)
    from opencheck.memory.gitport import SubprocessDisclosureCommitter

    for path in ("docs/development/analysis-targets/target-partition.json",
                 "docs/development/analysis-targets/heldout-manifests/HM-0001.json",
                 "docs/development/analysis-targets/heldout-manifests/../HM-0001.disclosure.jsonl",
                 "PITFALLS.md"):
        with pytest.raises(ValueError):
            SubprocessDisclosureCommitter(REPO / "nonexistent").commit_disclosure(path, "m")


def test_t_b12_importlinter_declares_the_same_contract():
    parser = configparser.ConfigParser()
    parser.read(REPO / ".importlinter", encoding="utf-8")
    contract = parser["importlinter:contract:self-evolution-forbidden"]
    assert contract["type"] == "forbidden"
    assert contract["source_modules"].split() == [PACKAGE]
    assert tuple(contract["forbidden_modules"].split()) == FORBIDDEN_FOR_SELF_EVOLUTION


def test_t_b12_applier_is_disabled_until_branch_protection():
    assert applier.PROMOTION_WRITE_ENABLED is False


def test_registered_schemas_have_no_drift():
    assert set(load_registered_schemas(REPO / "schemas" / SCHEMA_DIR_NAME)) >= {"wiki-proposal-v1"}


def test_partition_file_is_a_valid_fail_closed_allowlist():
    # Started empty (fail-closed); owner registrations (2026-11-15) must keep it schema-valid with
    # flags derived from history, and no identity may be both dev and held-out.
    from opencheck.memory.partition import parse_partition

    document = parse_partition((REPO / "docs/development/analysis-targets/target-partition.json").read_bytes())
    for record in document.targets:
        assert record.partition == record.history[-1].partition
        assert record.ever_dev == any(row.partition == "dev" for row in record.history)
        assert record.ever_heldout == any(row.partition != "dev" for row in record.history)
    dev = {(t.origin.repo_id, t.tree_digest) for t in document.targets if t.ever_dev}
    heldout = {(t.origin.repo_id, t.tree_digest) for t in document.targets if t.ever_heldout}
    assert not {repo for repo, _ in dev} & {repo for repo, _ in heldout}
    assert not {digest for _, digest in dev} & {digest for _, digest in heldout}


# --- T-B14 -------------------------------------------------------------------------------
def _surfaces() -> dict[str, str]:
    surfaces = {path.name: path.read_text("utf-8") for path in MODULES}
    surfaces["instructions"] = CONSOLIDATOR_INSTRUCTIONS
    return surfaces


# test_t_b14_lint_and_contamination_constants_are_target_neutral removed in reset (depended on a deleted
# stage-i test helper); target-neutrality is still covered by test_t_b14_no_known_target_name_is_hard_coded below.


def test_t_b14_no_known_target_name_is_hard_coded():
    # Partition slugs live in data (target-partition.json), never in code or instructions.
    for name, text in _surfaces().items():
        lowered = text.lower()
        for token in ("vulnpy", "pygoat", "dvna", "/vulnpy/", "do_"):
            assert token not in lowered, (name, token)


# ① boundary (D-8): the agent-proposal label is consumed read-only; no stamp is ever issued.
ISSUANCE_NAMES = frozenset({"issue_stamp", "_SENTINEL", "_IssuerCapability", "_CAPABILITY_CONTEXT_KEY",
                            "ProvenanceStampV1", "verify_stamp", "assert_may_issue", "ProvenanceIssuer"})


@pytest.mark.parametrize("module", MODULES, ids=lambda p: p.name)
def test_d8_label_consumer_never_issues_or_handles_stamps(module):
    names = _names(module) | {n.attr for n in ast.walk(_tree(module)) if isinstance(n, ast.Attribute)}
    assert not (names & ISSUANCE_NAMES), (module.name, names & ISSUANCE_NAMES)
    graph_schema_importers = {m.name for m in MODULES
                              if any(i == "opencheck.graph.schema" or i.startswith("opencheck.graph.schema.") for i in imports_of(m, PACKAGE))}
    assert graph_schema_importers == {"contracts.py"}
