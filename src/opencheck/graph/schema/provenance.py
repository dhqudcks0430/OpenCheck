"""Evidence-grade (provenance) enum and issuing-authority contract.

Design ① — Provenance Type System
(`docs/design/infra/provenance.md`).

This is a leaf module: it imports only the standard library and pydantic, never any
other project package (§6.2, enforced by ``tests/graph/schema``).

Authority (§8.1, owner decision B4 = option A):

* ``assert_may_issue`` is an advisory *consistency* check of a (grade, issuer)
  pair against ``PROVENANCE_AUTHORITY``; it is not authentication.
* A ``ProvenanceStampV1`` cannot be built from public fields. The only path is
  ``issue_stamp(capability, grade)``, where the capability is the module-private
  per-(issuer, grade) sentinel ``_SENTINEL[(issuer, grade)]``.
* ``verify_stamp`` checks *identity*: ``stamp._cap is _SENTINEL[(issued_by, grade)]``.
  Direct construction, ``model_validate``/``model_construct``/JSON
  deserialisation and ``model_copy(update=...)`` re-grading are rejected.
* Phase 1 creates no ``(CONFIRMATION_ORACLE, CONFIRMED)`` sentinel, so a
  ``CONFIRMED`` stamp is unconstructible on every path until oracle unit ②.

Grade absence is ``Provenance | None`` (owner decision B3); there is no fifth
"unknown" member.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType
from typing import Any, Final, NoReturn

from pydantic import BaseModel, ConfigDict, PrivateAttr, ValidationInfo, model_validator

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


class Provenance(str, Enum):
    """Epistemic grade of a graph fact. Declaration order is NOT a trust order."""

    OBSERVED = "observed"  # deterministic Joern/CPG fact
    INFERRED = "inferred"  # rule-based derivation of a deterministic analysis
    AGENT_PROPOSED = "agent_proposed"  # agent hypothesis — not evidence
    CONFIRMED = "confirmed"  # runtime confirmation by the oracle


class ProvenanceIssuer(str, Enum):
    """Subjects that may issue a grade.

    Critique, execution, evaluation and the host orchestrator are deliberately
    absent: they cannot issue any grade.
    """

    JOERN_ADAPTER = "joern_adapter"
    DETERMINISTIC_ANALYZER = "deterministic_analyzer"
    ANALYSIS_AGENT = "analysis_agent"
    CONFIRMATION_ORACLE = "confirmation_oracle"


UNAUTHORIZED_ISSUER: Final = "PROVENANCE:UNAUTHORIZED_ISSUER"
UNKNOWN_GRADE: Final = "PROVENANCE:UNKNOWN_GRADE"
UNKNOWN_ISSUER: Final = "PROVENANCE:UNKNOWN_ISSUER"
FORGED_STAMP: Final = "PROVENANCE:FORGED_STAMP"

# Fixed, bounded messages: input values are never echoed (§7, §8).
_MESSAGES: Final[Mapping[str, str]] = MappingProxyType(
    {
        UNAUTHORIZED_ISSUER: "issuer is not authorized for this provenance grade",
        UNKNOWN_GRADE: "value is not a known provenance grade",
        UNKNOWN_ISSUER: "value is not a known provenance issuer",
        FORGED_STAMP: "provenance stamp was not issued through an authorized capability",
    }
)


class ProvenanceViolation(Exception):
    """Fail-closed provenance contract violation carrying a fixed ``code``.

    Deliberately not a ``ValueError`` subclass, so pydantic validators raising
    it propagate the violation unchanged instead of wrapping it in a
    ``ValidationError``.
    """

    def __init__(self, code: str) -> None:
        if code not in _MESSAGES:
            raise ValueError("unknown provenance violation code")
        self.code = code
        super().__init__(f"{code}: {_MESSAGES[code]}")


PROVENANCE_AUTHORITY: Final[Mapping[Provenance, frozenset[ProvenanceIssuer]]] = (
    MappingProxyType(
        {
            Provenance.OBSERVED: frozenset(
                {
                    ProvenanceIssuer.JOERN_ADAPTER,
                    ProvenanceIssuer.DETERMINISTIC_ANALYZER,
                }
            ),
            Provenance.INFERRED: frozenset({ProvenanceIssuer.DETERMINISTIC_ANALYZER}),
            Provenance.AGENT_PROPOSED: frozenset({ProvenanceIssuer.ANALYSIS_AGENT}),
            Provenance.CONFIRMED: frozenset({ProvenanceIssuer.CONFIRMATION_ORACLE}),
        }
    )
)


def _fail(code: str) -> NoReturn:
    raise ProvenanceViolation(code) from None


def _exact_member(enum_type: type[Enum], value: object, code: str) -> Any:
    if isinstance(value, enum_type):
        return value
    if type(value) is str:
        for member in enum_type:
            if member.value == value:
                return member
    _fail(code)


def coerce_provenance(value: str | Provenance) -> Provenance:
    """Exact lowercase-value match only; case variants, whitespace, other vocabularies reject."""
    return _exact_member(Provenance, value, UNKNOWN_GRADE)


def _coerce_issuer(value: str | ProvenanceIssuer) -> ProvenanceIssuer:
    return _exact_member(ProvenanceIssuer, value, UNKNOWN_ISSUER)


def assert_may_issue(grade: Provenance, issuer: ProvenanceIssuer) -> None:
    """Advisory consistency check against ``PROVENANCE_AUTHORITY`` (not authentication, §8.1)."""
    grade = coerce_provenance(grade)
    issuer = _coerce_issuer(issuer)
    if issuer not in PROVENANCE_AUTHORITY[grade]:
        _fail(UNAUTHORIZED_ISSUER)


class _IssuerCapability:
    """Module-private (issuer, grade) sentinel. Identity is the only thing that matters."""

    __slots__ = ("_grade", "_issuer")

    def __init__(self, issuer: ProvenanceIssuer, grade: Provenance) -> None:
        object.__setattr__(self, "_issuer", issuer)
        object.__setattr__(self, "_grade", grade)

    @property
    def issuer(self) -> ProvenanceIssuer:
        return self._issuer

    @property
    def grade(self) -> Provenance:
        return self._grade

    def __setattr__(self, name: str, value: object) -> NoReturn:
        raise AttributeError("capability is immutable")

    # Copying keeps identity; serialisation would mint a new object, so refuse it.
    def __copy__(self) -> _IssuerCapability:
        return self

    def __deepcopy__(self, memo: dict[int, object]) -> _IssuerCapability:
        return self

    def __reduce__(self) -> NoReturn:
        raise TypeError("capability cannot be serialized")

    def __repr__(self) -> str:
        return "<provenance capability>"


# One sentinel per authorized (issuer, grade) pair, created at import time.
# Phase 1 (§8.1): the (CONFIRMATION_ORACLE, CONFIRMED) sentinel is NOT created;
# oracle unit ② introduces it.
_SENTINEL: Mapping[tuple[ProvenanceIssuer, Provenance], _IssuerCapability] = (
    MappingProxyType(
        {
            (issuer, grade): _IssuerCapability(issuer, grade)
            for grade, issuers in PROVENANCE_AUTHORITY.items()
            for issuer in sorted(issuers, key=lambda item: item.value)
            if grade is not Provenance.CONFIRMED
        }
    )
)

_CAPABILITY_CONTEXT_KEY: Final = object()


def _registered(
    issuer: ProvenanceIssuer, grade: Provenance
) -> _IssuerCapability | None:
    # Read the module global at call time (never cache): the registry is the authority.
    return _SENTINEL.get((issuer, grade))


class ProvenanceStampV1(BaseModel):
    """Issued, immutable provenance stamp. Build only via ``issue_stamp``.

    The capability is held in a private attribute: it is excluded from
    ``model_dump``/JSON, so the wire form is exactly ``{"grade", "issued_by"}``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    grade: Provenance
    issued_by: ProvenanceIssuer

    _cap: _IssuerCapability | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _require_capability(self, info: ValidationInfo) -> ProvenanceStampV1:
        assert_may_issue(self.grade, self.issued_by)
        context = info.context
        capability = None
        if isinstance(context, dict):
            capability = context.get(_CAPABILITY_CONTEXT_KEY)
        expected = _registered(self.issued_by, self.grade)
        if expected is None or capability is not expected:
            _fail(FORGED_STAMP)
        self._cap = capability
        return self

    @classmethod
    def model_construct(cls, *args: Any, **kwargs: Any) -> NoReturn:
        _fail(FORGED_STAMP)

    def model_copy(
        self, *, update: Mapping[str, Any] | None = None, deep: bool = False
    ) -> ProvenanceStampV1:
        copied = super().model_copy(update=update, deep=deep)
        # A re-graded copy keeps the source sentinel, which is not the registered
        # sentinel of the new (issuer, grade): reject it here, not only at consumption.
        return verify_stamp(copied)


