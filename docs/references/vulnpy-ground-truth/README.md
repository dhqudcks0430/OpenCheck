# Vulnpy source-path ground truth V3

Status: **implemented, independently reviewed, and integrated into both worktrees**.

This directory is the independent planning authority for the Vulnpy GT rewrite. It does not extend the legacy V1/private V2/public exploitability V2 plans. The source audit is in [audit-basis.md](audit-basis.md), delivery order is in [implementation-units.md](implementation-units.md), and execution status is in the [work item](../../development/work-items/vulnpy-ground-truth-rewrite.md).

Target repository: `https://github.com/Contrast-Security-OSS/vulnpy` at commit `b81885e58283a3449b578d20c20557aff637e5ea`.

## 1. Goal

Produce a source-reviewed GT that OpenCheck can use to evaluate Stage 1 static analysis without treating OpenCheck or Graft output as truth. The GT must:

- account for all 13 Vulnpy trigger labels and all 64 top-level `do_*` seed functions;
- identify canonical terminal security operations separately from the routes that reach them;
- retain source-to-sink path witnesses, framework/profile conditions, result consumption, and scoped counterexamples;
- distinguish structural weakness from profile-specific impact and preserve uncertainty;
- use the pinned 143-file inventory plus one manifest digest, with no row, node, snippet, or path hash chain;
- run with the same semantic manifest in both OpenCheck worktrees.

Finding and witness totals are derived from the pinned source audit. They are not constrained to the historical public scorecard's 60 rows.

## 2. Scope

### Included

- one versioned GT manifest containing label, seed, finding, witness, profile, counterexample, and provenance records;
- source and inventory validation against the pinned Vulnpy checkout;
- exact-key offline scoring for OpenCheck candidate results;
- focused tests and a concise current-behavior document;
- byte-identical manifest integration into `~/code/opencheck-working-security-graph-phase0`.

### Excluded

- target execution, exploit reproduction, network/browser/provider calls, and Stage 2 dynamic confirmation;
- changes to Graft, analysis scheduling, candidate admission, or the pinned Vulnpy source;
- a new private publisher, one-shot access service, receipt/claim store, approval state machine, or filesystem security subsystem;
- migration of historical V1/V2 results or changes to their access-control contracts;
- claims that an offline or post-hoc score is a newly blind qualification run.

Blind evaluation is achieved operationally: freeze the manifest digest before opening candidate predictions and never include GT rows in analysis prompts, graph construction, navigation, or candidate generation. This task does not add a new runtime isolation mechanism.

## 3. Current-to-target gap

| Current state | V3 target |
| --- | --- |
| Private V2 groups anchors by label | Every seed is recorded; each distinct terminal operation can be a finding |
| Public V2 mixes seeds, terminals, framework routes, and prerequisites | Findings and path witnesses are separate record types |
| The public scorecard has 60 mapped rows | Counts are derived from source; the historical 60 is not a denominator |
| XSS uses a trigger placeholder and misses framework output sites | Non-call output expressions and framework terminals are representable |
| Profile `CONFIRMED` can be read as runtime proof | Source-derived structural, confirmed-in-profile, conditional, and unknown states are explicit |
| Multiple per-row/anchor hashes appear in old contracts | Inventory hash plus one canonical manifest digest |
| Several consumers hard-code 24/33/60 | V3 scorer derives eligible sets from dispositions and profile selection |

Legacy artifacts and readers remain available under their existing names. V3 uses a separate directory, schema version, commands, and reports.

## 4. Deliverables

The preferred minimum file set is:

| Path | Responsibility |
| --- | --- |
| `results/ground-truth/vulnpy-source-path-v3/manifest.json` | Portable semantic GT and its single digest |
| `scripts/validate_vulnpy_ground_truth_v3.py` | Standard-library manifest, source-coordinate, inventory, reference, and digest validation |
| `scripts/evaluate_vulnpy_ground_truth_v3.py` | Standard-library exact-key structural/profile/witness scoring |
| `tests/targets/vulnpy/test_source_path_ground_truth_v3.py` | Focused real-corpus validation and invented scoring fixtures |
| `docs/references/vulnpy-ground-truth/component-overview.md` | Current behavior, commands, inputs, outputs, limitations, and legacy relationship |

A small shared Python module may be introduced only when both scripts would otherwise duplicate meaningful parsing or canonicalization logic. A separate JSON Schema, publisher, service, database, or per-record class hierarchy is not required for this corpus.

`code/index.html` is regenerated only if the existing documentation generator is active and the Markdown component is included by it.

## 5. Manifest contract

