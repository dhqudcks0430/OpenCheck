"""EXP-0017 preregistered gate rules."""

from __future__ import annotations

import math

from evaluation.harnesses.crossfile.gate import auc, decide, net_recall


def test_net_recall_penalises_false_positives():
    assert net_recall(4, 3, 4) == 0.25 and net_recall(1, 3, 4) == 0.0 and math.isnan(net_recall(0, 0, 0))


def test_auc_is_normalised():
    assert auc([0.05, 0.1, 0.2, 0.4], [1, 1, 1, 1]) == 1.0 and auc([0.4, 0.05, 0.2, 0.1], [0, 0, 0, 0]) == 0.0


def test_signal_needs_effect_interval_sign_and_precision():
    assert decide([0.2] * 6, 0.9)["verdict"] == "SIGNAL"
    assert decide([0.2] * 6, 0.4)["verdict"] == "INCONCLUSIVE"  # precision constraint
    assert decide([0.6, 0.6, 0, 0, 0, -0.1], 0.9)["verdict"] == "INCONCLUSIVE"  # only 2/6 positive


def test_no_signal_needs_small_mean_and_low_upper_bound():
    assert decide([0.0] * 6, 0.9)["verdict"] == "NO_SIGNAL"
    assert decide([0.3, -0.3, 0.3, -0.3, 0.2, -0.2], 0.9)["verdict"] == "INCONCLUSIVE"
