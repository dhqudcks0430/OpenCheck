"""``resolve(recipes ⊕ target, language) → ResolvedPolicyV1`` (spec §6.1). Pure; no I/O."""
from __future__ import annotations

from collections.abc import Mapping

from opencheck.contracts.serialization import canonical_hash
from opencheck.threat_models.errors import PolicyError
from opencheck.threat_models.loader import RecipeCatalog, validate_target
from opencheck.threat_models.models import (
    ResolvedClassV1,
    ResolvedPolicyV1,
    ThreatRecipeV1,
    ThreatTargetPolicyV1,
    effective_meaning,
)


def recipe_digest(recipes: Mapping[str, ThreatRecipeV1], classes: tuple[str, ...]) -> str:
    """sha256 over the canonical JSON of the recipes the target enables (key order independent)."""
    return canonical_hash({name: recipes[name].model_dump(mode="json", by_alias=True) for name in classes})


def target_digest(target: ThreatTargetPolicyV1) -> str:
    return canonical_hash(target.model_dump(mode="json", by_alias=True))


def _ordered_union(lists: list[tuple[str, ...]]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for items in lists:
        for item in items:
            seen.setdefault(item, None)
    return tuple(seen)


def resolve(recipes: Mapping[str, ThreatRecipeV1], target: ThreatTargetPolicyV1,
            language: str) -> ResolvedPolicyV1:
    if not isinstance(recipes, RecipeCatalog):
        raise TypeError("recipes must be a RecipeCatalog (load_recipes / RecipeCatalog.build)")
    validate_target(target, recipes)
    if language not in recipes.authority.supported_languages:
        raise PolicyError("POLICY_LANGUAGE_UNSUPPORTED", "language not in injected authority")
    override = target.overrides.get(language)
    extra_sources = override.extra_sources if override else ()
    extra_sinks = override.extra_sink_idioms if override else {}

    sinks: list[ResolvedClassV1] = []
    dispatch: list[ThreatRecipeV1] = []
    skipped: list[str] = []
    oracle_only: list[str] = []
    for name in target.enabled_classes:
        recipe = recipes[name]
        entry = recipe.languages.get(language)
        if entry is None:
            skipped.append(name)
            continue
        if not entry.static_discovery:
            oracle_only.append(name)
            continue
        if recipe.kind == "dispatch":
            dispatch.append(recipe)
            continue
        sources = tuple(entry.source_idioms) + tuple(extra_sources)
        if not sources:
            raise PolicyError("RECIPE_NO_SOURCES", f"no effective sources: {name}")
        sinks.append(_resolved(recipe, language, sources, extra_sinks.get(name, ())))

    resolved = list(sinks)
    if dispatch:
        # Dispatch reuses the sink classes' effective sources (§4 `source_idioms`).
        shared = _ordered_union([item.source_regexes for item in sinks]) if sinks else tuple(extra_sources)
        if not shared:
            raise PolicyError("RECIPE_NO_SOURCES", "dispatch recipe has no effective sources")
        resolved += [_resolved(r, language, shared, extra_sinks.get(r.vuln_class, ())) for r in dispatch]
    if not resolved:
        raise PolicyError("POLICY_EMPTY_FOR_LANGUAGE", f"no compilable class for language: {target.name}")
    return ResolvedPolicyV1(
        target_name=target.name,
        language=language,
        classes=tuple(resolved),
        skipped_classes=tuple(skipped),
        oracle_only_classes=tuple(oracle_only),
        recipe_digest=recipe_digest(recipes, target.enabled_classes),
        target_digest=target_digest(target),
    )


def _resolved(recipe: ThreatRecipeV1, language: str, sources: tuple[str, ...],
              extra_sinks: tuple[str, ...]) -> ResolvedClassV1:
    entry = recipe.languages[language]
    return ResolvedClassV1.model_validate({
        "class": recipe.vuln_class,
        "cwe": recipe.cwe,
        "kind": recipe.kind,
        "source_regexes": sources,
        "sink_idioms": tuple(entry.sink_idioms) + tuple(extra_sinks),
        "sanitizer_hints": tuple(entry.sanitizers),
        "expected_sink": entry.expected_sink,
        "oracle_mode": recipe.oracle_mode,
        "confirmed_meaning": effective_meaning(recipe.confirmed_meaning, recipe.oracle_mode,
                                               entry.expected_sink),
    })
