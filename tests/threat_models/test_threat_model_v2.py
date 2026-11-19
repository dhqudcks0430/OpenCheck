"""Threat-model v2 loader (static-domain-analysis spec §4): schema, fail-closed codes, 4-domain shape."""
from __future__ import annotations

import json
from typing import get_args

import pytest

from opencheck.threat_models import (
    THREAT_MODELS_DIR,
    PolicyError,
    load_threat_models,
    parse_threat_model_bytes,
)
from opencheck.threat_models.models_v2 import CLAIM_CEILING, GradeCeiling


def _injection() -> dict:
    return {
        "schema_version": "opencheck.threat-model.v2",
        "meta": {"id": "injection.sql", "name": "SQL Injection", "cwe_ids": ["CWE-89"],
                 "domain": "injection", "severity": "high"},
        "inert_legacy": {},
        "languages": {"python": {
            "discovery": {"taint": {
                "source_idioms": ["request\\.GET\\b"],
                "sink_idioms": ["\\bcursor\\.execute\\s*\\("],
                "sanitizers": ["\\bint\\s*\\("],
            }},
            "reasoning_playbook": "find source to sink",
            "claim_contract": {"claim_kind": "taint_flow",
                               "must_cite": {"taint_flow": ["entry_locus", "sink_locus", "flow_support"]},
                               "entry": "callable"},
            "grade_ceiling_by_claim": {"taint_flow": "INFERRED"},
            "confirmation": None,
        }},
    }


def _authz() -> dict:
    return {
        "schema_version": "opencheck.threat-model.v2",
        "meta": {"id": "authz.idor", "name": "IDOR", "cwe_ids": ["CWE-639"],
                 "domain": "authz", "severity": "high"},
        "inert_legacy": {},
        "languages": {"python": {
            "discovery": {"missing_control": {
                "protected_operations": ["\\.objects\\.get\\("],
                "required_check": [{"node_kind": "call", "name": "has_object_permission",
                                    "scope": "result_enforced_denial"}],
                "inspect_scope": ["decorator", "middleware", "callers:2"],
                "bypass_patterns": [],
            }},
            "reasoning_playbook": "check ownership dominates disclosure",
            "claim_contract": {"claim_kind": "missing_control",
                               "must_cite": {"missing_control":
                                             ["entry_locus", "protected_op_locus", "inspected_scope_proof"]},
                               "entry": "callable"},
            "grade_ceiling_by_claim": {"missing_control": "INFERRED"},
            "confirmation": None,
        }},
    }


def _config() -> dict:
    return {
        "schema_version": "opencheck.threat-model.v2",
        "meta": {"id": "config.insecure", "name": "Insecure Config", "cwe_ids": ["CWE-16"],
                 "domain": "config", "severity": "medium"},
        "inert_legacy": {},
        "languages": {"python": {
            "discovery": {"config_weakness": {
                "files": ["settings.py"], "settings": ["\\bDEBUG\\b"],
                "insecure_values": ["DEBUG\\s*=\\s*True"], "safe_values": ["DEBUG\\s*=\\s*False"],
            }},
            "reasoning_playbook": "effective literal vs insecure_values",
            "claim_contract": {"claim_kind": "insecure_config",
                               "must_cite": {"insecure_config": ["setting_locus", "value_locus"]},
                               "entry": "module_level"},
            "grade_ceiling_by_claim": {"insecure_config": "INFERRED"},
            "confirmation": None,
        }},
    }


def _logic() -> dict:
    return {
        "schema_version": "opencheck.threat-model.v2",
        "meta": {"id": "finance.balance", "name": "Balance Invariant", "cwe_ids": ["CWE-840"],
                 "domain": "logic", "severity": "high"},
        "inert_legacy": {},
        "languages": {"python": {
            "discovery": {"logic_invariant": {
                "invariant_source": "CWE-840", "invariant": "balance never negative",
                "violation_patterns": [{"node_kind": "assignment", "name": "balance",
                                        "scope": "not_guarded_by_sufficiency_check"}],
                "inspect_scope": ["function", "service", "db_constraint", "callers:2"],
            }},
            "reasoning_playbook": "sufficiency guard dominates debit",
            "claim_contract": {"claim_kind": "invariant_violation",
                               "must_cite": {"invariant_violation":
                                             ["state_locus", "violation_locus", "invariant_ref"]},
                               "entry": "callable"},
            "grade_ceiling_by_claim": {"invariant_violation": "INFERRED"},
            "confirmation": None,
        }},
    }


