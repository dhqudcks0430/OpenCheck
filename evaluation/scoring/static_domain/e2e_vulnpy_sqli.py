"""Billable dev E2E (preregistered): the static-domain pipeline with the REAL clean-room LLM on one VulnPy file.

PREREGISTRATION (frozen before the run; dev-set only, no re-tuning of rules/prompts/thresholds):
  Hypothesis: the v1 pipeline (no-refine), driven by gpt-5.6-luna through the strict_room clean room, detects the
    three SQL-injection sinks in VulnPy's trigger/sqli.py (do_sqlite3_execute / executemany / executescript, each a
    user_input -> str.format -> cursor.execute* flow, CWE-89), grounds their citations against the snapshot, and the
    Critique leaves them standing.
  Target (bounded to cap spend): src/vulnpy/trigger/sqli.py ONLY, copied to a fresh temp repo as sqli.py. VulnPy is
    the DEV set; this measures general rules on a dev target — no rule is tuned to VulnPy.
  Threat model: injection-sql (the one SQL threat model). Playbook/harness: the committed general injection ones.
  Metric: score_ablation (amendment cl. 9) of the terminal records vs. the label set below — pre (Analysis-alone)
    and post (after Critique) precision/recall, plus the raw records (what grounded / disposition).
  Labels (ground truth about the code, not tuned): three CWE-89 sinks; the hardcoded _db_reset executescript
    (line 8) is NOT a vuln (no user input) and carries no label.
  Caveats recorded honestly: (a) strict entry-identity matching — if the agent spells the entry differently from
    the label, the strict scorer counts a localization miss (FN) even on a correct detection; the raw records are
    reported alongside so detection is visible regardless. (b) no-refine v1 — a grounding miss ends `inconclusive`.
  Stop condition: one run, both arms scored, tokens recorded. No re-run on a disappointing number (no tuning).

Run:  python3 evaluation/scoring/static_domain/e2e_vulnpy_sqli.py   (from the repo root; makes real billable calls)
"""
from __future__ import annotations

# CLI (design 09 §4.5.2): --max-rounds N is required (the preregistered value; 0 = the no-refine run the docstring above
# preregisters). N > 0 needs --prereg-unit EXP-NNNN, and --prereg-unit needs --run-id (the ID the PLANNED unit fixed).
# The docstring above is the no-refine run's preregistration record and is reported verbatim; it is never edited.
import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from evaluation.harnesses.egv.strict_room import strict_llm
from evaluation.scoring.static_domain.pipeline import (
    CallPhase,
    PhasedLlm,
    band_reachability,
    breach_json,
    breach_of,
    phase_tokens,
    records_to_ablation,
    rounds_summary,
    run_pipeline,
    tokens_status,
)
from evaluation.scoring.static_domain.scoring import LabelV1, score_ablation
from opencheck.agents.prompt_common import LlmReplyLike
from opencheck.threat_models.knowledge import load_harness
from opencheck.threat_models.loader_v2 import load_threat_models

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_DIR = REPO_ROOT / "src/opencheck"
VULNPY_SQLI = Path("~/vulnpy/src/vulnpy/trigger/sqli.py").expanduser()
TM_PATH = REPO_ROOT / "src/opencheck/threat_models/data/threat-models/injection-sql.json"
MODEL, EFFORT = "gpt-5.6-luna", "medium"
NO_REFINE_PREFIX = "sda-pipeline-v1-sqli-e2e"  # the EXP-0022 / EXP-0023 spelling
_RUN_ID_REST = re.compile(r"[0-9A-Za-z][0-9A-Za-z-]*")
_PREREG_UNIT = re.compile(r"EXP-\d{4}")

# Ground-truth labels for sqli.py (file path as it appears in the temp repo). Entry = the public function that
# receives untrusted input; focus_span covers the cursor.execute* sink line (±1 for localization slack).
LABELS = [
    LabelV1(label_id="sqli-execute", domain="injection", file="sqli.py",
            entry="sqli.py::do_sqlite3_execute", focus_span=(36, 38), cwe="CWE-89"),
    LabelV1(label_id="sqli-executemany", domain="injection", file="sqli.py",
            entry="sqli.py::do_sqlite3_executemany", focus_span=(47, 49), cwe="CWE-89"),
    LabelV1(label_id="sqli-executescript", domain="injection", file="sqli.py",
            entry="sqli.py::do_sqlite3_executescript", focus_span=(58, 60), cwe="CWE-89"),
]


