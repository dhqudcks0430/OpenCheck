"""View-1003 CWE compatibility (static-domain-analysis spec §5 L4).

Two CWE ids are *compatible* for class-level localization scoring iff they are the same id, resolve to the
same View-1003 class, or one class is an ancestor of the other in the view. The normative taxonomy is the
kept catalog :data:`opencheck.core.cwe_view1003_classes.SOURCE_REVIEW_V7_CLASSES`
(MITRE CWE View-1003, taken whole); this module only indexes it. A class's ``cwe_ids`` lists the members
that roll up to it, and ``view_parent`` is its parent class in the view. An id outside the catalog resolves
to no class, so it is compatible only with an identical id (fail-closed — never silently cross-class).
"""
from __future__ import annotations

from opencheck.core.cwe_view1003_classes import (
    SOURCE_REVIEW_V7_CLASSES,
)

# The synthetic catch-all class groups ids that roll up to no real View-1003 member; its members share no
# weakness relation, so it must never unify two distinct ids (see ``cwe_compatible``).
_CATCH_ALL = "OTHER-WEAKNESS"

# "CWE-<n>" (member or class id) -> class id; and class id -> its view parent (or None at a root).
_MEMBER_TO_CLASS: dict[str, str] = {}
_PARENT: dict[str, str | None] = {}
for _entry in SOURCE_REVIEW_V7_CLASSES:
    _cid = _entry["class_id"]
    _PARENT[_cid] = _entry["view_parent"]
    _MEMBER_TO_CLASS[_cid] = _cid  # a class id is a member of itself (e.g. CWE-89 -> CWE-89)
    for _n in _entry["cwe_ids"]:
        _MEMBER_TO_CLASS[f"CWE-{_n}"] = _cid
del _entry, _cid, _n


def class_of(cwe: str) -> str | None:
    """The View-1003 class a CWE id rolls up to, or ``None`` if the id is outside the catalog."""
    return _MEMBER_TO_CLASS.get(cwe)


def _ancestors(class_id: str) -> set[str]:
    """``class_id`` and every class above it via ``view_parent`` (cycle-safe)."""
    seen: set[str] = set()
    cur: str | None = class_id
    while cur is not None and cur not in seen:
        seen.add(cur)
        cur = _PARENT.get(cur)
    return seen


def cwe_compatible(a: str, b: str) -> bool:
    """True iff ``a`` and ``b`` are the same id, the same class, or one class is an ancestor of the other."""
    if a == b:
        return True
    ca, cb = class_of(a), class_of(b)
    if ca is None or cb is None:
        return False
    # the catch-all is not a weakness class: its members are compatible only with an identical id (handled
    # above), never with each other or anything else.
    if ca == _CATCH_ALL or cb == _CATCH_ALL:
        return False
    if ca == cb:
        return True
    return ca in _ancestors(cb) or cb in _ancestors(ca)