def _bytes(model: dict) -> bytes:
    return json.dumps(model).encode("utf-8")


# --- valid ---

def test_shipped_injection_model_loads() -> None:
    catalog = load_threat_models(THREAT_MODELS_DIR)
    assert "injection.sql" in catalog
    model = catalog["injection.sql"]
    assert model.meta.domain == "injection"
    lang = model.languages["python"]
    assert lang.claim_contract.claim_kind == "taint_flow"
    assert lang.grade_ceiling_by_claim == {"taint_flow": "INFERRED"}
    assert lang.confirmation is None


@pytest.mark.parametrize("builder", [_injection, _authz, _config, _logic])
def test_each_domain_is_valid(builder) -> None:
    model = parse_threat_model_bytes(_bytes(builder()))
    want = {"injection": "taint_flow", "authz": "missing_control",
            "config": "insecure_config", "logic": "invariant_violation"}
    assert model.languages["python"].claim_contract.claim_kind == want[model.meta.domain]


def test_witness_free_ceilings_are_all_inferred() -> None:
    # Witness-free (02-T1): presence and absence kinds alike cap at INFERRED; OBSERVED is not a ceiling value.
    assert set(CLAIM_CEILING.values()) == {"INFERRED"}
    assert get_args(GradeCeiling) == ("INFERRED",)
    assert parse_threat_model_bytes(_bytes(_injection())).languages["python"].grade_ceiling_by_claim \
        == {"taint_flow": "INFERRED"}
    assert parse_threat_model_bytes(_bytes(_authz())).languages["python"].grade_ceiling_by_claim \
        == {"missing_control": "INFERRED"}


def test_witness_free_knowledge_text() -> None:
    # 02-T1: the shipped threat model, injection playbook and Analysis harness describe no deterministic witness
    # (G_det) and no OBSERVED grade; every edge is llm_inferred.
    pkg = THREAT_MODELS_DIR.parents[2]
    tm = (THREAT_MODELS_DIR / "injection-sql.json").read_text(encoding="utf-8")
    playbook = (pkg / "playbooks" / "injection.md").read_text(encoding="utf-8")
    harness = (pkg / "agents" / "harness" / "analysis.md").read_text(encoding="utf-8")
    for text in (tm, playbook, harness):
        assert "G_det" not in text
        assert "OBSERVED" not in text
        assert '"provenance": "deterministic"' not in text
    assert "sanitizer-barrier validator" not in tm


# --- fail-closed rejections ---

def _reject(model: dict, code: str) -> None:
    with pytest.raises(PolicyError) as exc:
        parse_threat_model_bytes(_bytes(model))
    assert exc.value.code == code


def test_unknown_schema_version() -> None:
    m = _injection(); m["schema_version"] = "opencheck.threat-model.v1"
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_unsupported_domain() -> None:
    m = _injection(); m["meta"]["domain"] = "network"
    _reject(m, "THREAT_MODEL_DOMAIN_UNSUPPORTED")


def test_two_facets_rejected() -> None:
    m = _injection()
    m["languages"]["python"]["discovery"]["missing_control"] = _authz()["languages"]["python"]["discovery"]["missing_control"]
    _reject(m, "THREAT_MODEL_FACET_MISMATCH")


def test_facet_not_matching_domain() -> None:
    m = _injection()
    m["languages"]["python"]["discovery"] = {"missing_control":
        _authz()["languages"]["python"]["discovery"]["missing_control"]}
    _reject(m, "THREAT_MODEL_FACET_MISMATCH")


def test_wrong_claim_kind() -> None:
    m = _injection(); m["languages"]["python"]["claim_contract"]["claim_kind"] = "missing_control"
    _reject(m, "THREAT_MODEL_FACET_MISMATCH")


def test_wrong_grade_ceiling() -> None:
    # OBSERVED is outside the witness-free GradeCeiling vocabulary: rejected by the schema, before facet checks.
    m = _injection(); m["languages"]["python"]["grade_ceiling_by_claim"] = {"taint_flow": "OBSERVED"}
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_wrong_must_cite() -> None:
    m = _injection()
    m["languages"]["python"]["claim_contract"]["must_cite"] = {"taint_flow": ["entry_locus"]}
    _reject(m, "THREAT_MODEL_FACET_MISMATCH")