The UTF-8 JSON object uses `schema_version = "vulnpy-source-path-ground-truth-v3"` and contains:

- `target`: repository URL, exact commit, logical inventory ID, and inventory digest;
- `provenance`: source-reviewed static evidence, author/reviewer identity, review date, `target_execution_performed = false`, and explicit exclusion of OpenCheck/Graft outputs;
- `profiles`: configuration assumptions and applicable framework roots;
- `labels`: exactly 13 label groups and their seed IDs;
- `seeds`: exactly 64 top-level `do_*` definitions, tests, linked findings/witnesses, disposition, and rationale;
- `findings`: canonical terminal operations;
- `witnesses`: source-to-sink/profile paths reaching a finding;
- `counterexamples`: narrowly scoped evidence explaining why a seed/path/property is not a positive witness;
- `manifest_digest`: one SHA-256 digest of the canonical JSON object with this field omitted.

Unknown fields, duplicate JSON keys, duplicate IDs, dangling references, unknown enum values, and noncanonical record order fail validation. Records use readable stable IDs; IDs are references rather than hashes.

### 5.1 Source references

A source reference contains repository-relative `path`, owner symbol when applicable, AST kind when applicable, zero-based half-open byte offsets, and one-based display lines. The validator reads the pinned bytes, checks the offsets and AST ownership, and derives display lines. It does not trust copied snippets or snippet hashes.

### 5.2 Seed dispositions

Every seed has one disposition:

- `SUPPORTS_FINDING`
- `NONEXECUTING`
- `SCOPED_NON_WITNESS`
- `NOT_ESTABLISHED`
- `OUT_OF_SCOPE`

Missing tests or external-tool silence never establish a negative.

### 5.3 Canonical findings

The finding equality key is:

`(target_commit, terminal_path, terminal_byte_start, terminal_byte_end, terminal_ast_kind, effective_operation_kind, vulnerability_class, root_cause_code)`.

Wrapper aliases and framework routes that reach the same key remain one finding. Different terminal spans or effective root causes remain distinct findings. A terminal may be a call, expression, return, response assignment, interpolation, or configuration operation.

Finding structural state is one of `STRUCTURALLY_SUPPORTED`, `NOT_ESTABLISHED`, or `OUT_OF_SCOPE`.

### 5.4 Path witnesses

A witness links one finding to a profile/framework/root and records:

- request or intrinsic source;
- ordered call/data/control/registration/result-consumption steps;
- argument bindings and transformations;
- guards and prerequisites;
- whether the result is consumed;
- impact state and evidence kind.

Impact state is `CONFIRMED_IN_PROFILE`, `CONDITIONAL`, `NOT_ESTABLISHED`, `SCOPED_NON_WITNESS`, `NONEXECUTING`, or `OUT_OF_SCOPE`. Initially all evidence is source-derived; no row may claim runtime observation.

## 6. Required semantic decisions

The implementation must preserve these audited distinctions:

- parameter pollution is a placeholder and not a positive finding;
- XXE remains `NOT_ESTABLISHED` until parser, configuration, and consumption evidence close the claim;
- `do_compile` does not become code execution when production paths discard its result;
- fixed-destination SSRF request/putrequest variants are scoped destination-control non-witnesses;
- non-fullmatch regex variants remain scoped ReDoS counterexamples for the audited forced-mismatch property;
- weak hash/random operations may be structural findings without a demonstrated security consumer;
- SQL injection can be structurally supported while deployment asset impact remains separate;
- XPath seed results and production consumption are separate facts;
- Falcon upload is conditional on multipart middleware and request shape;
- Falcon thread execution preserves the compound Contrast/context guard;
- XSS findings belong at actual framework output terminals, including non-call forms;
- multiple routes to the same terminal increase path coverage, not finding recall.

External analyzers may help locate candidate evidence. Their output cannot create, confirm, or negate a GT row.

## 7. Validation and scoring

The validator must prove:

1. the checkout is at the pinned commit and all 143 inventory entries match, including the two archive fixtures absent from the old 141-file snapshot;
2. AST enumeration yields exactly 13 trigger modules and 64 top-level `do_*` seeds, each represented once;
3. every source reference resolves to pinned bytes and an allowed AST/raw region;
4. all references are closed, IDs unique, arrays deterministically ordered, and the single manifest digest is correct;
5. every seed has an explicit disposition and every applicable finding/profile/root has a witness, scoped counterexample, out-of-scope decision, or unresolved state;
6. the manifest contains no OpenCheck/Graft candidate or score provenance and claims no target execution.

The evaluator accepts a validated manifest plus a frozen OpenCheck result. Its input projection is:

