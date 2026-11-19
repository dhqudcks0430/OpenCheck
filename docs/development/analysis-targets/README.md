# Analysis targets registry

One entry per analyzed repository, each organized as **snapshot → ground truth → analysis results
(Stage I static, Stage II dynamic)**. This file is a navigation index: it points at the authoritative
raw directories and experiment rows, it does not duplicate their content. Raw directories are left in
place (they are referenced by `docs/development/experiments/README.md`, work items, and tests); do not
move them — add new runs under the matching Stage I run directory.

Target role matters: **held-out** targets are frozen and used for generalization claims; **dev-set**
targets are exploratory only (no generalization). See `docs/현재_구현_상태.md` §일반화 근거.

Layout convention per target:

```
results/<target>/<stageI-run-id>/            # Stage I static source-review (sealed)
  ├─ v7/ v8/ | analysis/                      #   arm outputs
  ├─ evaluation.json | r9-evaluation.json     #   Stage I scoring vs GT
  └─ stage-ii-dynamic-verification-<date>-rN/ # Stage II dynamic verification (derived)
       ├─ verdicts.json / luna-autonomous-verdicts.json
       └─ README.md + driver + attacker
results/ground-truth/<target>-.../            # GT manifest + audit (dev-set targets)
```

---

## Partition registrations (2026-11-15) — `target-partition.json`

Authoritative partition is [`target-partition.json`](target-partition.json) (owner decision 2026-11-15); this table only indexes it.
`tree_digest = sha256("git-tree-sha1:" + git tree id)` from commit metadata (no corpus access).

| Key | Partition | Labels | Notes |
| --- | --- | --- | --- |
| `djangoat-082c88b` (Contrast-Security-OSS/DjanGoat, Django) | `heldout_frozen` | RealVuln v3.0.0 third-party (52 vuln / 6 FP traps), outside the worktree (0700) | Source never opened; only label metadata/counts read |
| `dvpwa-a1d8f89` (anxolerd/dvpwa, aiohttp) | `heldout_frozen` | RealVuln v3.0.0 third-party (23 / 4), outside the worktree (0700) | Source never opened |
| `dvga-a961308` (DVGA) | `heldout_reserved` | none yet (requires `heldout-registration-v2`) | 2026-11-07 reservation formalized; preserved for a final confirmatory run |
| `restaurant-d32d099` (RESTaurant) | `heldout_reserved` | none | 2026-11-07 alternate; test-file-name leak recorded |
| `vulnpy-b81885e` | `dev` | self-authored v3 manifest | dev set |
| `benchmarkpython-f129148` (OWASP BenchmarkPython v0.1) | `dev` | `expectedresults-0.1.csv` (1,230 cases) | sanitizer / FP-control development |

### RepoPairBench subset (2026-11-16, owner decision)

Source: DREA / RepoPairBench (`github.com/huhusmang/DREA` @ `f858c49a`, 100 Python CVE vuln/fix function pairs, 2021–2025). Registered: the
**51 pairs from 38 projects whose Python code is 1–20 MB** (repos > 20 MB excluded for Joern cost). Two snapshots per pair
(`-v` = parent of the fixing commit, `-f` = fixing commit), keys `rpb-<project>-<sha8>-<v|f>`. Project-level split
`sha256("rpb-partition-20261116:" + owner/repo) % 3 == 0` → `dev`: **14 projects / 19 pairs**; otherwise `heldout_frozen`: **24 projects / 32 pairs**.
Dev projects: `Clinical-Genomics/scout`, `binary-husky/gpt_academic`, `bmaltais/kohya_ss`, `dpgaspar/Flask-AppBuilder`, `facebookresearch/ParlAI`, `frappe/lms`, `goauthentik/authentik`, `horilla-opensource/horilla`, `kovidgoyal/kitty`, `materialsproject/pymatgen`, `octoprint/octoprint`, `pdm-project/pdm`, `piccolo-orm/piccolo`, `pytorchlightning/pytorch-lightning`.
Exposure: only project name, repo URL, fixing commit, parent commit, tree ids and GitHub size metadata were read; no function labels
(`vuln_data`), CVE ids or repository content were opened. The dataset clone lives under `/var/tmp/oc-heldout` (masked from the LLM clean room).

