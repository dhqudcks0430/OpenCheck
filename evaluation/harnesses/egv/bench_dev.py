"""BenchmarkPython dev sample + file-level scorer (spec §10). Dev data only.

  sample:  python3 -m evaluation.harnesses.egv.bench_dev sample --bench DIR --out files.txt \
               [--seed S] [--exclude previous_sample.txt ...]   (excluded files are removed before ranking)
  score:   python3 -m evaluation.harnesses.egv.bench_dev score --bench DIR --files files.txt \
               --arm NAME=results_<arm>.json ... [--out score.json]
  gate:    python3 -m evaluation.harnesses.egv.bench_dev gate --bench DIR --files scoring_files.txt \
               --arm D0=results.json --arm D0p=... --arm D1=... --arm D2=... [--claims NAME=claims.json ...] \
               [--out gate.json]
           discovery-supplement gate (spec amendment 2026-11-15): per arm TP/FP/FN/TN, precision, recall, F1, the same
           split into taint vs non-flow classes, discovery recall from claims.json, paired bootstrap (unit = test
           file) for D1-D0p, D2-D0p, D0p-D0, and the SUPPLEMENT_PASS / SUPPLEMENT_FAIL verdict.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from fractions import Fraction
from pathlib import Path

from .bootstrap import paired

SEED = "egv-dev-20261115"
PER_CATEGORY = 10
# acceptable reported CWEs per expected CWE (sibling/parent CWEs an analyst may legitimately choose)
ACCEPT = {
    "22": {"22", "23", "36", "73"}, "78": {"78", "77"}, "89": {"89"}, "79": {"79", "80"},
    "328": {"327", "328", "916"}, "330": {"330", "338"}, "614": {"614", "1004", "311"}, "501": {"501"},
    "90": {"90"}, "643": {"643"}, "601": {"601"}, "502": {"502"}, "94": {"94", "95"}, "611": {"611"},
}
_ROUTE = re.compile(r"/benchmark/([a-z]+)-\d+/")
NONFLOW = frozenset({"securecookie", "trustbound", "hash", "weakrand"})  # every other category is a taint class
GATE_BASE = "D0p"
GATE_MODES = ("D1", "D2")
GATE_ARMS = ("D0", "D0p", "D1", "D2")
GATE_MIN_RECALL_GAIN = Fraction(5, 100)
COMPARISONS = (("D0p", "D1"), ("D0p", "D2"), ("D0", "D0p"))  # (a, b) reports b - a


def expected(bench: Path) -> dict[str, dict]:
    rows = {}
    with (bench / next(p.name for p in bench.glob("expectedresults-*.csv"))).open() as fh:
        for r in csv.reader(fh):
            if not r or r[0].startswith("#"):
                continue
            rows[r[0].strip()] = {"category": r[1].strip(), "real": r[2].strip().lower() == "true", "cwe": r[3].strip()}
    return rows


def sample(bench: Path, seed: str = SEED, exclude: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Stratified by the route category visible in each test file; hash-ordered with a fixed seed.
    Files in ``exclude`` are removed before ranking, so a second sample is disjoint from the first."""
    by_cat: dict[str, list[str]] = {}
    for p in sorted((bench / "testcode").glob("BenchmarkTest*.py")):
        rel = f"testcode/{p.name}"
        if rel in exclude:
            continue
        m = _ROUTE.search(p.read_text(encoding="utf-8", errors="replace"))
        by_cat.setdefault(m.group(1) if m else "unknown", []).append(rel)
    out = []
    for cat in sorted(by_cat):
        ranked = sorted(by_cat[cat], key=lambda f: hashlib.sha256(f"{seed}:{f}".encode()).hexdigest())
        out += ranked[:PER_CATEGORY]
    return sorted(out)


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p, den = k / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def _cwes_by_file(claims: list[dict]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for c in claims:
        out.setdefault(c["file"], set()).add(c["cwe"].split("-")[-1])
    return out


def file_hits(exp: dict[str, dict], files: list[str], claims: list[dict]) -> dict[str, bool]:
    """Per scoring file: does ``claims`` contain a claim on that file with an acceptable CWE (``ACCEPT``)."""
    found = _cwes_by_file(claims)
    out = {}
    for f in files:
        e = exp[Path(f).stem]
        out[f] = bool(found.get(f, set()) & ACCEPT.get(e["cwe"], {e["cwe"]}))
    return out


def confirmed_claims(results: list[dict]) -> list[dict]:
    return [r["claim"] for r in results if r["verdict"] == "CONFIRMED"]


def score(bench: Path, files: list[str], results: list[dict]) -> dict:
    exp = expected(bench)
    hits = file_hits(exp, files, confirmed_claims(results))
    c = {"TP": 0, "FP": 0, "FN": 0, "TN": 0}
    per_cat: dict[str, dict] = {}
    for f in files:
        e = exp[Path(f).stem]
        hit = hits[f]
        cls = ("TP" if hit else "FN") if e["real"] else ("FP" if hit else "TN")
        c[cls] += 1
        per_cat.setdefault(e["category"], {"TP": 0, "FP": 0, "FN": 0, "TN": 0})[cls] += 1
    tp, fp, fn = c["TP"], c["FP"], c["FN"]
    return {**c, "precision": round(tp / (tp + fp), 3) if tp + fp else None, "precision_ci95": wilson(tp, tp + fp),
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "recall_ci95": wilson(tp, tp + fn),
            "per_category": per_cat}


def _frac(num: int, den: int) -> Fraction | None:
    return Fraction(num, den) if den else None


def _round(x: Fraction | None) -> float | None:
    return None if x is None else round(float(x), 3)


def confusion(exp: dict[str, dict], files: list[str], hits: dict[str, bool]) -> dict:
    """TP/FP/FN/TN with exact precision/recall/F1 (``Fraction``; None when the denominator is zero)."""
    c = {"TP": 0, "FP": 0, "FN": 0, "TN": 0}
    for f in files:
        c[("TP" if hits[f] else "FN") if exp[Path(f).stem]["real"] else ("FP" if hits[f] else "TN")] += 1
    tp, fp, fn = c["TP"], c["FP"], c["FN"]
    return {**c, "precision": _frac(tp, tp + fp), "recall": _frac(tp, tp + fn), "f1": _frac(2 * tp, 2 * tp + fp + fn)}


def _public(m: dict) -> dict:
    return {k: (_round(v) if isinstance(v, Fraction) or v is None else v) for k, v in m.items()}


def split_files(exp: dict[str, dict], files: list[str]) -> dict[str, list[str]]:
    nonflow = [f for f in files if exp[Path(f).stem]["category"] in NONFLOW]
    return {"all": list(files), "taint": [f for f in files if f not in set(nonflow)], "nonflow": nonflow}


def gate_verdict(overall: dict[str, dict]) -> dict:
    """Pre-registered gate: SUPPLEMENT_PASS iff ONE mode in {D1, D2} has BOTH recall - recall(D0p) >= 0.05 AND
    F1 >= F1(D0p) (exact fractions; an undefined recall or F1 does not pass). ``overall`` maps arm -> confusion()."""
    missing = [a for a in (GATE_BASE, *GATE_MODES) if a not in overall]
    if missing:
        raise ValueError(f"gate needs arms {missing}")
    base = overall[GATE_BASE]
    per_mode, passing = {}, []
    for mode in GATE_MODES:
        m = overall[mode]
        gain = None if m["recall"] is None or base["recall"] is None else m["recall"] - base["recall"]
        recall_ok = gain is not None and gain >= GATE_MIN_RECALL_GAIN
        f1_ok = m["f1"] is not None and base["f1"] is not None and m["f1"] >= base["f1"]
        per_mode[mode] = {"d_recall": _round(gain), "f1": _round(m["f1"]), "f1_base": _round(base["f1"]),
                          "recall_gain_ok": recall_ok, "f1_ok": f1_ok, "pass": recall_ok and f1_ok}
        if recall_ok and f1_ok:
            passing.append(mode)
    out = {"verdict": "SUPPLEMENT_PASS" if passing else "SUPPLEMENT_FAIL", "passing_modes": passing,
           "per_mode": per_mode}
    if "D0" in overall and overall["D0"]["recall"] is not None and base["recall"] is not None:
        out["batching_effect_d_recall"] = _round(base["recall"] - overall["D0"]["recall"])
    return out


def gate_report(bench: Path, files: list[str], arms: dict[str, list[dict]],
                claims: dict[str, list[dict]] | None = None) -> dict:
    """``arms``: name -> results_<arm>.json rows; ``claims``: name -> claims.json ``claims`` (discovery recall)."""
    exp = expected(bench)
    groups = split_files(exp, files)
    hits = {name: file_hits(exp, files, confirmed_claims(rows)) for name, rows in arms.items()}
    report: dict = {"files": len(files), "nonflow_classes": sorted(NONFLOW), "arms": {}, "comparisons": {}}
    overall = {}
    for name in arms:
        overall[name] = confusion(exp, files, hits[name])
        entry = {g: _public(confusion(exp, fs, hits[name])) for g, fs in groups.items()}
        if claims and name in claims:
            found = file_hits(exp, files, claims[name])
            entry["discovery_recall"] = {}
            for g, fs in groups.items():
                real = [f for f in fs if exp[Path(f).stem]["real"]]
                n = sum(1 for f in real if found[f])
                entry["discovery_recall"][g] = {"hits": n, "real": len(real), "recall": _round(_frac(n, len(real)))}
        report["arms"][name] = entry
    for a, b in COMPARISONS:
        if a in hits and b in hits:
            units = [(exp[Path(f).stem]["real"], hits[a][f], hits[b][f]) for f in files]
            report["comparisons"][f"{b}-{a}"] = paired(units)
    report["gate"] = gate_verdict(overall)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("sample")
    s1.add_argument("--bench", type=Path, required=True)
    s1.add_argument("--out", type=Path, required=True)
    s1.add_argument("--seed", default=SEED)
    s1.add_argument("--exclude", type=Path, action="append", default=[], help="file listing paths to exclude")
    s2 = sub.add_parser("score")
    s2.add_argument("--bench", type=Path, required=True)
    s2.add_argument("--files", type=Path, required=True)
    s2.add_argument("--arm", action="append", required=True)
    s2.add_argument("--out", type=Path)
    s3 = sub.add_parser("gate")
    s3.add_argument("--bench", type=Path, required=True)
    s3.add_argument("--files", type=Path, required=True, help="SCORING file list (test files only, no helpers)")
    s3.add_argument("--arm", action="append", required=True, help="NAME=results_armB.json; D0, D0p, D1, D2")
    s3.add_argument("--claims", action="append", default=[], help="NAME=claims.json (discovery recall)")
    s3.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "sample":
        exclude = {ln.strip() for path in a.exclude for ln in path.read_text().splitlines() if ln.strip()}
        files = sample(a.bench, a.seed, exclude)
        a.out.write_text("\n".join(files) + "\n")
        print(f"{len(files)} files")
        return 0
    files = [ln.strip() for ln in a.files.read_text().splitlines() if ln.strip()]
    if a.cmd == "gate":
        arms = {n: json.loads(Path(p).read_text()) for n, _, p in (s.partition("=") for s in a.arm)}
        missing = [n for n in GATE_ARMS if n not in arms]
        if missing:
            ap.error(f"gate needs --arm for {missing}")
        claims = {n: json.loads(Path(p).read_text())["claims"] for n, _, p in (s.partition("=") for s in a.claims)}
        rep = gate_report(a.bench, files, arms, claims)
        for name, entry in rep["arms"].items():
            for g in ("all", "taint", "nonflow"):
                m = entry[g]
                print(f"{name:5} {g:8} TP {m['TP']:3} FP {m['FP']:3} FN {m['FN']:3} TN {m['TN']:3}  "
                      f"precision {m['precision']}  recall {m['recall']}  F1 {m['f1']}")
            if "discovery_recall" in entry:
                print(f"{name:5} discovery recall " + "  ".join(
                    f"{g} {d['hits']}/{d['real']}={d['recall']}" for g, d in entry["discovery_recall"].items()))
        for key, b in rep["comparisons"].items():
            print(f"{key:8} d_recall {b['d_recall']} {b['d_recall_ci95']}  d_precision {b['d_precision']} "
                  f"{b['d_precision_ci95']}")
        print(json.dumps(rep["gate"]))
        if a.out:
            a.out.write_text(json.dumps(rep, indent=1))
        return 0
    out = {}
    for spec in a.arm:
        name, _, path = spec.partition("=")
        out[name] = score(a.bench, files, json.loads(Path(path).read_text()))
        m = out[name]
        print(f"{name:14} TP {m['TP']:3} FP {m['FP']:3} FN {m['FN']:3} TN {m['TN']:3}  precision {m['precision']} "
              f"{m['precision_ci95']}  recall {m['recall']} {m['recall_ci95']}")
    if a.out:
        a.out.write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