def test_confirmation_non_null() -> None:
    m = _injection(); m["languages"]["python"]["confirmation"] = {"oracle_mode": "iast_sink"}
    _reject(m, "THREAT_MODEL_CONFIRMATION_PRESENT")


def test_unknown_matcher_scope() -> None:
    m = _authz()
    m["languages"]["python"]["discovery"]["missing_control"]["required_check"][0]["scope"] = "made_up"
    _reject(m, "THREAT_MODEL_SCOPE_UNKNOWN")


def test_bad_inspect_scope_token() -> None:
    m = _authz()
    m["languages"]["python"]["discovery"]["missing_control"]["inspect_scope"] = ["callers:999"]
    _reject(m, "THREAT_MODEL_SCOPE_UNKNOWN")


@pytest.mark.parametrize("bad", ['req"uest', "a;b"])
def test_unsafe_idiom_charset(bad: str) -> None:
    m = _injection(); m["languages"]["python"]["discovery"]["taint"]["source_idioms"] = [bad]
    _reject(m, "THREAT_MODEL_IDIOM_UNSAFE")


def test_module_level_entry_only_for_config() -> None:
    m = _injection(); m["languages"]["python"]["claim_contract"]["entry"] = "module_level"
    _reject(m, "THREAT_MODEL_FACET_MISMATCH")


def test_duplicate_json_key() -> None:
    raw = _bytes(_injection()).replace(b'"severity": "high"', b'"severity": "high", "severity": "low"')
    with pytest.raises(PolicyError) as exc:
        parse_threat_model_bytes(raw)
    assert exc.value.code == "THREAT_MODEL_SCHEMA_INVALID"


def test_oversized_rejected() -> None:
    m = _injection(); m["languages"]["python"]["reasoning_playbook"] = "x" * 20000
    _reject(m, "THREAT_MODEL_TOO_LARGE")


def test_duplicate_id_in_directory(tmp_path) -> None:
    (tmp_path / "a.json").write_bytes(_bytes(_injection()))
    (tmp_path / "b.json").write_bytes(_bytes(_injection()))
    with pytest.raises(PolicyError) as exc:
        load_threat_models(tmp_path)
    assert exc.value.code == "THREAT_MODEL_DUPLICATE_ID"


def test_symlink_rejected(tmp_path) -> None:
    real = tmp_path / "real.json"; real.write_bytes(_bytes(_injection()))
    link = tmp_path / "link.json"; link.symlink_to(real)
    with pytest.raises(PolicyError):
        load_threat_models(tmp_path)


# --- review r2: preservation, strict legacy, charset/compile, facet-specific scopes, classifier ---

def test_inert_legacy_preserves_v1_subset() -> None:
    model = load_threat_models(THREAT_MODELS_DIR)["injection.sql"]
    py = model.inert_legacy["python"]
    assert py.static_discovery is False and py.expected_sink == "sqlite3.Cursor"
    js = model.inert_legacy["javascript"]
    assert js.sink_idioms == ("query",) and js.source_idioms == ("req\\.body", "req\\.query", "req\\.params")


def test_inert_legacy_record_is_strict() -> None:
    m = _injection()
    m["inert_legacy"] = {"python": {"kind": "sink", "static_discovery": False,
                                    "confirmed_meaning": "tainted_reaches_sink", "oracle_mode": "iast_sink",
                                    "confirmation": 17}}
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_matcher_name_charset_enforced() -> None:
    m = _authz()
    m["languages"]["python"]["discovery"]["missing_control"]["required_check"][0]["name"] = 'a"b'
    _reject(m, "THREAT_MODEL_IDIOM_UNSAFE")


def test_config_glob_charset_enforced() -> None:
    m = _config()
    m["languages"]["python"]["discovery"]["config_weakness"]["files"] = ["a;b.py"]
    _reject(m, "THREAT_MODEL_IDIOM_UNSAFE")


def test_config_value_charset_enforced() -> None:
    m = _config()
    m["languages"]["python"]["discovery"]["config_weakness"]["settings"] = ["a;b"]
    _reject(m, "THREAT_MODEL_IDIOM_UNSAFE")


