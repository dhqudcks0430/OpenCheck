"""Canonical answer-key scorer for per-candidate verdict reports (VulnPy source-path v3 manifest).

Replaces the ad-hoc ``score_headtohead.py`` / per-run scorers used for EXP-0010/0011 and the
witness pipeline. Its label rule is the manifest's **seed disposition**, never a string split of
counterexample ids (that split mapped ``counter.ssrf.fixed-destination.url`` to ``url`` and so
counted 8 SSRF fixed-destination counterexamples as true seeds).

Labels (per seed, keyed by (definition path relative to the package root, owner)):
  POS  SUPPORTS_FINDING
  NEG  SCOPED_NON_WITNESS | NONEXECUTING | OUT_OF_SCOPE
  NE   NOT_ESTABLISHED                      (excluded from binary metrics)
  UNL  candidate that matches no seed       (excluded)

Verdicts are normalised to CONFIRMED / REFUTED / UNCERTAIN; anything else (TIMEOUT, NO_JSON,
PARSE_FAIL, missing) is MISSING and is reported separately — it is never counted as a rejection.

Reported per arm: TP/FP/TN, FN split into refuted/uncertain/missing, classification recall over
covered POS seeds, discovery-inclusive recall over all manifest POS seeds, precision, Wilson 95%
intervals, and the number of distinct label clusters behind TP/FP (POS cluster = label id, NEG
cluster = counterexample root cause) so that 14 ReDoS seeds sharing one pattern are visible as one
cluster. Stdlib only.

Usage:
  python3 -m evaluation.scoring.answer_key.scorer --manifest M.json \
      --arm NAME=PATH [--arm NAME=PATH ...] [--out score.json]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

POS_DISPOSITIONS = frozenset({"SUPPORTS_FINDING"})
NEG_DISPOSITIONS = frozenset({"SCOPED_NON_WITNESS", "NONEXECUTING", "OUT_OF_SCOPE"})
NE_DISPOSITIONS = frozenset({"NOT_ESTABLISHED"})
VERDICTS = ("CONFIRMED", "REFUTED", "UNCERTAIN")
MISSING = "MISSING"
_RANK = {"CONFIRMED": 3, "REFUTED": 2, "UNCERTAIN": 1, MISSING: 0}


class ScoringError(ValueError):
    """Raised for a manifest or report this scorer cannot interpret."""


@dataclass(frozen=True)
class SeedLabel:
    seed_id: str
    path: str  # e.g. "trigger/ssrf.py" (definition path below the package directory)
    owner: str
    disposition: str
    label: str  # POS | NEG | NE
    cluster: str


def _label_for(disposition: str) -> str:
    if disposition in POS_DISPOSITIONS:
        return "POS"
    if disposition in NEG_DISPOSITIONS:
        return "NEG"
    if disposition in NE_DISPOSITIONS:
        return "NE"
    raise ScoringError(f"unknown seed disposition {disposition!r}")


def _package_relative(path: str) -> str:
    """'src/vulnpy/trigger/ssrf.py' -> 'trigger/ssrf.py' (drop src/<package>/ prefix)."""
    parts = path.replace("\\", "/").split("/")
    if len(parts) > 2 and parts[0] == "src":
        parts = parts[2:]
    return "/".join(parts)


def load_labels(manifest: dict) -> list[SeedLabel]:
    seeds = manifest.get("seeds")
    if not isinstance(seeds, list) or not seeds:
        raise ScoringError("manifest has no seeds")
    root_cause = {
        c["id"]: c.get("root_cause_code") or c["id"]
        for c in manifest.get("counterexamples", [])
    }
    labels = []
    for s in seeds:
        d = s["definition"]
        label = _label_for(s["disposition"])
        if label == "NEG":
            causes = sorted(
                {root_cause.get(cid, cid) for cid in s.get("counterexample_ids", [])}
            )
            cluster = "NEG:" + ("+".join(causes) if causes else s["disposition"])
        elif label == "POS":
            cluster = "POS:" + str(s.get("label_id") or s["id"].split(".", 1)[0])
        else:
            cluster = "NE:" + s["disposition"]
        labels.append(
            SeedLabel(
                s["id"],
                _package_relative(d["path"]),
                d["owner"],
                s["disposition"],
                label,
                cluster,
            )
        )
    return labels


def normalise_verdict(raw) -> str:
    v = str(raw).strip().upper() if raw is not None else ""
    return v if v in VERDICTS else MISSING


def extract_rows(report) -> list[dict]:
    """Accepts {'results': [...]} (pipeline) or a list of rows; verdict at row.verdict or row.result.verdict."""
    rows = report.get("results") if isinstance(report, dict) else report
    if not isinstance(rows, list):
        raise ScoringError(
            "report is neither a list nor an object with a 'results' list"
        )
    out = []
    for r in rows:
        if not isinstance(r, dict) or "method" not in r:
            raise ScoringError("every report row needs a 'method'")
        raw = r.get("verdict")
        if raw is None and isinstance(r.get("result"), dict):
            raw = r["result"].get("verdict")
        out.append(
            {
                "method": str(r["method"]),
                "loc": r.get("loc"),
                "raw_verdict": raw,
                "verdict": normalise_verdict(raw),
            }
        )
    return out


def match_row(row: dict, labels: list[SeedLabel]) -> SeedLabel | None:
    """Match by owner; disambiguate by the file part of 'loc' when several seeds share the owner."""
    same = [l for l in labels if l.owner == row["method"]]
    if len(same) <= 1:
        return same[0] if same else None
    loc_file = _package_relative(str(row.get("loc") or "").rsplit(":", 1)[0])
    narrowed = [
        l
        for l in same
        if loc_file and (l.path == loc_file or l.path.endswith("/" + loc_file))
    ]
    if len(narrowed) == 1:
        return narrowed[0]
    raise ScoringError(
        f"ambiguous seed owner {row['method']!r} (loc={row.get('loc')!r})"
    )


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


@dataclass
class ArmScore:
    name: str
    per_seed: dict = field(default_factory=dict)
    unlabeled: list = field(default_factory=list)
    duplicates: int = 0
    metrics: dict = field(default_factory=dict)


def score_arm(name: str, rows: list[dict], labels: list[SeedLabel]) -> ArmScore:
    arm = ArmScore(name)
    for row in rows:
        lab = match_row(row, labels)
        if lab is None:
            arm.unlabeled.append({"method": row["method"], "verdict": row["verdict"]})
            continue
        prev = arm.per_seed.get(lab.seed_id)
        if prev is not None:
            arm.duplicates += 1
            # one decision per seed: any CONFIRMED wins (an FP on a NEG must not be hidden)
            if _RANK[row["verdict"]] <= _RANK[prev["verdict"]]:
                continue
        arm.per_seed[lab.seed_id] = {
            "label": lab.label,
            "disposition": lab.disposition,
            "cluster": lab.cluster,
            "verdict": row["verdict"],
            "raw_verdict": row["raw_verdict"],
            "method": row["method"],
        }
    c = Counter((v["label"], v["verdict"]) for v in arm.per_seed.values())
    pos_total = sum(1 for l in labels if l.label == "POS")
    pos_cov = sum(n for (l, _), n in c.items() if l == "POS")
    neg_cov = sum(n for (l, _), n in c.items() if l == "NEG")
    tp, fp = c[("POS", "CONFIRMED")], c[("NEG", "CONFIRMED")]
    tn = c[("NEG", "REFUTED")] + c[("NEG", "UNCERTAIN")]
    seeds = arm.per_seed.values()
    tp_clusters = sorted(
        {
            v["cluster"]
            for v in seeds
            if v["label"] == "POS" and v["verdict"] == "CONFIRMED"
        }
    )
    fp_clusters = sorted(
        {
            v["cluster"]
            for v in seeds
            if v["label"] == "NEG" and v["verdict"] == "CONFIRMED"
        }
    )
    n_missing = sum(1 for v in seeds if v["verdict"] == MISSING) + sum(
        1 for u in arm.unlabeled if u["verdict"] == MISSING
    )
    arm.metrics = {
        "TP": tp,
        "FP": fp,
        "TN": tn,
        "FN_refuted": c[("POS", "REFUTED")],
        "FN_uncertain": c[("POS", "UNCERTAIN")],
        "FN_missing": c[("POS", MISSING)],
        "NEG_missing": c[("NEG", MISSING)],
        "pos_covered": pos_cov,
        "pos_total": pos_total,
        "neg_covered": neg_cov,
        "recall": round(tp / pos_cov, 3) if pos_cov else None,
        "recall_ci95": wilson(tp, pos_cov),
        "recall_all_pos": round(tp / pos_total, 3) if pos_total else None,
        "discovery_coverage": round(pos_cov / pos_total, 3) if pos_total else None,
        "precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "precision_ci95": wilson(tp, tp + fp),
        "missing_total": n_missing,
        "rows": len(rows),
        "duplicates": arm.duplicates,
        "unlabeled": len(arm.unlabeled),
        "NE_confirmed": c[("NE", "CONFIRMED")],
        "tp_clusters": len(tp_clusters),
        "fp_clusters": len(fp_clusters),
        "fp_cluster_ids": fp_clusters,
    }
    return arm


def render_table(arms: list[ArmScore]) -> str:
    head = (
        "| arm | TP | FP | TN | FN ref/unc/miss | recall [95% CI] | precision [95% CI] | missing | "
        "FP clusters |\n|---|---|---|---|---|---|---|---|---|"
    )
    lines = [head]
    for a in arms:
        m = a.metrics
        lines.append(
            f"| {a.name} | {m['TP']} | {m['FP']} | {m['TN']} | {m['FN_refuted']}/{m['FN_uncertain']}/"
            f"{m['FN_missing']} | {m['recall']} {m['recall_ci95']} | {m['precision']} {m['precision_ci95']} | "
            f"{m['missing_total']} | {m['fp_clusters']} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument(
        "--arm", action="append", required=True, help="NAME=PATH to a verdict report"
    )
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    labels = load_labels(json.loads(a.manifest.read_text(encoding="utf-8")))
    arms = []
    for spec in a.arm:
        name, _, path = spec.partition("=")
        if not path:
            raise ScoringError(f"--arm expects NAME=PATH, got {spec!r}")
        arms.append(
            score_arm(
                name,
                extract_rows(json.loads(Path(path).read_text(encoding="utf-8"))),
                labels,
            )
        )
    lab = Counter(l.label for l in labels)
    print(
        f"labels: POS={lab['POS']} NEG={lab['NEG']} NE={lab['NE']} "
        f"(NEG clusters={len({l.cluster for l in labels if l.label == 'NEG'})})"
    )
    print(render_table(arms))
    if a.out:
        a.out.write_text(
            json.dumps(
                {
                    "scorer": "evaluation/scoring/answer_key/scorer.py",
                    "manifest": str(a.manifest),
                    "label_counts": dict(lab),
                    "arms": {
                        x.name: {
                            "metrics": x.metrics,
                            "per_seed": x.per_seed,
                            "unlabeled": x.unlabeled,
                        }
                        for x in arms
                    },
                },
                indent=1,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
