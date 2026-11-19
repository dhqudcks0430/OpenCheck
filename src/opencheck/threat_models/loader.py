"""Recipe / target-policy loader and validator (spec §4, §5, §6.5, §9 I2/I4, §10).

Load is all-or-nothing. The loader reads only the directory or file it is given (by default the
repository-tracked ``policy/data``); it never reads agent output (I2).
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from opencheck.threat_models.errors import PolicyError, PolicyErrorCode
from opencheck.threat_models.models import (
    IDIOM_UNSAFE_ERROR,
    ConfirmationRecipeView,
    PolicyAuthorityV1,
    ThreatRecipeV1,
    ThreatTargetPolicyV1,
    effective_meaning,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
RECIPES_DIR = DATA_DIR / "recipes"
POLICIES_DIR = DATA_DIR / "policies"

MAX_RECIPE_BYTES = 2048
MAX_RECIPE_LINES = 30
MAX_RECIPES = 64
MAX_TARGET_BYTES = 16384

# §5 forbidden list: class-level authority and recipe-owned facts a target may not carry.
FORBIDDEN_TARGET_KEYS = frozenset({
    "confirmed_meaning", "oracle_mode", "expected_sink", "poc_template_ref", "cwe",
    "sink_idioms", "source_idioms", "sanitizers", "static_discovery", "kind", "languages",
    "remove_sink_idioms", "removed_sink_idioms", "exclude_sink_idioms", "drop_sink_idioms",
})


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def _parse_json(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)


def _validation_code(error: ValidationError, idiom_code: PolicyErrorCode,
                     schema_code: PolicyErrorCode) -> PolicyErrorCode:
    if any(item["type"] == IDIOM_UNSAFE_ERROR for item in error.errors()):
        return idiom_code
    return schema_code


def _read_regular_file(path: Path, limit: int, code: PolicyErrorCode, too_large: PolicyErrorCode) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise PolicyError(code, f"not a regular file: {path.name}")
    if path.stat().st_size > limit:
        raise PolicyError(too_large, f"file too large: {path.name}")
    raw = path.read_bytes()
    if len(raw) > limit:
        raise PolicyError(too_large, f"file too large: {path.name}")
    return raw


def parse_recipe_bytes(raw: bytes, label: str = "<recipe>") -> ThreatRecipeV1:
    """Schema + I4 validation of one recipe file's bytes (no authority checks)."""
    if len(raw) > MAX_RECIPE_BYTES or len(raw.splitlines()) > MAX_RECIPE_LINES:
        raise PolicyError("RECIPE_TOO_LARGE", f"recipe exceeds 30 lines / 2 KiB: {label}")
    try:
        _parse_json(raw)
    except (UnicodeDecodeError, ValueError):
        raise PolicyError("RECIPE_SCHEMA_INVALID", f"invalid JSON: {label}") from None
    try:
        return ThreatRecipeV1.model_validate_json(raw)
    except ValidationError as error:
        code = _validation_code(error, "RECIPE_IDIOM_UNSAFE", "RECIPE_SCHEMA_INVALID")
        raise PolicyError(code, f"recipe rejected: {label}") from None


def _check_recipe_authority(recipe: ThreatRecipeV1, authority: PolicyAuthorityV1) -> None:
    name = recipe.vuln_class
    if recipe.kind == "sink" and recipe.cwe not in authority.known_cwes:
        raise PolicyError("RECIPE_CWE_UNKNOWN", f"cwe not in injected authority: {name}")
    for language in recipe.languages:
        if language not in authority.supported_languages:
            raise PolicyError("POLICY_LANGUAGE_UNSUPPORTED", f"recipe language unsupported: {name}")
    if recipe.confirmed_meaning == "working_exploit":
        capable = all((name, lang) in authority.safe_demo_capable for lang in recipe.languages)
        if recipe.poc_template_ref is None or not capable:
            raise PolicyError("RECIPE_MEANING_UNSUPPORTED",
                              f"working_exploit needs capability and template: {name}")
    # Spec §7: tainted_reaches_sink (the headline CONFIRMED) is observable only via the IAST
    # sink path; it must not be authored with a non-iast_sink oracle_mode, which cannot witness
    # a marker at the inner sink (otherwise ② would be handed a confirmation path with no sensor).
    if recipe.confirmed_meaning == "tainted_reaches_sink" and recipe.oracle_mode != "iast_sink":
        raise PolicyError("RECIPE_MEANING_UNSUPPORTED",
                          f"tainted_reaches_sink requires oracle_mode=iast_sink: {name}")


