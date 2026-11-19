"""EXP-0021: does unchanged D0p discovery flag the labelled CVE function when it reads the file (and less so after the fix)?

Per pair and version (``v`` = parent of the fix, ``f`` = fix commit): a scratch repo holding only the labelled file at its
path; ``discover.discover`` (D0p: <= 3 files / <= 12,000 B, unchanged prompt) is called ``VOTES`` times through the strict
clean room. A vote "hits" when any claim's line lies inside the labelled function's span in that version. A version is
detected when hits >= MAJORITY. No target code is executed. Usage:

    PYTHONPATH=src python3 -m evaluation.harnesses.crossfile.detect_given_read <run_dir>   # reads pairs_dev_all.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from evaluation.harnesses.egv import discover as disc
from evaluation.harnesses.egv.strict_room import strict_llm

VOTES = 3
MAJORITY = 2
MASKS = (str(Path.home() / "exp0017-corpus"),)


def locate_span(text: str, code: str) -> tuple[int, int] | None:
    """1-based (start, end) of ``code`` inside ``text`` by exact stripped-line match of its first lines; None if absent."""
    lines, body = text.splitlines(), code.splitlines()
    if not body:
        return None
    probe = [b.strip() for b in body[: min(5, len(body))]]
    for i in range(len(lines) - len(probe) + 1):
        if [lines[i + k].strip() for k in range(len(probe))] == probe:
            return i + 1, i + len(body)
    return None


def hits(claims, label_file: str, span: tuple[int, int]) -> bool:
    return any(c.file == label_file and span[0] <= c.line <= span[1] for c in claims)


def gate(records: list[dict]) -> dict:
    n = len(records)
    v = sum(r.get("v_detected") is True for r in records)
    f = sum(r.get("f_detected") is True for r in records)
    if v >= 10 and v - f >= 5:
        verdict = "DETECTABLE"
    elif v <= 4:
        verdict = "NOT_DETECTABLE"
    else:
        verdict = "INCONCLUSIVE"
    return {"n": n, "v_detected": v, "f_flagged": f, "verdict": verdict,
            "registry_verdict": {"DETECTABLE": "PASS", "NOT_DETECTABLE": "FAIL"}.get(verdict, "INCONCLUSIVE")}


def _version_text(pair: dict, version: str) -> str:
    src = Path(pair.get("source_snapshot") or pair["snapshot"])
    rev = pair["fix_commit"] if version == "f" else "HEAD"
    return subprocess.run(["git", "-C", str(src), "show", f"{rev}:{pair['file']}"], capture_output=True, check=True).stdout.decode(
        "utf-8", errors="replace")


def run_version(pair: dict, version: str, code: str, work: Path, llm_factory) -> dict:
    text = _version_text(pair, version)
    span = locate_span(text, code)
    rec = {"span": span}
    if span is None:
        rec["error"] = "SPAN_NOT_LOCATED"
        return rec
    repo = work / f"repo-{version}"
    (repo / pair["file"]).parent.mkdir(parents=True, exist_ok=True)
    (repo / pair["file"]).write_text(text, encoding="utf-8")
    votes, tokens, failed = [], 0, 0
    for k in range(VOTES):
        out = disc.discover(repo, llm_factory(work / f"calls-{version}-{k}"), files=[pair["file"]],
                            max_bytes=disc.SMALL_MAX_BYTES, max_files=disc.SMALL_MAX_FILES, id_prefix=f"{version}{k}-")
        votes.append(hits(out["claims"], pair["file"], span))
        failed += len(out["failed_batches"])
        tokens = None if tokens is None or out["tokens"] is None else tokens + out["tokens"]
        rec.setdefault("claims_per_vote", []).append(len(out["claims"]))
    rec.update({"votes": votes, "detected": sum(votes) >= MAJORITY, "tokens": tokens, "failed_batches": failed})
    return rec


def strict_factory(base: Path):
    counter = {"n": 0}

    def make(_tag: Path):
        def llm(prompt: str):
            counter["n"] += 1
            return strict_llm(prompt, base / f"call-{counter['n']:05d}", MASKS)
        return llm
    return make


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path)
    a = ap.parse_args(argv)
    pairs = json.loads((a.run_dir / "pairs_dev_all.json").read_text())
    drea = {}
    dev_ids = {p["id"] for p in pairs}
    with open("/var/tmp/oc-heldout/drea/data/repopairbench_100.jsonl", encoding="utf-8") as fh:
        for line in fh:
            o = json.loads(line)
            if o["id"] in dev_ids:  # dev ids only; held-out lines are matched by id and never stored
                drea[o["id"]] = o["vuln_data"]
    factory = strict_factory(a.run_dir / "calls")
    records = []
    for pair in pairs:
        work = Path("/var/tmp/oc-rpb-e21") / pair["id"]
        rec = {"id": pair["id"], "project": pair["project"], "cwe": pair["cwe"], "file": pair["file"]}
        for version, code in (("v", drea[pair["id"]]["code_before"]), ("f", drea[pair["id"]]["code_after"])):
            try:
                r = run_version(pair, version, code, work, factory)
            except subprocess.CalledProcessError:
                r = {"error": "VERSION_FILE_UNAVAILABLE"}
            rec[version] = r
            rec[f"{version}_detected"] = r.get("detected")
        records.append(rec)
        print(json.dumps({"id": rec["id"], "project": rec["project"], "v": rec["v"].get("votes"), "f": rec["f"].get("votes"),
                          "v_err": rec["v"].get("error"), "f_err": rec["f"].get("error")}), flush=True)
    summary = {"pairs": records, "gate": gate(records)}
    (a.run_dir / "detect_given_read.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary["gate"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
