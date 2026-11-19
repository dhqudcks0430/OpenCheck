"""Generality lint (spec S-B3, §8 ``WIKI:NOT_GENERAL``).

A proposal's text and idioms must not name a benchmark, a target or anything from its evidence
trajectory. The lexicon has three injected parts:

* ``benchmark_identity`` — the benchmark-identity forbidden list. Its source of truth is the
  ground-truth manifest read by ``_forbidden()`` in
  ``tests/stage_i/static_analysis/test_source_review_v5_isolation.py`` (via the v4 isolation
  test); the trusted caller derives it and passes it in. Product code never imports tests or
  ground truth, and the lint's own constants stay target-neutral (T-B14).
* every slug, alias and key of the partition file (dev included);
* the evidence trajectory's repository paths, candidate ids, ground-truth ids, case ids and
  route strings.

Only the hit *category* is reported, never the matched token (§8).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .contracts import ScoringV1, TrajectoryStepV1
from .partition import PartitionState

__all__ = ["GeneralityLexicon", "build_lexicon", "lint_texts"]

_MIN_TOKEN = 3


def _norm(tokens: Iterable[str]) -> frozenset[str]:
    return frozenset(t.lower() for t in tokens if isinstance(t, str) and len(t) >= _MIN_TOKEN)


@dataclass(frozen=True)
class GeneralityLexicon:
    benchmark_identity: frozenset[str]
    partition_names: frozenset[str]
    trajectory: frozenset[str]


def build_lexicon(
    state: PartitionState,
    benchmark_identity: Iterable[str],
    steps: Iterable[TrajectoryStepV1] = (),
    scoring: ScoringV1 | None = None,
    trajectory_strings: Iterable[str] = (),
) -> GeneralityLexicon:
    names = {n for r in state.document.targets for n in (r.key, r.slug, *r.aliases)}
    trajectory: set[str] = set(trajectory_strings)
    trajectory.update(step.candidate_id for step in steps)
    if scoring is not None:
        for case in scoring.cases:
            trajectory.update(v for v in (case.case_id, case.candidate_id, case.gt_id) if v)
    return GeneralityLexicon(_norm(benchmark_identity), _norm(names), _norm(trajectory))


def lint_texts(texts: Iterable[str], lexicon: GeneralityLexicon) -> tuple[str, ...]:
    """Sorted hit categories (empty when general)."""
    joined = "\n".join(texts).lower()
    categories = []
    for category, tokens in (
        ("benchmark_identity", lexicon.benchmark_identity),
        ("partition_name", lexicon.partition_names),
        ("trajectory_identifier", lexicon.trajectory),
    ):
        if any(token in joined for token in tokens):
            categories.append(category)
    return tuple(sorted(categories))
