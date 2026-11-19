"""Threat-model v2 loader (static-domain-analysis spec §4).

Load is all-or-nothing and fail-closed: a schema violation, unsupported domain, missing/wrong/duplicate
facet, undefined matcher-scope token, a non-null ``confirmation`` or an unsafe/uncompilable idiom rejects
the whole set; a missing/empty directory or an unreadable file is a typed ``PolicyError``, never a silent
empty success. The loader reads only the directory it is given (default the repo-tracked
``policy/data/threat-models``); it never reads agent output. Data is JSON (same as v1 recipes) — the YAML
playbooks under ``docs/`` are the human-readable design drafts, not the loaded data.
"""
from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from pathlib import Path

from pydantic import ValidationError

from opencheck.threat_models.errors import PolicyError, PolicyErrorCode
from opencheck.threat_models.loader import _read_regular_file, _reject_duplicate_keys
from opencheck.threat_models.models import IDIOM_UNSAFE_ERROR
from opencheck.threat_models.models_v2 import FACET_CONTRACT, ThreatModelV2

DATA_DIR = Path(__file__).resolve().parent / "data"
THREAT_MODELS_DIR = DATA_DIR / "threat-models"

MAX_THREAT_MODEL_BYTES = 16384
MAX_THREAT_MODEL_LINES = 200
MAX_THREAT_MODELS = 128


def _v2_code(error: ValidationError) -> PolicyErrorCode:
    """Map a pydantic failure to a specific fail-closed code using exact schema paths (never user data)."""
    errors = error.errors()
    # 1. idiom charset (dedicated custom error type).
    if any(item["type"] == IDIOM_UNSAFE_ERROR for item in errors):
        return "THREAT_MODEL_IDIOM_UNSAFE"
    # 2. cross-field contract errors carry a stable marker in the message.
    if any(FACET_CONTRACT in str(item.get("msg", "")) for item in errors):
        return "THREAT_MODEL_FACET_MISMATCH"
    for item in errors:
        loc = tuple(str(part) for part in item["loc"])
        etype = item["type"]
        # confirmation must be null: only a value error on the real languages.<lang>.confirmation field
        # (not an extra "confirmation" key elsewhere, which is extra_forbidden → schema-invalid).
        if (etype == "none_required" and len(loc) == 3
                and loc[0] == "languages" and loc[2] == "confirmation"):
            return "THREAT_MODEL_CONFIRMATION_PRESENT"
        # domain: only a literal error on meta.domain.
        if etype == "literal_error" and loc == ("meta", "domain"):
            return "THREAT_MODEL_DOMAIN_UNSUPPORTED"
        # matcher scope: a Literal value error at a real `scope` field under a discovery facet.
        if (etype in {"literal_error", "enum"} and loc[-1:] == ("scope",)
                and ("required_check" in loc or "violation_patterns" in loc)):
            return "THREAT_MODEL_SCOPE_UNKNOWN"
        # inspect_scope: a pattern mismatch inside an inspect_scope list.
        if etype == "string_pattern_mismatch" and "inspect_scope" in loc:
            return "THREAT_MODEL_SCOPE_UNKNOWN"
    return "THREAT_MODEL_SCHEMA_INVALID"


def parse_threat_model_bytes(raw: bytes, label: str = "<threat-model>") -> ThreatModelV2:
    """Schema + I4 validation of one threat-model file's bytes (no catalog/duplicate checks)."""
    if len(raw) > MAX_THREAT_MODEL_BYTES or len(raw.splitlines()) > MAX_THREAT_MODEL_LINES:
        raise PolicyError("THREAT_MODEL_TOO_LARGE", f"threat model exceeds limits: {label}")
    try:
        json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeDecodeError, ValueError):
        raise PolicyError("THREAT_MODEL_SCHEMA_INVALID", f"invalid JSON: {label}") from None
    try:
        return ThreatModelV2.model_validate_json(raw)
    except ValidationError as error:
        raise PolicyError(_v2_code(error), f"threat model rejected: {label}") from None


class ThreatModelCatalog(Mapping[str, ThreatModelV2]):
    """Validated, immutable threat-model set keyed by ``meta.id``."""

    __slots__ = ("_models",)

    def __init__(self, models: dict[str, ThreatModelV2]) -> None:
        self._models = models

    def __getitem__(self, key: str) -> ThreatModelV2:
        return self._models[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._models)

    def __len__(self) -> int:
        return len(self._models)


def load_threat_models(directory: Path) -> ThreatModelCatalog:
    """Load every ``*.json`` in ``directory`` (sorted), fail-closed on the first violation.

    A missing directory, a non-directory, an empty set, or an unreadable file is a typed ``PolicyError`` —
    missing policy data never looks like a successful empty load.
    """
    if directory.is_symlink() or not directory.is_dir():
        raise PolicyError("THREAT_MODEL_SCHEMA_INVALID", f"not a threat-model directory: {directory.name}")
    files = sorted(p for p in directory.glob("*.json"))
    if not files:
        raise PolicyError("THREAT_MODEL_SCHEMA_INVALID", "no threat models found (fail-closed)")
    if len(files) > MAX_THREAT_MODELS:
        raise PolicyError("THREAT_MODEL_TOO_LARGE", f"too many threat models: {len(files)}")
    models: dict[str, ThreatModelV2] = {}
    for path in files:
        try:
            raw = _read_regular_file(
                path, MAX_THREAT_MODEL_BYTES, "THREAT_MODEL_SCHEMA_INVALID", "THREAT_MODEL_TOO_LARGE")
        except OSError:
            raise PolicyError("THREAT_MODEL_SCHEMA_INVALID", f"cannot read: {path.name}") from None
        model = parse_threat_model_bytes(raw, path.name)
        if model.meta.id in models:
            raise PolicyError("THREAT_MODEL_DUPLICATE_ID", f"duplicate threat-model id: {model.meta.id}")
        models[model.meta.id] = model
    return ThreatModelCatalog(models)
