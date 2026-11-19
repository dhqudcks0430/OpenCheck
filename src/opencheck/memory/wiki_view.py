"""The dev-allowed Wiki view — the only Wiki the Consolidator sees (spec §5.5, S-B9).

* recipes: every authority recipe (target-neutral product data, ④);
* PITFALLS: only items whose every source **positively** resolves to dev lineage (fail closed);
  unregistered / unresolved / held-out / unknown-origin / contaminated items are dropped whole
  (only the count is kept as host metadata);
* registry: never ``registry.json`` / README / unit files — a projection
  ``{id, status, changed_vars, verdict, lessons}`` of dev units only (held-out ids omitted).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .authority import AuthorityTree, authority_digest, parse_pitfalls
from .contamination import HeldoutIdentifiers, unit_partition
from .contracts import (
    DevWikiViewV1,
    PitfallViewItemV1,
    RecipeViewItemV1,
    RegistryViewItemV1,
)
from .errors import SelfEvolutionError
from .partition import PartitionState
from .paths import AUTHORITY_PITFALLS, AUTHORITY_RECIPES_DIR

__all__ = ["DevWikiViewMeta", "build_dev_wiki_view", "dev_run_ids", "dev_unit_ids"]

_EXP_ID = re.compile(r"EXP-[0-9]{4}")
_SOURCE_SEPARATOR = re.compile(r"[\s·]+")


@dataclass(frozen=True)
class DevWikiViewMeta:
    """Host metadata only — never a model input."""

    excluded_pitfalls: int
    excluded_units: int
    authority_snapshot_digest: str


def dev_unit_ids(
    registry_units: Iterable[Mapping[str, Any]],
    state: PartitionState,
    proven_units: frozenset[str] = frozenset(),
) -> frozenset[str]:
    return frozenset(
        unit["id"] for unit in registry_units
        if isinstance(unit.get("id"), str) and unit_partition(unit, state, proven_units) == "dev"
    )


def dev_run_ids(registry_units: Iterable[Mapping[str, Any]], dev_units: frozenset[str]) -> frozenset[str]:
    """Run ids recorded only under dev units (a run also listed by any other unit is not dev)."""
    dev: set[str] = set()
    other: set[str] = set()
    for unit in registry_units:
        runs = {run for run in unit.get("run_ids") or () if isinstance(run, str)}
        (dev if unit.get("id") in dev_units else other).update(runs)
    return frozenset(dev - other)


def _reference_is_dev(
    reference: str, dev_units: frozenset[str], dev_runs: frozenset[str], state: PartitionState
) -> bool:
    if _EXP_ID.fullmatch(reference):
        return reference in dev_units
    if reference in dev_runs:
        return True
    record = state.resolve_key(reference)
    if record is None:
        return False  # unregistered / unresolved
    try:
        closure = state.closure([record.key])
    except SelfEvolutionError:
        return False
    records = state.records
    return all(records[k].partition == "dev" and not records[k].ever_heldout for k in closure)


def _source_is_dev(
    token: str,
    dev_units: frozenset[str],
    state: PartitionState,
    dev_runs: frozenset[str] = frozenset(),
) -> bool:
    """Fail closed (§5.5): a source is dev only when it consists of references that each resolve,
    positively, to dev lineage — a dev unit's EXP-id, a dev-only run id, or a registered target whose
    whole identity closure is dev and never held-out. Anything unregistered, unresolved, held-out or of
    unknown origin (free-text document references included) is not dev, and the item is excluded."""
    references = [ref for ref in _SOURCE_SEPARATOR.split(token.strip()) if ref]
    return bool(references) and all(
        _reference_is_dev(ref, dev_units, dev_runs, state) for ref in references
    )


def build_dev_wiki_view(
    tree: AuthorityTree,
    state: PartitionState,
    registry_units: Iterable[Mapping[str, Any]],
    identifiers: HeldoutIdentifiers,
    proven_units: frozenset[str] = frozenset(),
) -> tuple[DevWikiViewV1, DevWikiViewMeta]:
    units = list(registry_units)
    dev_units = dev_unit_ids(units, state, proven_units)
    dev_runs = dev_run_ids(units, dev_units)

    recipes = tuple(
        RecipeViewItemV1(vuln_class=path.rsplit("/", 1)[-1][: -len(".json")], text=tree[path].decode("utf-8"))
        for path in sorted(tree)
        if path.startswith(AUTHORITY_RECIPES_DIR + "/")
    )

    pitfalls: list[PitfallViewItemV1] = []
    excluded_pitfalls = 0
    _, items = parse_pitfalls(tree.get(AUTHORITY_PITFALLS, b"").decode("utf-8"))
    for item in items:
        admissible = (
            item.sources is not None
            and all(_source_is_dev(token, dev_units, state, dev_runs) for token in item.sources)
            and not identifiers.hits(f"{item.id} {item.section} {item.body}")
        )
        if admissible:
            pitfalls.append(PitfallViewItemV1(id=item.id, section=item.section, text=item.body))
        else:
            excluded_pitfalls += 1

    registry: list[RegistryViewItemV1] = []
    excluded_units = 0
    for unit in sorted(units, key=lambda u: str(u.get("id"))):
        if unit.get("id") not in dev_units:
            excluded_units += 1
            continue
        item = RegistryViewItemV1(
            id=unit["id"],
            status=unit["status"],
            changed_vars=tuple(unit.get("changed_vars") or ()),
            verdict=unit.get("verdict"),
            lessons=tuple(unit.get("lessons") or ()),
        )
        if identifiers.hits(json.dumps(item.model_dump(mode="json"), ensure_ascii=False)):
            excluded_units += 1
            continue
        registry.append(item)

    view = DevWikiViewV1(recipes=recipes, pitfalls=tuple(pitfalls), registry=tuple(registry))
    meta = DevWikiViewMeta(excluded_pitfalls, excluded_units, authority_digest(tree))
    return view, meta
