"""Host bundler: run admission and ``TrajectoryBundleV1`` assembly (spec §5.4, §5.9, §6.6).

Admission order (first failure wins, every failure refuses the bundle and therefore the
Consolidator call): unit exists and lists the run → sealed manifest digest equals the unit record →
(origin, revision, tree digest) resolves to a dev target (slug ignored) → ``ever_heldout`` move rule →
every lineage item resolves (digest-bound) to dev and obeys the move rule, recursively → raw path
exists and its sealed snapshot carries the manifest tree digest.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .contracts import (
    LineageEntryV1,
    OriginV1,
    ScoringV1,
    SealedRunManifestV1,
    TargetRecordV1,
    TargetRefV1,
    TrajectoryBundleV1,
    TrajectoryStepV1,
    model_digest,
)
from .errors import SelfEvolutionError
from .partition import PartitionState

__all__ = [
    "AdmittedRun",
    "BundleRequest",
    "FilesystemRunArchive",
    "HostArtifact",
    "RunArchivePort",
    "admit_run",
    "assemble_bundle",
]


class RunArchivePort(Protocol):
    def raw_exists(self, raw_path: str) -> bool: ...

    def snapshot_tree_digest(self, raw_path: str) -> str | None: ...


class FilesystemRunArchive:
    """Raw run archive under ``results/`` (read-only). The sealed snapshot record is
    ``<raw_path>/sealed-snapshot.json`` with a ``tree_digest`` field."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def _dir(self, raw_path: str) -> Path | None:
        path = (self._root / raw_path).resolve()
        if not path.is_relative_to(self._root.resolve()):
            return None
        return path

    def raw_exists(self, raw_path: str) -> bool:
        path = self._dir(raw_path)
        return path is not None and path.is_dir()

    def snapshot_tree_digest(self, raw_path: str) -> str | None:
        path = self._dir(raw_path)
        record = path / "sealed-snapshot.json" if path else None
        if record is None or not record.is_file():
            return None
        try:
            value = json.loads(record.read_bytes()).get("tree_digest")
        except (ValueError, AttributeError):
            return None
        return value if isinstance(value, str) else None


@dataclass(frozen=True)
class HostArtifact:
    """A non-run lineage artifact (label manifest, derived dataset) as the host recorded it."""

    kind: str
    ref: str
    digest: str
    origin: OriginV1
    tree_digest: str
    sealed_at_commit: str


@dataclass(frozen=True)
class BundleRequest:
    manifest: SealedRunManifestV1
    registry_units: Sequence[Mapping[str, Any]]
    recorded_manifest_digests: Mapping[str, str]  # run_id -> digest recorded with the unit
    run_index: Mapping[str, SealedRunManifestV1] = field(default_factory=dict)
    artifact_index: Mapping[tuple[str, str], HostArtifact] = field(default_factory=dict)
    steps: tuple[TrajectoryStepV1, ...] = ()
    scoring: ScoringV1 = field(default_factory=lambda: ScoringV1(status="NOT_MEASURED"))
    # Host-extracted repository paths / route strings of this trajectory (generality lint, S-B3).
    trajectory_strings: frozenset[str] = frozenset()


@dataclass(frozen=True)
class AdmittedRun:
    manifest: SealedRunManifestV1
    manifest_digest: str
    unit: Mapping[str, Any]
    target: TargetRecordV1
    lineage: tuple[LineageEntryV1, ...]
    lineage_runs: frozenset[tuple[str, str]]  # (run_id, unit_id) admissible as source_runs


def _find_unit(units: Iterable[Mapping[str, Any]], unit_id: str) -> Mapping[str, Any] | None:
    for unit in units:
        if unit.get("id") == unit_id:
            return unit
    return None


def _admit_identity(state: PartitionState, origin: OriginV1, tree_digest: str, sealed_at: str) -> TargetRecordV1:
    resolution = state.resolve(origin, tree_digest)
    if not state.produced_after_moves(resolution.closure, sealed_at):
        raise SelfEvolutionError("WIKI:TARGET_NOT_DEV", "ever_heldout_move")
    return resolution.record


def _admit_lineage(
    manifest: SealedRunManifestV1,
    request: BundleRequest,
    state: PartitionState,
    entries: list[LineageEntryV1],
    runs: set[tuple[str, str]],
    visiting: set[str],
) -> None:
    for item in manifest.lineage:
        if item.kind == "run":
            if item.ref in visiting:
                raise SelfEvolutionError("WIKI:LINEAGE_UNRESOLVED", "cycle")
            parent = request.run_index.get(item.ref)
            if parent is None or model_digest(parent) != item.digest:
                raise SelfEvolutionError("WIKI:LINEAGE_UNRESOLVED", "run")
            _admit_identity(state, parent.origin, parent.tree_digest, parent.sealed_at_commit)
            runs.add((parent.run_id, parent.experiment_unit_id))
            _admit_lineage(parent, request, state, entries, runs, visiting | {item.ref})
        else:
            artifact = request.artifact_index.get((item.kind, item.ref))
            if artifact is None or artifact.digest != item.digest:
                raise SelfEvolutionError("WIKI:LINEAGE_UNRESOLVED", item.kind)
            _admit_identity(state, artifact.origin, artifact.tree_digest, artifact.sealed_at_commit)
        entries.append(LineageEntryV1(kind=item.kind, ref=item.ref, digest=item.digest, partition="dev"))


def admit_run(request: BundleRequest, state: PartitionState, archive: RunArchivePort) -> AdmittedRun:
    manifest = request.manifest
    unit = _find_unit(request.registry_units, manifest.experiment_unit_id)
    if unit is None or manifest.run_id not in (unit.get("run_ids") or ()):
        raise SelfEvolutionError("WIKI:UNIT_MISSING", "unit")
    digest = model_digest(manifest)
    if request.recorded_manifest_digests.get(manifest.run_id) != digest:
        raise SelfEvolutionError("WIKI:LINEAGE_UNRESOLVED", "manifest_digest")
    target = _admit_identity(state, manifest.origin, manifest.tree_digest, manifest.sealed_at_commit)
    entries: list[LineageEntryV1] = []
    runs: set[tuple[str, str]] = {(manifest.run_id, manifest.experiment_unit_id)}
    _admit_lineage(manifest, request, state, entries, runs, {manifest.run_id})
    raw_path = unit.get("raw_path")
    if not isinstance(raw_path, str) or not archive.raw_exists(raw_path):
        raise SelfEvolutionError("WIKI:RAW_MISSING", "raw_path")
    if archive.snapshot_tree_digest(raw_path) != manifest.tree_digest:
        raise SelfEvolutionError("WIKI:LINEAGE_UNRESOLVED", "tree_digest")
    return AdmittedRun(manifest, digest, unit, target, tuple(entries), frozenset(runs))


def assemble_bundle(admitted: AdmittedRun, request: BundleRequest, dev_view_digest: str) -> TrajectoryBundleV1:
    return TrajectoryBundleV1(
        run_id=admitted.manifest.run_id,
        experiment_unit_id=admitted.manifest.experiment_unit_id,
        run_manifest_digest=admitted.manifest_digest,
        target_ref=TargetRefV1(key=admitted.target.key, display_slug=admitted.target.slug, partition="dev"),
        lineage=admitted.lineage,
        steps=request.steps,
        scoring=request.scoring,
        dev_view_digest=dev_view_digest,
    )
