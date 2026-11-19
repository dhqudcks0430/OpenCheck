# Vulnpy source-path ground truth V3

## 1. Source basis

The corpus is a static source review of Vulnpy commit `b81885e58283a3449b578d20c20557aff637e5ea`, checked on 2026-10-08 against `~/vulnpy`. It binds the complete 143-file inventory, including both archive fixtures. Authoring used pinned source, tests, configuration, and the approved source audit; OpenCheck/Graft predictions, V1/V2 classifications, and run outputs were excluded. `target_execution_performed` is false. The new deliverables are local working-tree files; the surrounding unrelated dirty changes were excluded.

Independent source review is **approved**. Two `gpt-6.1-sol` high rereviews checked the semantic rows against the pinned source, repaired branch/path/profile-order defects, and ended with no Critical, High, Medium, or Low findings. Validator success remains a consistency check; the review supplies the independent semantic judgment.

## 2. Responsibility and excluded scope

V3 provides an additive offline evaluation corpus and two standard-library commands. A finding identifies one terminal operation; a witness describes a particular source, framework root, profile, and path. Multiple routes and repeated operations at one terminal do not increase finding recall.

Legacy V1/private V2/public V2 consumers and defaults are unchanged. V3 does not execute Vulnpy, reproduce exploits, run analysis providers, admit candidates, or establish a blind qualification run. Freeze its digest before opening evaluation predictions and keep the corpus out of candidate generation, prompts, graph construction, and navigation.

## 3. Implementation files and entrypoints

- [manifest.json](../../../results/ground-truth/vulnpy-source-path-v3/manifest.json): 13 labels, 64 seeds, 51 findings, 550 witnesses, 20 counterexamples, and 12 profiles (intrinsic seed API plus eleven adapters).
- validate_vulnpy_ground_truth_v3.py: schema, source, inventory, reference, ordering, and digest checks.
- evaluate_vulnpy_ground_truth_v3.py: source-derived exact-key normalization and offline scoring.
- test_source_path_ground_truth_v3.py: real-corpus and invented-input regression checks.

There is one canonical manifest digest; no row, snippet, node, or path hash chain. The inventory digest is independently computed from the entire canonical inventory JSON, including its existing metadata, rather than trusting its `inventory_hash` field. Canonical JSON uses sorted object keys, UTF-8, compact separators, and no nonfinite numbers. JSON whitespace does not affect the digest.

## 4. Inputs, outputs, dependencies, and flow

Run from the repository root with Python 3.10 or later and Git:

```sh
vulnpy_inventory=code/opencheck/repository_scanner/qualification_data/vulnpy-b81885e-inventory-v1.json
if [ ! -f "$vulnpy_inventory" ]; then
  vulnpy_inventory=src/agent_workflow/repository_scanner/qualification_data/vulnpy-b81885e-inventory-v1.json
fi
python3 scripts/validate_vulnpy_ground_truth_v3.py \
  --manifest results/ground-truth/vulnpy-source-path-v3/manifest.json \
  --inventory "$vulnpy_inventory" \
  --source-root ~/vulnpy
```

The validator verifies HEAD and all 143 tracked files against the pinned inventory, enumerates the 64 top-level seeds, and checks source offsets against AST ownership and one-based lines. Non-Python evidence may reference a whole-file `RAW` region. Arrays of records use ID order; source-reference arrays use coordinate order. Path steps retain their semantic order. Unknown fields, duplicate JSON keys/IDs, unclosed references, stale coordinates, noncanonical ordering, and incorrect digests fail validation.

The portable manifest uses logical inventory ID `vulnpy-b81885e-inventory-v1`. In the destination namespace, pass its `src/agent_workflow/repository_scanner/qualification_data/vulnpy-b81885e-inventory-v1.json` explicitly; do not alter the manifest to encode a namespace path.

An invented minimal evaluation input contains no payload:

```sh
cat > /tmp/vulnpy-v3-invented.json <<'JSON'
{
  "schema_version": "opencheck-vulnpy-evaluation-input-v3",
  "target_commit": "b81885e58283a3449b578d20c20557aff637e5ea",
  "candidates": [{
    "candidate_id": "invented-1",
    "vulnerability_class": "command-injection",
    "profile_id": "flask",
    "sink": {"path": "src/vulnpy/trigger/cmdi.py", "start_line": 6, "end_line": 6}
  }]
}
JSON
python3 scripts/evaluate_vulnpy_ground_truth_v3.py \
  --manifest results/ground-truth/vulnpy-source-path-v3/manifest.json \
  --inventory code/opencheck/repository_scanner/qualification_data/vulnpy-b81885e-inventory-v1.json \
  --source-root ~/vulnpy \
  --input /tmp/vulnpy-v3-invented.json --profile flask
```

The CLI validates the corpus before scoring. Candidate IDs in the projection must be nonempty, unique, and sorted. The source-only normalizer uses pinned AST syntax/imports and a fixed operation vocabulary to recover terminal keys, without using GT rows to select sink coordinates. Exact optional `ast_kind`, `byte_start`, and `byte_end` location fields disambiguate nodes; provide all three together. Supplied display lines must agree with the source. Zero or multiple supported terminal nodes remain `UNSCORABLE_CANDIDATE`.

