"""Stage 1 runner — run the static-domain pipeline on any target repo and emit the Stage 2 handoff file.

This generalizes ``e2e_vulnpy_sqli.py`` (which is pinned to one VulnPy file) to an arbitrary target. It is the
executable behind the ``stage1`` skill: it runs L0 enumeration → L1 coverage floor → the Analysis / Verify / Critique /
REFINE orchestration, then publishes, in this order, into a FRESH output directory (design 09 §4.5.1, 10 §4.1):

  * ``report.json``        — the run status, run configuration, per-phase call accounting and the full terminal
                             records (every candidate, every disposition), and
  * ``stage1-handoff.json``— the Stage 2 input: the FORWARDED candidates only (retained dispositions of a completed
                             run), each with its cited evidence and confidence band. A run stopped by a clean-room
                             boundary event forwards nothing.

The output directory must not exist yet: the run creates it (``mkdir``, never ``exist_ok``) before any model call, so
an existing directory — a previous run's, or one a concurrent invocation just created — is refused and nothing is
written into it. Domains covered = the threat models present under
``threat_models/data/threat-models/`` (today: injection only); the runner refuses a mixed-domain catalog until the
multi-playbook wiring lands.

Usage:
  python3 evaluation/scoring/static_domain/stage1_run.py --target <repo> [--out <dir>] [--mode dry|real]
      [--budget N] [--max-rounds R]

  --mode dry  (default): a no-finding fake LLM — proves the plumbing and emits an empty handoff, NO billing.
  --mode real          : the strict_room clean-room LLM (gpt-5.6-luna). BILLABLE. Masks the target from the model.
Exit status: 0 completed, 2 stopped by a clean-room boundary event, 1 refused (output directory already exists).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from evaluation.scoring.static_domain.pipeline import (
    _GRADE_BAND,
    CallPhase,
    PhasedLlm,
    band_reachability,
    breach_json,
    breach_of,
    phase_tokens,
    record_to_ablation,
    rounds_summary,
    run_pipeline,
    tokens_status,
)
from evaluation.scoring.static_domain.scoring import RETAINED_DISPOSITIONS
from opencheck.agents.orchestrator import CleanRoomBreachV1, TerminalRecordV1
from opencheck.agents.prompt_common import LlmReplyLike
from opencheck.core.repo_map import pin_snapshot
from opencheck.core.state_policy import RunStatus
from opencheck.threat_models.knowledge import load_harness
from opencheck.threat_models.loader_v2 import ThreatModelCatalog, load_threat_models

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_DIR = REPO_ROOT / "src/opencheck"
TM_DIR = PACKAGE_DIR / "threat_models/data/threat-models"
HANDOFF_VERSION = "opencheck.stage1-handoff.v1"

PLAYBOOK_BY_DOMAIN = {
    "injection": "injection.md",
    "authz": "broken-access-control.md",
    "config": "insecure-config.md",
    "logic": "business-logic.md",
}


class Stage1OutputError(ValueError):
    """The output directory already exists (``--out`` must name a path that does not exist yet)."""


@dataclass(frozen=True)
class Stage1ResultV1:
    """What ``run_stage1`` returns (design 09 §4.5.1): the v1 handoff dict and the orchestration's run status."""

    handoff: dict
    run_status: RunStatus
    breach: CleanRoomBreachV1 | None


@dataclass(frozen=True)
class _Reply:
    text: str
    ok: bool = True
    error: str = ""
    tokens: int | None = None


def _no_finding_turn(prompt: str) -> str:
    """A no-finding Analysis turn (design 04 §4.3): SETTLE the first node of the summary's PATH (the loop's entry seed)
    as a dead end, so the loop closes ``FRONTIER_EMPTY`` with no candidate."""
    path = prompt.split("\n## PATH\n", 1)[1] if "\n## PATH\n" in prompt else ""
    first = path.split("\n", 1)[0]
    node = first[2:].split(" ", 1)[0] if first.startswith("- ") else ""
    return json.dumps({"nodes": [], "edges": [], "action": {
        "kind": "SETTLE", "node_ids": [node], "reason": "dead_end", "note": "dry run: no finding"}})


