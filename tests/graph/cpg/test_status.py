"""T14 (pure part): status is a pure function of represented facts; well-formedness pre-check; §4.3 tiers."""
from __future__ import annotations

from dataclasses import replace

import pytest

from opencheck.graph.cpg.status import (
    LANGUAGE_TO_FRONTEND,
    PROVISIONAL_FRONTENDS,
    SUPPORTED_FRONTENDS,
    VERIFIED_FRONTENDS,
    CpgIntegrityError,
    StatusFacts,
    cpg_adoptable,
    derive_status,
    expected_failure_code,
    expected_fallback_reason,
    expected_substrate,
    is_supported_language,
    language_bucket,
)

BASE = StatusFacts(discovery="IDENTIFIED", detected_language="python", joern_available=True, provisional_smoke=False,
                   build_outcome="PARSED", files_total=10, files_parsed=10, truncations=(), has_build_products=True)


def test_frontend_tiers_are_verified_set_only() -> None:
    assert SUPPORTED_FRONTENDS == VERIFIED_FRONTENDS == frozenset({"jssrc2cpg", "pysrc2cpg"})
    assert PROVISIONAL_FRONTENDS == frozenset({"javasrc2cpg"})
    assert not SUPPORTED_FRONTENDS & PROVISIONAL_FRONTENDS
    assert LANGUAGE_TO_FRONTEND == {"python": "pysrc2cpg", "javascript": "jssrc2cpg", "java": "javasrc2cpg"}
    assert not is_supported_language("java", False) and is_supported_language("java", True)
    assert not is_supported_language("go", True) and not is_supported_language("jssrc2cpg", False)
    assert language_bucket("java", False) == "unknown" and language_bucket("java", True) == "java"


@pytest.mark.parametrize(("change", "status"), [
    ({}, "OK"),
    ({"discovery": "FAILED", "detected_language": None, "build_outcome": "NOT_ATTEMPTED", "files_parsed": 0,
      "has_build_products": False}, "DISCOVERY_FAILED"),
    ({"detected_language": "go", "build_outcome": "NOT_ATTEMPTED", "files_parsed": 0, "has_build_products": False},
     "UNSUPPORTED"),
    ({"detected_language": "java", "build_outcome": "NOT_ATTEMPTED", "files_parsed": 0, "has_build_products": False},
     "UNSUPPORTED"),  # PROVISIONAL java without the smoke flag
    ({"joern_available": False, "build_outcome": "NOT_ATTEMPTED", "files_parsed": 0, "has_build_products": False},
     "UNAVAILABLE"),
    ({"build_outcome": "PARSE_TIMEOUT", "files_parsed": 0}, "TIMEOUT"),
    ({"build_outcome": "QUERY_TIMEOUT"}, "TIMEOUT"),
    ({"build_outcome": "BUILD_ERROR", "files_parsed": 0}, "FAILED"),
    ({"build_outcome": "QUERY_ERROR"}, "FAILED"),                      # fatal wins even at 10/10 parsed
    ({"files_parsed": 0}, "FAILED"),                                   # 0/N parsed
    ({"files_parsed": 9}, "PARTIAL"),
    ({"truncations": ("SYMBOL_LIMIT",)}, "PARTIAL"),                   # all parsed but truncated: never OK
    ({"detected_language": "java", "provisional_smoke": True}, "OK"),  # explicit T6 smoke only
])
def test_status_partition(change: dict, status: str) -> None:
    assert derive_status(replace(BASE, **change)) == status


def test_go_unsupported_and_discovery_failed_are_distinguished_by_facts() -> None:
    common = {"build_outcome": "NOT_ATTEMPTED", "files_parsed": 0, "has_build_products": False, "files_total": 3}
    go = replace(BASE, detected_language="go", **common)
    failed = replace(BASE, discovery="FAILED", detected_language=None, **common)
    assert (derive_status(go), derive_status(failed)) == ("UNSUPPORTED", "DISCOVERY_FAILED")


