"""Held-out identifier set and the whole-model-input contamination check (spec §5.5, S-B9).

The identifier set itself never enters a model input. A hit refuses the Consolidator call
(``WIKI:INPUT_CONTAMINATED``) and records only the category, never the token (§8).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from .contracts import HELDOUT_PARTITIONS
from .errors import SelfEvolutionError
from .partition import PartitionState

__all__ = ["HeldoutIdentifiers", "check_contamination", "heldout_identifiers", "unit_partition"]

UnitPartition = Literal["dev", "heldout", "unresolved"]


def _unit_targets(unit: Mapping[str, Any]) -> list[str]:
    target = unit.get("target")
    if isinstance(target, str):
        return [target]
    if isinstance(target, list) and all(isinstance(t, str) for t in target):
        return list(target)
    return []


def unit_partition(
    unit: Mapping[str, Any], state: PartitionState, proven_units: frozenset[str] = frozenset()
) -> UnitPartition:
    """Most restrictive partition over a registry unit's targets (display slugs, §5.5).

    A unit is dev only when every target resolves to a dev record and the unit is not itself a
    held-out measurement. For a target that was ever held-out (moved to dev, §5.9) a unit is dev
    only when ``proven_units`` contains it — i.e. the bundler admitted its run under the move rule;
    otherwise it may predate the move and is treated as held-out.
    """
    targets = _unit_targets(unit)
    if unit.get("generalization") == "held-out":
        return "heldout"
    if not targets:
        return "unresolved"
    verdict: UnitPartition = "dev"
    for slug in targets:
        record = state.resolve_key(slug)
        if record is None:
            verdict = "unresolved" if verdict == "dev" else verdict
            continue
        closure = state.closure([record.key])
        records = state.records
        if any(records[k].partition in HELDOUT_PARTITIONS for k in closure):
            return "heldout"
        if any(records[k].ever_heldout for k in closure) and unit.get("id") not in proven_units:
            return "heldout"
    return verdict


@dataclass(frozen=True)
class HeldoutIdentifiers:
    tokens: frozenset[str]  # lower-cased

    def hits(self, text: str) -> bool:
        lowered = text.lower()
        return any(token in lowered for token in self.tokens)


def heldout_identifiers(
    state: PartitionState,
    registry_units: Iterable[Mapping[str, Any]],
    heldout_label_digests: Iterable[str] = (),
    proven_units: frozenset[str] = frozenset(),
) -> HeldoutIdentifiers:
    """Held-out slugs, aliases, origin identifiers, tree digests; held-out unit ids, run ids,
    raw paths; held-out label-manifest digests (§5.5)."""
    tokens: set[str] = set()
    for record in state.document.targets:
        if record.partition in HELDOUT_PARTITIONS:
            tokens.update({record.key, record.slug, *record.aliases})
            tokens.update({record.origin.repo_id, record.origin.revision})
            tokens.update({record.tree_digest, record.tree_digest.split(":", 1)[-1]})
    for unit in registry_units:
        if unit_partition(unit, state, proven_units) == "heldout":
            for key in ("id", "raw_path"):
                if isinstance(unit.get(key), str):
                    tokens.add(unit[key])
            tokens.update(r for r in unit.get("run_ids") or () if isinstance(r, str))
    for digest in heldout_label_digests:
        tokens.update({digest, digest.split(":", 1)[-1]})
    return HeldoutIdentifiers(frozenset(t.lower() for t in tokens if len(t) >= 3))


def check_contamination(model_input: bytes, identifiers: HeldoutIdentifiers) -> None:
    """Fail closed when any held-out identifier occurs anywhere in the serialized model input."""
    if identifiers.hits(model_input.decode("utf-8", errors="replace")):
        raise SelfEvolutionError("WIKI:INPUT_CONTAMINATED", "heldout_identifier")
