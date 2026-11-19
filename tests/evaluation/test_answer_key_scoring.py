"""Canonical answer-key scorer (evaluation/scoring/answer_key/scorer.py).

Work item: docs/development/work-items/answer-key-scoring.md. Locks the label rule (seed
disposition, not counterexample-id string split), MISSING handling, duplicate resolution, owner
disambiguation, Wilson intervals and cluster counts.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evaluation.scoring.answer_key import scorer

REPO = Path(__file__).resolve().parents[2]
VULNPY_V3 = REPO / "results/ground-truth/vulnpy-source-path-v3/manifest.json"


def _seed(sid, path, owner, disposition, label_id, counters=()):
    return {
        "id": sid,
        "label_id": label_id,
        "disposition": disposition,
        "definition": {"path": path, "owner": owner},
        "counterexample_ids": list(counters),
    }


def _manifest():
    return {
        "seeds": [
            _seed(
                "cmdi.do_os_system",
                "src/pkg/trigger/cmdi.py",
                "do_os_system",
                "SUPPORTS_FINDING",
                "cmdi",
            ),
            _seed(
                "ssrf.do_urlopen",
                "src/pkg/trigger/ssrf.py",
                "do_urlopen",
                "SUPPORTS_FINDING",
                "ssrf",
            ),
            # the regression: dotted counterexample id shared by two seeds
            _seed(
                "ssrf.do_req_url",
                "src/pkg/trigger/ssrf.py",
                "do_req_url",
                "SCOPED_NON_WITNESS",
                "ssrf",
                ["counter.ssrf.fixed-destination.url"],
            ),
            _seed(
                "ssrf.do_req_url2",
                "src/pkg/trigger/ssrf.py",
                "do_req_url2",
                "SCOPED_NON_WITNESS",
                "ssrf",
                ["counter.ssrf.fixed-destination.url"],
            ),
            _seed(
                "xxe.do_parse",
                "src/pkg/trigger/xxe.py",
                "do_parse",
                "NOT_ESTABLISHED",
                "xxe",
            ),
            # same owner name in two modules
            _seed(
                "a.do_dup", "src/pkg/trigger/a.py", "do_dup", "SUPPORTS_FINDING", "a"
            ),
            _seed(
                "b.do_dup",
                "src/pkg/trigger/b.py",
                "do_dup",
                "OUT_OF_SCOPE",
                "b",
                ["counter.b.do_dup"],
            ),
        ],
        "counterexamples": [
            {
                "id": "counter.ssrf.fixed-destination.url",
                "root_cause_code": "UNTRUSTED_NETWORK_DESTINATION",
            },
            {"id": "counter.b.do_dup", "root_cause_code": "PY2_UNAVAILABLE"},
        ],
    }


def test_dotted_counterexample_ids_label_seeds_negative():
    labels = {l.owner + "@" + l.path: l for l in scorer.load_labels(_manifest())}
    for owner in ("do_req_url", "do_req_url2"):
        lab = labels[owner + "@trigger/ssrf.py"]
        assert lab.label == "NEG"
        assert lab.cluster == "NEG:UNTRUSTED_NETWORK_DESTINATION"


def test_timeout_is_missing_not_a_rejection():
    rows = scorer.extract_rows(
        [
            {
                "method": "do_req_url",
                "loc": "trigger/ssrf.py:1",
                "result": {"verdict": "TIMEOUT"},
            },
            {
                "method": "do_os_system",
                "loc": "trigger/cmdi.py:1",
                "result": {"verdict": "NO_JSON"},
            },
        ]
    )
    m = scorer.score_arm("x", rows, scorer.load_labels(_manifest())).metrics
    assert (m["TN"], m["NEG_missing"], m["FN_missing"], m["missing_total"]) == (
        0,
        1,
        1,
        2,
    )
    assert m["precision"] is None


def test_any_confirmed_duplicate_wins_so_fp_is_not_hidden():
    rows = scorer.extract_rows(
        {
            "results": [
                {
                    "method": "do_req_url",
                    "loc": "trigger/ssrf.py:1",
                    "verdict": "REFUTED",
                },
                {
                    "method": "do_req_url",
                    "loc": "trigger/ssrf.py:9",
                    "verdict": "CONFIRMED",
                },
                {
                    "method": "do_req_url",
                    "loc": "trigger/ssrf.py:9",
                    "verdict": "UNCERTAIN",
                },
            ]
        }
    )
    m = scorer.score_arm("x", rows, scorer.load_labels(_manifest())).metrics
    assert (m["FP"], m["TN"], m["duplicates"]) == (1, 0, 2)


def test_shared_owner_is_disambiguated_by_loc_and_otherwise_rejected():
    labels = scorer.load_labels(_manifest())
    a = scorer.score_arm(
        "x",
        scorer.extract_rows(
            [{"method": "do_dup", "loc": "trigger/b.py:3", "verdict": "CONFIRMED"}]
        ),
        labels,
    )
    assert a.metrics["FP"] == 1 and a.metrics["fp_cluster_ids"] == [
        "NEG:PY2_UNAVAILABLE"
    ]
    with pytest.raises(scorer.ScoringError):
        scorer.score_arm(
            "x",
            scorer.extract_rows([{"method": "do_dup", "verdict": "CONFIRMED"}]),
            labels,
        )


def test_not_established_and_unlabeled_are_excluded_from_binary_metrics():
    rows = scorer.extract_rows(
        [
            {"method": "do_parse", "verdict": "CONFIRMED"},
            {"method": "helper_not_a_seed", "verdict": "CONFIRMED"},
            {
                "method": "do_os_system",
                "loc": "trigger/cmdi.py:5",
                "verdict": "CONFIRMED",
            },
        ]
    )
    m = scorer.score_arm("x", rows, scorer.load_labels(_manifest())).metrics
    assert (m["TP"], m["FP"], m["NE_confirmed"], m["unlabeled"], m["precision"]) == (
        1,
        0,
        1,
        1,
        1.0,
    )
    # 3 POS in manifest, 1 covered: classification recall 1.0, discovery-inclusive recall 1/3
    assert (m["recall"], m["recall_all_pos"], m["discovery_coverage"]) == (
        1.0,
        0.333,
        0.333,
    )


def test_fp_clusters_count_shared_root_causes_once():
    rows = scorer.extract_rows(
        [
            {
                "method": "do_req_url",
                "loc": "trigger/ssrf.py:1",
                "verdict": "CONFIRMED",
            },
            {
                "method": "do_req_url2",
                "loc": "trigger/ssrf.py:2",
                "verdict": "CONFIRMED",
            },
        ]
    )
    m = scorer.score_arm("x", rows, scorer.load_labels(_manifest())).metrics
    assert (m["FP"], m["fp_clusters"]) == (2, 1)


def test_wilson_interval_and_unknown_disposition():
    assert scorer.wilson(26, 35) == [0.579, 0.858]
    assert scorer.wilson(0, 0) is None
    bad = _manifest()
    bad["seeds"][0]["disposition"] = "SOMETHING_ELSE"
    with pytest.raises(scorer.ScoringError):
        scorer.load_labels(bad)


def test_cli_writes_report(tmp_path):
    man = tmp_path / "m.json"
    man.write_text(json.dumps(_manifest()))
    rep = tmp_path / "r.json"
    rep.write_text(
        json.dumps(
            [
                {
                    "method": "do_os_system",
                    "loc": "trigger/cmdi.py:5",
                    "verdict": "CONFIRMED",
                }
            ]
        )
    )
    out = tmp_path / "s.json"
    assert (
        scorer.main(["--manifest", str(man), "--arm", f"a={rep}", "--out", str(out)])
        == 0
    )
    assert json.loads(out.read_text())["arms"]["a"]["metrics"]["TP"] == 1


def test_real_vulnpy_v3_manifest_labels_fixed_destination_ssrf_negative():
    labels = scorer.load_labels(json.loads(VULNPY_V3.read_text(encoding="utf-8")))
    counts = {k: sum(1 for l in labels if l.label == k) for k in ("POS", "NEG", "NE")}
    assert counts == {"POS": 35, "NEG": 26, "NE": 3}
    fixed = [
        l
        for l in labels
        if l.owner.startswith(("do_httpconnection_", "do_httpsconnection_"))
        and not l.owner.endswith("_init")
    ]
    assert len(fixed) == 8 and all(l.label == "NEG" for l in fixed)
    redos_neg = {
        l.cluster for l in labels if l.path == "trigger/redos.py" and l.label == "NEG"
    }
    assert redos_neg == {"NEG:NESTED_QUANTIFIER_FORCED_REJECTION"}
