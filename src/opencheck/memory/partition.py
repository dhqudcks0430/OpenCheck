"""Target partition and lineage file (``target-partition-v1``, spec §5.9, S-B2).

Identity is (origin.repo_id, origin.revision, tree_digest), never the slug. Held-out status
propagates through the identity component (same ``repo_id`` or same ``tree_digest``) and through
``derived_from`` (most restrictive partition wins). The ``ever_dev`` / ``ever_heldout`` flags are
recomputed from the append-only history; the history itself is checked against committed git
history (a row's effective commit is the commit in which it first appeared, derived from git, not
from the value the row claims). Every unresolved case fails closed.

``ever_dev`` is a positive existence search that does not depend on the partition's path: every blob
that a commit on any ref or reflog adds or modifies, at any path (``GitPort.content_versions``, read on
the real object graph — replace refs and grafts ignored), is read when it **parses as a partition**, so a
``git mv`` of the partition followed by a dev classification on another ref is still an exposure.

A blob is a partition exactly when the production loader (``load_model(TargetPartitionV1, ...)``, the
same parser and schema validation ``load_partition_state`` applies) accepts it — the whole blob, or, in
a JSONL stream (every non-blank line opens a JSON object), any one line of it. Every other blob is
**not a partition and is ignored**: text that mentions the marker (source, Markdown, the JSON Schema),
ordinary JSONL, and a damaged, truncated or schema-invalid partition alike. There is no "looks like a damaged partition"
state, so no heuristic shape check and no path-dependent classification.

Why ignoring an unparsable blob is safe: ``ever_dev`` asks whether the system ever *validly* classified
the target as dev. A classification the system can honour is a valid partition document, and every
valid partition ever committed — any ref, reflog, path or commit, on the real object graph — is found
by this exhaustive parse. A damaged blob was never honoured as a classification by any reader (the
loader rejects it), so it classifies nothing. Removing the *valid* dev blob itself needs a force rewrite
of every ref and reflog plus gc (the residual below). Separately, any history overlay reported by
``GitPort.graph_overlays`` (replace refs, grafts, shallow) is *unresolved* — the object graph may be
masked or incomplete — so ``ever_dev`` is True for every target (fail closed).

Residual (git-local limit): this closes every *detectable* git-content manipulation — deletion,
forgery, another ref, rename or copy, evil merge, a reflog-only commit and a replace/graft overlay. A
force rewrite of the **whole** history that removes the dev commit itself from every ref and reflog
(then gc) leaves nothing to find; that is covered by the §5.7 trust boundary ("manifest·disclosure·
partition은 사람 커밋으로만 변경") plus branch protection (§5.8-3), a roadmap residual.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from pydantic import ValidationError

from .contracts import (
    HELDOUT_PARTITIONS,
    OriginV1,
    TargetPartitionV1,
    TargetRecordV1,
    load_model,
)
from .errors import SelfEvolutionError
from .gitport import GitPort
from .paths import PARTITION_FILE

__all__ = [
    "PartitionState",
    "Resolution",
    "load_partition_state",
    "parse_partition",
]


def parse_partition(raw: bytes) -> TargetPartitionV1:
    try:
        return load_model(TargetPartitionV1, raw)
    except (ValidationError, ValueError):
        raise SelfEvolutionError("WIKI:TARGET_UNRESOLVED", "partition_schema") from None


@dataclass(frozen=True)
class Resolution:
    record: TargetRecordV1
    closure: frozenset[str]  # every key whose partition constrains this target


@dataclass(frozen=True)
class PartitionState:
    """A validated partition: history intact, no dev re-entry. Only built by ``load_partition_state``."""

    document: TargetPartitionV1
    row_commits: Mapping[tuple[str, int], str]
    git: GitPort = field(repr=False)
    ref_versions: tuple[tuple[str, TargetPartitionV1], ...] = field(repr=False)  # any ref/path/reflog
    refs_unresolved: bool  # a history overlay exists (replace refs, grafts, shallow): possibly masked dev

    @property
    def records(self) -> dict[str, TargetRecordV1]:
        return {record.key: record for record in self.document.targets}

    # -- identity -------------------------------------------------------------------------
    def _component(self, key: str) -> set[str]:
        records = self.records
        seen = {key}
        frontier = [key]
        while frontier:
            current = records[frontier.pop()]
            for other in records.values():
                if other.key in seen:
                    continue
                if (other.origin.repo_id == current.origin.repo_id
                        or other.tree_digest == current.tree_digest):
                    seen.add(other.key)
                    frontier.append(other.key)
        return seen

    def closure(self, keys: Iterable[str]) -> frozenset[str]:
        """Identity components plus transitive ``derived_from`` ancestors (and their components)."""
        records = self.records
        result: set[str] = set()
        frontier = list(keys)
        while frontier:
            key = frontier.pop()
            if key in result:
                continue
            if key not in records:
                raise SelfEvolutionError("WIKI:LINEAGE_UNRESOLVED", "derived_from")
            for member in self._component(key):
                if member not in result:
                    result.add(member)
                    frontier.extend(records[member].derived_from)
        return frozenset(result)

    def resolve(self, origin: OriginV1, tree_digest: str) -> Resolution:
        """Resolve a run/artifact identity to a **dev** record, or fail closed (§5.9, T-B15)."""
        records = self.records
        candidates = [
            r for r in records.values() if r.origin == origin or r.tree_digest == tree_digest
        ]
        if not candidates:
            raise SelfEvolutionError("WIKI:TARGET_UNRESOLVED", "unregistered")
        closure = self.closure(r.key for r in candidates)
        if any(records[key].partition in HELDOUT_PARTITIONS for key in closure):
            raise SelfEvolutionError("WIKI:TARGET_NOT_DEV", "heldout_identity")
        exact = [r for r in candidates if r.origin == origin and r.tree_digest == tree_digest]
        if len(exact) != 1:
            raise SelfEvolutionError("WIKI:TARGET_UNRESOLVED", "identity_mismatch")
        return Resolution(record=exact[0], closure=closure)

    def resolve_key(self, key_or_slug: str) -> TargetRecordV1 | None:
        """Display-name lookup (slug or alias) for registry/PITFALLS source tokens only."""
        for record in self.document.targets:
            if key_or_slug in {record.key, record.slug, *record.aliases}:
                return record
        return None

    # -- one-way rules ------------------------------------------------------------------
    def move_commit(self, record: TargetRecordV1) -> str | None:
        """For an ``ever_heldout`` record now dev: the commit of its held-out → dev move."""
        last_heldout = max(
            (i for i, row in enumerate(record.history) if row.partition in HELDOUT_PARTITIONS),
            default=None,
        )
        if last_heldout is None:
            return None
        for index in range(last_heldout + 1, len(record.history)):
            if record.history[index].partition == "dev":
                return self.row_commits[(record.key, index)]
        return None

    def produced_after_moves(self, closure: Iterable[str], sealed_at: str) -> bool:
        """§5.9 ``ever_heldout`` rule: an artifact is admissible only if sealed strictly after every move."""
        records = self.records
        for key in closure:
            moved_at = self.move_commit(records[key])
            if moved_at is None:
                continue
            strictly_after = self.git.is_ancestor(moved_at, sealed_at) and not self.git.is_ancestor(
                sealed_at, moved_at
            )
            if not strictly_after:
                return False
        return True

    def ref_dev_exposures(self, key: str) -> tuple[tuple[str, str], ...]:
        """``(commit, key)`` on any ref where a partition version classified ``key``'s closure as dev."""
        records = self.records
        return _ref_dev_exposures([records[k] for k in self.closure([key])], self.ref_versions)

    def ever_dev(self, key: str) -> bool:
        """Effective ``ever_dev``: own history, identity component, a ``derived_from`` ancestor, or a dev
        classification of that identity closure in any committed version on any ref (fail closed)."""
        records = self.records
        if self.refs_unresolved:
            return True
        if any(_own_ever_dev(records[k]) for k in self.closure([key])):
            return True
        return bool(self.ref_dev_exposures(key))