def test_uncompilable_regex_rejected() -> None:
    m = _injection()
    m["languages"]["python"]["discovery"]["taint"]["sink_idioms"] = ["ab[c"]
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_authz_rejects_logic_inspect_scope() -> None:
    m = _authz()
    m["languages"]["python"]["discovery"]["missing_control"]["inspect_scope"] = ["function"]
    _reject(m, "THREAT_MODEL_SCOPE_UNKNOWN")


def test_logic_rejects_authz_inspect_scope() -> None:
    m = _logic()
    m["languages"]["python"]["discovery"]["logic_invariant"]["inspect_scope"] = ["decorator"]
    _reject(m, "THREAT_MODEL_SCOPE_UNKNOWN")


def test_absence_ceiling_escalation_rejected() -> None:
    m = _authz()
    m["languages"]["python"]["grade_ceiling_by_claim"] = {"missing_control": "OBSERVED"}
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_invalid_cwe_is_schema_not_facet() -> None:
    m = _injection()
    m["meta"]["cwe_ids"] = ["CWE-facet"]
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_missing_directory_fails_closed(tmp_path) -> None:
    with pytest.raises(PolicyError):
        load_threat_models(tmp_path / "nope")


def test_empty_directory_fails_closed(tmp_path) -> None:
    with pytest.raises(PolicyError):
        load_threat_models(tmp_path)


# --- review r3: overflow, classifier precision, §4 placement, line/symlink ---

def test_oversized_regex_repetition_rejected() -> None:
    m = _injection()
    m["languages"]["python"]["discovery"]["taint"]["sink_idioms"] = ["a{4294967296}"]
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_inert_legacy_discovery_key_is_not_a_scope_error() -> None:
    m = _injection()
    m["inert_legacy"] = {"discovery": {"kind": "sink", "static_discovery": True,
                                       "confirmed_meaning": "tainted_reaches_sink",
                                       "oracle_mode": "iast_sink", "scope": 42}}
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_active_idioms_in_discovery_preserved_in_inert() -> None:
    model = load_threat_models(THREAT_MODELS_DIR)["injection.sql"]
    # active target language (python) carries idioms in discovery; non-target (js) only in inert_legacy.
    assert "javascript" not in model.languages
    assert model.languages["python"].discovery.taint is not None
    assert model.languages["python"].discovery.taint.sink_idioms
    assert "javascript" in model.inert_legacy and model.inert_legacy["javascript"].sink_idioms == ("query",)


def test_line_limit_rejected() -> None:
    raw = _bytes(_injection())
    raw = raw[:1] + b"\n" * 205 + raw[1:]  # valid JSON whitespace, >200 physical lines, small bytes
    with pytest.raises(PolicyError) as exc:
        parse_threat_model_bytes(raw)
    assert exc.value.code == "THREAT_MODEL_TOO_LARGE"


def test_symlink_file_rejected_with_code(tmp_path) -> None:
    # isolate the symlink: the only *.json is a link, so no duplicate-id path can mask file-safety.
    target = tmp_path / "elsewhere.data"; target.write_bytes(_bytes(_injection()))
    link = tmp_path / "injection.sql.json"; link.symlink_to(target)
    with pytest.raises(PolicyError) as exc:
        load_threat_models(tmp_path)
    assert exc.value.code == "THREAT_MODEL_SCHEMA_INVALID"


def test_playbook_length_limit_is_schema_error() -> None:
    # over the 8192 reasoning_playbook cap but under the file byte/line caps → schema error, not TOO_LARGE.
    m = _injection(); m["languages"]["python"]["reasoning_playbook"] = "x" * 9000
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


def test_extra_scope_field_in_facet_is_schema_not_scope() -> None:
    m = _injection(); m["languages"]["python"]["discovery"]["taint"]["scope"] = 42
    _reject(m, "THREAT_MODEL_SCHEMA_INVALID")


@pytest.mark.parametrize("bad", ["(a+)+", "(a{1,})+", "((a)+)+", "(a|aa)+", "(.*)+", "a*a*a*a*a*b"])
def test_redos_shape_idiom_rejected(bad: str) -> None:
    m = _injection()
    m["languages"]["python"]["discovery"]["taint"]["sink_idioms"] = [bad]
    _reject(m, "THREAT_MODEL_IDIOM_UNSAFE")
