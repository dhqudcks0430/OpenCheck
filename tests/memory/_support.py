"""Offline fixtures for Part B (spec §9 Part B): fake git, sandbox authority tree, synthetic targets.

Provider calls 0: the Consolidator is a spy returning fixed bytes. Synthetic target names
(``alpha-app`` dev, ``beta-app`` held-out) are fixtures, not benchmark identities.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from opencheck.core.cwe_view1003_classes import (
    SOURCE_REVIEW_V7_CLASS_IDS,
)
from opencheck.memory.bundle import BundleRequest
from opencheck.memory.consolidation import (
    ConsolidationConfig,
    make_gate_context,
    prepare_consolidation,
    run_consolidation,
)
from opencheck.memory.contracts import (
    RegressionResultV1,
    ScoredCaseV1,
    ScoringV1,
    SealedRunManifestV1,
    TrajectoryStepV1,
    load_model,
    model_digest,
)
from opencheck.memory.gate import CaseFact, DevCaseEvidence
from opencheck.memory.paths import PARTITION_FILE
from opencheck.threat_models.models import PolicyAuthorityV1

REPO = Path(__file__).resolve().parents[2]
AUTHORITY = PolicyAuthorityV1(
    known_cwes=frozenset(SOURCE_REVIEW_V7_CLASS_IDS),
    supported_languages=frozenset({"python", "javascript", "java"}),
    safe_demo_capable=frozenset(),
)
BENCHMARK_TOKEN = "benchmark-repo-x"
CANDIDATE = "cand-alpha-0001"
TRAJECTORY_PATH = "app/routes/handler.js"
GATE_REV = "abcdef1"

_BUILDER_SPEC = importlib.util.spec_from_file_location(
    "build_experiment_registry_for_self_evolution", REPO / "scripts/build_experiment_registry.py"
)
registry_builder = importlib.util.module_from_spec(_BUILDER_SPEC)
sys.modules[_BUILDER_SPEC.name] = registry_builder
_BUILDER_SPEC.loader.exec_module(registry_builder)


def h(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


class FakeGit:
    """Linear HEAD history: ``is_ancestor(a, b)`` iff a was committed no later than b.

    ``side_commit`` records a commit on another ref (not in HEAD's ancestry): visible only to
    ``file_history(..., all_refs=True)`` and ``committed_paths``. With ``root`` set, ``dirty_paths``
    compares the worktree under ``root`` with HEAD, and ``commit_disclosure`` commits a worktree file
    (``fail_commit`` makes it raise, like a refused ``git commit``).
    """

    def __init__(self, root: Path | None = None) -> None:
        self.order: list[str] = []
        self.side: set[str] = set()
        self.files: dict[str, list[tuple[str, bytes]]] = {}
        self.root = root
        self.fail_commit = False
        self.overlays: tuple[str, ...] = ()  # what ``graph_overlays`` reports (replace refs, grafts, shallow)

    def _record(self, sha: str, changes: dict[str, bytes] | None) -> str:
        for path, raw in (changes or {}).items():
            self.files.setdefault(path, []).append((sha, raw))
        return sha

    def commit(self, changes: dict[str, bytes] | None = None) -> str:
        sha = f"{len(self.order) + len(self.side) + 1:040x}"
        self.order.append(sha)
        return self._record(sha, changes)

    def side_commit(self, changes: dict[str, bytes]) -> str:
        sha = f"{len(self.order) + len(self.side) + 1:040x}"
        self.side.add(sha)
        return self._record(sha, changes)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        if ancestor in self.side or descendant in self.side:
            return ancestor == descendant
        if ancestor not in self.order or descendant not in self.order:
            return False
        return self.order.index(ancestor) <= self.order.index(descendant)

    def file_history(self, path: str, *, all_refs: bool = False) -> tuple[tuple[str, bytes], ...]:
        return tuple(v for v in self.files.get(path, ()) if all_refs or v[0] not in self.side)

    def content_versions(self, wanted: Callable[[bytes], bool], *, paths: tuple[str, ...] = ()
                         ) -> tuple[tuple[str, str, bytes], ...]:
        """Any ref, any path (like ``SubprocessGit``): blobs ``wanted`` or at ``paths``."""
        return tuple((sha, path, raw) for path, versions in self.files.items() for sha, raw in versions
                     if raw and (path in paths or wanted(raw)))

    def graph_overlays(self) -> tuple[str, ...]:
        return self.overlays

    def committed_paths(self, directory: str) -> tuple[str, ...]:
        return tuple(sorted(path for path in self.files if path.startswith(directory.rstrip("/") + "/")))

    def dirty_paths(self, directory: str) -> tuple[str, ...]:
        if self.root is None:
            raise RuntimeError("FakeGit.dirty_paths needs a worktree root")
        prefix = directory.rstrip("/") + "/"
        base = self.root / directory
        paths = {p.relative_to(self.root).as_posix() for p in base.rglob("*") if p.is_file()} if base.is_dir() else set()
        paths |= {path for path in self.files if path.startswith(prefix)}
        dirty = set()
        for path in paths:
            head = self.file_history(path)
            committed = head[-1][1] if head else b""  # b"" = absent or deleted on HEAD
            on_disk = (self.root / path).read_bytes() if (self.root / path).is_file() else b""
            if committed != on_disk:
                dirty.add(path)
        return tuple(sorted(dirty))

    def commit_disclosure(self, path: str, message: str) -> str:
        if self.fail_commit or self.root is None:
            raise RuntimeError("git write failed")
        assert path.endswith(".disclosure.jsonl") and message
        return self.commit({path: (self.root / path).read_bytes()})


def record(key: str, rows: list[str], *, repo: str | None = None, rev: str | None = None,
           tree: str | None = None, aliases: tuple[str, ...] = (), derived: tuple[str, ...] = (),
           slug: str | None = None) -> dict[str, Any]:
    return {
        "key": key, "slug": slug or key, "aliases": list(aliases),
        "origin": {"repo_id": repo or f"example.org/{key}", "revision": rev or f"{key}-rev-0001"},
        "tree_digest": tree or h(f"tree:{key}"), "derived_from": list(derived),
        "partition": rows[-1],
        "ever_heldout": any(r != "dev" for r in rows), "ever_dev": "dev" in rows,
        "history": [{"partition": r, "effective_commit": "0000000", "reason": f"step {i}"} for i, r in enumerate(rows)],
    }


def partition_bytes(records: list[dict[str, Any]]) -> bytes:
    return json.dumps({"schema": "target-partition-v1", "targets": records}, indent=2).encode()


def commit_partition(git: FakeGit, records: list[dict[str, Any]]) -> bytes:
    raw = partition_bytes(records)
    git.commit({PARTITION_FILE: raw})
    return raw


def unit(uid: str, target: Any, runs: list[str], *, status: str = "RUNNING",
         generalization: str = "exploratory") -> dict[str, Any]:
    slug = target if isinstance(target, str) else target[0]
    return {"id": uid, "status": status, "target": target, "run_ids": runs,
            "raw_path": f"results/{slug}/{runs[0]}/", "generalization": generalization,
            "changed_vars": ["recipe_idiom"], "verdict": None, "lessons": []}


def manifest(run_id: str, unit_id: str, key: str, *, sealed_at: str, lineage: tuple = (),
             repo: str | None = None, rev: str | None = None, tree: str | None = None,
             display_slug: str | None = None, **extra: Any) -> SealedRunManifestV1:
    return load_model(SealedRunManifestV1, {
        "run_id": run_id, "experiment_unit_id": unit_id, "display_slug": display_slug,
        "origin": {"repo_id": repo or f"example.org/{key}", "revision": rev or f"{key}-rev-0001"},
        "tree_digest": tree or h(f"tree:{key}"), "impl_revision": "1234567",
        "partition_file_commit": "7654321", "lineage": list(lineage), "sealed_at_commit": sealed_at,
        **extra,
    })


@dataclass
class FakeArchive:
    digests: dict[str, str] = field(default_factory=dict)  # raw_path -> sealed tree digest

    def raw_exists(self, raw_path: str) -> bool:
        return raw_path in self.digests

    def snapshot_tree_digest(self, raw_path: str) -> str | None:
        return self.digests.get(raw_path)


class SpyConsolidator:
    def __init__(self, output: bytes | Exception) -> None:
        self.output = output
        self.calls: list[bytes] = []

    def __call__(self, model_input: bytes) -> bytes:
        self.calls.append(model_input)
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


@dataclass
class FixedRegression:
    result: RegressionResultV1
    calls: int = 0

    def measure(self, patch, base_tree, patched_files, lineage):
        self.calls += 1
        return self.result


SANDBOX_FILES = ("PITFALLS.md", "docs/development/experiments/registry.json",
                 "docs/development/experiments/README.md", "schemas/experiment-registry.schema.json")
SANDBOX_DIRS = ("src/opencheck/threat_models/data/recipes", "docs/development/experiments/units")


def _unit_placeholders(root: Path) -> None:
    """The registry builder requires each unit's raw_path / spec to exist; mirror them as empty stubs."""
    from opencheck.memory.authority import parse_unit_frontmatter

    for unit_file in (root / "docs/development/experiments/units").glob("EXP-*.md"):
        fields = parse_unit_frontmatter(unit_file.read_text(encoding="utf-8"))
        for key in ("raw_path", "spec"):
            value = fields.get(key, "null")
            if value in ("", "null") or ".." in value:
                continue
            target = root / value
            if value.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()


def make_sandbox(tmp: Path) -> Path:
    """A copy of the authority Wiki tree (no .git): the only tree tests ever write."""
    root = tmp / "repo"
    for relative in SANDBOX_FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relative, root / relative)
    for relative in SANDBOX_DIRS:
        shutil.copytree(REPO / relative, root / relative)
    (root / "docs/development/wiki-proposals").mkdir(parents=True)
    _unit_placeholders(root)
    return root