def _own_ever_dev(record: TargetRecordV1) -> bool:
    return any(row.partition == "dev" for row in record.history)


def _own_ever_heldout(record: TargetRecordV1) -> bool:
    return any(row.partition in HELDOUT_PARTITIONS for row in record.history)


def _shows_dev(record: TargetRecordV1) -> bool:
    """Any dev signal in one version (row, current partition or flag): inconsistent rows count too."""
    return record.partition == "dev" or record.ever_dev or _own_ever_dev(record)


def _labels(record: TargetRecordV1) -> set[str]:
    return {record.key, record.slug, *record.aliases}


def _ref_dev_exposures(
    seeds: Iterable[TargetRecordV1], versions: Iterable[tuple[str, TargetPartitionV1]]
) -> tuple[tuple[str, str], ...]:
    """Positive search: ``(commit, key)`` per version (any ref) where a closure record was classified dev.

    The closure is a fixed point across *all* versions: a record matches when it shares a label
    (key·slug·alias), the origin repository or the tree digest with the closure; a match adds its own
    identity and its ``derived_from`` ancestors (as labels). Descendants are not pulled in (§5.9: only
    records derived *from* an ``ever_dev`` target inherit it).
    """
    versions = tuple(versions)
    documents = list({id(document): document for _, document in versions}.values())  # one per blob
    labels: set[str] = set()
    repos: set[str] = set()
    trees: set[str] = set()

    def matches(record: TargetRecordV1) -> bool:
        return bool(_labels(record) & labels) or record.origin.repo_id in repos or record.tree_digest in trees

    def absorb(record: TargetRecordV1) -> None:
        labels.update(_labels(record), record.derived_from)
        repos.add(record.origin.repo_id)
        trees.add(record.tree_digest)

    for seed in seeds:
        absorb(seed)
    while True:
        size = (len(labels), len(repos), len(trees))
        for document in documents:
            for record in document.targets:
                if matches(record):
                    absorb(record)
        if (len(labels), len(repos), len(trees)) == size:
            break
    exposed = {
        id(document): {record.key for record in document.targets if matches(record) and _shows_dev(record)}
        for document in documents
    }
    exposures = {(commit, key) for commit, document in versions for key in exposed[id(document)]}
    return tuple(sorted(exposures))


