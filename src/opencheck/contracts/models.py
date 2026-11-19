from __future__ import annotations

from pydantic import BaseModel, ConfigDict


# Class docstrings become JSON-schema descriptions; keep the original schemas unchanged.
class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FrozenStrictModel(StrictModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
