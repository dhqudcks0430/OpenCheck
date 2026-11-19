"""Preregistered EXP-0017 gate (EGV spec amendment "blind cross-file navigation pilot", 게이트) + decision-rate simulation.

``decide`` is the frozen decision rule used on the real run. ``simulate`` estimates SIGNAL / NO_SIGNAL / INCONCLUSIVE rates
under assumed per-family effect distributions, to be recorded in the unit BEFORE sealing (not a forecast).
"""

from __future__ import annotations

import argparse
import json
import math

import numpy as np

TAU = 0.10
NULL_BAND = 0.05
MIN_POSITIVE_FAMILIES = 4
MIN_H_PRECISION = 0.5
BOOT = 10_000
SEED = 17


def net_recall(tp: int, fp: int, n_pos: int) -> float:
    return max(0, tp - fp) / n_pos if n_pos else math.nan


def auc(budget_fracs: list[float], values: list[float]) -> float:
    """Trapezoid area under value-vs-log2(budget) normalised by the log-range: in [0, 1] when values are."""
    xs = np.log2(np.asarray(budget_fracs, dtype=float))
    ys = np.asarray(values, dtype=float)
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    return float(np.trapezoid(ys, xs) / (xs[-1] - xs[0]))


def cluster_interval(deltas: list[float], *, boot: int = BOOT, seed: int = SEED) -> tuple[float, float]:
    d = np.asarray(deltas, dtype=float)
    rng = np.random.default_rng(seed)
    means = d[rng.integers(0, len(d), size=(boot, len(d)))].mean(axis=1)
    return float(np.quantile(means, 0.10)), float(np.quantile(means, 0.90))


def decide(deltas: list[float], h_precision: float, *, boot: int = BOOT, seed: int = SEED) -> dict:
    mean = float(np.mean(deltas))
    p10, p90 = cluster_interval(deltas, boot=boot, seed=seed)
    positive = int(sum(x > 0 for x in deltas))
    if mean >= TAU and p10 > 0 and positive >= MIN_POSITIVE_FAMILIES and h_precision >= MIN_H_PRECISION:
        verdict = "SIGNAL"
    elif mean < NULL_BAND and p90 < TAU:
        verdict = "NO_SIGNAL"
    else:
        verdict = "INCONCLUSIVE"
    return {"verdict": verdict, "mean_delta": mean, "p10": p10, "p90": p90, "positive_families": positive}


def simulate(scenarios: dict[str, tuple[float, float]], *, families: int = 6, sims: int = 2000, boot: int = 2000,
             seed: int = 2026) -> dict:
    rng = np.random.default_rng(seed)
    out = {}
    for name, (mu, sd) in scenarios.items():
        counts = {"SIGNAL": 0, "NO_SIGNAL": 0, "INCONCLUSIVE": 0}
        for i in range(sims):
            d = np.clip(rng.normal(mu, sd, families), -1, 1)
            counts[decide(list(d), 1.0, boot=boot, seed=i)["verdict"]] += 1
        out[name] = {k: round(v / sims, 3) for k, v in counts.items()}
    return out


SCENARIOS = {
    "null mu=0 sd=0.10": (0.0, 0.10), "null mu=0 sd=0.20": (0.0, 0.20),
    "small mu=0.05 sd=0.10": (0.05, 0.10),
    "worthwhile mu=0.15 sd=0.10": (0.15, 0.10), "worthwhile mu=0.15 sd=0.20": (0.15, 0.20),
    "large mu=0.25 sd=0.20": (0.25, 0.20),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sims", type=int, default=2000)
    a = ap.parse_args()
    print(json.dumps(simulate(SCENARIOS, sims=a.sims), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