def issue_stamp(capability: _IssuerCapability, grade: Provenance) -> ProvenanceStampV1:
    """The only construction path for ``ProvenanceStampV1`` (§8.1 option A)."""
    if not isinstance(capability, _IssuerCapability):
        _fail(FORGED_STAMP)
    grade = coerce_provenance(grade)
    issuer = capability.issuer
    assert_may_issue(grade, issuer)
    if capability.grade is not grade:
        _fail(UNAUTHORIZED_ISSUER)
    if _registered(issuer, grade) is not capability:
        _fail(FORGED_STAMP)
    return ProvenanceStampV1.model_validate(
        {"grade": grade, "issued_by": issuer},
        context={_CAPABILITY_CONTEXT_KEY: capability},
    )


def verify_stamp(stamp: object) -> ProvenanceStampV1:
    """Consume-time check by identity; returns the stamp or raises ``FORGED_STAMP``."""
    if type(stamp) is not ProvenanceStampV1:
        _fail(FORGED_STAMP)
    grade = stamp.__dict__.get("grade")
    issuer = stamp.__dict__.get("issued_by")
    if not isinstance(grade, Provenance) or not isinstance(issuer, ProvenanceIssuer):
        _fail(FORGED_STAMP)
    if issuer not in PROVENANCE_AUTHORITY[grade]:
        _fail(UNAUTHORIZED_ISSUER)
    private = getattr(stamp, "__pydantic_private__", None) or {}
    expected = _registered(issuer, grade)
    if expected is None or private.get("_cap") is not expected:
        _fail(FORGED_STAMP)
    return stamp


