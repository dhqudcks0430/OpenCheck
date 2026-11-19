"""Threat-model two-layer contracts (spec §4–§6): per-class recipe and per-target policy.

Idiom fields carry the §9 I4 charset validator as a custom pydantic error type
(:data:`IDIOM_UNSAFE_ERROR`) so the loader can map it to ``RECIPE_IDIOM_UNSAFE`` /
``POLICY_IDIOM_UNSAFE``; every other violation is a schema error. The validator runs whenever a
model is built, so no idiom can reach the compiler without passing it (I7).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated, Literal, NamedTuple

from pydantic import AfterValidator, Field, model_validator
from pydantic_core import PydanticCustomError

from opencheck.contracts.models import FrozenStrictModel

RECIPE_SCHEMA_VERSION = "opencheck.threat-recipe.v1"
TARGET_SCHEMA_VERSION = "opencheck.threat-target-policy.v1"
IDIOM_UNSAFE_ERROR = "opencheck_idiom_unsafe"

MAX_IDIOM_CHARS = 128
MAX_IDIOMS = 32

CLASS_SLUG_PATTERN = r"^[a-z][a-z0-9-]{1,47}$"
TARGET_NAME_PATTERN = r"^[a-z][a-z0-9-]{1,63}$"
CWE_PATTERN = r"^CWE-[1-9][0-9]{0,5}$"
LANGUAGE_PATTERN = r"^[a-z][a-z0-9_]{0,31}$"
POC_TEMPLATE_PATTERN = r"^recipes/poc/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$"

# I4: printable ASCII 0x20-0x7E excluding '"' (0x22) and ';' (0x3B). Write ';' as \x3b.
_REGEX_IDIOM_RE = re.compile(r"[\x20\x21\x23-\x3a\x3c-\x7e]{1,128}")
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")

ConfirmedMeaning = Literal["tainted_reaches_sink", "working_exploit", "unobservable"]
OracleMode = Literal["iast_sink", "reflection", "marker_file", "oob_callback", "timing"]
RecipeKind = Literal["sink", "dispatch"]


def _unsafe() -> PydanticCustomError:
    return PydanticCustomError(IDIOM_UNSAFE_ERROR, "idiom rejected by the I4 charset policy")


def validate_regex_idiom(value: str) -> str:
    if not _REGEX_IDIOM_RE.fullmatch(value):
        raise _unsafe()
    return value


def validate_identifier_idiom(value: str) -> str:
    if not _IDENTIFIER_RE.fullmatch(value):
        raise _unsafe()
    return value


RegexIdiom = Annotated[
    str,
    AfterValidator(validate_regex_idiom),
    Field(json_schema_extra={"pattern": r"^[\x20\x21\x23-\x3a\x3c-\x7e]{1,128}$"}),
]
IdentifierIdiom = Annotated[
    str,
    AfterValidator(validate_identifier_idiom),
    Field(json_schema_extra={"pattern": r"^[A-Za-z_][A-Za-z0-9_]{0,127}$"}),
]
ClassSlug = Annotated[str, Field(pattern=CLASS_SLUG_PATTERN)]
LanguageName = Annotated[str, Field(pattern=LANGUAGE_PATTERN)]


class RecipeLanguageEntryV1(FrozenStrictModel):
    """One (class, language) entry of a recipe."""

    static_discovery: bool = True
    source_idioms: tuple[RegexIdiom, ...] = Field(max_length=MAX_IDIOMS)
    sink_idioms: tuple[IdentifierIdiom, ...] = Field(max_length=MAX_IDIOMS)
    sanitizers: tuple[IdentifierIdiom, ...] = Field(max_length=MAX_IDIOMS)
    expected_sink: str | None = Field(default=None, min_length=1, max_length=MAX_IDIOM_CHARS)

    @model_validator(mode="after")
    def _discovery_shape(self) -> RecipeLanguageEntryV1:
        if self.static_discovery and not self.sink_idioms:
            raise ValueError("static_discovery entries need at least one sink idiom")
        if not self.static_discovery and self.sink_idioms:
            raise ValueError("oracle-only entries must have empty sink_idioms")
        return self


class ThreatRecipeV1(FrozenStrictModel):
    """Layer 1: per-class recipe (`recipes/<class>.json`)."""

    schema_version: Literal["opencheck.threat-recipe.v1"]
    kind: RecipeKind
    vuln_class: ClassSlug = Field(alias="class")
    cwe: str | None = Field(pattern=CWE_PATTERN)
    languages: dict[LanguageName, RecipeLanguageEntryV1] = Field(min_length=1, max_length=8)
    confirmed_meaning: ConfirmedMeaning
    oracle_mode: OracleMode
    poc_template_ref: str | None = Field(default=None, pattern=POC_TEMPLATE_PATTERN, max_length=256)

    @model_validator(mode="after")
    def _kind_shape(self) -> ThreatRecipeV1:
        if self.poc_template_ref is not None and ".." in self.poc_template_ref.split("/"):
            raise ValueError("poc_template_ref must not contain '..'")
        if self.kind == "sink":
            if self.cwe is None:
                raise ValueError("sink recipes need a cwe")
            return self
        if self.cwe is not None or self.confirmed_meaning != "unobservable":
            raise ValueError("dispatch recipes have cwe null and confirmed_meaning unobservable")
        for entry in self.languages.values():
            if entry.expected_sink is not None or entry.source_idioms or not entry.static_discovery:
                raise ValueError("dispatch entries: no expected_sink, no own sources, static only")
        return self


class TargetLanguageOverrideV1(FrozenStrictModel):
    extra_sources: tuple[RegexIdiom, ...] = Field(default=(), max_length=MAX_IDIOMS)
    extra_sink_idioms: dict[ClassSlug, tuple[IdentifierIdiom, ...]] = Field(default_factory=dict, max_length=64)

    @model_validator(mode="after")
    def _caps(self) -> TargetLanguageOverrideV1:
        if any(len(v) > MAX_IDIOMS for v in self.extra_sink_idioms.values()):
            raise ValueError("too many extra sink idioms")
        return self


class ThreatTargetPolicyV1(FrozenStrictModel):
    """Layer 2: per-target policy (`policies/<name>.json`) — scope and widening overrides only."""

    schema_version: Literal["opencheck.threat-target-policy.v1"]
    name: str = Field(pattern=TARGET_NAME_PATTERN)
    enabled_classes: tuple[ClassSlug, ...] = Field(min_length=1, max_length=64)
    overrides: dict[LanguageName, TargetLanguageOverrideV1] = Field(default_factory=dict, max_length=8)

    @model_validator(mode="after")
    def _unique(self) -> ThreatTargetPolicyV1:
        if len(set(self.enabled_classes)) != len(self.enabled_classes):
            raise ValueError("enabled_classes must be unique")
        return self


@dataclass(frozen=True)
class PolicyAuthorityV1:
    """Caller-injected authority data (§6.5). Required, no default; empty sets fail closed."""

    known_cwes: frozenset[str]
    supported_languages: frozenset[str]
    safe_demo_capable: frozenset[tuple[str, str]]

    def __post_init__(self) -> None:
        for name in ("known_cwes", "supported_languages", "safe_demo_capable"):
            if not isinstance(getattr(self, name), frozenset):
                raise TypeError(f"PolicyAuthorityV1.{name} must be a frozenset")


class ResolvedClassV1(FrozenStrictModel):
    vuln_class: ClassSlug = Field(alias="class")
    cwe: str | None = Field(pattern=CWE_PATTERN)
    kind: RecipeKind
    source_regexes: tuple[RegexIdiom, ...] = Field(min_length=1, max_length=2 * 64)
    sink_idioms: tuple[IdentifierIdiom, ...] = Field(min_length=1, max_length=2 * MAX_IDIOMS)
    sanitizer_hints: tuple[IdentifierIdiom, ...] = Field(max_length=MAX_IDIOMS)
    expected_sink: str | None
    oracle_mode: OracleMode
    confirmed_meaning: ConfirmedMeaning  # effective (collapsed, §7 / I6)


class ResolvedPolicyV1(FrozenStrictModel):
    target_name: str = Field(pattern=TARGET_NAME_PATTERN)
    language: LanguageName
    classes: tuple[ResolvedClassV1, ...] = Field(min_length=1, max_length=64)
    skipped_classes: tuple[str, ...]
    oracle_only_classes: tuple[str, ...]
    recipe_digest: str
    target_digest: str


EmitMode = Literal["parity", "flow"]
PARITY_EMIT_VERSION = "opencheck.cpgql-emit.parity.v1"
FLOW_EMIT_VERSION = "opencheck.cpgql-emit.flow.v2"


class CompiledQueryV1(FrozenStrictModel):
    language: str
    emit: EmitMode
    emit_version: Literal["opencheck.cpgql-emit.parity.v1", "opencheck.cpgql-emit.flow.v2"]
    cpgql: str
    classes: tuple[str, ...]
    source_set_count: int = Field(ge=1)
    recipe_digest: str
    target_digest: str


class ConfirmationRecipeView(NamedTuple):
    """§6.3 read-only view served to design ② (confirmation oracle)."""

    vuln_class: str
    expected_sink: str | None
    oracle_mode: OracleMode
    confirmed_meaning: ConfirmedMeaning


def effective_meaning(meaning: ConfirmedMeaning, oracle_mode: OracleMode,
                      expected_sink: str | None) -> ConfirmedMeaning:
    """I6: collapse IAST-dependent meanings to ``unobservable`` when no sensor exists.

    Per spec §7, ``tainted_reaches_sink`` (the headline CONFIRMED) is observable **only**
    through the IAST sink path: ``oracle_mode == iast_sink`` with a non-null ``expected_sink``.
    Any other mode (e.g. ``reflection``) cannot witness a marker at the inner sink, so a
    ``tainted_reaches_sink`` meaning there must not authorize confirmation and collapses to
    ``unobservable`` (defense in depth; the loader also rejects such a recipe at authoring time).
    """
    if meaning == "tainted_reaches_sink" and oracle_mode != "iast_sink":
        return "unobservable"
    if expected_sink is None and (meaning == "tainted_reaches_sink" or oracle_mode == "iast_sink"):
        return "unobservable"
    return meaning
