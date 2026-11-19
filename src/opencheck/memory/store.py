"""Isolated proposal store (spec §5.7, S-B1, D-6).

Every self-evolution write lands only under ``docs/development/wiki-proposals/WP-<id>/``:
``proposal.json`` (provenance = the ① agent-proposal label), the host-rendered ``preview.diff`` and the
``PromotionBindingV1`` (``binding.json``). Paths are containment-checked; existing proposals are
never overwritten. ④'s loader reads only its own data directory (I2), so a stored proposal cannot
reach the runtime.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .contracts import PromotionBindingV1, WikiProposalV1
from .paths import PROPOSALS_DIR, proposal_dir

__all__ = ["next_proposal_number", "proposal_bytes", "write_proposal"]

_ID = re.compile(r"^WP-([0-9]{4})$")


def proposal_bytes(proposal: WikiProposalV1) -> bytes:
    document = proposal.model_dump(mode="json", by_alias=True)
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def binding_bytes(binding: PromotionBindingV1) -> bytes:
    return (json.dumps(binding.model_dump(mode="json"), indent=2, sort_keys=True) + "\n").encode("utf-8")


def next_proposal_number(root: Path) -> int:
    base = Path(root) / PROPOSALS_DIR
    numbers = [int(m[1]) for p in base.glob("WP-*") if (m := _ID.match(p.name))] if base.is_dir() else []
    return max(numbers, default=0) + 1


def _contained(root: Path, proposal_id: str) -> Path:
    base = (Path(root) / PROPOSALS_DIR).resolve()
    target = (Path(root) / proposal_dir(proposal_id)).resolve()
    if target.parent != base:
        raise ValueError("proposal path escapes the isolated proposals directory")
    return target


def write_proposal(
    root: Path, proposal: WikiProposalV1, preview: str, binding: PromotionBindingV1
) -> Path:
    if proposal.status not in {"READY_FOR_REVIEW", "HELD"}:
        raise ValueError("only gated (READY_FOR_REVIEW / HELD) proposals are stored")
    if binding.proposal_id != proposal.proposal_id:
        raise ValueError("binding does not belong to this proposal")
    target = _contained(root, proposal.proposal_id)
    target.mkdir(parents=True, exist_ok=False)
    (target / "proposal.json").write_bytes(proposal_bytes(proposal))
    (target / "preview.diff").write_text(preview, encoding="utf-8")
    (target / "binding.json").write_bytes(binding_bytes(binding))
    return target
