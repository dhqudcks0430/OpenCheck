"""Typed policy errors (spec §10). Messages are bounded and never carry file contents."""
from __future__ import annotations

from typing import Literal, get_args

PolicyErrorCode = Literal[
    "RECIPE_SCHEMA_INVALID",
    "RECIPE_TOO_LARGE",
    "RECIPE_DUPLICATE_CLASS",
    "RECIPE_CWE_UNKNOWN",
    "RECIPE_IDIOM_UNSAFE",
    "POLICY_IDIOM_UNSAFE",
    "POLICY_CPG_PATH_UNSAFE",
    "RECIPE_NO_SOURCES",
    "RECIPE_MEANING_UNSUPPORTED",
    "POLICY_SCHEMA_INVALID",
    "POLICY_UNKNOWN_CLASS",
    "POLICY_OVERRIDE_FORBIDDEN",
    "POLICY_EMPTY_FOR_LANGUAGE",
    "POLICY_LANGUAGE_UNSUPPORTED",
    # Threat-model v2 (static-domain-analysis). Load is all-or-nothing, fail-closed.
    "THREAT_MODEL_SCHEMA_INVALID",
    "THREAT_MODEL_TOO_LARGE",
    "THREAT_MODEL_IDIOM_UNSAFE",
    "THREAT_MODEL_DOMAIN_UNSUPPORTED",
    "THREAT_MODEL_FACET_MISMATCH",
    "THREAT_MODEL_SCOPE_UNKNOWN",
    "THREAT_MODEL_CONFIRMATION_PRESENT",
    "THREAT_MODEL_DUPLICATE_ID",
]

POLICY_ERROR_CODES: frozenset[str] = frozenset(get_args(PolicyErrorCode))

_MAX_DETAIL = 160


class PolicyError(Exception):
    """A typed, fail-closed policy error. ``code`` is one of :data:`POLICY_ERROR_CODES`."""

    def __init__(self, code: PolicyErrorCode, detail: str = "") -> None:
        if code not in POLICY_ERROR_CODES:
            raise ValueError("unknown policy error code")
        self.code: PolicyErrorCode = code
        self.detail = detail[:_MAX_DETAIL]
        super().__init__(f"{code}: {self.detail}" if self.detail else code)
