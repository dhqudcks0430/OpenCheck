"""Read-only access to the authority Wiki tree (spec §5.7) and its parsers.

The tree is a mapping ``repository-relative path -> bytes`` of every authority path (recipes,
``PITFALLS.md``, experiment units, and the generated registry outputs). Nothing here writes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from opencheck.contracts.serialization import canonical_hash, sha256_bytes

from .paths import (
    AUTHORITY_GENERATED,
    AUTHORITY_PITFALLS,
    AUTHORITY_RECIPES_DIR,
    AUTHORITY_UNITS_DIR,
    is_authority_path,
)

__all__ = [
    "AuthorityTree",
    "PitfallItem",
    "authority_digest",
    "parse_pitfalls",
    "parse_unit_frontmatter",
    "read_authority_tree",
]

AuthorityTree = Mapping[str, bytes]

_ITEM = re.compile(r'^- <a id="(?P<id>[^"]+)"></a>\*\*(?P<label>[^*]+)\*\* (?P<body>.*)$')
_TRAILING_SOURCE = re.compile(r"\((?P<sources>[^()]*)\)\s*$")


def read_authority_tree(root: Path) -> dict[str, bytes]:
    """Read every authority path under ``root`` (read-only)."""
    root = Path(root)
    tree: dict[str, bytes] = {}
    candidates = [AUTHORITY_PITFALLS, *AUTHORITY_GENERATED]
    candidates += [f"{AUTHORITY_RECIPES_DIR}/{p.name}" for p in (root / AUTHORITY_RECIPES_DIR).glob("*.json")]
    candidates += [f"{AUTHORITY_UNITS_DIR}/{p.name}" for p in (root / AUTHORITY_UNITS_DIR).glob("*.md")]
    for relative in sorted(set(candidates)):
        path = root / relative
        if is_authority_path(relative) and path.is_file() and not path.is_symlink():
            tree[relative] = path.read_bytes()
    return tree


def authority_digest(tree: AuthorityTree) -> str:
    """Digest of the whole authority tree (``authority_snapshot_digest`` / ``base_authority_digest``)."""
    return canonical_hash({path: sha256_bytes(tree[path]) for path in sorted(tree) if is_authority_path(path)})


@dataclass(frozen=True)
class PitfallItem:
    id: str
    section: str  # heading text after "## "
    line_no: int  # 0-based line index in PITFALLS.md
    body: str  # text after the bold label, including the trailing source parenthetical
    sources: tuple[str, ...] | None  # tokens of the trailing parenthetical; None when absent

    @property
    def statement(self) -> str:
        """The body without its trailing source parenthetical."""
        match = _TRAILING_SOURCE.search(self.body)
        return self.body[: match.start()].rstrip() if match else self.body


def parse_pitfalls(text: str) -> tuple[tuple[str, ...], tuple[PitfallItem, ...]]:
    """Return (section headings in order, items). Items outside a section are ignored."""
    sections: list[str] = []
    items: list[PitfallItem] = []
    current: str | None = None
    for line_no, line in enumerate(text.split("\n")):
        if line.startswith("## "):
            current = line[3:].strip()
            sections.append(current)
            continue
        match = _ITEM.match(line)
        if match and current is not None:
            source = _TRAILING_SOURCE.search(match["body"])
            sources = (
                tuple(token.strip() for token in source["sources"].split(",") if token.strip())
                if source
                else None
            )
            items.append(PitfallItem(match["id"], current, line_no, match["body"], sources))
    return tuple(sections), tuple(items)


_FRONT_KEY = re.compile(r"^([a-z_]+):(?:[ \t]+(.*))?$")


def parse_unit_frontmatter(text: str) -> dict[str, str]:
    """Raw ``key: value`` strings of a unit's frontmatter (values unparsed)."""
    lines = text.split("\n")
    if not lines or lines[0] != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            break
        match = _FRONT_KEY.match(line)
        if match:
            fields[match[1]] = (match[2] or "").strip()
    return fields