class _NoFindingLlm:
    """Dry-run seam: every Analysis turn settles its entry seed with no candidate (as a real analyst may), so no
    Critique or REFINE is ever reached. Counts calls per phase; reports no usage (``tokens=None``). No provider call,
    no billing."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def phased(self) -> PhasedLlm:
        return PhasedLlm(call=self._call)

    def _call(self, prompt: str, phase: CallPhase) -> LlmReplyLike:
        self.calls.append({"n": len(self.calls) + 1, "kind": phase, "tokens": None})
        return _Reply(_no_finding_turn(prompt))


class _AccountingStrictLlm:
    """Real seam: wraps ``strict_room.strict_llm`` — a fresh call dir per call, per-phase accounting by the adapter's
    explicit phase tag, and the clean-room boundary detection (design 08 §4.6): the call is recorded first, then a
    ``SURFACE:*`` / ``TOOL_USE_DETECTED`` reply raises ``CleanRoomBreach`` instead of being returned."""

    def __init__(self, base_dir: Path, masks: tuple[str, ...]) -> None:
        from evaluation.harnesses.egv.strict_room import strict_llm

        self._strict_llm = strict_llm
        self.base_dir = base_dir
        self.masks = masks
        self.calls: list[dict] = []
        self._n = 0

    def phased(self) -> PhasedLlm:
        return PhasedLlm(call=self._call)

    def _call(self, prompt: str, phase: CallPhase) -> LlmReplyLike:
        self._n += 1
        t0 = time.monotonic()
        reply = self._strict_llm(prompt, self.base_dir / f"call-{self._n:04d}", self.masks)
        self.calls.append({
            "n": self._n, "kind": phase, "ok": reply.ok, "tokens": reply.tokens,
            "error": reply.error, "seconds": round(time.monotonic() - t0, 1),
        })
        signal = breach_of(reply, phase=phase, call_index=self._n)
        if signal is not None:
            raise signal
        return reply


def _select_playbook(catalog: ThreatModelCatalog) -> tuple[str, str]:
    """Return (domain, playbook text) for the single domain present. Refuse a mixed catalog (v1 is single-playbook)."""
    domains = sorted({catalog[k].meta.domain for k in catalog})
    if not domains:
        raise SystemExit("stage1: no threat models loaded")
    if len(domains) > 1:
        raise SystemExit(f"stage1: v1 pipeline is single-playbook; catalog mixes domains {domains} — not yet wired")
    domain = domains[0]
    return domain, (PACKAGE_DIR / "playbooks" / PLAYBOOK_BY_DOMAIN[domain]).read_text(encoding="utf-8")


def build_handoff(records: Sequence[TerminalRecordV1], *, run_status: RunStatus, breach: CleanRoomBreachV1 | None,
                  run_id: str, target: str, domain: str, revision: str | None) -> dict:
    """Project the terminal records onto the Stage 2 input (v1 keys, design 10 §4.1). A completed run forwards its
    retained candidates; a run stopped by a clean-room boundary event forwards nothing (its retained records are
    counted under ``not_forwarded``)."""
    if (run_status == "CLEANROOM_BREACH") != (breach is not None):
        raise ValueError("breach must be given iff run_status == CLEANROOM_BREACH")
    stopped = breach is not None
    forwarded = []
    not_forwarded: dict[str, int] = {}
    for r in records:
        if stopped or r.disposition not in RETAINED_DISPOSITIONS:
            not_forwarded[r.disposition] = not_forwarded.get(r.disposition, 0) + 1
            continue
        band = record_to_ablation(r).post_confidence or _GRADE_BAND[r.frozen_baseline.grade]
        forwarded.append({
            "candidate_id": r.candidate_id,
            "domain": r.domain,
            "claim_kind": r.claim_kind,
            "cwe": r.cwe,
            "entry": {"file": r.entry.file, "func": r.entry.func},
            "focus": {"file": r.focus.file, "line": r.focus.line},
            "claim": r.claim,
            "grade": r.grade,
            "confidence_band": band,
            "disposition": r.disposition,
            "grounding_status": r.grounding_status,
            "cited_loci": [
                {"file": loc.file, "line": loc.line, "role": loc.role, "ledger_key": loc.ledger_key}
                for loc in r.cited_loci
            ],
            "witness_edges": [
                {"from": w.from_node, "to": w.to_node, "provenance": w.provenance} for w in r.witness_edges
            ],
        })
    if stopped:
        assert breach is not None
        note = (f"CLEANROOM_BREACH: {breach.code} during {breach.phase} — no candidate is forwarded from this run. "
                "The run stopped at a clean-room boundary event; its outputs may be contaminated, so Stage 2 must not "
                "start a candidate loop for it.")
    else:
        note = ("Forwarded candidates are Stage 1's retained findings (stands / stands_conservative / "
                "forwarded_refine_exhausted). Stage 2 confirms or refutes each in an isolated sandbox. Suppressed / "
                "inconclusive candidates are not forwarded and Stage 2 cannot recover them.")
    return {
        "handoff_version": HANDOFF_VERSION,
        "stage": "stage1->stage2",
        "run_id": run_id,
        "target": target,
        "domain": domain,
        "revision": revision,
        "produced_by": "evaluation/scoring/static_domain/stage1_run.py",
        "note": note,
        "counts": {"records": len(records), "forwarded": len(forwarded), "not_forwarded": not_forwarded},
        "forwarded": forwarded,
    }


def _create_output_dir(out_dir: Path) -> None:
    """Create the fresh output directory before any model call; an existing path is refused (``Stage1OutputError``)."""
    try:
        out_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise Stage1OutputError(f"output directory already exists (--out must not exist yet): {out_dir}") from None


def _publish(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def _check_count(name: str, value: object) -> None:
    """The run's budget / round arguments: a non-negative int (not bool). Checked before the output directory is
    created, so a rejected invocation never creates the destination."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative int, got {value!r}")


