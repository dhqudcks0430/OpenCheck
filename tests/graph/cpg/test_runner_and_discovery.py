"""Subprocess boundary (timeouts, telemetry, version pin) and the deterministic module partition (§7)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from opencheck.graph.cpg.discovery import collect_inventory, plan_modules
from opencheck.graph.cpg.runner import JoernExecutor, _run, build_module
from tests.graph.cpg.support import FakeExecutor, python_policy


def test_run_kills_on_timeout_and_reports_not_measured_exit(tmp_path: Path) -> None:
    result = _run([sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path, env={}, timeout_s=1)
    assert result.timed_out and result.returncode is None and result.wall_ms < 20000


def test_run_captures_output_and_peak_rss(tmp_path: Path) -> None:
    result = _run([sys.executable, "-c", "print('OCDONE|structure')"], cwd=tmp_path, env={}, timeout_s=30)
    assert (result.returncode, result.timed_out) == (0, False)
    assert "OCDONE|structure" in result.stdout.split("\n")
    assert result.peak_rss_mb is None or result.peak_rss_mb > 0


@pytest.mark.parametrize(("mode", "outcome", "stage"), [
    ("ok", "PARSED", ""), ("parse_timeout", "PARSE_TIMEOUT", "parse"), ("build_error", "BUILD_ERROR", "parse"),
    ("structure_timeout", "QUERY_TIMEOUT", "structure"), ("structure_error", "QUERY_ERROR", "structure"),
    ("query_timeout", "QUERY_TIMEOUT", "flow"), ("query_error", "QUERY_ERROR", "flow"),
])
def test_build_module_outcomes_and_cleanup(tmp_path: Path, mode: str, outcome: str, stage: str) -> None:
    run = build_module(FakeExecutor(modes={"pysrc2cpg": mode}), frontend="pysrc2cpg", files={"a.py": b"x\n"},
                       policy=python_policy(), parse_timeout_s=5, query_timeout_s=5, workdir_base=tmp_path)
    assert (run.build_outcome, run.stage) == (outcome, stage)
    assert list(tmp_path.iterdir()) == []  # private build dir removed


def _fake_joern(tmp_path: Path, version: str) -> tuple[Path, Path]:
    home = tmp_path / "joern-cli"
    (home / "lib").mkdir(parents=True)
    (home / "lib" / f"io.joern.joern-cli-{version}.jar").write_bytes(b"")
    (home / "frontends" / "pysrc2cpg" / "lib").mkdir(parents=True)
    (home / "frontends" / "pysrc2cpg" / "lib" / f"io.joern.pysrc2cpg-{version}.jar").write_bytes(b"")
    for name in ("joern", "joern-parse"):
        (home / name).write_text("#!/bin/sh\nexit 1\n")
    java = tmp_path / "jdk" / "bin"
    java.mkdir(parents=True)
    (java / "java").write_text("")
    return home, tmp_path / "jdk"


def test_executor_version_detection_and_pin(tmp_path: Path) -> None:
    home, jdk = _fake_joern(tmp_path, "4.0.677")
    executor = JoernExecutor(home, jdk, isolate_network=False)
    assert executor.runtime_version == "4.0.677" and executor.frontend_version("pysrc2cpg") == "4.0.677"
    assert executor.joern_version is None  # present but refused: no network isolation (fail-closed)
    assert JoernExecutor(home, jdk, expected_version="4.0.999", isolate_network=False).runtime_version is None
    assert JoernExecutor(tmp_path / "missing", jdk, isolate_network=False).runtime_version is None
    assert JoernExecutor(tmp_path / "missing", jdk, isolate_network=False).host_limits(None)["sandbox_refused"] == 0


def test_partition_is_deterministic_and_deepest_root_wins() -> None:
    paths = ["package.json", "index.js", "svc/pyproject.toml", "svc/app.py", "svc/static/x.js",
             "svc/sub/package.json", "svc/sub/y.js", "tools/z.py"]
    plans = {p.module_root: p for p in plan_modules(paths)}
    assert plans == {p.module_root: p for p in plan_modules(list(reversed(paths)))}
    assert plans["."].detected_language == "javascript" and plans["."].files == ("index.js",)
    assert plans["."].foreign_files == 1                                   # tools/z.py
    assert plans["svc"].files == ("svc/app.py",) and plans["svc"].foreign_files == 1
    assert plans["svc/sub"].files == ("svc/sub/y.js",)


def test_partition_failures_are_explicit() -> None:
    (only,) = plan_modules(["pkg/package.json", "pkg/readme.ts"])
    assert (only.module_root, only.discovered, only.detected_language) == ("pkg", False, None)  # manifest lang with 0 files
    (go,) = plan_modules(["go.mod", "main.go"])
    assert (go.discovered, go.detected_language) == (True, "go")


def test_collect_inventory_reads_sources_and_manifests_only(tmp_path: Path) -> None:
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "i.js").write_text("evil()\n")
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "pyproject.toml").write_text("[p]\n")
    (tmp_path / "notes.txt").write_text("n\n")
    assert collect_inventory(tmp_path) == {"a.py": b"x = 1\n", "pyproject.toml": b"[p]\n"}
