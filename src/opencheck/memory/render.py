"""Pure, in-memory rendering of a proposal onto an authority tree (spec §5.8 ``applied_diff_hash``).

This module computes what the trusted applier *would* write — the changed authority files — and
never touches the filesystem. The gate uses it for ``preview.diff`` and the promotion binding; only
``applier`` (the trusted executor) writes the result to disk.

* ``PITFALL_ADD`` appends one item at the end of an existing section, numbered after the section's
  highest id, with its anchor; existing items are byte-identical (S-B8, D-9: no new section).
* ``RECIPE_PATCH`` rewrites exactly one recipe file in the repository's recipe layout;
  ``NEW_RECIPE`` creates ``<class>.json`` in the fixed conservative form (§5.6).
* ``REGISTRY_LESSON_LINK`` appends ``PITFALLS#<id>`` to a unit's ``lessons:`` and lets the injected
  registry builder regenerate the generated outputs.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from opencheck.contracts.serialization import canonical_hash, sha256_bytes

from .authority import AuthorityTree, parse_pitfalls, parse_unit_frontmatter
from .contracts import (
    NewRecipeValueV1,
    PitfallAddPayloadV1,
    RecipePatchPayloadV1,
    RegistryLessonLinkPayloadV1,
    WikiProposalV1,
)
from .errors import SelfEvolutionError
from .paths import (
    AUTHORITY_PITFALLS,
    AUTHORITY_RECIPES_DIR,
    AUTHORITY_UNITS_DIR,
    is_authority_path,
)

__all__ = [
    "NEW_RECIPE_FIXED",
    "GeneratedRebuilder",
    "diff_hash",
    "preview_diff",
    "render_payload",
    "render_proposal",
    "render_recipe_json",
]

GeneratedRebuilder = Callable[[Mapping[str, bytes]], Mapping[str, bytes]]

# §5.6 NEW_RECIPE conservative form: proposer cannot change any of these.
NEW_RECIPE_FIXED: dict[str, Any] = {
    "schema_version": "opencheck.threat-recipe.v1",
    "kind": "sink",
    "confirmed_meaning": "unobservable",
    "oracle_mode": "iast_sink",
    "poc_template_ref": None,
}
_TOP_ORDER = ("schema_version", "kind", "class", "cwe", "languages", "confirmed_meaning",
              "oracle_mode", "poc_template_ref")


def render_recipe_json(document: Mapping[str, Any]) -> bytes:
    """Repository recipe layout: one top-level key per line, one language entry per line."""
    lines = ["{"]
    keys = list(document)
    for index, key in enumerate(keys):
        comma = "," if index < len(keys) - 1 else ""
        value = document[key]
        if key == "languages" and isinstance(value, dict):
            lines.append('  "languages": {')
            names = list(value)
            for j, name in enumerate(names):
                inner = "," if j < len(names) - 1 else ""
                lines.append(f"    {json.dumps(name)}: {json.dumps(value[name], ensure_ascii=False)}{inner}")
            lines.append("  }" + comma)
        else:
            lines.append(f"  {json.dumps(key)}: {json.dumps(value, ensure_ascii=False)}{comma}")
    lines.append("}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _recipe_path(vuln_class: str) -> str:
    return f"{AUTHORITY_RECIPES_DIR}/{vuln_class}.json"


def _render_recipe(payload: RecipePatchPayloadV1, tree: AuthorityTree) -> dict[str, bytes]:
    path = _recipe_path(payload.vuln_class)
    if payload.op == "NEW_RECIPE":
        assert isinstance(payload.value, NewRecipeValueV1)
        if path in tree:
            raise SelfEvolutionError("WIKI:RECIPE_INVALID", "class_exists")
        value = payload.value
        document = {**NEW_RECIPE_FIXED, "class": payload.vuln_class, "cwe": value.cwe,
                    "languages": {payload.language: {
                        "source_idioms": list(value.source_idioms),
                        "sink_idioms": list(value.sink_idioms),
                        "sanitizers": [],
                        "expected_sink": None,
                    }}}
        return {path: render_recipe_json({key: document[key] for key in _TOP_ORDER})}
    if path not in tree:
        raise SelfEvolutionError("WIKI:RECIPE_INVALID", "unknown_class")
    try:
        document = json.loads(tree[path].decode("utf-8"))
    except ValueError:
        raise SelfEvolutionError("WIKI:RECIPE_INVALID", "base_recipe") from None
    entry = document.get("languages", {}).get(payload.language)
    if not isinstance(entry, dict) or entry.get("static_discovery", True) is not True:
        raise SelfEvolutionError("WIKI:RECIPE_INVALID", "language_entry")
    value = payload.value
    assert isinstance(value, str)
    field = {"ADD_SOURCE_IDIOM": "source_idioms", "ADD_SINK_IDIOM": "sink_idioms",
             "ADD_SANITIZER": "sanitizers"}.get(payload.op)
    if field is not None:
        if value in entry.get(field, []):
            raise SelfEvolutionError("WIKI:DUPLICATE", "idiom_present")
        entry[field] = [*entry.get(field, []), value]
    else:  # REMOVE_IDIOM: only discovery idioms (removing a sanitizer would widen)
        for name in ("source_idioms", "sink_idioms"):
            if value in entry.get(name, []):
                entry[name] = [item for item in entry[name] if item != value]
                break
        else:
            raise SelfEvolutionError("WIKI:RECIPE_INVALID", "idiom_absent")
    return {path: render_recipe_json(document)}


def _render_pitfall(payload: PitfallAddPayloadV1, tree: AuthorityTree) -> dict[str, bytes]:
    text = tree.get(AUTHORITY_PITFALLS, b"").decode("utf-8")
    sections, items = parse_pitfalls(text)
    if payload.section not in sections:
        raise SelfEvolutionError("WIKI:SCHEMA", "section")  # D-9: no new section
    members = [item for item in items if item.section == payload.section]
    prefixes = {item.id.rsplit("-", 1)[0] for item in members}
    numbers = [item.id.rsplit("-", 1)[-1] for item in members]
    if len(prefixes) != 1 or not all(n.isdigit() for n in numbers):
        raise SelfEvolutionError("WIKI:SCHEMA", "section_numbering")
    new_id = f"{prefixes.pop()}-{max(int(n) for n in numbers) + 1}"
    statement = " ".join(line.strip() for line in payload.text.split("\n"))
    line = f'- <a id="{new_id}"></a>**{new_id}** {statement} ({", ".join(payload.sources)})'
    lines = text.split("\n")
    insert_at = max(item.line_no for item in members) + 1
    lines.insert(insert_at, line)
    return {AUTHORITY_PITFALLS: "\n".join(lines).encode("utf-8")}


_LESSONS = re.compile(r"^lessons:[ \t]*\[(?P<inner>.*)\][ \t]*$")


def _render_lesson_link(
    payload: RegistryLessonLinkPayloadV1, tree: AuthorityTree, rebuild: GeneratedRebuilder | None
) -> dict[str, bytes]:
    prefix = f"{AUTHORITY_UNITS_DIR}/{payload.unit_id}-"
    paths = [p for p in tree if p.startswith(prefix) and p.endswith(".md")]
    if len(paths) != 1:
        raise SelfEvolutionError("WIKI:SCHEMA", "unit")
    lines = tree[paths[0]].decode("utf-8").split("\n")
    for index, line in enumerate(lines[1:], start=1):
        if line == "---":
            break
        match = _LESSONS.match(line)
        if match:
            inner = match["inner"].strip()
            if payload.lesson in [item.strip() for item in inner.split(",")]:
                raise SelfEvolutionError("WIKI:DUPLICATE", "lesson_linked")
            lines[index] = f"lessons: [{inner + ', ' if inner else ''}{payload.lesson}]"
            break
    else:
        raise SelfEvolutionError("WIKI:SCHEMA", "lessons_field")
    changes = {paths[0]: "\n".join(lines).encode("utf-8")}
    if rebuild is not None:
        merged = {**tree, **changes}
        for path, raw in rebuild(merged).items():
            if is_authority_path(path) and tree.get(path) != raw:
                changes[path] = raw
    return changes


def render_payload(
    kind: str, payload: Any, tree: AuthorityTree, rebuild: GeneratedRebuilder | None = None
) -> dict[str, bytes]:
    """Changed authority files (path → new bytes). Raises ``SelfEvolutionError`` when inapplicable."""
    if kind == "PITFALL_ADD":
        return _render_pitfall(payload, tree)
    if kind == "RECIPE_PATCH":
        return _render_recipe(payload, tree)
    if kind == "REGISTRY_LESSON_LINK":
        return _render_lesson_link(payload, tree, rebuild)
    raise SelfEvolutionError("WIKI:SCHEMA", "kind")


def render_proposal(
    proposal: WikiProposalV1, tree: AuthorityTree, rebuild: GeneratedRebuilder | None = None
) -> dict[str, bytes]:
    return render_payload(proposal.kind, proposal.payload, tree, rebuild)


def diff_hash(base: AuthorityTree, changes: Mapping[str, bytes]) -> str:
    """Canonical hash of the full authority diff (before/after byte digests per changed path)."""
    rows = []
    for path in sorted(changes):
        before = base.get(path)
        after = changes[path]
        if before == after:
            continue
        rows.append({"path": path, "before": sha256_bytes(before) if before is not None else None,
                     "after": sha256_bytes(after)})
    return canonical_hash(rows)


def preview_diff(base: AuthorityTree, changes: Mapping[str, bytes]) -> str:
    """Deterministic unified diff for human review (``preview.diff``)."""
    chunks: list[str] = []
    for path in sorted(changes):
        before = base.get(path)
        old = before.decode("utf-8").splitlines(keepends=True) if before is not None else []
        new = changes[path].decode("utf-8").splitlines(keepends=True)
        chunks.extend(difflib.unified_diff(
            old, new, fromfile=f"a/{path}" if before is not None else "/dev/null", tofile=f"b/{path}"
        ))
    return "".join(chunk if chunk.endswith("\n") else chunk + "\n" for chunk in chunks)


def unit_status(tree: AuthorityTree, unit_id: str) -> str | None:
    prefix = f"{AUTHORITY_UNITS_DIR}/{unit_id}-"
    for path, raw in tree.items():
        if path.startswith(prefix) and path.endswith(".md"):
            return parse_unit_frontmatter(raw.decode("utf-8")).get("status")
    return None
