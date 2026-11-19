"""Leaf graph-schema layer: stdlib + pydantic only, no other project package imports.

Re-export shim kept for one release when WI-06 moves this package to ``graph/schema/``
(provenance spec §6.2). ``_IssuerCapability`` and ``_SENTINEL`` are deliberately not
re-exported.
"""

from .provenance import (
    PROVENANCE_AUTHORITY,
    Provenance,
    ProvenanceIssuer,
    ProvenanceStampV1,
    ProvenanceViolation,
    assert_may_issue,
    coerce_provenance,
    issue_stamp,
    provenance_of_derivation,
    provenance_of_graft_confidence,
    verify_stamp,
)

__all__ = [
    "PROVENANCE_AUTHORITY",
    "Provenance",
    "ProvenanceIssuer",
    "ProvenanceStampV1",
    "ProvenanceViolation",
    "assert_may_issue",
    "coerce_provenance",
    "issue_stamp",
    "provenance_of_derivation",
    "provenance_of_graft_confidence",
    "verify_stamp",
]
