"""View-1003 CWE compatibility (static-domain-analysis spec §5 L4: CWE 호환 = 동일/조상/자손)."""
from __future__ import annotations

from opencheck.core.cwe_view1003 import (
    class_of,
    cwe_compatible,
)


def test_class_of_resolves_member_to_class() -> None:
    # 564 rolls up to CWE-89 (SQL injection class); the class id resolves to itself.
    assert class_of("CWE-564") == "CWE-89"
    assert class_of("CWE-89") == "CWE-89"


def test_class_of_unknown_is_none() -> None:
    assert class_of("CWE-999999") is None


def test_identical_ids_compatible_even_outside_catalog() -> None:
    # exact id equality is trivially compatible, catalog membership notwithstanding.
    assert cwe_compatible("CWE-999999", "CWE-999999") is True


def test_same_class_compatible() -> None:
    # 89 and 564 are both the CWE-89 class.
    assert cwe_compatible("CWE-89", "CWE-564") is True


def test_ancestor_descendant_compatible_both_directions() -> None:
    # CWE-89 view_parent is CWE-74; ancestor/descendant is compatible either way.
    assert cwe_compatible("CWE-89", "CWE-74") is True
    assert cwe_compatible("CWE-74", "CWE-89") is True


def test_transitive_ancestor_compatible() -> None:
    # CWE-290 -> CWE-287 (parent). CWE-287 is a root; 290 and 294 are siblings under 287.
    assert cwe_compatible("CWE-290", "CWE-287") is True


def test_siblings_not_compatible() -> None:
    # CWE-290 and CWE-294 share parent CWE-287 but neither is ancestor of the other.
    assert cwe_compatible("CWE-290", "CWE-294") is False


def test_unrelated_classes_not_compatible() -> None:
    # CWE-89 (injection tree) vs CWE-287 (authentication tree): disjoint.
    assert cwe_compatible("CWE-89", "CWE-287") is False


def test_unknown_id_not_compatible_unless_identical() -> None:
    assert cwe_compatible("CWE-999999", "CWE-89") is False
    assert cwe_compatible("CWE-89", "CWE-999999") is False


def test_catch_all_members_not_mutually_compatible() -> None:
    # CWE-11 and CWE-489 both roll up to the synthetic OTHER-WEAKNESS catch-all, which groups unrelated
    # weaknesses; they must NOT be treated as the same class.
    assert class_of("CWE-11") == "OTHER-WEAKNESS"
    assert class_of("CWE-489") == "OTHER-WEAKNESS"
    assert cwe_compatible("CWE-11", "CWE-489") is False
    # an identical catch-all id is still trivially compatible with itself.
    assert cwe_compatible("CWE-11", "CWE-11") is True
