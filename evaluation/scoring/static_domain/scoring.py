"""L4 ScoringV1 — class-compatible 1:1 localization scoring (static-domain-analysis spec §5 L4).

A pure, dependency-free dev-evaluation module: it scores frozen predictions against corpus labels and must
be callable before labels are seen (predictions are inputs, not produced here). It reuses only the Wilson
interval from :mod:`evaluation.scoring.answer_key.scorer`; the matching and metrics are new, as the spec
requires (scorer.py is not reused for matching).

Matching is deterministic. A candidate–label pair is *matchable* iff same domain, same file, the candidate
focus line lies inside the label focus span, and some candidate CWE is View-1003-compatible with the label
CWE (see :mod:`opencheck.core.cwe_view1003`). Among matchable pairs the score picks a
**maximum-cardinality** 1:1 matching and, among those, the **lexicographically minimal** one under the edge
order (span-overlap desc, confidence desc, candidate id asc, label id asc) — greedily committing an edge
only when doing so still permits a maximum matching, so a high-priority greedy pick never lowers cardinality.
Predictions are deduplicated (same domain+file+focus+CWE collapse to one, keeping the best band). Matched
pairs are TP; unmatched predictions are FP; unmatched labels are FN. Metrics are reported overall, per
confidence threshold, and per domain. This measures **class-compatible localization**, not full
defect-mechanism correctness (RepoPairBench labels give only file/function/CWE) — reports must say so.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Literal, get_args

from pydantic import Field, model_validator

from evaluation.scoring.answer_key.scorer import wilson
from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.cwe_view1003 import cwe_compatible
from opencheck.core.state_policy import TerminalDisposition
from opencheck.threat_models.models import CWE_PATTERN

ConfidenceBand = Literal["HIGH", "MEDIUM", "LOW"]
# Agent-centric terminal dispositions (state_policy vocab; detailed-spec amendment clauses 7, 9). A retained
# disposition keeps the candidate as a post-arm prediction; `suppressed` is the Critique kill (excluded post);
# `inconclusive` is an abstention (excluded from both arms). There is no REJECTED.
AblationDisposition = TerminalDisposition  # re-export: design 07 §4.1 is the single definition
# The ONE disposition classification (design 09 §4.1), shared by Stage 1 scoring (post arm) and the Stage 2 handoff
# (``forwarded``): retained = post prediction + forwarded, killed = the Critique kill, abstained = typed evidence gap.
# ``pipeline.py`` and ``stage1_run.py`` import these; no module keeps a local copy.
RETAINED_DISPOSITIONS: frozenset[str] = frozenset({"stands", "stands_conservative", "forwarded_refine_exhausted"})
KILLED_DISPOSITIONS: frozenset[str] = frozenset({"suppressed"})
ABSTAINED_DISPOSITIONS: frozenset[str] = frozenset({"inconclusive"})


def _check_classification() -> None:
    """Fail closed at import: the three classes partition the State Policy's terminal dispositions exactly."""
    classes = (RETAINED_DISPOSITIONS, KILLED_DISPOSITIONS, ABSTAINED_DISPOSITIONS)
    union = frozenset().union(*classes)
    if sum(len(c) for c in classes) != len(union):
        raise RuntimeError("disposition classes overlap")
    if union != frozenset(get_args(TerminalDisposition)) or union != frozenset(get_args(AblationDisposition)):
        raise RuntimeError("disposition classes do not cover exactly the terminal dispositions")


_check_classification()
_BAND_RANK: dict[str, int] = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
_THRESHOLDS: tuple[ConfidenceBand, ...] = ("HIGH", "MEDIUM", "LOW")
_RANK_TIERS: tuple[int, ...] = (0, 1)
RankTier = Literal[0, 1]
_Cwe = Annotated[str, Field(pattern=CWE_PATTERN)]


class CandidateV1(FrozenStrictModel):
    """A frozen prediction to be scored. ``focus_line`` must lie within ``line_span`` (start, end inclusive).

    ``entry`` is the flow entry-point identity (e.g. the route/source function); the same sink ``focus_line``
    reached from two entry points is two distinct findings, so ``entry`` is part of identity and matching.
    """

    candidate_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    file: str = Field(min_length=1)
    entry: str = Field(min_length=1)
    focus_line: int
    line_span: tuple[int, int]
    cwe_ids: tuple[_Cwe, ...] = Field(min_length=1, max_length=16)
    confidence: ConfidenceBand
    # Ranking tier (design 09 §4.2): 1 = the agent's backtrace judged the flow SAFE (a rank demotion, never a band,
    # grade or eligibility change). Every candidate is tier 0 before stage ③. A scoring input, not a report field.
    rank_tier: RankTier = 0

    @model_validator(mode="after")
    def _focus_in_span(self) -> CandidateV1:
        lo, hi = self.line_span
        if lo > hi:
            raise ValueError("line_span start must be <= end")
        if not lo <= self.focus_line <= hi:
            raise ValueError("focus_line must lie within line_span")
        if len(set(self.cwe_ids)) != len(self.cwe_ids):
            raise ValueError("cwe_ids must not contain duplicates")
        return self