Raw Stage I `AnalysisOutput`-compatible objects are accepted when annotated with an explicit `target_commit`; `finding_id` becomes `candidate_id`, unrelated fields and location `content_hash` values are discarded, and raw candidate order is normalized. An unannotated raw output cannot prove its source commit and fails with `E_INPUT_TARGET_REQUIRED`. No commit is inferred from `target_hash`.

Reports separately expose structural precision/recall, profile-impact precision/recall, conditional witness coverage, and independent path-witness coverage. They bind the input, manifest, inventory digests, target commit, selected profile, eligible/matched/FN IDs, duplicate IDs, and outcomes. Omitting `--profile` gives the union across profiles; a supplied unknown profile fails explicitly.

## 5. States, errors, and stop conditions

Finding outcomes are `TP`, `EXPLICIT_FP`, `UNSCORED_UNCERTAIN`, `UNSCORED_UNKNOWN`, `UNSCORABLE_CANDIDATE`, and `DUPLICATE`. Each eligible unmatched finding is an FN. Precision includes only TP and explicit scoped FP; recall includes only eligible findings. Empty denominators have `value: null` and a reason. Structural and profile-impact candidate outcomes are separate: a SQL interpolation finding may be structurally TP while its selected-profile asset-impact claim is explicit FP.

Witness coverage requires independently source-normalized entrypoint, attacker-input and ordered path locations, matching profile, and explicit required bindings, transformations, guards, prerequisites, step facts, and result consumption. Extra witness facts use `bindings`, `transformations`, `prerequisites`, `guard_facts`, `facts`, and `result_consumed` fields. `facts` covers the required step facts and semantic binding/transformation/prerequisite facts. Location arrays alone do not assert these facts. Missing facts produce `WITNESS_UNSCORABLE_INPUT`; the minimal example above grants no witness coverage. Duplicate sink predictions remain available for separate path matching and never multiply finding TP.

Validation and evaluation errors exit 2 with a concise stable code on stderr, without printing source excerpts or corpus rows. Invalid CLI inputs receive no partial score.

## 6. Change precautions and compatibility

Preserve the additive path/version boundary and existing readers. A semantic corpus correction changes its single digest and must be reviewed before use; historical reports retain their original digest. The normalizer vocabulary must remain independent of manifest contents. Scope explicit FP records narrowly; unmatched or unresolved operations cannot become fabricated negatives. The evaluator API expects a manifest already checked by `validate`; the CLI performs that check itself.

This Markdown is the current behavior source. The shared component registry and generated HTML remain owned by the active uncommitted documentation migration, so this unit links the document from the living specifications without staging that migration. The plan and work item record the completed review and two-worktree integration. The destination commit remains separate while its existing Git index is owned by another qualification session.

## 7. Tests and verification

Focused checks run without importing or executing Vulnpy:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider \
  tests/targets/vulnpy/test_source_path_ground_truth_v3.py
python3 -m py_compile scripts/validate_vulnpy_ground_truth_v3.py \
  scripts/evaluate_vulnpy_ground_truth_v3.py \
  tests/targets/vulnpy/test_source_path_ground_truth_v3.py
```

The focused suite validates the real corpus and includes digest/count/reference/order/coordinate/type mutations, duplicate-key and UTF-8 checks, non-call terminals, exact matching, unknown/unscorable/explicit-FP cases, profile separation, raw projection, ordered witnesses, and noninflation. Both CLI commands are exercised with invented candidates. The same suite and CLI validation pass in the Working Security Graph worktree with identical manifest bytes. These checks do not prove runtime exploitability.

## 8. Known limitations and unresolved semantics

Of 51 findings, 48 are structurally supported and three XXE operations are `NOT_ESTABLISHED` because parser/configuration/entity-consumption closure is missing. The 550 witness dispositions are 125 `CONFIRMED_IN_PROFILE`, 200 `CONDITIONAL`, 144 `NOT_ESTABLISHED`, and 81 `SCOPED_NON_WITNESS`; every confirmation is source-derived.

Parameter pollution and the XSS trigger are nonexecuting placeholders. XSS findings are at eleven adapter output sites plus the separate Flask/Jinja output, including `Return` and response `Assign` forms. Compile is not execution when its result is discarded. Fourteen non-fullmatch regex variants and eight fixed-destination SSRF variants remain scoped non-witnesses. `execfile` is out of scope for the pinned Python 3 requirement. Weak hashes/randomness have structural findings without an assumed security consumer; SQLi uses an ephemeral database; XPath production adapter results are discarded. Falcon upload and thread witnesses retain their explicit request/middleware and compound Contrast/context prerequisites.

The current raw candidate contract lacks required semantic witness facts. Offline finding matching can still work, but absent facts remain unscorable for path coverage. Third-party behavior, runtime parser configurations, framework dependency versions, deployment assets, timings, and actual network transport were not verified.

The explicit witness ledger repeats source references to keep each reviewed path portable and inspectable. Whitespace compaction places source references and scalar lists inline while preserving every record and the canonical digest. Further factoring into shared nodes/path templates was not introduced because it would change the approved schema and obscure per-path dispositions.

## 9. Related contracts

See the [V3 plan](README.md), [source audit](audit-basis.md), and [implementation units](implementation-units.md). The corpus is additive to the legacy contracts described by the plan; no historical denominator is reinterpreted.