def _immutable_prefix(old: TargetRecordV1, new: TargetRecordV1) -> bool:
    return (
        old.origin == new.origin
        and old.tree_digest == new.tree_digest
        and new.history[: len(old.history)] == old.history
        and new.aliases[: len(old.aliases)] == old.aliases
        and new.derived_from[: len(old.derived_from)] == old.derived_from
    )


def _check_append_only(
    versions: list[tuple[str, TargetPartitionV1]], current: TargetPartitionV1
) -> dict[tuple[str, int], str]:
    """Every committed version's records survive as prefixes; returns each row's first commit."""
    row_commits: dict[tuple[str, int], str] = {}
    chain = [*versions, ("", current)]
    for index, (commit, document) in enumerate(chain):
        records = {r.key: r for r in document.targets}
        if index:
            previous = {r.key: r for r in chain[index - 1][1].targets}
            for key, old in previous.items():
                if key not in records or not _immutable_prefix(old, records[key]):
                    raise SelfEvolutionError("WIKI:PARTITION_HISTORY_REWRITTEN", "history")
        for key, record in records.items():
            for row_index in range(len(record.history)):
                if (key, row_index) in row_commits:
                    continue
                if not commit:  # only in the working copy: not an effective (committed) change
                    raise SelfEvolutionError("WIKI:PARTITION_HISTORY_REWRITTEN", "uncommitted")
                row_commits[(key, row_index)] = commit
    return row_commits


def _check_flags(document: TargetPartitionV1) -> None:
    for record in document.targets:
        if (
            record.ever_dev != _own_ever_dev(record)
            or record.ever_heldout != _own_ever_heldout(record)
            or record.partition != record.history[-1].partition
        ):
            raise SelfEvolutionError("WIKI:PARTITION_HISTORY_REWRITTEN", "flags")


def _check_no_dev_reentry(state: PartitionState) -> None:
    """§5.9 one-way: no held-out row may follow a dev exposure of the same identity closure."""
    records = state.records
    for record in records.values():
        own_dev = [i for i, row in enumerate(record.history) if row.partition == "dev"]
        heldout_rows = [
            i for i, row in enumerate(record.history) if row.partition in HELDOUT_PARTITIONS
        ]
        if own_dev and any(h > min(own_dev) for h in heldout_rows):
            raise SelfEvolutionError("WIKI:PARTITION_DEV_REENTRY", "own_history")
        exposures = [
            state.row_commits[(other, i)]
            for other in state.closure([record.key])
            if other != record.key
            for i, row in enumerate(records[other].history)
            if row.partition == "dev"
        ]
        for h in heldout_rows:
            held_at = state.row_commits[(record.key, h)]
            if any(state.git.is_ancestor(exposed_at, held_at) for exposed_at in exposures):
                raise SelfEvolutionError("WIKI:PARTITION_DEV_REENTRY", "related_identity")
        if not heldout_rows:
            continue
        # Any ref: a dev classification of this identity closure that is not provably at-or-after the
        # held-out row is a re-entry — e.g. dev on a branch forked from a common base while this branch
        # registers the same target held-out. In the held-out row's own commit, another record's dev
        # classification is a re-entry too; this record's own row order there is ``own_history``'s.
        ref_exposures = state.ref_dev_exposures(record.key)
        for h in heldout_rows:
            held_at = state.row_commits[(record.key, h)]
            for exposed_at, exposed_key in ref_exposures:
                if not state.git.is_ancestor(held_at, exposed_at) or (
                    exposed_key != record.key and state.git.is_ancestor(exposed_at, held_at)
                ):
                    raise SelfEvolutionError("WIKI:PARTITION_DEV_REENTRY", "any_ref")