```json
{
  "schema_version": "opencheck-vulnpy-evaluation-input-v3",
  "target_commit": "b81885e58283a3449b578d20c20557aff637e5ea",
  "candidates": [
    {
      "candidate_id": "candidate-1",
      "vulnerability_class": "command-injection",
      "entrypoint": {"path": "src/example.py", "start_line": 1, "end_line": 3},
      "attacker_input": {"path": "src/example.py", "start_line": 2, "end_line": 2},
      "call_chain": [{"path": "src/example.py", "start_line": 2, "end_line": 3}],
      "guards": [],
      "sink": {"path": "src/example.py", "start_line": 3, "end_line": 3}
    }
  ]
}
```

This is a content-hash-free projection of the existing `AnalysisOutput.findings` fields needed for evaluation. The script may accept a raw `AnalysisOutput` JSON and discard unrelated fields, but it must produce the same projection before reading the GT manifest.

The source-only normalizer parses the pinned target and maps each sink location to exactly one terminal AST node. A fixed, manifest-independent vocabulary maps that node's syntax/callee and the candidate vulnerability class to `effective_operation_kind` and `root_cause_code`. Zero or multiple terminal nodes, unsupported syntax, or a class/operation conflict is `UNSCORABLE_CANDIDATE`; it is not fuzzy-matched. The resulting exact finding key is grouped and looked up in a dictionary. Duplicate candidates for one key are reported but do not multiply true positives.

Finding outcomes are:

- `TP`: exact key is eligible for the selected structural or profile-impact dimension;
- `EXPLICIT_FP`: exact key matches a scoped `NONEXECUTING` or `SCOPED_NON_WITNESS` record for the claimed class/dimension;
- `UNSCORED_UNCERTAIN`: exact key maps to `NOT_ESTABLISHED`, an unsupported profile, or an unresolved class/operation conflict;
- `UNSCORED_UNKNOWN`: the normalized key has no GT record;
- `DUPLICATE`: another candidate already owns the same key.

`FN` is each eligible GT finding with no `TP`. Precision is `TP / (TP + EXPLICIT_FP)` and is undefined when that denominator is zero. Recall is `TP / (TP + FN)` and is undefined when the eligible set is empty. Uncertain, unknown, unscorable, out-of-scope, and duplicate candidates never enter either denominator; their counts and IDs are reported separately.

Witness matching is independent of finding matching. A candidate must first match the witness's finding, profile, and vulnerability class. Its normalized attacker-input/entrypoint/call-chain/guard locations must then cover the witness's required source and ordered path steps; any required argument binding, transformation, guard, or result-consumption fact must be present in the evaluation input or the witness is `WITNESS_UNSCORABLE_INPUT`. Sink equality alone never establishes path coverage. Witness coverage is matched eligible witnesses divided by eligible witnesses; it does not reuse finding precision.

It reports separately:

- structural finding precision/recall over `STRUCTURALLY_SUPPORTED` findings;
- profile-impact finding precision/recall over findings with a `CONFIRMED_IN_PROFILE` witness for the selected profile;
- conditional coverage as a separate set;
- path-witness coverage with its own denominator;
- unresolved/out-of-scope/counterexample matches without converting them to false negatives or confirmed positives.

Undefined fractions remain undefined with a reason. Reports bind target commit, inventory digest, manifest digest, selected profile/dimension, input result digest, eligible IDs, matched IDs, duplicates, and unmatched reasons.

## 8. Error behavior

Validation and evaluation fail with stable nonzero exits and concise error codes for pin/inventory mismatch, malformed or noncanonical JSON, digest mismatch, stale coordinates, ledger count mismatch, duplicate/dangling IDs, unknown vocabulary, candidate target mismatch, or unsupported result shape. They do not partially score invalid input.

Errors must not print source excerpts, complete GT rows, or prediction contents by default. This is output hygiene for evaluation logs, not a new authorization system.

## 9. Migration and rollback

V3 is additive. Existing V1/private V2/public exploitability V2 paths, defaults, reports, and historical results remain unchanged. Consumers opt in with the V3 manifest and command. The old 24/33/60 denominators are never silently reinterpreted.

Rollback removes V3 from the selected evaluation command/configuration and uses the previous explicit evaluator. No historical file is overwritten or deleted. A corrected GT creates a new manifest revision and digest; it does not mutate prior reports.

## 10. Working Security Graph integration

