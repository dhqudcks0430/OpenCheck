"""Promotion verification — the ``wiki-promotion-verify`` check logic (spec §5.8, S-B10).

Pure verification; it writes nothing. A trusted CI job (or the owner's local CLI) supplies the PR
state it read from git: the merge-base authority tree, every changed path with its merge-base and
head bytes, the head commit and the approvals. Re-gating needs the full bundle context, so the
caller injects ``regate`` (returns the recomputed ``gate_result_hash``).

Order: binding/proposal integrity → base freshness (``WIKI:STALE``) → re-gate → applier re-render
and diff-hash → PR diff equals the applier output byte-for-byte, nothing outside the authority
paths but ``wiki-proposals/WP-<id>/`` → owner approval of the PR **head** commit. Any mismatch is
``WIKI:PROMOTION_MISMATCH`` (merge blocked). Post-merge verification on the merge commit sets
``PROMOTED`` or reports ``WIKI:PROMOTION_DRIFT`` (no automatic revert).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from .authority import AuthorityTree, authority_digest
from .contracts import (
    PromotionBindingV1,
    WikiProposalV1,
    load_model,
    proposal_content_hash,
    proposal_file_hash,
)
from .errors import SelfEvolutionError
from .paths import is_authority_path, proposal_dir
from .render import GeneratedRebuilder, diff_hash, render_proposal

__all__ = ["PullRequestState", "promoted_document", "verify_merged", "verify_promotion"]

Regate = Callable[[WikiProposalV1], str]


@dataclass(frozen=True)
class PullRequestState:
    head_commit: str
    base_tree: AuthorityTree  # authority tree at the PR merge-base
    changed: Mapping[str, tuple[bytes | None, bytes | None]]  # path -> (merge-base, head)
    approvals: tuple[tuple[str, str], ...]  # (approver identity, approved commit)


def _load(proposal: bytes, binding: bytes) -> tuple[WikiProposalV1, PromotionBindingV1]:
    try:
        parsed = load_model(WikiProposalV1, proposal)
        bound = load_model(PromotionBindingV1, binding)
    except (ValidationError, ValueError):
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "unparsable") from None
    if bound.proposal_id != parsed.proposal_id or proposal_file_hash(proposal) != bound.proposal_content_hash:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "proposal_content")
    return parsed, bound


def verify_promotion(
    *,
    proposal: bytes,
    binding: bytes,
    pr: PullRequestState,
    owners: frozenset[str],
    regate: Regate,
    rebuild_generated: GeneratedRebuilder | None = None,
) -> WikiProposalV1:
    parsed, bound = _load(proposal, binding)
    if parsed.status != "READY_FOR_REVIEW":
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "status")
    if authority_digest(pr.base_tree) != bound.base_authority_digest:
        raise SelfEvolutionError("WIKI:STALE", "base_changed")
    if regate(parsed) != bound.gate_result_hash:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "gate")
    expected = render_proposal(parsed, pr.base_tree, rebuild_generated)
    if diff_hash(pr.base_tree, expected) != bound.applied_diff_hash:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "applier_output")
    allowed_prefix = proposal_dir(parsed.proposal_id) + "/"
    authority_changes: dict[str, bytes | None] = {}
    for path, (before, after) in pr.changed.items():
        if is_authority_path(path):
            if before != pr.base_tree.get(path):
                raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "base_bytes")
            authority_changes[path] = after
        elif not path.startswith(allowed_prefix):
            raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "outside_scope")
    if authority_changes != {path: raw for path, raw in expected.items() if pr.base_tree.get(path) != raw}:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "pr_diff")
    if not any(who in owners and commit == pr.head_commit for who, commit in pr.approvals):
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "head_approval")
    return parsed


def promoted_document(proposal: WikiProposalV1, merge_commit: str) -> WikiProposalV1:
    document = proposal.model_dump(mode="json", by_alias=True)
    document.update(status="PROMOTED", promoted_in=merge_commit)
    document["content_hash"] = proposal_content_hash(document)
    return load_model(WikiProposalV1, document)


def verify_merged(
    *,
    proposal: bytes,
    binding: bytes,
    first_parent_tree: AuthorityTree,
    merge_tree: AuthorityTree,
    merge_commit: str,
    regate: Regate,
    rebuild_generated: GeneratedRebuilder | None = None,
) -> WikiProposalV1:
    """Re-verify on the default-branch merge commit; success → ``PROMOTED`` (``promoted_in``)."""
    try:
        parsed, bound = _load(proposal, binding)
    except SelfEvolutionError:
        raise SelfEvolutionError("WIKI:PROMOTION_DRIFT", "proposal_content") from None
    expected = render_proposal(parsed, first_parent_tree, rebuild_generated)
    actual = {
        path: raw for path, raw in merge_tree.items()
        if is_authority_path(path) and first_parent_tree.get(path) != raw
    }
    removed = [p for p in first_parent_tree if is_authority_path(p) and p not in merge_tree]
    if (
        authority_digest(first_parent_tree) != bound.base_authority_digest
        or regate(parsed) != bound.gate_result_hash
        or diff_hash(first_parent_tree, expected) != bound.applied_diff_hash
        or removed
        or actual != {p: raw for p, raw in expected.items() if first_parent_tree.get(p) != raw}
    ):
        raise SelfEvolutionError("WIKI:PROMOTION_DRIFT", "merge_commit")
    return promoted_document(parsed, merge_commit)
