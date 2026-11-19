# Work item — canonical answer-key scoring (measurement hygiene)

Risk: **medium** (evaluation harness only; no `src/` product contract, schema or authority change).
State: **complete**. Detailed specification: none required (not a new independent unit; extends the
experiment-registry harness). Next unit: evidence-graded verification pipeline (high risk, own spec).

## Goal

One stdlib scorer for per-candidate verdict reports against the VulnPy source-path v3 manifest, so
that no run is scored by an ad-hoc script again.

## Non-goals

- Changing the v4/v7 label-manifest scorer (`evaluation/Label_Manifest_Scoring`, different report shape).
- Rewriting raw `results/` dirs (the old `score_headtohead.py` stays as historical evidence, retired).
- Scoring third-party (RealVuln) labels — the held-out run uses that benchmark's own scorer.

## Contract (implemented in `evaluation/Answer_Key_Scoring/scorer.py`)

- Label = seed `disposition`: POS `SUPPORTS_FINDING`; NEG `SCOPED_NON_WITNESS|NONEXECUTING|OUT_OF_SCOPE`;
  NE `NOT_ESTABLISHED` (excluded); unmatched candidate = unlabeled (excluded). Unknown disposition = error.
- Candidates match seeds by owner; shared owners are disambiguated by the `loc` file, else error.
- Verdict outside CONFIRMED/REFUTED/UNCERTAIN = `MISSING`, reported separately, never a rejection.
- Duplicate candidates per seed: any CONFIRMED wins (an FP is never hidden).
- Reports TP/FP/TN, FN split ref/unc/miss, recall over covered POS and over all POS, discovery
  coverage, precision, Wilson 95% CI, TP/FP cluster counts (POS=label id, NEG=root cause).

## Acceptance

- [x] Re-scoring reproduces the 2026-11-15 table: pipeline 26/18 (0.743/0.591), Arm A 29/5
  (0.829/0.853, missing 12), Arm B 32/13 (0.914/0.711).
- [x] Regression tests: dotted counterexample id → NEG, TIMEOUT → MISSING, duplicate CONFIRMED wins,
  owner disambiguation, NE/unlabeled exclusion, cluster count, Wilson, CLI, real-manifest label counts.
- [x] EXP-0011 / EXP-0012 closed TERMINAL (INCONCLUSIVE) with canonical numbers; registry regenerated.
- [x] PITFALLS 측정-1~3 added and referenced from the units' `lessons`.

## Verification evidence

- `python3 -m pytest tests/evaluation/test_answer_key_scoring.py -q` → 9 passed.
- `python3 -m pytest tests/scripts/test_build_experiment_registry.py -q` → 40 passed.
- `python3 scripts/build_experiment_registry.py validate` / `check` → valid, up to date.
- `ruff check evaluation/Answer_Key_Scoring tests/evaluation` → clean (`N999` suppressed to match the
  existing `evaluation/<Title_Case>` package convention).
- `git diff --check` clean.

## Review disposition

Independent read-only review (Opus 5.5 high advisor, 2026-11-15) identified the measurement defects
this item fixes (scorer split bug, MISSING counted as rejection, missing CIs/cluster counts).

## Living specifications

- `docs/현재_구현_상태.md`: 08-evaluation-experiments row names the canonical scorer and EXP-0011/0012
  status (EXP-0011/0012); §8 adds the verification-layer re-measurement item.
- `docs/Agent_Workflow_통합_명세서.md`: Experiment Registry row states that per-candidate reports are
  scored only by the canonical scorer.
