"""Threat-model v2 contracts (static-domain-analysis spec §4).

One file = one class. A threat model is **data, not a prompt** (no target tokens). Every regex/idiom field
reuses the §9 I4 charset validator (no ``"`` or ``;`` — no CPGQL/string-break) **and** must compile in the
Python ``re`` dialect; globs get the charset check only (``*`` is not a valid regex). Exactly one discovery
facet per language, matched to the domain; the claim kind, must-cite loci and grade ceiling follow from the
facet; the core is always ``confirmation: null`` (the dynamic oracle is out of core, §12). Witness-free: every claim
kind caps at INFERRED (all witness edges are the agent's ``llm_inferred`` reading; there is no deterministic witness).
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator
from pydantic_core import PydanticCustomError

from opencheck.contracts.models import FrozenStrictModel
from opencheck.threat_models.models import (
    CWE_PATTERN,
    IDIOM_UNSAFE_ERROR,
    MAX_IDIOM_CHARS,
    MAX_IDIOMS,
    ConfirmedMeaning,
    LanguageName,
    OracleMode,
    validate_regex_idiom,
)

# ReDoS hardening for idioms that are later run over file content (spec §5 L1a scan). Threat models are
# TRUSTED authored data committed to the repo and reviewed — not attacker-controlled target input — so
# this is defense against an authoring mistake, not a hostile idiom. Two static load-time bounds:
#  - no quantified group `)*`, `)+`, `){...}` — covers the exponential class ((a+)+, (a{1,})+, ((a)+)+,
#    (a|aa)+, (.*)+). Shipped idioms use only `)?` or a group followed by a non-quantifier, so none trip it.
#  - at most MAX_UNBOUNDED_QUANTIFIERS `*`/`+` in one idiom, to bound polynomial (a*a*…b) degree.
# Combined with the scan-time line cap this bounds realistic authored idioms. Full adversarial-ReDoS
# immunity (RE2 / sandboxed matching) is a deferred hardening item (threat models are trusted); see
# PITFALLS 측정-13.
_REDOS_SHAPE = re.compile(r"\)[*+{]")
_UNBOUNDED_QUANTIFIER = re.compile(r"(?<!\\)[*+]")
MAX_UNBOUNDED_QUANTIFIERS = 4

THREAT_MODEL_V2_SCHEMA = "opencheck.threat-model.v2"

Domain = Literal["injection", "authz", "config", "logic"]
ClaimKind = Literal["taint_flow", "missing_control", "insecure_config", "invariant_violation"]
GradeCeiling = Literal["INFERRED"]
Entry = Literal["callable", "module_level"]


def _compilable_regex(value: str) -> str:
    """I4 charset (raises the idiom-unsafe custom error) then re-dialect compilation.

    Compilation failure — a syntax error, an oversized repetition (``OverflowError``) or a nesting
    blow-up (``RecursionError``) — is a plain ``ValueError`` so the loader maps it to a typed
    ``THREAT_MODEL_SCHEMA_INVALID`` instead of letting it escape.
    """
    validate_regex_idiom(value)
    if _REDOS_SHAPE.search(value):
        raise PydanticCustomError(IDIOM_UNSAFE_ERROR, "idiom has a quantified-group ReDoS shape")
    if len(_UNBOUNDED_QUANTIFIER.findall(value)) > MAX_UNBOUNDED_QUANTIFIERS:
        raise PydanticCustomError(IDIOM_UNSAFE_ERROR, "idiom has too many unbounded quantifiers")
    try:
        re.compile(value)
    except (re.error, OverflowError, RecursionError):
        raise ValueError("idiom is not a valid regular expression") from None
    return value


# Charset + compilable regex (sources, sinks, sanitizers, settings, values, matcher names).
RegexIdiomV2 = Annotated[str, AfterValidator(_compilable_regex),
                         Field(min_length=1, max_length=MAX_IDIOM_CHARS)]
# I4 charset only (globs: `*`/`/` are not valid regex, so no compilation).
GlobPattern = Annotated[str, AfterValidator(validate_regex_idiom),
                        Field(min_length=1, max_length=MAX_IDIOM_CHARS)]

# Facet-specific inspect-scope vocabularies (spec §4 — authz and logic differ).
AUTHZ_INSPECT_PATTERN = r"^(decorator|middleware|same_module|callers:[1-9][0-9]?)$"
LOGIC_INSPECT_PATTERN = r"^(function|service|db_constraint|callers:[1-9][0-9]?)$"
AuthzInspectScope = Annotated[str, Field(pattern=AUTHZ_INSPECT_PATTERN)]
LogicInspectScope = Annotated[str, Field(pattern=LOGIC_INSPECT_PATTERN)]

# Closed matcher-scope vocabulary (spec §4). Undefined token = invalid data (loader reject);
# a valid-but-unresolvable scope is a runtime AGENT_PROPOSED outcome, not a schema error.
MatcherScope = Literal[
    "route",
    "dominates_op",
    "dominates_op_with_denial",
    "result_enforced_denial",
    "queryset_scoped_to_request_user",
    "not_guarded_by_sufficiency_check",
    "amount_from_input_unvalidated",
    "money_as_float",
    "no_idempotency_key",
]
NodeKind = Literal[
    "decorator", "call", "comparison", "assignment", "construction", "route", "binary_op",
]

DOMAIN_FACET: dict[str, str] = {
    "injection": "taint",
    "authz": "missing_control",
    "config": "config_weakness",
    "logic": "logic_invariant",
}
FACET_CLAIM: dict[str, str] = {
    "taint": "taint_flow",
    "missing_control": "missing_control",
    "config_weakness": "insecure_config",
    "logic_invariant": "invariant_violation",
}
CLAIM_CEILING: dict[str, str] = {
    "taint_flow": "INFERRED",
    "insecure_config": "INFERRED",
    "missing_control": "INFERRED",
    "invariant_violation": "INFERRED",
}
CLAIM_MUST_CITE: dict[str, tuple[str, ...]] = {
    "taint_flow": ("entry_locus", "sink_locus", "flow_support"),
    "missing_control": ("entry_locus", "protected_op_locus", "inspected_scope_proof"),
    "insecure_config": ("setting_locus", "value_locus"),
    "invariant_violation": ("state_locus", "violation_locus", "invariant_ref"),
}

# Stable prefix on cross-field contract errors so the loader classifies without matching user data.
FACET_CONTRACT = "facet-contract:"


class MatcherV2(FrozenStrictModel):
    """A structural matcher: a node kind, an identifier selector (regex, I4-safe & compilable), a scope."""

    node_kind: NodeKind
    name: RegexIdiomV2
    scope: MatcherScope


class InertLegacyRecord(FrozenStrictModel):
    """A preserved, inert v1 record (spec §4 migration). Validated, never executed."""

    kind: Literal["sink", "dispatch"]
    static_discovery: bool
    confirmed_meaning: ConfirmedMeaning
    oracle_mode: OracleMode
    poc_template_ref: str | None = Field(default=None, max_length=256)
    expected_sink: str | None = Field(default=None, max_length=MAX_IDIOM_CHARS)
    source_idioms: tuple[GlobPattern, ...] = Field(default=(), max_length=MAX_IDIOMS)
    sink_idioms: tuple[GlobPattern, ...] = Field(default=(), max_length=MAX_IDIOMS)
    sanitizers: tuple[GlobPattern, ...] = Field(default=(), max_length=MAX_IDIOMS)


class TaintFacet(FrozenStrictModel):
    """injection / taint_flow (presence)."""

    source_idioms: tuple[RegexIdiomV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    sink_idioms: tuple[RegexIdiomV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    sanitizers: tuple[RegexIdiomV2, ...] = Field(default=(), max_length=MAX_IDIOMS)


class MissingControlFacet(FrozenStrictModel):
    """authz / missing_control (absence)."""

    protected_operations: tuple[RegexIdiomV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    required_check: tuple[MatcherV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    inspect_scope: tuple[AuthzInspectScope, ...] = Field(min_length=1, max_length=16)
    bypass_patterns: tuple[RegexIdiomV2, ...] = Field(default=(), max_length=MAX_IDIOMS)


class ConfigWeaknessFacet(FrozenStrictModel):
    """config / insecure_config (presence)."""

    files: tuple[GlobPattern, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    settings: tuple[RegexIdiomV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    insecure_values: tuple[RegexIdiomV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    safe_values: tuple[RegexIdiomV2, ...] = Field(default=(), max_length=MAX_IDIOMS)


class LogicInvariantFacet(FrozenStrictModel):
    """logic / invariant_violation (absence)."""

    invariant_source: str = Field(min_length=1, max_length=MAX_IDIOM_CHARS)
    invariant: str = Field(min_length=1, max_length=512)
    violation_patterns: tuple[MatcherV2, ...] = Field(min_length=1, max_length=MAX_IDIOMS)
    inspect_scope: tuple[LogicInspectScope, ...] = Field(min_length=1, max_length=16)


class DiscoveryV2(FrozenStrictModel):
    """Exactly one facet is set (checked against the domain by :class:`ThreatModelV2`)."""

    taint: TaintFacet | None = None
    missing_control: MissingControlFacet | None = None
    config_weakness: ConfigWeaknessFacet | None = None
    logic_invariant: LogicInvariantFacet | None = None

    def present(self) -> tuple[str, ...]:
        return tuple(
            name for name in ("taint", "missing_control", "config_weakness", "logic_invariant")
            if getattr(self, name) is not None
        )


class ClaimContractV2(FrozenStrictModel):
    claim_kind: ClaimKind
    must_cite: dict[ClaimKind, tuple[str, ...]] = Field(min_length=1)
    entry: Entry


class MetaV2(FrozenStrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_.]{1,63}$")
    name: str = Field(min_length=1, max_length=128)
    cwe_ids: tuple[Annotated[str, Field(pattern=CWE_PATTERN)], ...] = Field(min_length=1, max_length=16)
    domain: Domain
    severity: Literal["low", "medium", "high", "critical"]


class LanguageV2(FrozenStrictModel):
    discovery: DiscoveryV2
    reasoning_playbook: str = Field(min_length=1, max_length=8192)
    claim_contract: ClaimContractV2
    grade_ceiling_by_claim: dict[ClaimKind, GradeCeiling] = Field(min_length=1)
    confirmation: None = None


class ThreatModelV2(FrozenStrictModel):
    """Layer-1 per-class threat model (`threat-models/<id>.json`), spec §4."""

    schema_version: Literal["opencheck.threat-model.v2"]
    meta: MetaV2
    inert_legacy: dict[LanguageName, InertLegacyRecord] = Field(default_factory=dict, max_length=8)
    languages: dict[LanguageName, LanguageV2] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def _facet_claim_ceiling_consistency(self) -> ThreatModelV2:
        domain = self.meta.domain
        want_facet = DOMAIN_FACET[domain]
        want_claim = FACET_CLAIM[want_facet]
        for lang, entry in self.languages.items():
            present = entry.discovery.present()
            if present != (want_facet,):
                raise ValueError(
                    f"{FACET_CONTRACT} {lang}: domain {domain} needs exactly the {want_facet} facet, got {present}"
                )
            if entry.claim_contract.claim_kind != want_claim:
                raise ValueError(f"{FACET_CONTRACT} {lang}: claim_kind must be {want_claim}")
            if entry.claim_contract.must_cite.get(want_claim) != CLAIM_MUST_CITE[want_claim]:
                raise ValueError(f"{FACET_CONTRACT} {lang}: must_cite[{want_claim}] mismatch")
            if dict(entry.grade_ceiling_by_claim) != {want_claim: CLAIM_CEILING[want_claim]}:
                raise ValueError(
                    f"{FACET_CONTRACT} {lang}: grade_ceiling must be {{{want_claim!r}: {CLAIM_CEILING[want_claim]!r}}}"
                )
            if entry.claim_contract.entry == "module_level" and domain != "config":
                raise ValueError(f"{FACET_CONTRACT} {lang}: entry=module_level only for config")
        return self
