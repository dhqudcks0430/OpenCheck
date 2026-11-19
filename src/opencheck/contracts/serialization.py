from __future__ import annotations

import hashlib
import json
from typing import Any


def _reject_float(value: Any) -> None:
    if isinstance(value, float):
        raise TypeError("floating point values are not allowed in canonical artifacts")
    if isinstance(value, dict):
        for child in value.values():
            _reject_float(child)
    elif isinstance(value, list):
        for child in value:
            _reject_float(child)


def canonical_json_bytes(value: Any) -> bytes:
    _reject_float(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return f"sha256:{hashlib.sha256(value).hexdigest()}"


def canonical_hash(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))
