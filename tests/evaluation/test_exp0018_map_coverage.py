"""EXP-0018 E1 map coverage: schedule, exposure, random baseline, gate, GUI rule, and an opt-in real-Joern fixture."""

from __future__ import annotations

import math
import os
from pathlib import Path

import pytest

from evaluation.harnesses.crossfile import map_coverage as mc


def test_schedule_orders_by_distance_then_path_and_disconnected_last():
    tokens = {"b.py": 1, "a.py": 1, "z.py": 1, "c.py": 1}
    order = mc.schedule(tokens, {"z.py": 0, "c.py": 1, "a.py": 1})
    assert order == ["z.py", "a.py", "c.py", "b.py"]


def test_exposure_is_cumulative_token_fraction():
    tokens = {"a.py": 10, "b.py": 30, "c.py": 60}
    assert mc.exposure(["a.py", "b.py", "c.py"], tokens, "b.py") == 0.4
    assert mc.exposure(["c.py", "a.py", "b.py"], tokens, "c.py") == 0.6
    assert math.isinf(mc.exposure(["a.py"], tokens, "c.py"))


def test_random_baseline_matches_uniform_expectation():
    tokens = {f"f{i}.py": 1 for i in range(20)}
    rnd = mc.random_coverage(tokens, "f3.py", perms=4000, seed=1)
    for p in mc.PROBES:
        assert abs(rnd[p] - p) < 0.03


def _rec(exp, rnd25=0.25, cls="SELECTED"):
    return {"class": cls, "exposure": exp, "random": {"0.1": 0.1, "0.25": rnd25, "0.5": 0.5}}


def test_gate_rules():
    assert mc.gate([_rec(0.05)] * 9 + [_rec(0.4)])["verdict"] == "KEEP_L1"
    assert mc.gate([_rec(0.3)] * 10)["verdict"] == "DROP_L1"
    assert mc.gate([_rec(0.2)] * 4 + [_rec(0.6)] * 6)["verdict"] == "INCONCLUSIVE"  # Δ25 +0.15, cov50 0.4
    err = {"class": "ERROR"}
    assert mc.gate([err] * 4 + [_rec(0.05)] * 6)["verdict"] == "INCONCLUSIVE"
    assert mc.gate([err] * 3 + [_rec(0.05)] * 7)["ERROR"] == 3


def test_gui_callbacks_rule(tmp_path):
    (tmp_path / "ui.py").write_text("btn.click(run_job, inputs=[a])\nbox.change(fn=refresh)\nlog.info(nope)\n")
    assert mc.gui_callbacks(tmp_path) == ["refresh", "run_job"]


ROUTES = '''from flask import Flask, request

from svc import worker

app = Flask(__name__)


@app.route("/run")
def run_view():
    return worker.build(request.args.get("name", ""))
'''
WORKER = '''def build(name):
    return name.upper()
'''
ORPHAN = '''def unused(x):
    return x
'''


@pytest.mark.skipif(os.environ.get("EXP0017_JOERN") != "1", reason="opt-in: EXP0017_JOERN=1 (real Joern)")
def test_fixture_distances_with_real_joern(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    snap = tmp_path / "snap"
    (snap / "svc").mkdir(parents=True)
    (snap / "app.py").write_text(ROUTES)
    (snap / "svc" / "__init__.py").write_text("")
    (snap / "svc" / "worker.py").write_text(WORKER)
    (snap / "orphan.py").write_text(ORPHAN)
    pair = {"id": "fx", "project": "fx", "cwe": [], "file": "svc/worker.py", "snapshot": str(snap)}
    rec = mc.run_pair(JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21"), pair, tmp_path / "work")
    assert rec["class"] == "SELECTED" and rec["label_dist"] == 1, rec
    assert rec["rank"] == 2 and rec["n_files_sched"] == 4
