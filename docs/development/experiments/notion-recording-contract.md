# Notion experiment recording contract

The shared operating record is [OpenCheck 실험 기록 공통 계약 v1](https://app.notion.com/p/40b68053b69781bd9c9fd9ff5b7c3f77?pvs=204). Read it at the start of an architecture experiment and continue using the existing experiment and run identities. This file remains discoverable when a new session has no conversation history.

The [experiment tracker index](https://app.notion.com/p/40b68053b6978151ac10effd5a356e5b?pvs=204) links five related data sources: Architecture `779b65bc-b451-4823-b3b9-214dd0a4c338`, Experiment `ab42bb32-c2bf-4f39-89c0-079af8cf0b31`, Run `685b75fd-eb92-4a1f-a405-cd9f456bc456`, Case Result `cd44a495-2b02-4ee2-a017-88d089eb66e5`, and Decision `385c5b69-1d42-4c3e-aaf3-cdb35c2739b6`. Fetch the current schema and search for existing IDs before writing. The databases were created empty; do not infer historical runs were imported. Cold runs, Full evaluation and Case comparison views are available.

`docs/development/experiments/README.md` remains the repository's experiment registration and terminal comparison record. Register a PLANNED run and pin the implementation revision before execution. Preserve terminal rows and raw artifacts; record corrections separately.

Record architecture version, hypothesis, changed and fixed conditions, source, dataset, ground truth, evaluator, role/model/prompt, budgets, repetition and cache provenance. Keep original artifacts in `results/`; Notion holds summaries, interpretation, paths and hashes. Do not publish private raw content.

Distinguish N/A, NOT_MEASURED and INCONCLUSIVE from zero and from false positives. Report matching rules, denominators, unscored cases, execution failures and repeated-run variability. If Notion is unavailable, preserve local evidence and report the unsynchronized status; do not claim synchronization.