Held-out runs go only through `heldout-eval-manifest-v1` (`heldout-manifests/HM-<id>.json`, committed with pinned arms before
the first corpus or label access).

## PyGoat — role: **held-out** (generalization)

| Pillar | Value |
| --- | --- |
| **Snapshot** | `github.com/adeyosemanputra/pygoat` @ `2aa4cc14f251e4a780e94e200aed6b36a5b15c21` (acquisition.json; the report `revision` field `740a1495` is the OpenCheck registration revision, NOT PyGoat's commit) |
| **Ground truth** | Access-controlled `opencheck-label-manifest-v1`, built by an isolated label worker, scored by an isolated harness; ~20 known vulns. **Not in the working tree by design** (anti-overfitting: analysis actors never see label content). Referenced only by digest. |
| **Stage I (static)** | v7/v8 paired held-out source-review, luna medium. Verdict **NOT_IMPROVED** (mapped recall v7 0.70 / v8 0.65; ECP precision 1.0 both). Phase A adapter → 52 admitted / 13 runtime-representable survivors. Raw: `results/pygoat/pygoat-static-source-review-v8-vs-v7-luna-medium-h1/` (`v7/ v8/ evaluation.json`). |
| **Stage II (dynamic)** | 2026-11-09 zero-risk luna-loopback verification of the 13 survivors. Hand-authored **12/13 CONFIRMED** (s13 CWE-79 = static FP, Jinja autoescape). luna-autonomous **9/13** (recall 9/12 on the exploitable; FP correctly rejected). Raw: `.../stage-ii-dynamic-verification-20261109-r1/`. Experiment rows: PyGoat section of `docs/development/experiments/README.md`. |
| **Notes** | PyGoat labs RETURN the trigger result (reflected/leaked/secret), so black-box dynamic confirmation is broadly possible (12/13). Echoey by design — overstates DAST reach vs real code. |

## VulnPy — role: **dev set** (exploratory, NOT generalization)

| Pillar | Value |
| --- | --- |
| **Snapshot** | `~/vulnpy` @ `b81885e58283a3449b578d20c20557aff637e5ea` (multi-framework vulnerable web library; triggers in `src/vulnpy/trigger/`, apps in `apps/`). |
| **Ground truth** | `results/ground-truth/vulnpy-source-path-v3/manifest.json` — `vulnpy-source-path-ground-truth-v3`: 51 findings / 20 counterexamples / 550 witnesses / 64 seeds. **Self-authored** (`evidence_kind=SOURCE_REVIEW`, `target_execution_performed=false`, author Codex — NOT an independent/official answer key). Structural validity: `validate_vulnpy_ground_truth_v3` → ok, digest intact. Independent audit (`audit-20261103/static-validity-review.md`): 29 CONFIRMED_STATIC_CONDITIONAL / 19 INSUFFICIENT_EVIDENCE / 0 INVALID / 0 DUPLICATE (+3 XXE NOT_ESTABLISHED) → **~46% conditional/insufficient**; SSRF canonicalized (13 source sinks → 2 findings). |
| **Stage I (static)** | v8 profile, r9 measurement (2026-11-06), luna medium. vs GT: **39 TP / 14 FP → precision 0.736, recall 0.8125 (39/48)**, verdict IMPROVED vs r8. 35 runtime-representable survivors / 8 classes. Raw: `results/vulnpy/vulnpy-static-source-review-v8-luna-medium-20261106-r1/` (`analysis/ r9-evaluation.json`). |
| **Stage II (dynamic)** | 2026-11-09 zero-risk luna-autonomous verification. **4/8 classes CONFIRMED** (xss reflection + cmdi/code-exec/deser RCE markers); the other 4 (sqli/pt/xxe/ssrf) are **UNOBSERVABLE** — VulnPy triggers discard the sink result (blind), so black-box power is zero there. **Instrumentation (IAST) run 2026-11-09 resolves all 4**: an in-container `sitecustomize` sink probe confirms tainted input reaches sqlite execute / open / etree.fromstring / urlopen (ssrf neutralized) → CONFIRMED_BY_INSTRUMENTATION. Combined = 4/8 black-box + 4/4 instrumentation = 8/8 runtime-confirmed. Raw: `.../stage-ii-dynamic-verification-20261109-r1/` + `.../stage-ii-instrumentation-20261109-r1/`. |
| **Graph gap-check (Joern)** | 2026-11-09: built a Joern CPG (`pysrc2cpg`, 41 files, 238 KB) to test which Python-ast Stage I breaks the real DDG closes. **Intra-sink closure/HOF chains → CLOSED (7/7)**: `do_*(param)` → inner closure / `_execute(db_func)→db_func(cursor)` → dangerous call connects via `reachableByFlows` for sqli/cmdi/xxe/pt. **Route→trigger dynamic dispatch → STILL BROKEN (0 e2e flows), correctly**: `get_trigger` returns `getattr(module, "do_"+computed_name)`, unresolvable by any static engine; coincides with the dashed-red inferred edge + UNOBSERVABLE→IAST boundary. Raw: `results/vulnpy/vulnpy-joern-cpg-gapcheck-20261109-r1/`. |
| **Notes** | VulnPy triggers EXECUTE but do NOT return results (only xss/raw reflects) → the blind-sink contrast that motivated the three-verdict taxonomy (CONFIRMED / REFUTED / UNOBSERVABLE). The GT's conditional/self-authored nature means "39 detected / 26% FP" is a **structural source-review match, not demonstrated exploits**. |

---

## DVNA — role: **PoC / exploratory** (JavaScript, multi-language adapter feasibility)

| Pillar | Value |
| --- | --- |
| **Snapshot** | `github.com/appsecco/dvna` (Damn Vulnerable NodeJS Application; Express + Sequelize). Shallow clone, source only (no node_modules/vendor assets). |
| **Ground truth** | None constructed (PoC). Vulnerabilities are self-evident intentional sinks in `core/appHandler.js`. |
| **Stage I (static)** | **Via Joern, not Python ast** — the multi-language adapter PoC. `joern-parse` (jssrc2cpg) → CPG → one CPGQL adapter query → projection (14 methods, 302 call-edges) + 12 source→sink dataflows / 3 distinct candidates (CWE-78 req.body.address→exec, CWE-89 req.body.login→sequelize.query, CWE-94 req.body.eqn→eval). luna source-review: 3/3 RETAIN HIGH. Raw: `results/dvna/dvna-joern-jssrc-stage-i-20261109-r1/`. Design note: `docs/development/joern-multilang-stage-i-poc.md`. |
| **Stage II (dynamic)** | Not run (PoC scope was Stage I language-portability). |
| **Notes** | Proves a JS repo can be analyzed Stage-I end-to-end without a hand-written JS parser: Joern (community-maintained, multi-language) generates the graph; OpenCheck writes one CPGQL adapter. PoC only — not the wired SourceReviewV4 contract, no ground truth, not a generalization claim. |

## Verdict taxonomy & method-applicability (shared)

Dynamic verdicts are three, not two (spec amendment 2026-11-09,
`docs/references/stage2-legacy/heldout-dynamic-verification/detailed-spec.md`):
`CONFIRMED` (attack-induced observable) / `REFUTED` (observable surface, payloads failed — the only
dynamic-FP case) / `UNOBSERVABLE` (sink runs but no black-box observable — zero information, never an FP).
Method applicability: clean dataflow → static suffices; ambiguous + observable → black-box dynamic;
ambiguous + unobservable → host instrumentation (IAST). Black-box recall/precision is defined over the
observable subset only.
