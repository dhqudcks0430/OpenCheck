"""Module status integrity as a pure function of represented facts (spec §4.1, §4.2).

The recorded ``status``/``failure_code``/``substrate``/``fallback_reason`` of a module are *derived*
values. Validators never trust them: they recompute every derived value from the facts below and
reject any mismatch as ``PROJECTION_SCHEMA_INVALID``. Order matters and is fixed by the spec:
(0) well-formedness pre-check, then rules 1–8, first match wins.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

Frontend = Literal["jssrc2cpg", "pysrc2cpg", "javasrc2cpg"]
ModuleStatus = Literal["OK", "PARTIAL", "FAILED", "TIMEOUT", "UNSUPPORTED", "UNAVAILABLE", "DISCOVERY_FAILED"]
FallbackReason = Literal["CPG_BUILD_FAILED", "CPG_BUILD_TIMEOUT", "CPG_PARTIAL", "JOERN_UNAVAILABLE"]
CpgTruncationCode = Literal[
    "MODULE_LIMIT", "FILE_LIMIT", "SYMBOL_LIMIT", "CALL_LIMIT", "FLOW_LIMIT", "HOP_LIMIT", "PARSE_TIMEOUT", "QUERY_TIMEOUT",
]
BuildOutcome = Literal["NOT_ATTEMPTED", "PARSED", "PARSE_TIMEOUT", "QUERY_TIMEOUT", "BUILD_ERROR", "QUERY_ERROR"]
Discovery = Literal["IDENTIFIED", "FAILED"]
LanguageBucket = Literal["python", "javascript", "java", "unknown"]
Substrate = Literal["CPG", "PYTHON_AST_FALLBACK", "NONE"]

# §4.3: verified tier-1 set vs provisional candidates. Support decisions use SUPPORTED_FRONTENDS only.
VERIFIED_FRONTENDS: frozenset[str] = frozenset({"jssrc2cpg", "pysrc2cpg"})
PROVISIONAL_FRONTENDS: frozenset[str] = frozenset({"javasrc2cpg"})
SUPPORTED_FRONTENDS: frozenset[str] = VERIFIED_FRONTENDS

# Language token -> frontend id. Tokens are never compared with frontend ids directly.
LANGUAGE_TO_FRONTEND: dict[str, str] = {"python": "pysrc2cpg", "javascript": "jssrc2cpg", "java": "javasrc2cpg"}

# §8 closed error-code set (module failure codes + projection-level errors).
MODULE_FAILURE_CODES: frozenset[str] = frozenset({
    "UNSUPPORTED_LANGUAGE", "JOERN_UNAVAILABLE", "CPG_BUILD_FAILED", "CPG_BUILD_TIMEOUT", "CPG_QUERY_FAILED",
    "CPG_QUERY_TIMEOUT", "CPG_PARTIAL", "MODULE_DISCOVERY_FAILED",
})
ERROR_CODES: frozenset[str] = MODULE_FAILURE_CODES | {"PROJECTION_SCHEMA_INVALID", "PATH_ESCAPE", "LIMIT_EXCEEDED"}

NOT_ATTEMPTED_STATUSES: frozenset[str] = frozenset({"DISCOVERY_FAILED", "UNSUPPORTED", "UNAVAILABLE"})
ATTEMPTED_STATUSES: frozenset[str] = frozenset({"OK", "PARTIAL", "FAILED", "TIMEOUT"})


class CpgIntegrityError(ValueError):
    """Represented-but-invalid fact combination; always surfaces as ``PROJECTION_SCHEMA_INVALID``."""

    code = "PROJECTION_SCHEMA_INVALID"


def effective_supported_frontends(provisional_smoke: bool) -> frozenset[str]:
    return SUPPORTED_FRONTENDS | (PROVISIONAL_FRONTENDS if provisional_smoke else frozenset())


def is_supported_language(detected_language: str | None, provisional_smoke: bool) -> bool:
    if detected_language is None or detected_language not in LANGUAGE_TO_FRONTEND:
        return False
    return LANGUAGE_TO_FRONTEND[detected_language] in effective_supported_frontends(provisional_smoke)


def language_bucket(detected_language: str | None, provisional_smoke: bool) -> LanguageBucket:
    if is_supported_language(detected_language, provisional_smoke):
        return detected_language  # type: ignore[return-value]
    return "unknown"


def expected_frontend(detected_language: str | None, provisional_smoke: bool) -> str | None:
    return LANGUAGE_TO_FRONTEND[detected_language] if is_supported_language(detected_language, provisional_smoke) else None  # type: ignore[index]


@dataclass(frozen=True)
class StatusFacts:
    discovery: Discovery
    detected_language: str | None
    joern_available: bool
    provisional_smoke: bool
    build_outcome: BuildOutcome
    files_total: int
    files_parsed: int
    truncations: tuple[str, ...]
    has_build_products: bool  # any symbols/calls/flows present


def check_well_formed(facts: StatusFacts) -> None:
    """§4.1 (0): reject representable-but-invalid fact combinations before deriving a status."""
    f = facts
    supported = is_supported_language(f.detected_language, f.provisional_smoke)
    if not 0 <= f.files_parsed <= f.files_total:
        raise CpgIntegrityError("files_parsed out of range")
    if f.files_total == 0 and f.discovery != "FAILED":
        raise CpgIntegrityError("files_total==0 requires discovery FAILED")
    if (f.discovery == "FAILED") != (f.detected_language is None):
        raise CpgIntegrityError("discovery FAILED <=> detected_language is None")
    must_skip = f.discovery == "FAILED" or not supported or not f.joern_available
    if (f.build_outcome == "NOT_ATTEMPTED") != must_skip:
        raise CpgIntegrityError("build_outcome NOT_ATTEMPTED <=> (discovery FAILED or unsupported or Joern unavailable)")
    if f.build_outcome == "NOT_ATTEMPTED" and (f.files_parsed or f.truncations or f.has_build_products):
        raise CpgIntegrityError("a module whose build was not attempted carries no parse/build products")
    if f.provisional_smoke and f.detected_language != "java":
        raise CpgIntegrityError("provisional_smoke is only valid for java")


def derive_status(facts: StatusFacts) -> ModuleStatus:
    """§4.1 rules 1–8, first match wins (after the well-formedness pre-check)."""
    check_well_formed(facts)
    f = facts
    if f.discovery == "FAILED":
        return "DISCOVERY_FAILED"
    if not is_supported_language(f.detected_language, f.provisional_smoke):
        return "UNSUPPORTED"
    if not f.joern_available:
        return "UNAVAILABLE"
    if f.build_outcome in ("PARSE_TIMEOUT", "QUERY_TIMEOUT"):
        return "TIMEOUT"
    if f.build_outcome in ("BUILD_ERROR", "QUERY_ERROR"):
        return "FAILED"
    # build_outcome == "PARSED"
    if f.files_parsed == 0:
        return "FAILED"
    if f.files_parsed == f.files_total and not f.truncations:
        return "OK"
    return "PARTIAL"


_FAILURE_CODE: dict[tuple[str, str], str | None] = {
    ("OK", "PARSED"): None,
    ("PARTIAL", "PARSED"): "CPG_PARTIAL",
    ("FAILED", "PARSED"): "CPG_BUILD_FAILED",       # 0/N parsed
    ("FAILED", "BUILD_ERROR"): "CPG_BUILD_FAILED",
    ("FAILED", "QUERY_ERROR"): "CPG_QUERY_FAILED",
    ("TIMEOUT", "PARSE_TIMEOUT"): "CPG_BUILD_TIMEOUT",
    ("TIMEOUT", "QUERY_TIMEOUT"): "CPG_QUERY_TIMEOUT",
    ("DISCOVERY_FAILED", "NOT_ATTEMPTED"): "MODULE_DISCOVERY_FAILED",
    ("UNSUPPORTED", "NOT_ATTEMPTED"): "UNSUPPORTED_LANGUAGE",
    ("UNAVAILABLE", "NOT_ATTEMPTED"): "JOERN_UNAVAILABLE",
}


def expected_failure_code(status: str, build_outcome: str) -> str | None:
    """§4.2 closed 1:1 binding of ``failure_code`` to (status, build_outcome)."""
    try:
        return _FAILURE_CODE[(status, build_outcome)]
    except KeyError as exc:  # unreachable after derive_status, kept fail-closed
        raise CpgIntegrityError("status/build_outcome combination has no failure code") from exc


def parse_ratio_text(files_parsed: int, files_total: int) -> str:
    return f"{files_parsed}/{files_total}"


def coverage_meets(files_parsed: int, files_total: int, min_parse_coverage: str) -> bool:
    if files_total <= 0:
        return False
    return Fraction(files_parsed, files_total) >= Fraction(min_parse_coverage)


def cpg_adoptable(status: str, *, truncations: tuple[str, ...], files_parsed: int, files_total: int,
                  min_parse_coverage: str) -> bool:
    """§4.1 PARTIAL adoption rule (fail-closed), shared by §4.2 cross-check, §5.3 view and §6 fallback."""
    if status == "OK":
        return True
    if status == "PARTIAL":
        return not truncations and coverage_meets(files_parsed, files_total, min_parse_coverage)
    return False


def expected_substrate(status: str, language: str, adoptable: bool) -> Substrate:
    if adoptable:
        return "CPG"
    if status in ("DISCOVERY_FAILED", "UNSUPPORTED"):
        return "NONE"
    # FAILED / TIMEOUT / UNAVAILABLE / non-adopted PARTIAL: Python only falls back (§6).
    return "PYTHON_AST_FALLBACK" if language == "python" else "NONE"


_FALLBACK_REASON: dict[str, str] = {
    "FAILED": "CPG_BUILD_FAILED",
    "TIMEOUT": "CPG_BUILD_TIMEOUT",
    "PARTIAL": "CPG_PARTIAL",
    "UNAVAILABLE": "JOERN_UNAVAILABLE",
}


def expected_fallback_reason(status: str, substrate: str) -> str | None:
    if substrate != "PYTHON_AST_FALLBACK":
        return None
    return _FALLBACK_REASON[status]
