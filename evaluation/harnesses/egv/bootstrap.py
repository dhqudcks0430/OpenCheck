"""Paired bootstrap of Δprecision / Δrecall at the scorer's independent unit (spec §10). Stdlib only.

A unit is (is_positive, predicted_a, predicted_b). Resampling draws whole units with replacement, so the two
arms are always compared on the same resample.
"""

from __future__ import annotations

import random


def _pr(units, idx):
    tp = sum(1 for u in units if u[0] and u[idx])
    fp = sum(1 for u in units if not u[0] and u[idx])
    pos = sum(1 for u in units if u[0])
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / pos if pos else None
    return prec, rec


def paired(units: list[tuple[bool, bool, bool]], n: int = 2000, seed: str = "egv-bootstrap") -> dict:
    rng = random.Random(seed)
    point = {}
    for name, i in (("a", 1), ("b", 2)):
        point[name] = _pr(units, i)
    dprec, drec = [], []
    for _ in range(n):
        sample = [units[rng.randrange(len(units))] for _ in units]
        (pa, ra), (pb, rb) = _pr(sample, 1), _pr(sample, 2)
        if pa is not None and pb is not None:
            dprec.append(pb - pa)
        if ra is not None and rb is not None:
            drec.append(rb - ra)

    def ci(xs):
        if not xs:
            return None
        xs = sorted(xs)
        return [round(xs[int(0.025 * (len(xs) - 1))], 3), round(xs[int(0.975 * (len(xs) - 1))], 3)]

    pa, ra = point["a"]
    pb, rb = point["b"]
    return {"precision_a": pa, "precision_b": pb, "recall_a": ra, "recall_b": rb,
            "d_precision": None if pa is None or pb is None else round(pb - pa, 3), "d_precision_ci95": ci(dprec),
            "d_recall": None if ra is None or rb is None else round(rb - ra, 3), "d_recall_ci95": ci(drec),
            "units": len(units), "resamples": n}
