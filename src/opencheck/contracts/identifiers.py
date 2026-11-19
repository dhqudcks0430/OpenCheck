from __future__ import annotations

from typing import TypeGuard

HASH_PATTERN = r"^sha256:[0-9a-f]{64}$"


def is_canonical_hash(value: object) -> TypeGuard[str]:
    return (
        type(value) is str
        and value.startswith("sha256:")
        and len(value) == 71
        and all(
            character in "0123456789abcdef"
            for character in value.removeprefix("sha256:")
        )
    )