class _AccountingLlm:
    """Wraps ``strict_llm``: a fresh call_dir per call, accounting by the pipeline adapter's explicit phase tag, and the
    clean-room boundary detection (design 08 §4.6) — the call is recorded first, then a ``SURFACE:*`` /
    ``TOOL_USE_DETECTED`` reply raises ``CleanRoomBreach``. Records every call for the sealed report."""

    def __init__(self, base_dir: Path, masks: tuple[str, ...]) -> None:
        self.base_dir = base_dir
        self.masks = masks
        self.calls: list[dict] = []
        self._n = 0

    def phased(self) -> PhasedLlm:
        return PhasedLlm(call=self._call)

    def _call(self, prompt: str, phase: CallPhase) -> LlmReplyLike:
        self._n += 1
        call_dir = self.base_dir / f"call-{self._n:04d}"
        t0 = time.monotonic()
        reply = strict_llm(prompt, call_dir, self.masks)
        self.calls.append({
            "n": self._n, "kind": phase, "ok": reply.ok, "tokens": reply.tokens,
            "error": reply.error, "prompt_chars": len(prompt), "seconds": round(time.monotonic() - t0, 1),
        })
        signal = breach_of(reply, phase=phase, call_index=self._n)
        if signal is not None:
            raise signal
        return reply


def _variant(max_rounds: int) -> tuple[str, str]:
    """(pipeline_version, run-ID prefix) for the preregistered ``max_rounds`` value."""
    if max_rounds == 0:
        return "v1-no-refine", NO_REFINE_PREFIX
    return f"v1-refine-r{max_rounds}", f"sda-pipeline-v1-refine-r{max_rounds}-sqli-e2e"


def _parse_args(argv: Sequence[str] | None) -> tuple[argparse.Namespace, str, Path]:
    """Validate the inputs before any call (an invalid input is an argparse error with zero LLM calls)."""
    ap = argparse.ArgumentParser(description="Billable dev E2E: the static-domain pipeline on one VulnPy file.")
    ap.add_argument("--max-rounds", type=int, required=True, help="preregistered REFINE rounds per candidate (>= 0)")
    ap.add_argument("--budget", type=int, default=50, help="Analysis-call budget (initial + REFINE)")
    ap.add_argument("--prereg-unit", default=None, help="the PLANNED experiment unit (EXP-NNNN); required if N > 0")
    ap.add_argument("--run-id", default=None, help="the run ID the PLANNED unit fixed; required with --prereg-unit")
    args = ap.parse_args(argv)
    if args.max_rounds < 0:
        ap.error("--max-rounds must be >= 0")
    if args.budget < 0:
        ap.error("--budget must be >= 0")
    if args.max_rounds > 0 and args.prereg_unit is None:
        ap.error("--max-rounds > 0 requires --prereg-unit (a PLANNED experiment unit)")
    if args.prereg_unit is not None and not _PREREG_UNIT.fullmatch(args.prereg_unit):
        ap.error("--prereg-unit must look like EXP-NNNN")
    if args.prereg_unit is not None and args.run_id is None:
        ap.error("--prereg-unit requires --run-id (the run ID fixed by the PLANNED unit)")
    _, prefix = _variant(args.max_rounds)
    if args.run_id is not None:
        if not (args.run_id.startswith(f"{prefix}-") and _RUN_ID_REST.fullmatch(args.run_id[len(prefix) + 1:])):
            ap.error(f"--run-id must be {prefix}-<[0-9A-Za-z][0-9A-Za-z-]*>")
        run_id = args.run_id
    else:
        run_id = f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}"
    out_dir = REPO_ROOT / "results" / "vulnpy" / run_id
    if out_dir.exists():
        ap.error(f"output directory already exists (never overwritten): {out_dir}")
    return args, run_id, out_dir


