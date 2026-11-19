"""Trusted promotion applier — the **only** module of this package that writes authority Wiki files
(spec §5.8-4, S-B1, S-B10).

* Run only by a trusted executor (the owner's local CLI or the ``wiki-promotion-verify`` CI job). It
  is not registered in any agent tool registry, and the Consolidator, bundler, gate and store
  modules never import it (T-B12).
* It writes only when the recomputed ``base_authority_digest``, ``gate_result_hash`` and
  ``applied_diff_hash`` equal the binding; any mismatch writes nothing (T-B26).
* It never commits or pushes (human commit).
* **Disabled** against the repository's own authority tree (``PROMOTION_WRITE_ENABLED = False``)
  until branch protection and owner-required review are applied to the repository (completion
  criterion §10-8). Until then no git checkout (this repository or any clone/worktree) is written —
  only sandbox trees such as a temporary copy — and the
  live path stops at ``HELD`` / ``READY_FOR_REVIEW``. Enabling it is a separate human commit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from pydantic import ValidationError

from .authority import authority_digest, read_authority_tree
from .contracts import (
    PromotionBindingV1,
    WikiProposalV1,
    load_model,
    proposal_file_hash,
)
from .errors import SelfEvolutionError
from .paths import is_authority_path
from .render import GeneratedRebuilder, diff_hash, render_proposal

__all__ = ["PROMOTION_WRITE_ENABLED", "REPOSITORY_ROOT", "apply_promotion"]

PROMOTION_WRITE_ENABLED: Final = False
REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[3]


def apply_promotion(
    root: Path,
    *,
    proposal: bytes,
    binding: bytes,
    recomputed_gate_result_hash: str,
    rebuild_generated: GeneratedRebuilder | None = None,
) -> tuple[str, ...]:
    """Write the bound applier output into ``root``; returns the written authority paths."""
    try:
        parsed = load_model(WikiProposalV1, proposal)
        bound = load_model(PromotionBindingV1, binding)
    except (ValidationError, ValueError):
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "unparsable") from None
    if bound.proposal_id != parsed.proposal_id or proposal_file_hash(proposal) != bound.proposal_content_hash:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "proposal_content")
    if parsed.status != "READY_FOR_REVIEW":
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "status")
    root = Path(root).resolve()
    tree = read_authority_tree(root)
    if authority_digest(tree) != bound.base_authority_digest:
        raise SelfEvolutionError("WIKI:STALE", "base_changed")
    if recomputed_gate_result_hash != bound.gate_result_hash:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "gate")
    changes = render_proposal(parsed, tree, rebuild_generated)
    if diff_hash(tree, changes) != bound.applied_diff_hash:
        raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "applier_output")
    if not PROMOTION_WRITE_ENABLED and (root == REPOSITORY_ROOT or (root / ".git").exists()):
        raise SelfEvolutionError("WIKI:APPLIER_DISABLED", "branch_protection_pending")
    for path in changes:  # validate every path before the first write (no partial write)
        if not is_authority_path(path) or not (root / path).resolve().is_relative_to(root):
            raise SelfEvolutionError("WIKI:PROMOTION_MISMATCH", "path")
    written = []
    for path, raw in sorted(changes.items()):
        if tree.get(path) != raw:
            (root / path).write_bytes(raw)
            written.append(path)
    return tuple(written)
