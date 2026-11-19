"""Closed error-code surface (spec §8) and the fail-closed loader."""
from __future__ import annotations

from pydantic import ValidationError

from opencheck.graph.cpg.contracts import (
    CpgProjectionEnvelopeV1,
    CpgProjectionV1,
)
from opencheck.graph.cpg.status import ERROR_CODES


class CpgSubstrateError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown CPG substrate error code: {code}")
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def load_projection(data: bytes | str) -> CpgProjectionV1:
    """Validate on load; any schema or integrity violation is ``PROJECTION_SCHEMA_INVALID`` (§8.6)."""
    try:
        return CpgProjectionV1.model_validate_json(data)
    except ValidationError as exc:
        raise CpgSubstrateError("PROJECTION_SCHEMA_INVALID", f"{exc.error_count()} error(s)") from exc


def load_envelope(data: bytes | str) -> CpgProjectionEnvelopeV1:
    try:
        return CpgProjectionEnvelopeV1.model_validate_json(data)
    except ValidationError as exc:
        raise CpgSubstrateError("PROJECTION_SCHEMA_INVALID", f"{exc.error_count()} error(s)") from exc
