"""02-T7 — the harness loader (design 02 §10 T7). No LLM."""
from __future__ import annotations

from pathlib import Path

import pytest

from opencheck.threat_models.knowledge import HARNESS_DIR, KnowledgeError, load_harness

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("role", ["analysis", "critique", "refine"])
def test_02t7_loads_each_role_byte_exact(role: str) -> None:
    text = load_harness(role)
    assert text == (ROOT / "src/opencheck/agents/harness" / f"{role}.md").read_bytes().decode("utf-8")
    assert HARNESS_DIR == ROOT / "src/opencheck/agents/harness"


@pytest.mark.parametrize(("role", "content", "code"), [
    ("triage", None, "HARNESS_ROLE_UNKNOWN"),
    ("analysis", None, "HARNESS_MISSING"),
    ("analysis", b"", "HARNESS_EMPTY"),
    ("analysis", b" \n\t\n", "HARNESS_EMPTY"),
    ("analysis", b"\xff\xfe bad", "HARNESS_UNDECODABLE"),
])
def test_02t7_fails_closed(tmp_path: Path, role: str, content: bytes | None, code: str) -> None:
    if content is not None:
        (tmp_path / f"{role}.md").write_bytes(content)
    with pytest.raises(KnowledgeError) as exc:
        load_harness(role, harness_dir=tmp_path)
    assert exc.value.code == code


def test_02t7_runners_read_harnesses_through_the_loader() -> None:
    for name in ("stage1_run.py", "e2e_vulnpy_sqli.py"):
        text = (ROOT / "evaluation/scoring/static_domain" / name).read_text(encoding="utf-8")
        assert "harness/" not in text, name
        assert 'load_harness("analysis")' in text and 'load_harness("critique")' in text, name
