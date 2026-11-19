"""L1a deterministic dispatch floor (static-domain-analysis spec §5 L1).

``build_floor`` enumerates one ``WorkUnitV1`` per (served file, threat model) whose facet applies to the
file's language — the complete coverage floor the recon agent and orchestrator may only reorder/augment,
never shrink. The **obligation is the file itself**: a unit with no seed is still fully covered (it goes
to the low-priority residual). Seed loci are a cheap **line-local priority hint**, not a proof — a sink
split across physical lines may carry no seed yet still be the L2 analyst's to find; seed imprecision
only lowers priority, never drops coverage. Pure and deterministic: no LLM, no Joern, no I/O (content is
passed in and checked against the inventory's content hashes).

Scan safety: idioms are loader-rejected for exponential-ReDoS shapes; here each physical line over
``MAX_SCAN_LINE_CHARS`` is left unscanned and the unit is marked ``scan_incomplete`` (never a silent
clean result), bounding polynomial cost. Milestone 1 ships the injection (taint) facet; other facets
register a seed extractor at their milestone — an applicable facet with no extractor fails closed.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from typing import Literal

from pydantic import Field

from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.repo_map import RepoInventoryV1, decode_served
from opencheck.threat_models.loader_v2 import ThreatModelCatalog
from opencheck.threat_models.models_v2 import DOMAIN_FACET, LanguageV2

MAX_SCAN_LINE_CHARS = 2000

PlacementProvenance = Literal["floor", "orchestrator"]
Disposition = Literal["PENDING", "completed", "deferred", "failed", "partial"]


class FloorInputError(ValueError):
    """The passed content is missing or inconsistent with the inventory (fail-closed)."""


class WorkUnitV1(FrozenStrictModel):
    threat_model_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    file: str = Field(min_length=1)
    lang: str = Field(min_length=1)
    seed_loci: tuple[int, ...]  # 1-based physical line numbers where a seed idiom matched (sorted, unique)
    read_scope: tuple[str, ...] = Field(min_length=1)
    scan_incomplete: bool = False  # a line was over the scan cap and left unmatched (not a clean result)
    placement_provenance: PlacementProvenance = "floor"
    disposition: Disposition = "PENDING"

    @property
    def has_seed(self) -> bool:
        return bool(self.seed_loci)


class CoverageFloorV1(FrozenStrictModel):
    """The complete (file, threat_model) obligation set — nothing is silently omitted."""

    units: tuple[WorkUnitV1, ...]
    threat_model_ids: tuple[str, ...]
    served_file_count: int = Field(ge=0)
    residual_count: int = Field(ge=0)  # units with no seed (low priority, still covered)
    uncovered_served: tuple[str, ...] = ()  # served files no threat model's language covers (reported, not dropped)


def _physical_lines(raw: bytes) -> list[str]:
    # The one decode rule (design 01 §4.5), so seed line numbers equal the metered view's line numbers.
    return list(decode_served(raw).lines)


def _taint_seed_scan(entry: LanguageV2, lines: list[str]) -> tuple[tuple[int, ...], bool]:
    facet = entry.discovery.taint
    assert facet is not None
    patterns = [re.compile(idiom) for idiom in facet.sink_idioms]
    hit: set[int] = set()
    incomplete = False
    for n, text in enumerate(lines, start=1):
        if len(text) > MAX_SCAN_LINE_CHARS:
            incomplete = True
            continue
        if any(pattern.search(text) for pattern in patterns):
            hit.add(n)
    return tuple(sorted(hit)), incomplete


_SEED_EXTRACTORS: dict[str, Callable[[LanguageV2, list[str]], tuple[tuple[int, ...], bool]]] = {
    "taint": _taint_seed_scan,
}


def build_floor(
    inventory: RepoInventoryV1,
    contents: Mapping[str, bytes],
    catalog: ThreatModelCatalog,
) -> CoverageFloorV1:
    """Enumerate the complete (served file, threat model) floor with seed loci. Deterministic.

    Every served file's content must be present in ``contents`` and hash-consistent with the inventory;
    a missing or altered file is a :class:`FloorInputError`, never a silently seedless residual.
    """
    served = [e for e in inventory.entries if e.served]
    for entry in served:
        raw = contents.get(entry.path)
        if raw is None:
            raise FloorInputError(f"content missing for served file: {entry.path}")
        if hashlib.sha256(raw).hexdigest() != entry.content_hash:
            raise FloorInputError(f"content hash mismatch for: {entry.path}")

    units: list[WorkUnitV1] = []
    residual = 0
    covered_files: set[str] = set()
    for model_id in sorted(catalog):
        model = catalog[model_id]
        domain = model.meta.domain
        facet_name = DOMAIN_FACET[domain]
        for entry in served:
            lang_entry = model.languages.get(entry.lang or "")
            if lang_entry is None:
                continue  # this threat model does not cover the file's language
            extractor = _SEED_EXTRACTORS.get(facet_name)
            if extractor is None:
                raise NotImplementedError(f"no floor seed extractor for facet {facet_name!r}")
            seeds, incomplete = extractor(lang_entry, _physical_lines(contents[entry.path]))
            residual += 0 if seeds else 1
            covered_files.add(entry.path)
            units.append(WorkUnitV1(
                threat_model_id=model_id, domain=domain, file=entry.path, lang=entry.lang or "",
                seed_loci=seeds, read_scope=(entry.path,), scan_incomplete=incomplete))
    uncovered = tuple(sorted(e.path for e in served if e.path not in covered_files))
    return CoverageFloorV1(
        units=tuple(units), threat_model_ids=tuple(sorted(catalog)),
        served_file_count=len(served), residual_count=residual, uncovered_served=uncovered)