The manifest stores logical inventory ID `vulnpy-b81885e-inventory-v1`, not a worktree-relative path. The validator requires `--inventory PATH` and verifies that file's canonical digest against the manifest. The expected current paths are `code/opencheck/repository_scanner/qualification_data/vulnpy-b81885e-inventory-v1.json` in the source worktree and `src/agent_workflow/repository_scanner/qualification_data/vulnpy-b81885e-inventory-v1.json` in the destination. Path differences are allowed; inventory bytes and digest must agree.

After source-worktree validation, copy the actual portable deliverables to `~/code/opencheck-working-security-graph-phase0`:

- the byte-identical `manifest.json`;
- validator and evaluator scripts;
- focused tests;
- current behavior document and this plan directory when their relative links remain valid.

Before writing, record destination HEAD, index, and dirty paths. Do not overwrite differing destination files, touch pre-staged paths, or bulk stage. Namespace-specific wrappers may differ, but the manifest bytes and computed digest must match exactly.

Integration completes only when both worktrees independently pass manifest validation and the same invented sample evaluation, and a direct byte comparison proves identical manifest content. Documentation-only copy does not satisfy integration.

## 11. Test scenarios and completion criteria

Focused tests cover:

- valid real corpus and the 13/64/143 invariants;
- one mutation for every reference/digest/count/order failure class;
- call and non-call terminal coordinates;
- finding deduplication across multiple witnesses;
- structural/profile/conditional/unknown/out-of-scope scoring;
- duplicate predictions and exact-key mismatch;
- fixed-destination SSRF, regex non-witness, discarded compile/XPath results, XSS outputs, and Falcon prerequisites;
- legacy path/default noninterference;
- byte-identical destination manifest and successful commands in both worktrees.

The change is complete when:

1. the real source-reviewed manifest exists and passes validation against the pinned 143-file checkout;
2. the evaluator produces deterministic structural, profile-impact, conditional, and witness results from invented candidate fixtures;
3. independent Codex review has zero unresolved Critical/High findings;
4. current behavior documentation matches the implementation;
5. both worktrees pass the same validation/sample evaluation and have the same manifest bytes/digest;
6. only owned paths are staged and committed, or commit is withheld with the exact index/ownership reason.

## 12. Review history

### Cycle 1 — independent Codex architecture review, 2026-10-08

Verdict: **revise before implementation**; 0 Critical, 0 High, 4 Medium, 1 Low.

- Accepted: remove the new publisher/access/receipt subsystem; preserve only manifest freezing and input exclusion.
- Accepted: replace row-level approval/proposal machinery with source-review provenance and explicit uncertainty.
- Accepted: copy and verify the actual manifest, tools, tests, and docs in the destination worktree.
- Accepted: collapse the implementation to one manifest, validator, evaluator, focused tests, and documentation.
- Accepted: replace general assignment with exact-key lookup and deterministic duplicate handling.

The review history records past decisions; current readiness is determined by the latest cycle below.

### Cycle 2 — independent Codex architecture rereview, 2026-10-08

Verdict: **approved**; 0 Critical, 0 High, 3 Medium.

- Accepted: define the real OpenCheck candidate projection, manifest-independent source normalization, finding/witness match rules, and precision/recall denominators.
- Rejected: add mandatory Claude plan/final reviews. The current user-supplied project instructions make external Claude review opt-in, and the user selected Codex `gpt-6.1-sol high` for review. No runtime review subsystem is added.
- Accepted: make inventory identity logical and require explicit `--inventory` paths so the same manifest bytes work in both namespaces.

Cycle 2 approves implementation readiness. It does not approve the semantic correctness of rows that have not yet been authored.

### Cycle 3 — independent Codex implementation review, 2026-10-08

Verdict: **request changes**; 0 Critical, 1 High, 3 Medium, 1 Low.

- Accepted and fixed: correct all 152 Falcon/Falcon-ASGI caught and uncaught branch references from pinned AST branches.
- Accepted and fixed: correct the WSGI raw XSS append reference and order all 38 WSGI trigger-resolution steps before request-input reads.
- Accepted and fixed: isolate selected-profile counterexample ownership from foreign-profile candidates and duplicates.
- Accepted and fixed: reject empty or ill-typed witness steps and require source, terminal, and generator-result path closure.
- Accepted and fixed: replace copied positive prose on 14 ReDoS, eight SSRF, compile, and `execfile` seed rows with disposition-specific rationales.

### Cycle 4 — final Codex rereview, 2026-10-08

Verdict: **approved**; 0 Critical, 0 High, 0 Medium, 0 Low after the targeted profile-order repair. The rereviews used `gpt-6.1-sol` high, source-derived fixtures, and the pinned Vulnpy checkout. Destination integration preserves identical manifest bytes and does not change the source-only evidence boundary.
