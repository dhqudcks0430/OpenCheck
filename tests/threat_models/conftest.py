"""Composition root for policy tests (spec §6.5): authority is built here and injected."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from opencheck.core.cwe_view1003_classes import (
    SOURCE_REVIEW_V7_CLASS_IDS,
)
from opencheck.threat_models import (
    POLICIES_DIR,
    RECIPES_DIR,
    PolicyAuthorityV1,
    RecipeCatalog,
    load_recipes,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
POC_DIR = REPO_ROOT / "results" / "threat-model-policy-poc-20261109-r1"
CPG = "/var/tmp/opencheck/dvna/cpg.bin"
# Interim until design ⑤ publishes SUPPORTED_FRONTENDS (§4 `languages.<lang>`).
SUPPORTED_FRONTENDS_INTERIM = frozenset({"python", "javascript", "java"})


def composition_root_authority(
    safe_demo_capable: frozenset[tuple[str, str]] = frozenset(),
) -> PolicyAuthorityV1:
    return PolicyAuthorityV1(
        known_cwes=frozenset(SOURCE_REVIEW_V7_CLASS_IDS),
        supported_languages=SUPPORTED_FRONTENDS_INTERIM,
        safe_demo_capable=safe_demo_capable,  # ② table does not exist yet: wave-1 state is empty
    )


@pytest.fixture
def authority() -> PolicyAuthorityV1:
    return composition_root_authority()


@pytest.fixture
def catalog(authority: PolicyAuthorityV1) -> RecipeCatalog:
    return load_recipes(RECIPES_DIR, authority)


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    """A writable copy of the shipped data tree (recipes/ and policies/)."""
    root = tmp_path / "data"
    shutil.copytree(RECIPES_DIR, root / "recipes")
    shutil.copytree(POLICIES_DIR, root / "policies")
    return root


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text("utf-8"))


def write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload) + "\n", "utf-8")
    return path


def sink_recipe(name: str = "test-ssrf", cwe: str = "CWE-918", **top: Any) -> dict[str, Any]:
    entry = {"source_idioms": ["req\\.body"], "sink_idioms": ["fetch"], "sanitizers": [], "expected_sink": None}
    entry.update(top.pop("entry", {}))
    recipe: dict[str, Any] = {
        "schema_version": "opencheck.threat-recipe.v1",
        "kind": "sink",
        "class": name,
        "cwe": cwe,
        "languages": {"javascript": entry},
        "confirmed_meaning": "tainted_reaches_sink",
        "oracle_mode": "iast_sink",
        "poc_template_ref": None,
    }
    recipe.update(top)
    return recipe


def target_policy(name: str = "t-policy", classes: tuple[str, ...] = ("sql-injection",),
                  **top: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "opencheck.threat-target-policy.v1",
        "name": name,
        "enabled_classes": list(classes),
        "overrides": {},
    }
    payload.update(top)
    return payload