def snapshot_files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def rebuild_generated(tree):
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for path, raw in tree.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(raw)
        schema = root / "schemas/experiment-registry.schema.json"
        schema.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / "schemas/experiment-registry.schema.json", schema)
        _unit_placeholders(root)
        return {p: c.encode() for p, c in registry_builder.expected_files(root).items()}


@dataclass
class World:
    """A standard dev scenario: dev ``alpha-app`` run ``alpha-run-1`` of unit EXP-0901 plus a
    held-out ``beta-app`` (EXP-0902, ``beta-run-1``)."""

    root: Path
    git: FakeGit
    partition: bytes
    request: BundleRequest
    archive: FakeArchive
    config: ConsolidationConfig
    case_evidence: dict = field(default_factory=dict)
    dev_tp_evidence: tuple | None = None

    def run(self, output: bytes | Exception) -> tuple[Any, SpyConsolidator]:
        spy = SpyConsolidator(output)
        report = run_consolidation(
            self.request, partition=self.partition, git=self.git, archive=self.archive,
            consolidator=spy, config=self.config, case_evidence=self.case_evidence,
            dev_tp_evidence=self.dev_tp_evidence,
        )
        return report, spy

    def prepared(self):
        return prepare_consolidation(self.request, partition=self.partition, git=self.git,
                                     archive=self.archive, config=self.config)

    def ctx(self, **overrides: Any):
        context = make_gate_context(self.prepared(), self.request, self.config,
                                    case_evidence=self.case_evidence, dev_tp_evidence=self.dev_tp_evidence)
        return replace(context, **overrides)

    def with_manifest(self, m: SealedRunManifestV1, *, record_digest: bool = True) -> World:
        digests = dict(self.request.recorded_manifest_digests)
        if record_digest:
            digests[m.run_id] = model_digest(m)
        return replace(self, request=replace(self.request, manifest=m, recorded_manifest_digests=digests))