_MARKER = "target-partition-v1"
# Any of the marker's characters (t a r g e - p i o n v 1) as a JSON \u00XX escape.
_MARKER_ESCAPE = re.compile(rb"\\u00(?:74|61|72|67|65|2[dD]|70|69|6[eEfF]|76|31)")


def _spells_marker(raw: bytes) -> bool:
    """Sound prefilter: every valid partition spells its ``schema`` marker, literally or with escaped
    characters (every JSON spelling of it). A blob that does not cannot parse as a partition."""
    return _MARKER.encode() in raw or (b"\\u00" in raw and _MARKER_ESCAPE.search(raw) is not None)


def _parse_or_none(raw: bytes) -> TargetPartitionV1 | None:
    try:
        return load_model(TargetPartitionV1, raw)
    except (ValidationError, ValueError):
        return None


def _partitions_in(raw: bytes) -> tuple[TargetPartitionV1, ...]:
    """The partitions a blob holds by the production loader: the whole blob, else — for a JSONL stream
    (every non-blank line opens a JSON object) — each line that parses on its own, whatever its
    neighbours hold. Anything that does not parse is no partition (ignored, never unresolved); a JSON
    line embedded in other text (a Markdown or source example) is not read."""
    whole = _parse_or_none(raw)
    if whole is not None:
        return (whole,)
    lines = [line for line in raw.splitlines() if line.strip()]
    if not all(line.lstrip().startswith(b"{") for line in lines):
        return ()
    return tuple(document for line in lines if _spells_marker(line)
                 if (document := _parse_or_none(line)) is not None)


def _partition_versions(git: GitPort) -> tuple[tuple[tuple[str, TargetPartitionV1], ...], bool]:
    """Every committed partition on any ref/reflog at any path, plus whether a history overlay exists.

    Classification is a pure function of the blob bytes (the cache key): path plays no part."""
    parsed: dict[bytes, tuple[TargetPartitionV1, ...]] = {}
    versions: dict[tuple[str, int], tuple[str, TargetPartitionV1]] = {}
    unresolved = bool(git.graph_overlays())  # a masked or incomplete object graph: possibly dev
    for commit, _, raw in git.content_versions(_spells_marker):
        if raw not in parsed:
            parsed[raw] = _partitions_in(raw)
        for document in parsed[raw]:
            versions.setdefault((commit, id(document)), (commit, document))
    return tuple(versions.values()), unresolved


def load_partition_state(current: bytes, git: GitPort, path: str = PARTITION_FILE) -> PartitionState:
    """Parse, verify append-only history against git, recompute flags and reject dev re-entry.

    ``PARTITION_HISTORY_REWRITTEN`` and ``PARTITION_DEV_REENTRY`` invalidate the whole file: the
    caller must stop every bundle and every held-out evaluation (fail closed, owner action).
    """
    document = parse_partition(current)
    versions: list[tuple[str, TargetPartitionV1]] = []
    for commit, raw in git.file_history(path):
        if not raw:
            raise SelfEvolutionError("WIKI:PARTITION_HISTORY_REWRITTEN", "deleted")
        try:
            versions.append((commit, load_model(TargetPartitionV1, raw)))
        except (ValidationError, ValueError):
            raise SelfEvolutionError("WIKI:PARTITION_HISTORY_REWRITTEN", "unparsable") from None
    row_commits = _check_append_only(versions, document)  # rewrite check: HEAD ancestry only
    _check_flags(document)
    ref_versions, refs_unresolved = _partition_versions(git)  # ever_dev: any ref, any path
    state = PartitionState(document=document, row_commits=row_commits, git=git,
                           ref_versions=ref_versions, refs_unresolved=refs_unresolved)
    for record in document.targets:  # every derived_from key must exist
        state.closure([record.key])
    _check_no_dev_reentry(state)
    return state