class LabelV1(FrozenStrictModel):
    """A corpus label. ``focus_span`` (start, end inclusive) is the accepted localization range."""

    label_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    file: str = Field(min_length=1)
    entry: str = Field(min_length=1)
    focus_span: tuple[int, int]
    cwe: _Cwe

    @model_validator(mode="after")
    def _span_ordered(self) -> LabelV1:
        if self.focus_span[0] > self.focus_span[1]:
            raise ValueError("focus_span start must be <= end")
        return self


class MetricsV1(FrozenStrictModel):
    tp: int
    fp: int
    fn: int
    precision: float | None
    recall: float | None
    precision_ci95: tuple[float, float] | None
    recall_ci95: tuple[float, float] | None


class ScoreV1(FrozenStrictModel):
    overall: MetricsV1
    by_threshold: dict[str, MetricsV1]
    by_domain: dict[str, MetricsV1]
    by_rank_tier: dict[str, MetricsV1]  # {"0", "1"}; each over all labels (design 09 §4.2)
    assigned: tuple[tuple[str, str], ...]  # (candidate_id, label_id), sorted by candidate_id


class AblationCandidateV1(FrozenStrictModel):
    """A frozen candidate identity carrying the pre-Critique baseline band and the agent-centric disposition.

    ``post_confidence`` is the surviving band, present iff the disposition RETAINS the candidate
    (stands / stands_conservative / forwarded_refine_exhausted); a ``suppressed`` (Critique kill) or ``inconclusive``
    (abstention) candidate has no post band. The baseline band is always present.
    """

    candidate_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    file: str = Field(min_length=1)
    entry: str = Field(min_length=1)
    focus_line: int
    line_span: tuple[int, int]
    cwe_ids: tuple[_Cwe, ...] = Field(min_length=1, max_length=16)
    baseline_confidence: ConfidenceBand
    baseline_grounded: bool  # whether the Analysis proposal was grounded AT FREEZE (pre-arm eligibility,
    # frozen independently of the final disposition — clause 9(e): later Critique/REFINE failures must not
    # retroactively remove a valid pre prediction, nor must a later repair add one).
    post_confidence: ConfidenceBand | None
    disposition: AblationDisposition
    rank_tier: RankTier = 0  # the same in both arms (design 09 §4.3); a scoring input, never serialized in a report

    @model_validator(mode="after")
    def _confidence_matches_disposition(self) -> AblationCandidateV1:
        lo, hi = self.line_span
        if lo > hi:
            raise ValueError("line_span start must be <= end")
        if not lo <= self.focus_line <= hi:
            raise ValueError("focus_line must lie within line_span")
        if len(set(self.cwe_ids)) != len(self.cwe_ids):
            raise ValueError("cwe_ids must not contain duplicates")
        if self.disposition in RETAINED_DISPOSITIONS:
            if self.post_confidence is None:
                raise ValueError("a retained candidate must carry a post_confidence")
        elif self.post_confidence is not None:
            raise ValueError("a suppressed/inconclusive candidate must have no post_confidence")
        return self


class AblationV1(FrozenStrictModel):
    """Critique ablation over frozen identities: metrics before (pre) and after (post) Critique."""

    pre: ScoreV1
    post: ScoreV1
    suppressed_pos: int      # suppressed candidates assigned a label in the pre arm (killed a true positive)
    suppressed_nonpos: int   # suppressed candidates assigned nothing in the pre arm (killed a non-positive)
    abstention_count: int    # inconclusive candidates (excluded from both arms as abstentions)


# ---- matching ----

def _overlap(a: tuple[int, int], b: tuple[int, int]) -> int:
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return max(0, hi - lo + 1)


def _matchable(c: CandidateV1, lab: LabelV1) -> bool:
    return (
        c.domain == lab.domain
        and c.file == lab.file
        and c.entry == lab.entry
        and lab.focus_span[0] <= c.focus_line <= lab.focus_span[1]
        and any(cwe_compatible(x, lab.cwe) for x in c.cwe_ids)
    )


def rank_key(c: CandidateV1) -> tuple[int, int, str]:
    """The ONE ranking key (design 09 §4.2): band descending, then rank tier ascending, then candidate id ascending.
    Both the dedup tie-break and the matching edge order use it. With every candidate at tier 0 it orders exactly as
    the former (band desc, candidate_id asc) rule."""
    return (-_BAND_RANK[c.confidence], c.rank_tier, c.candidate_id)