UNITS = [
    unit("EXP-0901", "alpha-app", ["alpha-run-1", "alpha-run-0"]),
    unit("EXP-0902", "beta-app", ["beta-run-1"], status="TERMINAL", generalization="held-out"),
]


def make_world(tmp: Path, *, records: list[dict[str, Any]] | None = None, regression=None,
               units: list[dict[str, Any]] | None = None) -> World:
    git = FakeGit()
    records = records if records is not None else [
        record("alpha-app", ["dev"]),
        record("beta-app", ["heldout_frozen"], aliases=("beta-alias",)),
    ]
    partition = commit_partition(git, records)
    sealed = git.commit()
    m = manifest("alpha-run-1", "EXP-0901", "alpha-app", sealed_at=sealed)
    steps = (
        TrajectoryStepV1(attempt_no=1, candidate_id=CANDIDATE, phase="plan", summary="planned one probe"),
        TrajectoryStepV1(attempt_no=1, candidate_id=CANDIDATE, phase="final", final_verdict="INCONCLUSIVE"),
    )
    scoring = ScoringV1(status="MEASURED", cases=(
        ScoredCaseV1(case_id="case-fn-0001", candidate_id=CANDIDATE, gt_id="gt-alpha-0001", label="FN"),
    ))
    units = units if units is not None else UNITS
    request = BundleRequest(
        manifest=m, registry_units=units, recorded_manifest_digests={m.run_id: model_digest(m)},
        steps=steps, scoring=scoring, trajectory_strings=frozenset({TRAJECTORY_PATH}),
    )
    root = make_sandbox(tmp)
    kwargs = {"regression": regression} if regression is not None else {}
    config = ConsolidationConfig(root=root, policy_authority=AUTHORITY, gate_impl_revision=GATE_REV,
                                 benchmark_identity=frozenset({BENCHMARK_TOKEN}),
                                 rebuild_generated=rebuild_generated, **kwargs)
    archive = FakeArchive({u["raw_path"]: h(f"tree:{u['target'] if isinstance(u['target'], str) else u['target'][0]}")
                           for u in units})
    return World(root, git, partition, request, archive, config)