class RecipeCatalog(Mapping[str, ThreatRecipeV1]):
    """Validated, immutable recipe set keyed by class. Only built through :meth:`build`."""

    __slots__ = ("_authority", "_recipes")

    def __init__(self, recipes: dict[str, ThreatRecipeV1], authority: PolicyAuthorityV1,
                 _token: object = None) -> None:
        if _token is not _BUILD_TOKEN:
            raise TypeError("use RecipeCatalog.build or load_recipes")
        self._recipes = dict(recipes)
        self._authority = authority

    @classmethod
    def build(cls, recipes: Iterable[ThreatRecipeV1], authority: PolicyAuthorityV1) -> RecipeCatalog:
        if not isinstance(authority, PolicyAuthorityV1):
            raise TypeError("authority must be a PolicyAuthorityV1")
        result: dict[str, ThreatRecipeV1] = {}
        for recipe in recipes:
            if not isinstance(recipe, ThreatRecipeV1):
                raise TypeError("recipes must be ThreatRecipeV1")
            if recipe.vuln_class in result:
                raise PolicyError("RECIPE_DUPLICATE_CLASS", f"duplicate class: {recipe.vuln_class}")
            _check_recipe_authority(recipe, authority)
            result[recipe.vuln_class] = recipe
            if len(result) > MAX_RECIPES:
                raise PolicyError("RECIPE_TOO_LARGE", "more than 64 recipes")
        if not result:
            raise PolicyError("RECIPE_SCHEMA_INVALID", "no recipes")
        return cls(result, authority, _BUILD_TOKEN)

    @property
    def authority(self) -> PolicyAuthorityV1:
        return self._authority

    def __getitem__(self, key: str) -> ThreatRecipeV1:
        return self._recipes[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._recipes)

    def __len__(self) -> int:
        return len(self._recipes)

    def recipe_view(self, vuln_class: str, language: str) -> ConfirmationRecipeView | None:
        """§6.3: what ② needs for (class, language), including oracle-only entries."""
        recipe = self._recipes.get(vuln_class)
        if recipe is None:
            return None
        entry = recipe.languages.get(language)
        if entry is None:
            return None
        return ConfirmationRecipeView(
            vuln_class=recipe.vuln_class,
            expected_sink=entry.expected_sink,
            oracle_mode=recipe.oracle_mode,
            confirmed_meaning=effective_meaning(recipe.confirmed_meaning, recipe.oracle_mode,
                                                entry.expected_sink),
        )


_BUILD_TOKEN = object()


def load_recipes(dir: Path, authority: PolicyAuthorityV1) -> RecipeCatalog:
    """Load every ``*.json`` recipe in ``dir`` (``*.notes.md`` and subdirectories are ignored)."""
    if not isinstance(authority, PolicyAuthorityV1):
        raise TypeError("authority must be a PolicyAuthorityV1")
    paths = sorted(Path(dir).glob("*.json"))
    if len(paths) > MAX_RECIPES:
        raise PolicyError("RECIPE_TOO_LARGE", "more than 64 recipes")
    recipes = [
        parse_recipe_bytes(
            _read_regular_file(path, MAX_RECIPE_BYTES, "RECIPE_SCHEMA_INVALID", "RECIPE_TOO_LARGE"),
            path.name,
        )
        for path in paths
    ]
    return RecipeCatalog.build(recipes, authority)


def _forbidden_keys(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if FORBIDDEN_TARGET_KEYS & set(payload):
        return True
    overrides = payload.get("overrides")
    if isinstance(overrides, dict):
        for override in overrides.values():
            if isinstance(override, dict) and FORBIDDEN_TARGET_KEYS & set(override):
                return True
    return False


def parse_target_bytes(raw: bytes, label: str = "<policy>") -> ThreatTargetPolicyV1:
    """Schema + forbidden-field + I4 validation of one target policy's bytes."""
    if len(raw) > MAX_TARGET_BYTES:
        raise PolicyError("POLICY_SCHEMA_INVALID", f"policy too large: {label}")
    try:
        payload = _parse_json(raw)
    except (UnicodeDecodeError, ValueError):
        raise PolicyError("POLICY_SCHEMA_INVALID", f"invalid JSON: {label}") from None
    if _forbidden_keys(payload):
        raise PolicyError("POLICY_OVERRIDE_FORBIDDEN", f"class-level field in target: {label}")
    try:
        return ThreatTargetPolicyV1.model_validate_json(raw)
    except ValidationError as error:
        code = _validation_code(error, "POLICY_IDIOM_UNSAFE", "POLICY_SCHEMA_INVALID")
        raise PolicyError(code, f"policy rejected: {label}") from None


def validate_target(target: ThreatTargetPolicyV1, recipes: RecipeCatalog) -> None:
    """Cross-check a target against a validated catalog (also re-run by ``resolve``)."""
    if not isinstance(recipes, RecipeCatalog):
        raise TypeError("recipes must be a RecipeCatalog (built with an authority)")
    if not isinstance(target, ThreatTargetPolicyV1):
        raise TypeError("target must be a ThreatTargetPolicyV1")
    for name in target.enabled_classes:
        if name not in recipes:
            raise PolicyError("POLICY_UNKNOWN_CLASS", f"enabled class has no recipe: {name}")
    for language, override in target.overrides.items():
        if language not in recipes.authority.supported_languages:
            raise PolicyError("POLICY_LANGUAGE_UNSUPPORTED", f"override language unsupported: {target.name}")
        for name in override.extra_sink_idioms:
            if name not in target.enabled_classes:
                raise PolicyError("POLICY_UNKNOWN_CLASS", f"extra_sink_idioms class not enabled: {name}")
            entry = recipes[name].languages.get(language)
            if entry is None or not entry.static_discovery:
                # A target cannot create a search pair or turn an oracle-only pair into one (§4.1).
                raise PolicyError("POLICY_OVERRIDE_FORBIDDEN", f"extra sinks on non-search entry: {name}")


def load_target_policy(path: Path, recipes: RecipeCatalog) -> ThreatTargetPolicyV1:
    path = Path(path)
    raw = _read_regular_file(path, MAX_TARGET_BYTES, "POLICY_SCHEMA_INVALID", "POLICY_SCHEMA_INVALID")
    target = parse_target_bytes(raw, path.name)
    validate_target(target, recipes)
    return target


def recipe_view(recipes: RecipeCatalog, vuln_class: str, language: str) -> ConfirmationRecipeView | None:
    """Module-level form of :meth:`RecipeCatalog.recipe_view`."""
    return recipes.recipe_view(vuln_class, language)
