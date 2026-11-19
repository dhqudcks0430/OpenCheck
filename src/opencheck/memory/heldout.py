"""Held-out pre-registered evaluation manifest and disclosure log (spec §5.10, S-B2, S-B4).

* A manifest (``HM-<id>.json``) is immutable after its first commit; its pre-registration commit
  is the commit that first added it (git, not a claimed value).
* The disclosure log (``HM-<id>.disclosure.jsonl``) is separate and append-only; every version
  committed on **any ref** (other branches and diverged histories included) must be preserved as a
  line prefix of the current log (else ``HELDOUT:DISCLOSURE_LOG_REWRITTEN`` → every measurement of
  that manifest is ``exploratory``). A related record whose working copy differs from HEAD
  (uncommitted, edited, deleted) is never taken as "no prior access": ``heldout_record_uncommitted``.
* Pre-registration (rule 1/2): the manifest commit is an ancestor of every access/run event of the
  target — judged on the §5.9 identity closure, across **every** manifest/disclosure the repository
  has held (working tree ∪ git history, never a caller-supplied list) — and of the run's
  ``launch_commit``; the run's sealed manifest carries ``heldout_manifest_ref`` and is bound to the
  manifest (pinned arm ``impl_revision``, target identity, experiment unit). ``sealed_at_commit`` is
  never the criterion. An unresolvable record in the set fails closed (``exploratory``).
* The launcher (``launch_heldout_access``) is the only corpus path: no committed valid manifest, an
  ``ever_dev`` target (``HELDOUT:TARGET_EVER_DEV``) or an invalid partition → corpus provider never
  called. It appends the disclosure event and **commits it** (``DisclosureCommitter``, only that
  path) *before* access; a dirty record, an inconsistent log or a failed commit → corpus not served.

Residual (git-local limit): a local force rewrite of history that drops every ref holding a record
is not detectable from the repository alone — §5.7 trust boundary (manifest·disclosure는 사람 커밋으로만
변경) plus remote branch protection (roadmap, like ① §8.1). See ``gitport``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from opencheck.contracts.serialization import canonical_json_bytes

from .contracts import (
    DisclosureEventV1,
    HeldoutEvalManifestV1,
    HeldoutTargetV1,
    SealedRunManifestV1,
    load_model,
    model_digest,
)
from .errors import SelfEvolutionError
from .gitport import DisclosureCommitter, GitPort
from .partition import PartitionState
from .paths import DISCLOSURE_SUFFIX, HELDOUT_MANIFEST_DIR

__all__ = [
    "HeldoutRecords",
    "MeasurementStatus",
    "append_disclosure_event",
    "assess_measurement",
    "authorize_corpus_access",
    "disclosure_path",
    "launch_heldout_access",
    "load_disclosure_log",
    "load_heldout_records",
    "manifest_commit",
    "manifest_path",
    "parse_manifest",
    "record_disclosure_event",
    "validate_manifest_target",
]

_ACCESS_EVENTS = frozenset({"CORPUS_ACCESSED", "LABELS_ACCESSED", "RUN_STARTED"})
_MANIFEST_FILE = re.compile(r"(HM-[0-9]{4})\.json")
_DISCLOSURE_FILE = re.compile(r"(HM-[0-9]{4})" + re.escape(DISCLOSURE_SUFFIX))
T = TypeVar("T")


def manifest_path(manifest_id: str) -> str:
    return f"{HELDOUT_MANIFEST_DIR}/{manifest_id}.json"


def disclosure_path(manifest_id: str) -> str:
    return f"{HELDOUT_MANIFEST_DIR}/{manifest_id}{DISCLOSURE_SUFFIX}"


def parse_manifest(raw: bytes) -> HeldoutEvalManifestV1:
    try:
        return load_model(HeldoutEvalManifestV1, raw)
    except (ValidationError, ValueError):
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "manifest_schema") from None


def manifest_commit(git: GitPort, manifest_id: str, current: bytes) -> str:
    """The commit that first added the manifest; any later byte change voids pre-registration."""
    versions = git.file_history(manifest_path(manifest_id), all_refs=True)
    if not versions:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "uncommitted")
    first_commit, first_bytes = versions[0]
    if any(raw != first_bytes for _, raw in versions) or current != first_bytes:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "manifest_mutated")
    if not all(git.is_ancestor(first_commit, commit) for commit, _ in versions[1:]):
        # added independently on diverged refs: no single pre-registration commit
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "manifest_commit_ambiguous")
    return first_commit


def _parse_lines(raw: bytes) -> tuple[DisclosureEventV1, ...]:
    events = []
    for line in raw.decode("utf-8").splitlines():
        if line.strip():
            events.append(load_model(DisclosureEventV1, line.encode("utf-8")))
    if [e.seq for e in events] != list(range(1, len(events) + 1)):
        raise ValueError("seq must be contiguous from 1")
    return tuple(events)


def load_disclosure_log(git: GitPort, manifest_id: str, current: bytes) -> tuple[DisclosureEventV1, ...]:
    """Parse the log; every version committed on any ref must be a line prefix of ``current``.

    Prefix-of-current for every version also makes the versions mutually consistent, independent of
    the order git reports diverged refs in. A row that any ref ever held and ``current`` lost or
    altered (deleted row, edited ``commit`` field, overwritten log, deleted file) is a rewrite.
    """
    current_lines = current.splitlines()
    try:
        for _, raw in git.file_history(disclosure_path(manifest_id), all_refs=True):
            old_lines = raw.splitlines()
            if current_lines[: len(old_lines)] != old_lines:
                raise SelfEvolutionError("HELDOUT:DISCLOSURE_LOG_REWRITTEN", "history")
        return _parse_lines(current)
    except (ValidationError, ValueError):
        raise SelfEvolutionError("HELDOUT:DISCLOSURE_LOG_REWRITTEN", "unparsable") from None


def validate_manifest_target(manifest: HeldoutEvalManifestV1, state: PartitionState) -> None:
    """The target must be a registered, identity-exact ``heldout_frozen`` record never exposed to dev."""
    record = state.records.get(manifest.target.key)
    if record is None or (
        record.origin.repo_id, record.origin.revision, record.tree_digest
    ) != (manifest.target.repo_id, manifest.target.revision, manifest.target.tree_digest):
        raise SelfEvolutionError("WIKI:TARGET_UNRESOLVED", "manifest_target")
    if state.ever_dev(record.key):
        raise SelfEvolutionError("HELDOUT:TARGET_EVER_DEV", "ever_dev")
    if record.partition != "heldout_frozen":
        raise SelfEvolutionError("WIKI:TARGET_UNRESOLVED", "not_heldout_frozen")


@dataclass(frozen=True)
class MeasurementStatus:
    generalization: str  # "preregistered_heldout" | "exploratory"
    codes: tuple[str, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class HeldoutRecords:
    """Every held-out manifest / disclosure log the repository has ever held (§5.10 rule 2).

    Built from the working tree **and** every path ever committed under the manifest directory, so a
    manifest or log that a caller omits, deletes or renames is still seen (a deleted log then fails
    the append-only check). ``stray`` lists names in the directory that look like held-out records but
    match neither file form; their presence makes the set unresolved (fail closed). ``dirty`` lists
    the ids whose manifest or disclosure working copy differs from HEAD (git status, untracked and
    ignored included): such a record is not provably the committed one.
    """

    ids: frozenset[str]
    manifest_versions: Mapping[str, tuple[bytes, ...]]  # committed versions, then the working copy
    current_manifests: Mapping[str, bytes]  # working copy only
    current_disclosures: Mapping[str, bytes]  # working copy only (absent → b"")
    stray: tuple[str, ...]
    dirty: frozenset[str] = frozenset()


def _read(root: Path, relative: str) -> bytes | None:
    path = Path(root) / relative
    return path.read_bytes() if path.is_file() else None


def load_heldout_records(root: Path, git: GitPort) -> HeldoutRecords:
    """Enumerate the trusted full set: working-tree files ∪ every committed path (never a caller list)."""
    base = Path(root) / HELDOUT_MANIFEST_DIR
    names = {path.name for path in base.iterdir()} if base.is_dir() else set()
    prefix = HELDOUT_MANIFEST_DIR + "/"
    stray: set[str] = set()
    dirty_names: set[str] = set()
    for paths, collected in ((git.committed_paths(HELDOUT_MANIFEST_DIR), names),
                             (git.dirty_paths(HELDOUT_MANIFEST_DIR), dirty_names)):
        for path in paths:
            if not path.startswith(prefix) or "/" in path[len(prefix):]:
                stray.add(path)
                continue
            collected.add(path[len(prefix):])
    names |= dirty_names
    ids: set[str] = set()
    dirty: set[str] = set()
    for name in names:
        match = _MANIFEST_FILE.fullmatch(name) or _DISCLOSURE_FILE.fullmatch(name)
        if match:
            ids.add(match.group(1))
            if name in dirty_names:
                dirty.add(match.group(1))
        elif name.startswith("HM-") or name.endswith((".json", ".jsonl")):
            stray.add(name)
    versions: dict[str, tuple[bytes, ...]] = {}
    manifests: dict[str, bytes] = {}
    disclosures: dict[str, bytes] = {}
    for manifest_id in ids:
        current = _read(root, manifest_path(manifest_id))
        committed = [raw for _, raw in git.file_history(manifest_path(manifest_id), all_refs=True) if raw]
        versions[manifest_id] = (*committed, *((current,) if current is not None else ()))
        if current is not None:
            manifests[manifest_id] = current
        disclosures[manifest_id] = _read(root, disclosure_path(manifest_id)) or b""
    return HeldoutRecords(frozenset(ids), versions, manifests, disclosures, tuple(sorted(stray)),
                          frozenset(dirty))


def _target_closure(state: PartitionState, target: HeldoutTargetV1) -> frozenset[str]:
    """§5.9 identity closure of a manifest target: key, same origin repo, same tree digest, lineage."""
    matches = [
        record.key for record in state.records.values()
        if record.key == target.key or record.origin.repo_id == target.repo_id
        or record.tree_digest == target.tree_digest
    ]
    if not matches:
        raise SelfEvolutionError("WIKI:TARGET_UNRESOLVED", "manifest_target")
    return state.closure(matches)


def _same_target(records: HeldoutRecords, other_id: str, closure: frozenset[str], state: PartitionState) -> bool:
    """Whether any version of ``other_id`` names a target in ``closure``; unresolvable → raise."""
    versions = records.manifest_versions.get(other_id, ())
    if not versions:  # a disclosure log with no manifest anywhere: its target is unknown
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "orphan_disclosure")
    related = False
    for raw in versions:
        parsed = parse_manifest(raw)
        if parsed.manifest_id != other_id:
            raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "manifest_id")
        related = related or bool(_target_closure(state, parsed.target) & closure)
    return related


def _same_commit(git: GitPort, left: str, right: str) -> bool:
    return left == right or (git.is_ancestor(left, right) and git.is_ancestor(right, left))


def _run_binding_reasons(run: SealedRunManifestV1, manifest: HeldoutEvalManifestV1, git: GitPort) -> set[str]:
    """The run must be the pre-registered measurement: a pinned arm, the manifest target and unit."""
    reasons: set[str] = set()
    if not any(_same_commit(git, run.impl_revision, arm.impl_revision) for arm in manifest.selection.arms):
        reasons.add("run_impl_revision_unbound")
    target = manifest.target
    if (run.origin.repo_id, run.origin.revision, run.tree_digest) != (
        target.repo_id, target.revision, target.tree_digest
    ):
        reasons.add("run_target_mismatch")
    if run.experiment_unit_id != manifest.experiment_unit_id:
        reasons.add("run_unit_mismatch")
    return reasons


def assess_measurement(
    *,
    root: Path,
    manifest_id: str,
    run: SealedRunManifestV1 | None,
    state: PartitionState,
    git: GitPort,
) -> MeasurementStatus:
    """Decide whether one held-out measurement is pre-registered (§5.10 rules 1–3).

    The manifest / disclosure set is read from the repository (``load_heldout_records``), never taken
    from the caller. Prior access is judged per target identity closure (§5.9), across every manifest
    that ever named a related target; an unresolvable record in the set voids pre-registration.
    Refusals that forbid the measurement altogether (``TARGET_EVER_DEV``, invalid partition, no
    manifest) raise; anything that only voids pre-registration returns ``exploratory`` with its code.
    """
    records = load_heldout_records(root, git)
    current = records.current_manifests.get(manifest_id)
    if current is None:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "no_manifest")
    manifest = parse_manifest(current)
    if manifest.manifest_id != manifest_id:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "manifest_id")
    validate_manifest_target(manifest, state)
    codes: set[str] = set()
    reasons: set[str] = set()
    try:
        commit = manifest_commit(git, manifest_id, current)
    except SelfEvolutionError as error:
        return MeasurementStatus("exploratory", (error.code,), (error.detail,))

    closure = _target_closure(state, manifest.target)
    if records.stray:
        codes.add("HELDOUT:NOT_PREREGISTERED")
        reasons.add("heldout_set_unresolved")
    target_events: list[tuple[str, DisclosureEventV1]] = []
    for other_id in sorted(records.ids):
        try:
            if other_id != manifest_id and not _same_target(records, other_id, closure, state):
                continue
        except SelfEvolutionError:
            codes.add("HELDOUT:NOT_PREREGISTERED")
            reasons.add("heldout_set_unresolved")
            continue
        if other_id in records.dirty:  # never "no prior access" from a record HEAD does not hold
            codes.add("HELDOUT:NOT_PREREGISTERED")
            reasons.add("heldout_record_uncommitted")
        try:
            events = load_disclosure_log(git, other_id, records.current_disclosures.get(other_id, b""))
        except SelfEvolutionError as error:
            codes.add(error.code)
            reasons.add("disclosure_rewritten")
            continue
        target_events.extend((other_id, event) for event in events)

    for _, event in target_events:
        if event.event in _ACCESS_EVENTS and not git.is_ancestor(commit, event.commit):
            codes.add("HELDOUT:NOT_PREREGISTERED")
            reasons.add("access_before_manifest")

    ref = run.heldout_manifest_ref if run else None
    if (
        run is None or ref is None or run.launch_commit is None
        or (ref.manifest_id, ref.digest) != (manifest_id, model_digest(manifest))
        or not git.is_ancestor(commit, ref.commit) or not git.is_ancestor(ref.commit, commit)
        or not git.is_ancestor(commit, run.launch_commit)
    ):
        codes.add("HELDOUT:NOT_PREREGISTERED")
        reasons.add("run_not_bound")
    else:
        binding = _run_binding_reasons(run, manifest, git)
        if binding:
            codes.add("HELDOUT:NOT_PREREGISTERED")
            reasons |= binding
        own = [event for mid, event in target_events if mid == manifest_id]
        started = [e for e in own if e.event == "RUN_STARTED" and e.run_id == run.run_id]
        disclosed = [e.seq for e in own if e.event == "RESULTS_DISCLOSED"]
        if not started:
            codes.add("HELDOUT:NOT_PREREGISTERED")
            reasons.add("run_not_recorded")
        else:
            first = min(started, key=lambda e: e.seq)
            if disclosed and min(disclosed) < first.seq:
                reasons.add("single_use_reused")  # SINGLE_USE: after disclosure only exploratory
            if any(
                mid != manifest_id and e.event == "RESULTS_DISCLOSED"
                and not (git.is_ancestor(first.commit, e.commit) and not git.is_ancestor(e.commit, first.commit))
                for mid, e in target_events
            ):
                reasons.add("target_results_disclosed")  # rule 3: the target was already disclosed
    generalization = "exploratory" if codes or reasons else "preregistered_heldout"
    return MeasurementStatus(generalization, tuple(sorted(codes)), tuple(sorted(reasons)))


def authorize_corpus_access(
    *, manifest_id: str, manifest: bytes | None, state: PartitionState, git: GitPort
) -> HeldoutEvalManifestV1:
    """Launcher gate: a committed, unmodified manifest for a never-dev ``heldout_frozen`` target."""
    if manifest is None:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "no_manifest")
    parsed = parse_manifest(manifest)
    if parsed.manifest_id != manifest_id:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "manifest_id")
    validate_manifest_target(parsed, state)
    manifest_commit(git, manifest_id, manifest)
    return parsed


def _disclosure_file(root: Path, manifest_id: str) -> Path:
    base = (Path(root) / HELDOUT_MANIFEST_DIR).resolve()
    target = (Path(root) / disclosure_path(manifest_id)).resolve()
    if target.parent != base or not target.name.endswith(DISCLOSURE_SUFFIX):
        raise ValueError("disclosure path escapes the held-out manifest directory")
    return target


def append_disclosure_event(root: Path, manifest_id: str, event: DisclosureEventV1) -> None:
    path = _disclosure_file(root, manifest_id)
    existing = path.read_bytes() if path.is_file() else b""
    try:
        events = _parse_lines(existing)
    except (ValidationError, ValueError):
        raise SelfEvolutionError("HELDOUT:DISCLOSURE_LOG_REWRITTEN", "unparsable") from None
    if event.seq != len(events) + 1:
        raise SelfEvolutionError("HELDOUT:DISCLOSURE_LOG_REWRITTEN", "seq")
    with path.open("ab") as handle:
        handle.write(canonical_json_bytes(event.model_dump(mode="json")) + b"\n")


def record_disclosure_event(
    *, root: Path, manifest_id: str, event: DisclosureEventV1, git: GitPort, committer: DisclosureCommitter
) -> str:
    """Append ``event`` and commit the log atomically; return the commit that holds it.

    A worktree-only row is never accepted as "access recorded": the record must be clean against
    HEAD before the append, consistent with every ref's history, and committed (only this path)
    afterwards with exactly the bytes written. Any failure raises; the corpus is then not served,
    and a row left uncommitted keeps every assessment of the target fail-closed until a human
    commits or resolves it.
    """
    relative = disclosure_path(manifest_id)
    dirty = set(git.dirty_paths(HELDOUT_MANIFEST_DIR))
    if relative in dirty or manifest_path(manifest_id) in dirty:
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "record_uncommitted")
    path = _disclosure_file(root, manifest_id)
    load_disclosure_log(git, manifest_id, path.read_bytes() if path.is_file() else b"")
    append_disclosure_event(root, manifest_id, event)
    written = path.read_bytes()
    commit = ""
    try:
        commit = committer.commit_disclosure(
            relative, f"heldout: record {manifest_id} disclosure seq {event.seq} ({event.event})"
        )
        committed = (commit, written) in git.file_history(relative, all_refs=True)
        clean = relative not in git.dirty_paths(HELDOUT_MANIFEST_DIR)
    except (RuntimeError, OSError):
        committed = clean = False
    if not (committed and clean):
        raise SelfEvolutionError("HELDOUT:NOT_PREREGISTERED", "disclosure_not_committed")
    return commit


def launch_heldout_access(
    *,
    root: Path,
    manifest_id: str,
    manifest: bytes | None,
    event: DisclosureEventV1,
    state: PartitionState,
    git: GitPort,
    committer: DisclosureCommitter,
    corpus_provider: Callable[[], T],
) -> T:
    """The only held-out corpus/label path: authorize, record **and commit** the event, then access."""
    if event.event not in _ACCESS_EVENTS:
        raise ValueError("launcher records access events only")
    authorize_corpus_access(manifest_id=manifest_id, manifest=manifest, state=state, git=git)
    record_disclosure_event(root=root, manifest_id=manifest_id, event=event, git=git, committer=committer)
    return corpus_provider()
