"""Kill-test 2: does sink->source backtrace lower false positives *net*, given it is itself INFERRED (witness-free)?

§4-3 claim: forward discovery (source->sink) over-approximates -> many FP candidates; backtrace (sink->source)
filters FPs by checking "does an attacker value actually reach this sink". §8 caveat: backtrace is agent
inference, so it also wrongly filters some TRUE flows (FN). So the real question is NOT "does it filter some FPs"
(trivially yes) but:
  (1) given imperfect backtrace, is it net-positive, or does deleting wrongly-filtered TPs cost more recall than
      the precision it buys?
  (2) is DOWNWEIGHT (§8: keep the candidate, lower confidence) strictly safer than DELETE?

Deterministic Monte-Carlo, NO LLM. A corpus of forward-emitted candidates with ground truth; backtrace is a noisy
classifier with specificity s (P filter | FP) and false-filter rate f (P filter | TP). We measure precision/recall
for forward-only, forward+backtrace(DELETE), forward+backtrace(DOWNWEIGHT = report high-confidence tier; nothing
deleted so overall recall is preserved and TPs it demoted still reach Critique/Stage 2).
"""
from __future__ import annotations

import random

N = 4000


def run(r: float, s: float, f: float, seed: int = 1) -> dict:
    """r = fraction of forward candidates that are REAL (forward precision). s = backtrace specificity (filters a
    constant FP). f = backtrace false-filter (wrongly filters a real flow). Returns metrics for the 3 modes."""
    rng = random.Random(seed)
    tp_keep = fp_keep = tp_filt = fp_filt = 0
    for _ in range(N):
        real = rng.random() < r
        if real:
            filtered = rng.random() < f          # backtrace WRONGLY says "constant"
            if filtered: tp_filt += 1
            else: tp_keep += 1
        else:
            filtered = rng.random() < s          # backtrace CORRECTLY says "constant"
            if filtered: fp_filt += 1
            else: fp_keep += 1
    tp_total = tp_keep + tp_filt
    def prec(tp, fp): return tp / (tp + fp) if (tp + fp) else 0.0
    return {
        "fwd_prec": prec(tp_total, fp_keep + fp_filt), "fwd_rec": 1.0,
        # DELETE: filtered candidates removed
        "del_prec": prec(tp_keep, fp_keep), "del_rec": tp_keep / tp_total if tp_total else 0.0,
        # DOWNWEIGHT: high-confidence tier = NOT filtered (same precision as delete's kept set);
        # overall recall preserved (filtered TPs demoted, not deleted -> still in output / reach Critique)
        "dw_toptier_prec": prec(tp_keep, fp_keep), "dw_overall_rec": 1.0,
        "fp_removed": fp_filt, "tp_lost_delete": tp_filt,
    }


print("r=forward precision | s=backtrace specificity(catch FP) | f=false-filter(kill TP)\n")
print(f"{'r':>4} {'s':>4} {'f':>5} | {'FWD prec/rec':>14} | {'DELETE prec/rec':>16} | {'DOWNWT top-prec/rec':>20} | note")
for r in (0.20, 0.33, 0.50):
    for s in (0.6, 0.8):
        for f in (0.05, 0.15, 0.30):
            m = run(r, s, f)
            note = ""
            if m["del_rec"] < 0.90: note += "DELETE recall<0.90 "
            if m["del_prec"] <= m["fwd_prec"] + 0.02: note += "DELETE no-prec-gain "
            print(f"{r:>4.2f} {s:>4.1f} {f:>5.2f} | "
                  f"{m['fwd_prec']:.2f}/{m['fwd_rec']:.2f}      | "
                  f"{m['del_prec']:.2f}/{m['del_rec']:.2f}        | "
                  f"{m['dw_toptier_prec']:.2f}/{m['dw_overall_rec']:.2f}            | {note}")

print("\n== break-even: at what false-filter rate f does DELETE stop being worth it? ==")
print("(DELETE recall = 1 - f regardless of r,s — every wrongly-filtered TP is destroyed)")
for f in (0.05, 0.10, 0.15, 0.20, 0.30):
    print(f"  f={f:.2f} -> DELETE recall = {1-f:.2f}  (DOWNWEIGHT recall = 1.00 always)")

print("\n== does backtrace help at ALL (precision gain in the kept/top tier)? depends on s>0 ==")
for r in (0.33,):
    for s in (0.0, 0.3, 0.6, 0.9):
        m = run(r, s, 0.10)
        print(f"  r={r} s={s:.1f} -> top-tier precision {m['fwd_prec']:.2f} -> {m['dw_toptier_prec']:.2f} "
              f"(FP removed {m['fp_removed']}/{int(N*(1-r))})")