def run_stage1(target: Path, out_dir: Path, *, mode: str, budget: int, max_rounds: int = 0) -> Stage1ResultV1:
    if mode not in ("dry", "real"):
        raise SystemExit(f"stage1: unknown mode {mode!r} (dry|real)")
    _check_count("budget", budget)
    _check_count("max_rounds", max_rounds)
    catalog = load_threat_models(TM_DIR)
    domain, playbook = _select_playbook(catalog)
    analysis_harness = load_harness("analysis")
    critique_harness = load_harness("critique")
    refine_harness = load_harness("refine")
    _create_output_dir(out_dir)  # before any model call

    llm = (_AccountingStrictLlm(out_dir / "calls", masks=(str(target.resolve()),)) if mode == "real"
           else _NoFindingLlm())
    t0 = time.monotonic()
    pinned = pin_snapshot(target, repo_label=target.name)  # read once; its revision goes into the handoff (01 T1)
    result = run_pipeline(
        pinned, repo_label=target.name, catalog=catalog, playbook=playbook,
        analysis_harness=analysis_harness, critique_harness=critique_harness, refine_harness=refine_harness,
        llm=llm.phased(), budget=budget, max_rounds=max_rounds,
    )
    wall = round(time.monotonic() - t0, 1)

    by_phase = phase_tokens(llm.calls)
    status = tokens_status(by_phase)
    report = {
        "run_id": out_dir.name, "mode": mode, "domain": domain, "target": str(target), "wall_seconds": wall,
        "run_status": result.run_status, "breach": breach_json(result),
        "max_rounds": result.max_rounds, "budget": result.budget, "refine_calls": result.refine_calls,
        "rounds": rounds_summary(result.records), "band_reachability": band_reachability(),
        "tokens": {
            "status": status,
            "analysis_calls": by_phase["analysis_initial"]["calls"] + by_phase["analysis_refine"]["calls"],
            "critique_calls": by_phase["critique"]["calls"],
            "total_tokens": sum(p["tokens"] for p in by_phase.values()) if status == "MEASURED" else None,
            "by_phase": by_phase,
        },
        "records": [json.loads(r.model_dump_json()) for r in result.records],
    }
    handoff = build_handoff(result.records, run_status=result.run_status, breach=result.breach, run_id=out_dir.name,
                            target=str(target), domain=domain, revision=pinned.inventory.snapshot.revision)
    _publish(out_dir / "report.json", report)  # the report first: a handoff never exists without its report
    _publish(out_dir / "stage1-handoff.json", handoff)
    return Stage1ResultV1(handoff=handoff, run_status=result.run_status, breach=result.breach)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run OpenCheck Stage 1 and emit the Stage 2 handoff file.")
    ap.add_argument("--target", required=True, type=Path, help="target repository root (exact snapshot)")
    ap.add_argument("--out", type=Path, default=None,
                    help="output dir, must not exist yet (default: a fresh results/stage1/<target>-<stamp>)")
    ap.add_argument("--mode", choices=("dry", "real"), default="dry", help="dry (no billing) | real (clean-room LLM)")
    ap.add_argument("--budget", type=int, default=50, help="Analysis-call budget (initial + REFINE)")
    ap.add_argument("--max-rounds", type=int, default=0, help="REFINE rounds per candidate (0 = no REFINE)")
    args = ap.parse_args(argv)
    if not args.target.is_dir():
        raise SystemExit(f"stage1: target is not a directory: {args.target}")
    if args.max_rounds < 0:
        ap.error("--max-rounds must be >= 0")
    if args.budget < 0:
        ap.error("--budget must be >= 0")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = args.out or (REPO_ROOT / "results" / "stage1" / f"{args.target.name}-{stamp}")
    try:
        result = run_stage1(args.target, out_dir, mode=args.mode, budget=args.budget, max_rounds=args.max_rounds)
    except Stage1OutputError as exc:
        print(f"stage1: {exc}", file=sys.stderr)
        return 1
    handoff = result.handoff
    if result.run_status == "CLEANROOM_BREACH":
        assert result.breach is not None
        print(f"=== Stage 1 stopped: CLEANROOM_BREACH ({args.mode}) ===")
        print(f"code={result.breach.code} phase={result.breach.phase} call_index={result.breach.call_index}")
        print("forwarded=0 (handoff carries no candidates)")
        print(f"report: {out_dir / 'report.json'}")
        print(f"handoff: {out_dir / 'stage1-handoff.json'}")
        return 2
    print(f"=== Stage 1 complete ({args.mode}) ===")
    print(f"domain={handoff['domain']}  records={handoff['counts']['records']}  "
          f"forwarded={handoff['counts']['forwarded']}  not_forwarded={handoff['counts']['not_forwarded']}")
    print(f"handoff for Stage 2: {out_dir / 'stage1-handoff.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
