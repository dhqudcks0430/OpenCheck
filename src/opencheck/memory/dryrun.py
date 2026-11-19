"""④ temporary-directory dry-run of a patched recipe set (spec S-B6, §6.6).

The full recipe set (base + patched files) is written into a fresh temporary directory — never into
the authority tree — and loaded with ④ ``load_recipes`` (``parse_recipe_bytes`` + I4 charset
validator + ``RecipeCatalog.build``). The ④ error code is preserved.
"""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from pathlib import Path

from opencheck.threat_models.errors import PolicyError
from opencheck.threat_models.loader import load_recipes
from opencheck.threat_models.models import PolicyAuthorityV1

__all__ = ["dry_run_recipes"]


def dry_run_recipes(recipe_files: Mapping[str, bytes], authority: PolicyAuthorityV1) -> str | None:
    """Return ``None`` when the set loads, else the ④ ``PolicyError`` code. ``recipe_files`` maps a
    bare file name (``<class>.json``) to its bytes."""
    with tempfile.TemporaryDirectory(prefix="opencheck-recipe-dryrun-") as directory:
        for name, raw in recipe_files.items():
            if "/" in name or not name.endswith(".json"):
                return "RECIPE_SCHEMA_INVALID"
            (Path(directory) / name).write_bytes(raw)
        try:
            load_recipes(Path(directory), authority)
        except PolicyError as error:
            return error.code
    return None