def main(argv: Sequence[str] | None = None) -> dict:
    args, run_id, out_dir = _parse_args(argv)
    version, _ = _variant(args.max_rounds)
    out_dir.mkdir(parents=True)

    work = Path(tempfile.mkdtemp(prefix="oc-e2e-sqli-"))
    repo = work / "repo"
    repo.mkdir()
    shutil.copy(VULNPY_SQLI, repo / "sqli.py")

    catalog = load_threat_models(TM_PATH.parent)
    playbook = (PACKAGE_DIR / "playbooks/injection.md").read_text(encoding="utf-8")
    analysis_harness = load_harness("analysis")
    critique_harness = load_harness("critique")

    llm = _AccountingLlm(work / "calls", masks=(str(repo),))
    t0 = time.monotonic()
    result = run_pipeline(
        repo, repo_label="vulnpy-sqli", catalog=catalog, playbook=playbook,
        analysis_harness=analysis_harness, critique_harness=critique_harness,
        refine_harness=load_harness("refine"), llm=llm.phased(), budget=args.budget, max_rounds=args.max_rounds,
    )
    wall = round(time.monotonic() - t0, 1)

    completed = result.run_status == "COMPLETED"
    # A run stopped by a clean-room boundary event is not scored (its partial records may be contaminated).
    ablation = score_ablation(records_to_ablation(result.records), LABELS) if completed else None
    by_phase = phase_tokens(llm.calls)
    status = tokens_status(by_phase)
    analysis_known = all(by_phase[p]["tokens"] is not None for p in ("analysis_initial", "analysis_refine"))
    report = {
        "run_id": run_id,
        "preregistration": __doc__ if args.max_rounds == 0 else None,
        "preregistration_unit": args.prereg_unit,
        "model": MODEL, "effort": EFFORT, "pipeline_version": version,
        "target": str(VULNPY_SQLI), "wall_seconds": wall,
        "run_status": result.run_status, "breach": breach_json(result),
        "run_config": {"max_rounds": result.max_rounds, "budget": result.budget},
        "refine": {"refine_calls": result.refine_calls, "rounds": rounds_summary(result.records)},
        "band_reachability": band_reachability(),
        "tokens": {
            "status": status,
            "analysis_calls": by_phase["analysis_initial"]["calls"] + by_phase["analysis_refine"]["calls"],
            "critique_calls": by_phase["critique"]["calls"],
            "analysis_tokens": (by_phase["analysis_initial"]["tokens"] + by_phase["analysis_refine"]["tokens"])
            if analysis_known else None,
            "critique_tokens": by_phase["critique"]["tokens"],
            "total_tokens": sum(p["tokens"] for p in by_phase.values()) if status == "MEASURED" else None,
        },
        "tokens_by_phase": by_phase,
        "calls": llm.calls,
        "records": [json.loads(r.model_dump_json()) for r in result.records],
        "ablation": None if ablation is None else json.loads(ablation.model_dump_json()),
        "ablation_status": "MEASURED" if ablation is not None else "NOT_MEASURED",
        "labels": [json.loads(lab.model_dump_json()) for lab in LABELS],
    }
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if not completed:
        assert result.breach is not None
        print(f"run_status=CLEANROOM_BREACH code={result.breach.code} phase={result.breach.phase} "
              f"call_index={result.breach.call_index}")
        print(f"report: {out_dir / 'report.json'}")
        return report
    assert ablation is not None
    print(f"=== dev E2E complete: {run_id} ===")
    print(f"wall={wall}s  tokens={report['tokens']}")
    print(f"records={len(result.records)}  "
          f"dispositions={ {r.disposition: sum(1 for x in result.records if x.disposition == r.disposition) for r in result.records} }")
    print(f"pre  tp/fp/fn = {ablation.pre.overall.tp}/{ablation.pre.overall.fp}/{ablation.pre.overall.fn}")
    print(f"post tp/fp/fn = {ablation.post.overall.tp}/{ablation.post.overall.fp}/{ablation.post.overall.fn}")
    print(f"report: {out_dir / 'report.json'}")
    return report


def cli(argv: Sequence[str] | None = None) -> int:
    """The entry point's exit status (design 09 §4.5.2): 2 when a clean-room boundary event stopped the run, else 0."""
    return 2 if main(argv)["run_status"] == "CLEANROOM_BREACH" else 0


if __name__ == "__main__":
    # Run through the importable module object, so the script and ``python3 -m`` execute one module (its constants and
    # seams are the ones an offline test patches when it executes this block).
    from evaluation.scoring.static_domain import e2e_vulnpy_sqli as _module

    sys.exit(_module.cli())
