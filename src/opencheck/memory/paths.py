"""Repository-relative locations (spec §5.7, D-6).

Authority Wiki paths are **read-only** for every module of this package except ``applier`` (the
trusted promotion executor, §5.8-4). Isolated write locations are ``wiki-proposals/`` (proposals)
and the held-out disclosure logs (``*.disclosure.jsonl``, appended by the evaluation launcher).
``tests/memory/test_static_boundary.py`` (T-B12) enforces this.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = [
    "AUTHORITY_GENERATED",
    "AUTHORITY_PITFALLS",
    "AUTHORITY_RECIPES_DIR",
    "AUTHORITY_UNITS_DIR",
    "DISCLOSURE_SUFFIX",
    "HELDOUT_MANIFEST_DIR",
    "PARTITION_FILE",
    "PROPOSALS_DIR",
    "is_authority_path",
    "proposal_dir",
]

AUTHORITY_RECIPES_DIR: Final = "src/opencheck/threat_models/data/recipes"
AUTHORITY_PITFALLS: Final = "PITFALLS.md"
AUTHORITY_UNITS_DIR: Final = "docs/development/experiments/units"
# Generated from the units by scripts/build_experiment_registry.py (only the builder writes them).
AUTHORITY_GENERATED: Final = (
    "docs/development/experiments/registry.json",
    "docs/development/experiments/README.md",
)

PROPOSALS_DIR: Final = "docs/development/wiki-proposals"
PARTITION_FILE: Final = "docs/development/analysis-targets/target-partition.json"
HELDOUT_MANIFEST_DIR: Final = "docs/development/analysis-targets/heldout-manifests"
DISCLOSURE_SUFFIX: Final = ".disclosure.jsonl"

_PROPOSAL_ID = re.compile(r"^WP-[0-9]{4}$")


def is_authority_path(path: str) -> bool:
    """True for every path of the authority Wiki tree (§5.7), generated outputs included."""
    if path == AUTHORITY_PITFALLS or path in AUTHORITY_GENERATED:
        return True
    for directory, suffix in ((AUTHORITY_RECIPES_DIR, ".json"), (AUTHORITY_UNITS_DIR, ".md")):
        prefix = directory + "/"
        if path.startswith(prefix) and "/" not in path[len(prefix):] and path.endswith(suffix):
            return True
    return False


def proposal_dir(proposal_id: str) -> str:
    if not _PROPOSAL_ID.fullmatch(proposal_id):
        raise ValueError("invalid proposal id")
    return f"{PROPOSALS_DIR}/{proposal_id}"
