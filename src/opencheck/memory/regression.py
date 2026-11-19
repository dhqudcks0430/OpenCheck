"""Dev regression contract (spec §6.7). Host-computed; model-submitted values are never read.

``RegressionPort.measure`` re-runs ④ resolve/compile and the ⑤ query on the lineage's sealed dev CPG
artifacts with the base and patched recipes and scores the candidate-set change against the dev
label manifest. ``score_candidate_sets`` is the deterministic scoring half. The live ⑤
re-execution adapter is not wired in this unit, so the default port is ``UnavailableRegression``:
it reports ``NOT_MEASURED`` and every proposal needing a regression is ``HELD`` (never promoted
without a measurement, never recorded as 0).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from .authority import AuthorityTree
from .contracts import LineageEntryV1, RecipePatchPayloadV1, RegressionResultV1

__all__ = [
    "DevLabel",
    "RegressionPort",
    "UnavailableRegression",
    "not_measured",
    "score_candidate_sets",
]


def not_measured() -> RegressionResultV1:
    return RegressionResultV1(status="NOT_MEASURED")


class RegressionPort(Protocol):
    def measure(
        self,
        patch: RecipePatchPayloadV1,
        base_tree: AuthorityTree,
        patched_files: Mapping[str, bytes],
        lineage: tuple[LineageEntryV1, ...],
    ) -> RegressionResultV1: ...


class UnavailableRegression:
    """Default: no sealed CPG re-execution adapter → ``NOT_MEASURED`` (→ ``HELD``)."""

    def measure(self, patch, base_tree, patched_files, lineage) -> RegressionResultV1:
        return not_measured()


@dataclass(frozen=True)
class DevLabel:
    case_id: str
    vulnerable: bool  # True: a ground-truth vulnerability (TP when found, FN when missed)


def score_candidate_sets(
    before: frozenset[str], after: frozenset[str], labels: Mapping[str, DevLabel]
) -> RegressionResultV1:
    """Score a candidate-set change (candidate keys) against dev labels."""
    added, removed = after - before, before - after
    recovered = sorted(labels[k].case_id for k in added if k in labels and labels[k].vulnerable)
    lost = sorted(labels[k].case_id for k in removed if k in labels and labels[k].vulnerable)
    removed_fp = sorted(labels[k].case_id for k in removed if k in labels and not labels[k].vulnerable)
    return RegressionResultV1(
        status="MEASURED",
        before=len(before),
        after=len(after),
        delta_candidates=len(after) - len(before),
        recovered_tp=len(recovered),
        lost_tp=len(lost),
        removed_fp=len(removed_fp),
        new_unlabelled=sum(1 for k in added if k not in labels),
        changed_candidates=len(added) + len(removed),
        recovered_case_ids=tuple(recovered),
        lost_case_ids=tuple(lost),
        removed_fp_case_ids=tuple(removed_fp),
    )