@pytest.mark.parametrize("change", [
    {"files_total": 0, "files_parsed": 0},                                            # 0 files must be DISCOVERY_FAILED
    {"discovery": "FAILED"},                                                          # FAILED <=> language None
    {"detected_language": None},
    {"build_outcome": "NOT_ATTEMPTED"},                                               # supported+available must build
    {"joern_available": False},                                                       # unavailable must not build
    {"detected_language": "go"},                                                      # unsupported must not build
    {"joern_available": False, "build_outcome": "NOT_ATTEMPTED"},                     # parsed files without a build
    {"joern_available": False, "build_outcome": "NOT_ATTEMPTED", "files_parsed": 0},  # build products without a build
    {"joern_available": False, "build_outcome": "NOT_ATTEMPTED", "files_parsed": 0, "has_build_products": False,
     "truncations": ("FILE_LIMIT",)},
    {"provisional_smoke": True},                                                      # smoke only for java
    {"files_parsed": 11},
    {"files_parsed": -1},
])
def test_well_formedness_rejects_invalid_fact_combinations(change: dict) -> None:
    with pytest.raises(CpgIntegrityError) as caught:
        derive_status(replace(BASE, **change))
    assert caught.value.code == "PROJECTION_SCHEMA_INVALID"


def test_failure_code_binding_is_closed_and_one_to_one() -> None:
    assert expected_failure_code("OK", "PARSED") is None
    assert expected_failure_code("PARTIAL", "PARSED") == "CPG_PARTIAL"
    assert expected_failure_code("FAILED", "QUERY_ERROR") == "CPG_QUERY_FAILED"
    assert expected_failure_code("FAILED", "BUILD_ERROR") == expected_failure_code("FAILED", "PARSED") == "CPG_BUILD_FAILED"
    assert expected_failure_code("TIMEOUT", "PARSE_TIMEOUT") == "CPG_BUILD_TIMEOUT"
    assert expected_failure_code("TIMEOUT", "QUERY_TIMEOUT") == "CPG_QUERY_TIMEOUT"
    assert expected_failure_code("UNAVAILABLE", "NOT_ATTEMPTED") == "JOERN_UNAVAILABLE"
    with pytest.raises(CpgIntegrityError):
        expected_failure_code("OK", "QUERY_ERROR")


@pytest.mark.parametrize(("status", "trunc", "parsed", "adopt"), [
    ("OK", (), 10, True),
    ("PARTIAL", (), 8, True),            # 8/10 >= 0.8
    ("PARTIAL", (), 7, False),           # below min_parse_coverage
    ("PARTIAL", ("FLOW_LIMIT",), 10, False),
    ("FAILED", (), 10, False),
    ("TIMEOUT", (), 10, False),
])
def test_adoption_rule_is_fail_closed(status: str, trunc: tuple, parsed: int, adopt: bool) -> None:
    assert cpg_adoptable(status, truncations=trunc, files_parsed=parsed, files_total=10, min_parse_coverage="0.8") is adopt


@pytest.mark.parametrize(("status", "language", "substrate", "reason"), [
    ("FAILED", "python", "PYTHON_AST_FALLBACK", "CPG_BUILD_FAILED"),
    ("TIMEOUT", "python", "PYTHON_AST_FALLBACK", "CPG_BUILD_TIMEOUT"),
    ("PARTIAL", "python", "PYTHON_AST_FALLBACK", "CPG_PARTIAL"),
    ("UNAVAILABLE", "python", "PYTHON_AST_FALLBACK", "JOERN_UNAVAILABLE"),
    ("FAILED", "javascript", "NONE", None),
    ("UNAVAILABLE", "javascript", "NONE", None),
    ("PARTIAL", "javascript", "NONE", None),
    ("UNSUPPORTED", "unknown", "NONE", None),
    ("DISCOVERY_FAILED", "unknown", "NONE", None),
])
def test_non_adopted_substrate_mapping(status: str, language: str, substrate: str, reason: str | None) -> None:
    assert expected_substrate(status, language, adoptable=False) == substrate
    assert expected_fallback_reason(status, substrate) == reason
