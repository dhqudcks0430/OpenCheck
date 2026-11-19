"""Threat-model two-layer policy (design ④ / WI-03).

Per-class recipes ⊕ per-target policy → resolved scope → pure CPGQL compile. Policy is scope, never
evidence (I1). This package may import ``opencheck.contracts`` only; authority data
(CWE set, supported frontends, ②'s safe-demo capability table) is injected via
:class:`PolicyAuthorityV1`. Joern execution belongs to design ⑤.
"""
from __future__ import annotations

from opencheck.threat_models.compile import compile_cpgql, validate_cpg_path
from opencheck.threat_models.errors import POLICY_ERROR_CODES, PolicyError
from opencheck.threat_models.flow_output import FlowParseResultV1, parse_flow_output
from opencheck.threat_models.loader import (
    POLICIES_DIR,
    RECIPES_DIR,
    RecipeCatalog,
    load_recipes,
    load_target_policy,
    recipe_view,
)
from opencheck.threat_models.loader_v2 import (
    THREAT_MODELS_DIR,
    ThreatModelCatalog,
    load_threat_models,
    parse_threat_model_bytes,
)
from opencheck.threat_models.models import (
    CompiledQueryV1,
    ConfirmationRecipeView,
    PolicyAuthorityV1,
    ResolvedClassV1,
    ResolvedPolicyV1,
    ThreatRecipeV1,
    ThreatTargetPolicyV1,
)
from opencheck.threat_models.models_v2 import THREAT_MODEL_V2_SCHEMA, ThreatModelV2
from opencheck.threat_models.resolve import resolve

# Interim legacy oracle key → recipe class map (§6.3), until ② / WI-04 land.
LEGACY_ORACLE_CLASS_MAP: dict[str, str] = {
    "sqli": "sql-injection",
    "cmdi": "command-injection",
    "unsafe_code_exec": "code-injection",
    "deserialization": "insecure-deserialization",
}

__all__ = [
    "LEGACY_ORACLE_CLASS_MAP",
    "POLICIES_DIR",
    "POLICY_ERROR_CODES",
    "RECIPES_DIR",
    "THREAT_MODELS_DIR",
    "THREAT_MODEL_V2_SCHEMA",
    "CompiledQueryV1",
    "ConfirmationRecipeView",
    "FlowParseResultV1",
    "PolicyAuthorityV1",
    "PolicyError",
    "RecipeCatalog",
    "ResolvedClassV1",
    "ResolvedPolicyV1",
    "ThreatModelCatalog",
    "ThreatModelV2",
    "ThreatRecipeV1",
    "ThreatTargetPolicyV1",
    "compile_cpgql",
    "load_recipes",
    "load_target_policy",
    "load_threat_models",
    "parse_flow_output",
    "parse_threat_model_bytes",
    "recipe_view",
    "resolve",
    "validate_cpg_path",
]
