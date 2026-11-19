# Vulnpy rewrite audit basis

This is supporting evidence for the [authoritative rewrite plan](README.md), not a sealed oracle or an implementation approval. Checked on 2026-10-08 against target commit `b81885e58283a3449b578d20c20557aff637e5ea`; OpenCheck workspace HEAD was `c8e91225c45467b25377384b54481c59ba6ef444` with extensive pre-existing dirty changes. Current `code/opencheck` paths are working-tree implementation; their presence does not establish committed or tested behavior.

## Provenance and permitted evidence

The coordinator supplied the completed independent semantic audit synthesis `/tmp/vulnpy-gt-independent-audit-task-138ddc15428d.md` (Orca task `task_138ddc15428d`; source messages `msg_2363aa83f86e`, `msg_700b7f229ad0`, `msg_db2ef691e236`) and contract/consumer map `/tmp/vulnpy-gt-map-task-c78d4792eff2.md`. The facts needed for this plan are preserved below because temporary files are not durable dependencies. The synthesis records source-derived conclusions, not target execution. No OpenCheck candidate, Graft projection, run findings, or score was used to author these conclusions. Historical scorecard schema/provenance was inspected only to identify migration obligations.

The exact pin was also verified with `git rev-parse HEAD` in the audit target checkout. Static AST enumeration of its trigger modules corroborated the counts below. Future implementation must recover every coordinate and source reference from the full pinned inventory; this summary does not substitute for private row-level evidence.

## Enumeration findings

| Label module | Top-level `do_*` seeds |
| --- | ---: |
| cmdi | 2 |
| deserialization | 4 |
| hash | 3 |
| parameter_pollution | 1 |
| pt | 8 |
| rand | 4 |
| redos | 16 |
| sqli | 3 |
| ssrf | 13 |
| unsafe_code_exec | 3 |
| xpath | 3 |
| xss | 1 |
| xxe | 3 |
| Total | 64 |

- Dedicated trigger tests reference 46 distinct seeds. Generic framework tests enumerate `TRIGGER_MAP`; they establish smoke coverage rather than security impact.
- Existing private V2 policy includes 11 label groups and excludes parameter pollution and XXE, leaving 60 eligible seeds. Eligibility is historical policy, not a conclusion that those seeds are 60 positive findings.
- Public exploitability V2's 60 rows are `64 seeds - 11 omitted seeds + 7 app rows`: 52 literal seed rows, one relocated XSS row, and seven app rows. Its IDs are locally mapped, not authoritative upstream finding IDs.
- The public scorecard snapshot has 141 files. The full pinned inventory has 143; `tests/trigger/samples/sample.tar` and `tests/trigger/samples/sample.tar.bz2` are absent from that snapshot. The audit found matching bytes for present source/test files and matching recorded snippet hashes. Missing files remain an inventory gap and cannot be silently dropped.

## Semantic findings to preserve

| Audit conclusion | Required rewrite disposition |
| --- | --- |
| Private generation collapses findings by label and treats multiple anchors as ambiguity | Enumerate distinct terminal operations; labels are grouping metadata |
| Wrapper/app routes can reach the same `os.system` terminal | One canonical finding with separate witnesses; no route-based finding inflation |
| XSS seed `do_raw` is a placeholder; actual framework outputs include eleven distinct sites | Retain the seed, place findings at actual outputs, support non-call AST forms, preserve each framework witness |
| Parameter pollution is a placeholder | `NONEXECUTING` seed disposition; no positive or global safety claim |
| XXE lacks established parser/version/configuration and consumption evidence | `NOT_ESTABLISHED`; missing tests do not establish a negative |
| Production `do_compile` results are discarded; execution occurs only in a test | Separate compilation property from execution impact; test-only execution cannot establish a production witness |
| Eight connection request/putrequest variants bind destination to `TRUSTED_HOST` | Record scoped destination-control non-witnesses; path/method control does not establish SSRF destination control |
| Fourteen non-fullmatch ReDoS variants do not establish the audited fixed-regex rejection condition | Scoped counterexample/non-witness evidence; no general safety conclusion |
| Hash/rand show weak structural properties | Structural positives; deployment impact requires a security consumer |
| SQLi is structurally demonstrated against an ephemeral DB | Preserve the operation finding, separately justify any deployment asset impact |
| XPath returns results at the seed boundary; generic adapters discard them | Distinguish seed result from production consumption and impact |
| Falcon upload requires optional multipart middleware and upload request shape | Conditional profile/framework witness with explicit prerequisites |
| Falcon thread guard is Contrast import AND (Protect disabled OR context present) | Preserve the boolean guard and its evidence, not a flattened list |
| Public `CONFIRMED` statuses were produced without target execution | Label source-derived profile support accurately; never imply runtime observation |

These conclusions guide authoring and regression fixtures, but do not preapprove every new finding or witness. Unresolved semantic decisions remain `NOT_ESTABLISHED` and unscored. External tools may supply hints or supplemental checks; their silence, agreement, or output never replaces pinned source evidence and owner disposition.

## Contract and consumer evidence

The current private wires are V1 and V2. V2 matches `(analysis_class, anchor_hash)` in matching, with delayed one-shot access in access. Its store primitive is in memory; durable restart-safe publication/consumption must be tested rather than assumed.

The separate public scorecard is `results/ground-truth/vulnpy-exploitability-v2/`; its validator assumes 60 rows. The full-denominator evaluator assumes 24 confirmed/33 positive rows. Static-capability and AST-shadow readers consume the same directory after seal checks. These are migration facts, not evidence for GT classifications. The full inventory and source object contract are the pinned-byte validation inputs.