# --- proposal builders -------------------------------------------------------------------
SOURCE_RUNS = [{"run_id": "alpha-run-1", "unit_id": "EXP-0901"}]
PITFALL_TEXT = "A judge verdict stands only on a host-verified graph fact; free text never grounds it."


def pitfall(text: str = PITFALL_TEXT, section: str = "확정 (confirmation)",
            sources: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    return {"kind": "PITFALL_ADD", "payload": {"section": section, "text": text,
            "sources": sources or ["EXP-0901"]}, "source_runs": SOURCE_RUNS,
            "rationale": "observed across attempts", **extra}


def recipe_patch(op: str, value: Any, *, cls: str = "command-injection", language: str = "javascript",
                 cases: list | None = None, counterexamples: list | None = None, **payload_extra: Any) -> dict[str, Any]:
    return {"kind": "RECIPE_PATCH",
            "payload": {"class": cls, "language": language, "op": op, "value": value, **payload_extra},
            "evidence": {"cases": cases or [], "counterexamples": counterexamples or []},
            "source_runs": SOURCE_RUNS}


def case(case_id: str, label: str, fact_id: str, run_id: str = "alpha-run-1") -> dict[str, Any]:
    return {"run_id": run_id, "case_id": case_id, "label": label,
            "fact_ref": {"fact_id": fact_id, "content_hash": h(fact_id)}}


def evidence(case_id: str, label: str, fact_id: str, role: str, *symbols: str,
             run_id: str = "alpha-run-1") -> DevCaseEvidence:
    return DevCaseEvidence(run_id, case_id, label, {fact_id: CaseFact(h(fact_id), role, tuple(symbols))})


def output(*proposals: dict[str, Any]) -> bytes:
    return json.dumps({"proposals": list(proposals)}).encode()
