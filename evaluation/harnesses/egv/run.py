"""EGV runner (spec §6): target -> CPG -> shared discovery -> witness/checks -> arms -> raw + exports.

  python3 -m evaluation.harnesses.egv.run --repo DIR --out DIR [--include PREFIX ...]
         [--files-from FILE] [--claims claims.json] [--arms armB,nograph_k3,egv] [--k 3] [--workers 6]
         [--discovery-mode batch|small|graph_scope|union] [--union-from claims_a.json,claims_b.json]

``--discovery-mode`` (default ``small`` = D0p since EXP-0015; ``batch`` = D0, the original discovery of EXP-0013/0014): ``small`` = D0p (same prompt, batches of at most
3 files / 12_000 bytes); ``graph_scope`` = D1 (Joern scope functions, 3 per call); ``union`` = D2 = D0 claims plus new
D1 claims (claim ids ``d*`` from D0, ``g*`` from D1; ``discovery_origin.json`` maps each kept id to every id sharing
its key). graph_scope/union require Joern and refuse otherwise (no silent fallback).

``--union-from A,B`` builds D2 from two STORED claim files (the measured D0 and D1 ``claims.json``) with ZERO
discovery calls: ``union_claims(A, B)``, ids kept as stored, the two input SHA-256s recorded in ``summary.json``
(``discovery.union_from``), then verification as usual. The D2 experiment uses this, not ``--discovery-mode union``
(which re-runs both discoveries and so would not be the union of the measured claim sets).

``--claims`` reuses a previous run's shared discovery (so arms/rounds can share candidates).
Raw outputs stay under --out (never staged).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from dataclasses import asdict
from pathlib import Path

from .checkers import run_checks
from .contracts import Check, Claim, Sink, Source, Vote, Witness
from .decide import decide, majority
from .discover import (
    SMALL_MAX_BYTES,
    SMALL_MAX_FILES,
    discover,
    discover_units,
    list_sources,
    union_claims,
)
from .export import scorer_rows, semgrep_json
from .llm import EFFORT, MODEL, LlmFn, codex_llm
from .scope import run_scope, to_units
from .verify import armb_prompt, egv_prompt, nograph_prompt, run_votes
from .witness import run_witness

ALL_ARMS = ("armB", "nograph_k3", "egv")
DISCOVERY_MODES = ("batch", "small", "graph_scope", "union")
GRAPH_MODES = ("graph_scope", "union")


def claim_from_json(d: dict) -> Claim:
    return Claim(d["claim_id"], d["file"], d["line"], d["function"], d["cwe"], d["vuln_class"], Source(**d["source"]),
                 Sink(**d["sink"]), d.get("rationale", ""))


def stage_input(repo: Path, files: list[str], dest: Path) -> None:
    """Copy exactly the planned files (no symlinks, no siblings) into the Joern input dir."""
    if dest.exists():
        shutil.rmtree(dest)
    for f in files:
        src = repo / f
        if src.is_symlink() or not src.is_file():
            continue
        target = dest / f
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)


def build_cpg(executor, input_dir: Path, out_cpg: Path) -> dict:
    t0 = time.time()
    res = executor.parse("pysrc2cpg", input_dir, out_cpg, 1800, max_memory_mb=6144)
    if res.returncode != 0 or not out_cpg.exists():
        raise RuntimeError(f"JOERN_PARSE_FAILED rc={res.returncode} {res.stderr_tail[-400:]}")
    return {"seconds": round(time.time() - t0, 1), "cpg_bytes": out_cpg.stat().st_size}


def _sum_tokens(raws: list[dict]) -> int | None:
    vals = [r.get("tokens") for r in raws]
    return None if not vals or any(v is None for v in vals) else sum(vals)


def _mode_stats(d: dict) -> dict:
    out = {"dropped": d["dropped"], "failed_batches": d["failed_batches"], "n_batches": len(d["batches"]),
           "calls": d["calls"], "tokens": d["tokens"], "n_claims": len(d["claims"])}
    if "oversized_single_file_batches" in d:
        out["oversized_single_file_batches"] = d["oversized_single_file_batches"]
    return out


def load_claims(path: Path) -> list[Claim]:
    return [claim_from_json(d) for d in json.loads(path.read_text())["claims"]]


def _union_stats(first: list[Claim], second: list[Claim], kept: list[Claim]) -> dict:
    return {"n_claims": len(kept), "n_batch": len(first), "n_graph_scope_new": len(kept) - len(first),
            "n_graph_scope_duplicate": len(second) - (len(kept) - len(first))}


def _dump(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False))


def _discover_mode(repo: Path, out: Path, files: list[str], llm: LlmFn, executor, mode: str, meta: dict,
                   ensure_cpg) -> list[Claim]:
    if mode == "batch":
        d = discover(repo, llm, files)
        meta["discovery"] = {"mode": mode, "dropped": d["dropped"], "failed_batches": d["failed_batches"],
                             "n_batches": len(d["batches"]), "modes": {"batch": _mode_stats(d)}}
        meta["tokens"]["discovery"] = d["tokens"]
        _dump(out / "discovery_raw.json", d["batches"])
        return d["claims"]
    if mode == "small":
        d = discover(repo, llm, files, max_bytes=SMALL_MAX_BYTES, max_files=SMALL_MAX_FILES)
        meta["discovery"] = {"mode": mode, "modes": {"small": _mode_stats(d)}}
        meta["tokens"]["discovery"] = d["tokens"]
        _dump(out / "discovery_raw.json", d["batches"])
        return d["claims"]
    if mode not in GRAPH_MODES:
        raise ValueError(f"unknown discovery mode {mode!r}")
    ensure_cpg()
    t0 = time.time()
    stats: dict = {}
    functions = run_scope(executor, out / "cpg.bin", files, out, stats=stats, repo=repo)
    shutil.rmtree(out / "workspace", ignore_errors=True)
    unit_stats: dict = {}
    units = to_units(functions, repo, unit_stats)
    meta["timings"]["scope_s"] = round(time.time() - t0, 1)
    _dump(out / "scope.json", functions)
    g = discover_units(repo, llm, units)
    g_stats = {**_mode_stats(g), "n_scope_functions": len(functions),
               "n_timed_out_methods": sum(1 for f in functions if f["timed_out"]),
               "n_errored_methods": sum(1 for f in functions if f.get("errored")),
               "n_methods": stats.get("n_methods"), "n_scope_files": stats.get("n_files"), "n_units": len(units),
               **unit_stats}
    meta["discovery"] = {"mode": mode, "modes": {"graph_scope": g_stats}}
    if mode == "graph_scope":
        meta["tokens"]["discovery"] = g["tokens"]
        _dump(out / "discovery_raw.json", g["batches"])
        return g["claims"]
    d = discover(repo, llm, files)
    meta["discovery"]["modes"]["batch"] = _mode_stats(d)
    claims, origin = union_claims(d["claims"], g["claims"])
    meta["discovery"]["union"] = _union_stats(d["claims"], g["claims"], claims)
    meta["tokens"]["discovery"] = None if d["tokens"] is None or g["tokens"] is None else d["tokens"] + g["tokens"]
    _dump(out / "discovery_raw_batch.json", d["batches"])
    _dump(out / "discovery_raw_graph_scope.json", g["batches"])
    _dump(out / "claims_batch.json", {"claims": [c.to_json() for c in d["claims"]]})
    _dump(out / "claims_graph_scope.json", {"claims": [c.to_json() for c in g["claims"]]})
    _dump(out / "discovery_origin.json", origin)
    return claims


def run(repo: Path, out: Path, files: list[str], *, llm: LlmFn, executor, arms: tuple[str, ...], k: int,
        workers: int, claims_path: Path | None, discovery_mode: str = "small",
        union_from: tuple[Path, Path] | None = None) -> dict:
    repo, out = repo.resolve(), out.resolve()  # JoernExecutor runs with cwd = the CPG directory
    if discovery_mode not in DISCOVERY_MODES:
        raise ValueError(f"unknown discovery mode {discovery_mode!r}")
    if union_from is not None and (claims_path is not None or len(union_from) != 2):
        raise ValueError("union_from takes exactly two stored claim files and excludes claims_path")
    discovers = claims_path is None and union_from is None
    if executor is None and ("egv" in arms or (discovers and discovery_mode in GRAPH_MODES)):
        raise RuntimeError("JOERN_UNAVAILABLE: refusing to run (no silent no-graph fallback)")
    out.mkdir(parents=True, exist_ok=True)
    meta: dict = {"model": f"{MODEL}@{EFFORT}", "arms": list(arms), "k": k, "files": len(files), "timings": {}, "tokens": {}}

    def ensure_cpg() -> None:
        if "cpg" not in meta:
            stage_input(repo, files, out / "joern_input")
            meta["cpg"] = build_cpg(executor, out / "joern_input", out / "cpg.bin")

    t0 = time.time()
    if claims_path:
        claims = load_claims(claims_path)
        meta["discovery"] = {"reused": str(claims_path)}
    elif union_from is not None:  # D2 from the measured D0/D1 claim files: no discovery call
        first, second = (load_claims(p) for p in union_from)
        claims, origin = union_claims(first, second)
        meta["discovery"] = {"mode": "union", "union_from": [
            {"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in union_from],
            "union": _union_stats(first, second, claims)}
        meta["tokens"]["discovery"] = 0
        _dump(out / "discovery_origin.json", origin)
    else:
        claims = _discover_mode(repo, out, files, llm, executor, discovery_mode, meta, ensure_cpg)
    (out / "claims.json").write_text(json.dumps({"claims": [c.to_json() for c in claims]}, indent=1, ensure_ascii=False))
    meta["timings"]["discovery_s"] = round(time.time() - t0, 1)
    meta["n_claims"] = len(claims)

    witnesses: dict[str, Witness] = {}
    checks: dict[str, list[Check]] = {}
    if "egv" in arms:
        t0 = time.time()
        ensure_cpg()
        witnesses = run_witness(executor, out / "cpg.bin", claims, out)
        shutil.rmtree(out / "workspace", ignore_errors=True)
        meta["timings"]["witness_s"] = round(time.time() - t0, 1)
        t0 = time.time()
        checks = {c.claim_id: run_checks(c, witnesses[c.claim_id], repo) for c in claims}
        meta["timings"]["checks_s"] = round(time.time() - t0, 1)
        (out / "witness.json").write_text(json.dumps({cid: asdict(w) for cid, w in witnesses.items()}, indent=1))
        (out / "checks.json").write_text(json.dumps({cid: [asdict(x) for x in xs] for cid, xs in checks.items()}, indent=1))

    jobs: dict[str, list[tuple[str, str]]] = {a: [] for a in arms}
    for c in claims:
        if "armB" in arms:
            jobs["armB"].append((c.claim_id, armb_prompt(repo, c)))
        if "nograph_k3" in arms:
            p = nograph_prompt(repo, c)
            jobs["nograph_k3"] += [(c.claim_id, p)] * k
        if "egv" in arms:
            p = egv_prompt(repo, c, witnesses[c.claim_id], checks[c.claim_id])
            jobs["egv"] += [(c.claim_id, p)] * k
    results: dict[str, list[dict]] = {}
    for arm in arms:
        t0 = time.time()
        votes = run_votes(llm, jobs[arm], workers=workers)
        meta["timings"][f"verify_{arm}_s"] = round(time.time() - t0, 1)
        raws = [raw for cid in votes for _, raw in votes[cid]]
        meta["tokens"][f"verify_{arm}"] = _sum_tokens(raws)
        with (out / f"votes_{arm}.jsonl").open("w") as fh:
            for cid, vs in votes.items():
                for v, raw in vs:
                    fh.write(json.dumps({"claim_id": cid, "vote": asdict(v), **raw}, ensure_ascii=False) + "\n")
        variants = {arm: False} if arm != "egv" else {"egv": True, "egv_nochecks": False}
        for name, use_checks in variants.items():
            rows = []
            for c in claims:
                vs: list[Vote] = [v for v, _ in votes.get(c.claim_id, [])]
                w = witnesses.get(c.claim_id, Witness("NO_FLOW"))
                if arm == "egv":
                    verdict, grade, by = decide(checks.get(c.claim_id, []) if use_checks else [], vs, w)
                else:
                    verdict, grade, by = majority(vs), "LLM_ONLY", f"llm:k={len(vs)}"
                rows.append({"claim": c.to_json(), "witness": asdict(w) if arm == "egv" else None,
                             "checks": [asdict(x) for x in checks.get(c.claim_id, [])] if use_checks else [],
                             "votes": [asdict(v) for v in vs], "verdict": verdict, "evidence_grade": grade,
                             "decided_by": by})
            results[name] = rows
            (out / f"results_{name}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
            (out / f"scorer_rows_{name}.json").write_text(json.dumps(scorer_rows(rows), indent=1))
            (out / f"semgrep_{name}.json").write_text(json.dumps(semgrep_json(rows, tool=name), indent=1))
    meta["verdicts"] = {n: _count(rows, "verdict") for n, rows in results.items()}
    meta["grades"] = {n: _count([r for r in rows if r["verdict"] == "CONFIRMED"], "evidence_grade") for n, rows in results.items()}
    if witnesses:
        meta["witness_status"] = _count([{"s": w.status} for w in witnesses.values()], "s")
    (out / "summary.json").write_text(json.dumps(meta, indent=1))
    return meta


def _count(rows: list[dict], key: str) -> dict:
    out: dict = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + 1
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--include", action="append", default=[], help="repo-relative path prefix to include")
    ap.add_argument("--files-from", type=Path, help="file listing repo-relative paths (one per line)")
    ap.add_argument("--claims", type=Path, help="reuse shared discovery claims.json")
    ap.add_argument("--arms", default=",".join(ALL_ARMS))
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--require-cleanroom", action="store_true", help="held-out: refuse LLM calls outside bwrap")
    ap.add_argument("--discovery-mode", choices=DISCOVERY_MODES, default="small",
                    help="small (D0p, default since EXP-0015) | batch (D0, reproduces EXP-0013/0014) | "
                         "graph_scope (D1, Joern) | union (D0 + D1, Joern)")
    ap.add_argument("--union-from", help="D2 from two stored claim files A,B (no discovery calls)")
    a = ap.parse_args(argv)
    union_from = None
    if a.union_from is not None:
        union_from = tuple(Path(x) for x in a.union_from.split(",") if x)
        if len(union_from) != 2 or a.claims is not None:
            ap.error("--union-from takes exactly two claim files A,B and excludes --claims")
    from opencheck.graph.cpg.runner import JoernExecutor

    files = list_sources(a.repo)
    if a.files_from:
        wanted = {ln.strip() for ln in a.files_from.read_text().splitlines() if ln.strip()}
        files = [f for f in files if f in wanted]
    if a.include:
        files = [f for f in files if any(f.startswith(p) for p in a.include)]
    executor = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    arms = tuple(x for x in a.arms.split(",") if x)
    needs_joern = "egv" in arms or (a.claims is None and union_from is None and a.discovery_mode in GRAPH_MODES)
    if needs_joern and executor.joern_version is None:
        print("JOERN_UNAVAILABLE: refusing to run (no silent no-graph fallback)", file=sys.stderr)
        return 2
    from functools import partial

    from .llm import cleanroom_prefix
    if a.require_cleanroom and cleanroom_prefix() is None:
        print("CLEANROOM_UNAVAILABLE: refusing to run", file=sys.stderr)
        return 2
    llm = partial(codex_llm, require_cleanroom=a.require_cleanroom)
    meta = run(a.repo, a.out, files, llm=llm, executor=executor, arms=arms, k=a.k, workers=a.workers,
               claims_path=a.claims, discovery_mode=a.discovery_mode, union_from=union_from)
    print(json.dumps({k: meta[k] for k in ("n_claims", "verdicts", "grades", "timings", "tokens") if k in meta}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
