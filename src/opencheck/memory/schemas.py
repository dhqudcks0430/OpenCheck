"""Schema registry for the Part B wire contracts (spec §5.4–§5.10).

``python -m opencheck.memory.schemas`` regenerates ``schemas/self-evolution/``;
``load_registered_schemas`` fails on a missing, extra or drifted file.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final

from .contracts import (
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

__all__ = ["SCHEMAS", "SCHEMA_DIR_NAME", "export_schemas", "load_registered_schemas", "render"]

SCHEMA_DIR_NAME: Final = "self-evolution"

SCHEMAS: Final[Mapping[str, type]] = MappingProxyType(
    {
        "target-partition-v1": TargetPartitionV1,
        "sealed-run-manifest-v1": SealedRunManifestV1,
        "heldout-eval-manifest-v1": HeldoutEvalManifestV1,
        "disclosure-event-v1": DisclosureEventV1,
        "trajectory-bundle-v1": TrajectoryBundleV1,
        "dev-wiki-view-v1": DevWikiViewV1,
        "consolidator-proposal-v1": ConsolidatorProposalV1,
        "wiki-proposal-v1": WikiProposalV1,
        "promotion-binding-v1": PromotionBindingV1,
    }
)


def render(model: type) -> str:
    payload = json.dumps(model.model_json_schema(by_alias=True), ensure_ascii=False, indent=2, sort_keys=True)
    return f"{payload}\n"


def export_schemas(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    expected = {root / f"{name}.schema.json" for name in SCHEMAS}
    for stale in root.glob("*.schema.json"):
        if stale not in expected:
            stale.unlink()
    for name, model in SCHEMAS.items():
        (root / f"{name}.schema.json").write_text(render(model), "utf-8")


def load_registered_schemas(root: Path) -> dict[str, dict]:
    present = {path.name for path in root.glob("*.schema.json")}
    expected = {f"{name}.schema.json" for name in SCHEMAS}
    if present != expected:
        raise ValueError("self-evolution schema set drifted")
    loaded = {}
    for name, model in SCHEMAS.items():
        text = (root / f"{name}.schema.json").read_text("utf-8")
        if text != render(model):
            raise ValueError(f"schema drift: {name}")
        loaded[name] = json.loads(text)
    return loaded


if __name__ == "__main__":  # pragma: no cover
    export_schemas(Path(__file__).resolve().parents[3] / "schemas" / SCHEMA_DIR_NAME)
