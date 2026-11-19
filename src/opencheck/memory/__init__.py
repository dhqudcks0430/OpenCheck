"""LLM-Wiki Self-Evolution — Part B (spec §5.4–§5.10, §6.6–§6.7, §7 Part B).

Detailed spec: ``docs/design/infra/self-evolution.md``.

A Consolidator distils lessons from **dev-lineage** trajectories into ``agent_proposed`` proposals
stored only under ``docs/development/wiki-proposals/`` (S-B1). A deterministic gate (generality
lint, ④ dry-run, class-authority guard, direct evidence, dev regression, ``HELD`` when unmeasured)
decides ``GATE_REJECTED`` / ``HELD`` / ``READY_FOR_REVIEW``; promotion to the authority Wiki happens
only through an owner-approved PR whose diff equals the bound applier output (§5.8, S-B10).
Held-out targets are frozen by origin/revision/tree-digest identity, lineage and pre-registered
manifests (§5.9, §5.10, S-B2). Runtime effect of promoted lessons is via ④ recipes only (D-7).

Authority writes: only ``applier`` writes authority paths, and it is disabled for any git checkout
until branch protection and owner-required review are applied (§10-8). No provider adapter ships
here (the Consolidator is injected). Import boundary: ``.importlinter``
``self-evolution-forbidden`` and ``tests/memory/test_static_boundary.py`` (T-B12).
"""

from .consolidation import (
    CONSOLIDATOR_INSTRUCTIONS,
    ConsolidationConfig,
    ConsolidationReport,
    build_model_input,
    run_consolidation,
)
from .contracts import (
    CONSOLIDATOR_MODEL_ROLE,
    MAX_PROPOSALS_PER_RUN,
    ConsolidatorProposalV1,
    DevWikiViewV1,
    DisclosureEventV1,
    HeldoutEvalManifestV1,
    PromotionBindingV1,
    SealedRunManifestV1,
    TargetPartitionV1,
    TrajectoryBundleV1,
    WikiProposalV1,
)
from .errors import SELF_EVOLUTION_CODES, SelfEvolutionError

__all__ = [
    "CONSOLIDATOR_INSTRUCTIONS",
    "CONSOLIDATOR_MODEL_ROLE",
    "MAX_PROPOSALS_PER_RUN",
    "SELF_EVOLUTION_CODES",
    "ConsolidationConfig",
    "ConsolidationReport",
    "ConsolidatorProposalV1",
    "DevWikiViewV1",
    "DisclosureEventV1",
    "HeldoutEvalManifestV1",
    "PromotionBindingV1",
    "SealedRunManifestV1",
    "SelfEvolutionError",
    "TargetPartitionV1",
    "TrajectoryBundleV1",
    "WikiProposalV1",
    "build_model_input",
    "run_consolidation",
]
