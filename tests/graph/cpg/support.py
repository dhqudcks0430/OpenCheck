"""Offline helpers: a fake Joern executor and resolved ④ policies (no Joern, no network)."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from opencheck.contracts.serialization import canonical_hash
from opencheck.core.cwe_view1003_classes import (
    SOURCE_REVIEW_V7_CLASS_IDS,
)
from opencheck.graph.cpg.contracts import CpgProjectionV1
from opencheck.graph.cpg.errors import CpgSubstrateError, load_projection
from opencheck.graph.cpg.runner import ProcessResult
from opencheck.threat_models import (
    POLICIES_DIR,
    RECIPES_DIR,
    PolicyAuthorityV1,
    ResolvedPolicyV1,
    load_recipes,
    load_target_policy,
    resolve,
)

PY_CLASS = "sql-injection"
JS_CLASS = "command-injection"


def python_policy() -> ResolvedPolicyV1:
    """Test-local Python policy (the product ④ catalog has no Python static-discovery entry yet)."""
    return ResolvedPolicyV1.model_validate_json(json.dumps({
        "target_name": "cpg-offline", "language": "python",
        "classes": [{"class": PY_CLASS, "cwe": "CWE-89", "kind": "sink", "source_regexes": ["request\\.args"],
                     "sink_idioms": ["execute"], "sanitizer_hints": [], "expected_sink": None,
                     "oracle_mode": "iast_sink", "confirmed_meaning": "tainted_reaches_sink"}],
        "skipped_classes": [], "oracle_only_classes": [], "recipe_digest": "offline", "target_digest": "offline",
    }))


def javascript_policy() -> ResolvedPolicyV1:
    authority = PolicyAuthorityV1(known_cwes=frozenset(SOURCE_REVIEW_V7_CLASS_IDS),
                                  supported_languages=frozenset({"python", "javascript", "java"}),
                                  safe_demo_capable=frozenset())
    catalog = load_recipes(RECIPES_DIR, authority)
    return resolve(catalog, load_target_policy(POLICIES_DIR / "dvna-extended.json", catalog), "javascript")


def policies() -> dict[str, ResolvedPolicyV1]:
    return {"python": python_policy(), "javascript": javascript_policy()}


def _files(src: Path) -> list[str]:
    return sorted(p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file())


def default_structure(src: Path) -> str:
    lines: list[str] = []
    index = 0
    for rel in _files(src):
        lines.append(f"OCFILE|{rel}")
        lines.append(f"OCMETHOD|{index}|{rel}|<module>|{rel}:<module>|1|4|-1|-1")
        lines.append(f"OCMETHOD|{index + 1}|{rel}|handler|{rel}:handler|2|4|0|9")
        lines.append(f"OCCALL|{rel}|3|4|helper|{index + 1}|{index}")
        lines.append(f"OCCALL|{rel}|4|4|execute|{index + 1}|-1")
        index += 2
    lines.append("OCFILE|<unknown>")
    lines.append("OCDONE|structure")
    return "Joern banner\n" + "\n".join(lines) + "\n"


def default_flows(src: Path, query_class: str) -> str:
    lines = ["SRCN|0|1"]
    flow = 0
    for rel in _files(src):
        if b"SINK" in (src / rel).read_bytes():
            lines.append(f"FLOWHOP|{query_class}|{flow}|0|{rel}|2|request.args.get(q)")
            lines.append(f"FLOWHOP|{query_class}|{flow}|1|{rel}|3|x = q")
            lines.append(f"FLOWHOP|{query_class}|{flow}|2|{rel}|4|cur.execute(x)")
            flow += 1
    lines.append("OCDONE|flow")
    return "\n".join(lines) + "\n"


class FakeExecutor:
    """Deterministic Joern stand-in. ``modes`` maps a frontend to an injected failure.

    Limit modes: ``parse_memory``/``structure_memory`` (``max_memory_mb`` breached), ``flow_output``
    (``max_output_bytes`` breached). ``network_isolated=False`` models a host without a private netns.
    """

    def __init__(self, *, version: str | None = "4.0.677", modes: dict[str, str] | None = None,
                 structure: Callable[[Path], str] = default_structure,
                 flows: Callable[[Path, str], str] | None = None, wall_ms: int = 7, rss: int | None = 11,
                 network_isolated: bool = True) -> None:
        self.joern_version = version
        self.network_isolated = network_isolated
        self.memory_caps: list[int | None] = []
        self.parses = 0
        self.modes = modes or {}
        self.structure = structure
        self.flows = flows or default_flows
        self.wall_ms = wall_ms
        self.rss = rss
        self.scripts: list[str] = []
        self._current: tuple[str, Path] | None = None

    def frontend_version(self, frontend: str) -> str | None:
        return "4.0.677"

    def host_limits(self, max_memory_mb: int | None) -> dict[str, int | None]:
        return {"network_isolated": 1 if self.network_isolated else 0, "rlimit_data_mb": max_memory_mb}

    def _result(self, stdout: str = "", rc: int | None = 0, timed_out: bool = False,
                exceeded: str | None = None) -> ProcessResult:
        killed = timed_out or exceeded is not None
        return ProcessResult(None if killed else rc, stdout, "", timed_out, self.wall_ms, self.rss, exceeded)

    def parse(self, frontend: str, input_dir: Path, out_cpg: Path, timeout_s: int, *,
              max_memory_mb: int | None) -> ProcessResult:
        self._current = (frontend, input_dir)
        self.memory_caps.append(max_memory_mb)
        self.parses += 1
        mode = self.modes.get(frontend, "ok")
        if mode == "parse_memory":
            return self._result(exceeded="max_memory_mb")
        if mode == "parse_timeout":
            return self._result(timed_out=True)
        if mode == "build_error":
            return self._result(rc=1)
        out_cpg.write_bytes(b"cpg")
        return self._result()

    def query(self, script: str, workdir: Path, timeout_s: int, *, max_memory_mb: int | None) -> ProcessResult:
        assert self._current is not None
        self.scripts.append(script)
        self.memory_caps.append(max_memory_mb)
        frontend, src = self._current
        mode = self.modes.get(frontend, "ok")
        if "OCDONE|structure" in script:
            if mode == "structure_memory":
                return self._result(exceeded="max_memory_mb")
            if mode == "structure_timeout":
                return self._result(timed_out=True)
            if mode == "structure_error":
                return self._result("partial\n", rc=1)
            return self._result(self.structure(src))
        query_class = PY_CLASS if frontend == "pysrc2cpg" else JS_CLASS
        if mode == "query_timeout":
            return self._result(timed_out=True)
        if mode == "query_error":
            return self._result("SRCN|0|1\n", rc=1)
        if mode == "flow_output":
            return self._result(exceeded="max_output_bytes")
        return self._result(self.flows(src, query_class))


def mutate(projection: CpgProjectionV1, edit: Callable[[dict[str, Any]], None], *, rehash: bool = True) -> str:
    """Edit the JSON form; by default re-derive ``projection_id`` so only the targeted rule can fail."""
    data = projection.model_dump(mode="json")
    edit(data)
    if rehash:
        data["projection_id"] = canonical_hash({
            "domain": "cpg-projection-v1", "source_inventory_hash": data["source_inventory_hash"],
            "query_set_hash": data["query_set_hash"], "limits": data["limits"], "modules": data["modules"],
        })
    return json.dumps(data)


def rejection(text: str) -> str:
    """Load ``text``; assert fail-closed ``PROJECTION_SCHEMA_INVALID`` and return the validator detail."""
    import pytest

    with pytest.raises(CpgSubstrateError) as caught:
        load_projection(text)
    assert caught.value.code == "PROJECTION_SCHEMA_INVALID"
    try:
        CpgProjectionV1.model_validate_json(text)
    except ValidationError as exc:
        return str(exc)
    raise AssertionError("expected a validation error")