def dedup(candidates: list[CandidateV1]) -> list[CandidateV1]:
    """Collapse predictions sharing domain+file+entry+focus_line+CWE set, keeping the best band.

    Spec §5 L4 dedups on "focus+cwe"; ``entry`` is part of a finding's identity (the same sink reached from
    two entry points is two findings), so it is part of the key, and the CWE set is canonicalized so that
    ``("CWE-89",)`` and ``("CWE-89","CWE-89")`` (were the latter allowed) would not escape dedup. The survivor is
    the smallest ``rank_key`` (higher band, then tier 0, then smaller candidate_id); ``score``/``score_ablation``
    reject duplicate candidate ids up front, so the tie-break is only ever exercised between distinct ids.
    """
    best: dict[tuple, CandidateV1] = {}
    for c in candidates:
        key = (c.domain, c.file, c.entry, c.focus_line, tuple(sorted(set(c.cwe_ids))))
        cur = best.get(key)
        if cur is None:
            best[key] = c
            continue
        if rank_key(c) < rank_key(cur):  # deterministic: band, then tier, then candidate_id
            best[key] = c
    return sorted(best.values(), key=lambda c: c.candidate_id)


def _kuhn_size(adj: dict[int, list[int]]) -> int:
    """Maximum bipartite matching size (Kuhn); left keys are ``adj``'s keys, right values its lists."""
    match_r: dict[int, int] = {}

    def augment(u: int, visited: set[int]) -> bool:
        for v in adj.get(u, ()):
            if v in visited:
                continue
            visited.add(v)
            if v not in match_r or augment(match_r[v], visited):
                match_r[v] = u
                return True
        return False

    count = 0
    for u in sorted(adj):
        if augment(u, set()):
            count += 1
    return count


def _match(cands: list[CandidateV1], labels: list[LabelV1]) -> dict[int, int]:
    """Maximum-cardinality, lexicographically-minimal matching of candidate index -> label index."""
    adj: dict[int, list[int]] = defaultdict(list)
    edges: list[tuple[int, int]] = []
    for ci, c in enumerate(cands):
        for li, lab in enumerate(labels):
            if _matchable(c, lab):
                adj[ci].append(li)
                edges.append((ci, li))
    if not edges:
        return {}
    edges.sort(
        key=lambda e: (
            -_overlap(cands[e[0]].line_span, labels[e[1]].focus_span),
            rank_key(cands[e[0]]),
            labels[e[1]].label_id,
        )
    )
    target = _kuhn_size(dict(adj))  # full maximum-matching size
    committed: dict[int, int] = {}
    used_c: set[int] = set()
    used_l: set[int] = set()
    for ci, li in edges:
        if ci in used_c or li in used_l:
            continue
        # tentatively commit (ci, li): keep it only if a maximum matching is still reachable.
        free_l = {x for x in range(len(labels)) if x not in used_l and x != li}
        sub = {
            c: [x for x in adj[c] if x in free_l]
            for c in range(len(cands))
            if c not in used_c and c != ci
        }
        if (len(committed) + 1) + _kuhn_size(sub) == target:
            committed[ci] = li
            used_c.add(ci)
            used_l.add(li)
    return committed


# ---- metrics ----

def _metrics(tp: int, fp: int, fn: int) -> MetricsV1:
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    p_ci = wilson(tp, tp + fp) if (tp + fp) else None
    r_ci = wilson(tp, tp + fn) if (tp + fn) else None
    return MetricsV1(
        tp=tp, fp=fp, fn=fn,
        precision=precision, recall=recall,
        precision_ci95=tuple(p_ci) if p_ci is not None else None,
        recall_ci95=tuple(r_ci) if r_ci is not None else None,
    )


def _score_subset(cands: list[CandidateV1], labels: list[LabelV1]) -> tuple[MetricsV1, dict[int, int]]:
    committed = _match(cands, labels)
    tp = len(committed)
    fp = len(cands) - tp
    fn = len(labels) - tp
    return _metrics(tp, fp, fn), committed


def _require_unique(ids: list[str], what: str) -> None:
    """Fail closed on duplicate identities — otherwise scoring would depend on input order."""
    seen: set[str] = set()
    for i in ids:
        if i in seen:
            raise ValueError(f"duplicate {what}: {i!r}")
        seen.add(i)