# --- Safe read-only projections (owner decision: B1/B2 DEFERRED) -----------------
# Only the two settled mappings are provided. Producers are NOT wired to them.

_DERIVATION_PROJECTION: Final[Mapping[str, Provenance | None]] = MappingProxyType(
    {
        "MODEL_PROPOSED": Provenance.AGENT_PROPOSED,
        # Mapping undecided (B1): grade absence, never a guessed grade.
        "HOST_VALIDATED": None,
        "ADAPTER_PROVEN": None,
    }
)

_GRAFT_CONFIDENCE_PROJECTION: Final[Mapping[str, Provenance]] = MappingProxyType(
    {"extracted": Provenance.OBSERVED, "inferred": Provenance.INFERRED}
)


def provenance_of_derivation(value: str) -> Provenance | None:
    """Project an ``EvidenceDerivation`` value. ``MODEL_PROPOSED`` → ``AGENT_PROPOSED``.

    ``HOST_VALIDATED``/``ADAPTER_PROVEN`` return ``None`` until B1 is decided;
    any other input is rejected with ``PROVENANCE:UNKNOWN_GRADE``.
    """
    if type(value) is not str or value not in _DERIVATION_PROJECTION:
        _fail(UNKNOWN_GRADE)
    return _DERIVATION_PROJECTION[value]


def provenance_of_graft_confidence(value: str) -> Provenance:
    """Project graft ``confidence``: ``extracted`` → ``OBSERVED``, ``inferred`` → ``INFERRED``."""
    if type(value) is not str or value not in _GRAFT_CONFIDENCE_PROJECTION:
        _fail(UNKNOWN_GRADE)
    return _GRAFT_CONFIDENCE_PROJECTION[value]