def score(candidates: list[CandidateV1], labels: list[LabelV1]) -> ScoreV1:
    """Score frozen predictions against labels: overall, per confidence threshold, and per domain."""
    _require_unique([c.candidate_id for c in candidates], "candidate_id")
    _require_unique([lab.label_id for lab in labels], "label_id")
    cands = dedup(candidates)
    overall, committed = _score_subset(cands, labels)
    assigned = tuple(
        sorted((cands[ci].candidate_id, labels[li].label_id) for ci, li in committed.items())
    )

    by_threshold: dict[str, MetricsV1] = {}
    for t in _THRESHOLDS:
        kept = [c for c in cands if _BAND_RANK[c.confidence] >= _BAND_RANK[t]]
        by_threshold[t], _ = _score_subset(kept, labels)

    by_domain: dict[str, MetricsV1] = {}
    domains = {c.domain for c in cands} | {lab.domain for lab in labels}
    for d in sorted(domains):
        dc = [c for c in cands if c.domain == d]
        dl = [lab for lab in labels if lab.domain == d]
        by_domain[d], _ = _score_subset(dc, dl)

    by_rank_tier = {str(k): _score_subset([c for c in cands if c.rank_tier == k], labels)[0] for k in _RANK_TIERS}
    return ScoreV1(overall=overall, by_threshold=by_threshold, by_domain=by_domain, by_rank_tier=by_rank_tier,
                   assigned=assigned)


def metrics_by_rank_tier(candidates: list[CandidateV1], labels: list[LabelV1]) -> dict[str, MetricsV1]:
    """Per-rank-tier metrics of one arm (design 09 §4.2-§4.3): dedup the arm's predictions once, split the survivors by
    ``rank_tier``, and match each subset against ALL labels (so each tier's recall denominator is every label and the
    tier tps need not sum to the overall tp). An empty tier is tp=fp=0, fn=#labels. ``ScoreV1.by_rank_tier`` carries
    the same values."""
    _require_unique([c.candidate_id for c in candidates], "candidate_id")
    _require_unique([lab.label_id for lab in labels], "label_id")
    cands = dedup(candidates)
    return {str(k): _score_subset([c for c in cands if c.rank_tier == k], labels)[0] for k in _RANK_TIERS}


def _as_candidate(a: AblationCandidateV1, band: ConfidenceBand) -> CandidateV1:
    return CandidateV1(
        candidate_id=a.candidate_id, domain=a.domain, file=a.file, entry=a.entry,
        focus_line=a.focus_line, line_span=a.line_span, cwe_ids=a.cwe_ids, confidence=band, rank_tier=a.rank_tier,
    )


def score_ablation(candidates: list[AblationCandidateV1], labels: list[LabelV1]) -> AblationV1:
    """Critique ablation on frozen identities: pre (baseline) vs post (Critique-survivors), agent-centric.

    Per the amendment (clauses 7, 9(e)): **pre-arm** eligibility is frozen at Analysis time —  a candidate is
    a pre prediction iff its baseline was grounded (``baseline_grounded``), at its frozen baseline band,
    regardless of the final disposition (so a later ``inconclusive`` keeps its valid pre prediction, and a
    later repair does not add one). The **post** arm scores only the retained dispositions (stands / forwarded_refine_exhausted
    / stands_conservative) at their surviving band — ``suppressed`` (the Critique kill) is dropped post, and
    an ungrounded-baseline or ``inconclusive`` candidate abstains. ``suppressed_pos`` / ``suppressed_nonpos``
    split the suppressed candidates by whether they were **assigned a label in the pre arm** (killed a true
    positive vs a non-positive); a suppressed identity collapsed by dedup is not counted. There is no REJECTED
    and no oracle.
    """
    _require_unique([a.candidate_id for a in candidates], "candidate_id")
    _require_unique([lab.label_id for lab in labels], "label_id")

    pre_cands = [_as_candidate(a, a.baseline_confidence) for a in candidates if a.baseline_grounded]
    post_cands = [
        _as_candidate(a, a.post_confidence)  # type: ignore[arg-type]
        for a in candidates
        if a.disposition in RETAINED_DISPOSITIONS and a.post_confidence is not None
    ]
    pre = score(pre_cands, labels)

    # Split the suppressed (killed) candidates by their fate in the pre-arm assignment. A suppressed candidate
    # that was not a pre prediction (ungrounded baseline) cannot have been assigned, so it is a non-positive.
    suppressed_ids = {a.candidate_id for a in candidates if a.disposition == "suppressed"}
    assigned_ids = {cid for cid, _ in pre.assigned}
    pre_dedup_ids = {c.candidate_id for c in dedup(pre_cands)}  # ids that were not collapsed by dedup
    suppressed_pos = len(suppressed_ids & assigned_ids)
    suppressed_nonpos = len((suppressed_ids & pre_dedup_ids) - assigned_ids)
    # Abstentions = candidates that never became a post prediction and were not killed: inconclusive, or an
    # ungrounded baseline that did not reach a retained disposition.
    abstention_count = sum(
        1 for a in candidates
        if a.disposition == "inconclusive" or (not a.baseline_grounded and a.disposition not in RETAINED_DISPOSITIONS)
    )

    return AblationV1(
        pre=pre,
        post=score(post_cands, labels),
        suppressed_pos=suppressed_pos,
        suppressed_nonpos=suppressed_nonpos,
        abstention_count=abstention_count,
    )
