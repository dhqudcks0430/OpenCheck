# Injection — playbook

> Reasoning guidance for the **injection** domain, sent to the Analysis agent after the harness and the threat
> model. Class-general: it names no target repository or expected answer. The threat model supplies the machine
> idioms (source/sink/sanitizer regexes) that seed the floor; this playbook is how to *reason* about a flow.

## The class

An **injection** is an **untrusted value reaching an interpreter through a channel it was not meant to control**.
The claim kind is `taint_flow`: a *source* (attacker-controlled input) flows, without an effective neutralizing
step, into a *sink* that interprets the value — a SQL query, a shell command, evaluated code, a template, a path,
a redirect target, a deserializer. SQL injection (CWE-89) is the worked example below; the same shape covers the
family — only the source/sink/sanitizer idioms change:

| Family member | CWE | Sink interprets the value as | Channel that matters |
| --- | --- | --- | --- |
| SQL injection | CWE-89 | a SQL statement | the query-string argument |
| Command injection | CWE-78 | a shell command | the command string / `shell=True` |
| Code injection | CWE-94 | evaluated code | the `eval`/`exec`/`compile` argument |
| Deserialization | CWE-502 | an object graph | the serialized bytes |
| Open redirect | CWE-601 | a navigation target | the redirect URL |

## Attack structure

The attack is a **path** over the Security Evidence Graph (node/edge kinds, 결정사항 §5.1): an attacker value enters
at a trust boundary and reaches an interpreter with **no effective neutralizing control on the way**.

```
Entrypoint ──CALL──▶ … ──CALL──▶ InputSource ──DATAFLOW──▶ … ──DATAFLOW──▶ SensitiveOperation
   (route/CLI/          (request/body/            (assign, call, concat,        (the interpreter:
    parser/hook)         env/file/IPC)             format = flow_support)         execute/eval/system/…)
                                     └─ no enforcing SecurityControl (sanitizer / bound-parameter) on this path ─┘
```

- **Shape family:** `path` (presence). The vulnerability is a flow that **exists**, so it can be read in the code —
  unlike the absence shapes (authz `missing_control`, logic `invariant_violation`).
- **Predicate (what makes it vulnerable):** a `DATAFLOW` path carries the `InputSource` value into the
  `SensitiveOperation`'s interpreting argument **and** no `SecurityControl` on that path neutralizes it (no
  parameter binding, no escaping, no allowlist). Present flow + absent sanitizer.
- **Edges and grade ceiling:** every edge on the path is the agent's own reading of the code and is marked
  `llm_inferred` — including a hop it infers across dynamic dispatch, an ORM wrapper or an out-of-scope callee. The
  highest grade is therefore **INFERRED**. No path found → no candidate (never a claim of safety).
- **Footprint (족적) the agent records as evidence:** the `witness_edges` it followed (`{from, to, provenance}`,
  file:line = `CodeEvidence`) and the three `cited_loci` roles below. The footprint graph *is* the evidence — a
  reviewer re-walks it; the Evidence Verifier checks each cited `CodeEvidence` against the snapshot.

> **Not a contract.** This structure is reasoning guidance. The Evidence Verifier only checks that each citation
> matches the snapshot; whether the flow is real and unneutralized is judged by the agents (Analysis proposes,
> Critique tries to refute) and finally by Stage 2. Writing the shape here does not by itself prove it.

## How to trace a flow

1. **Find the source.** Use the threat model's `source_idioms` to locate attacker-controlled values (request
   parameters, headers, body, query/form fields, CLI args, environment). An idiom match is a *hint* — confirm the
   value is actually attacker-reachable in this code, not a constant or an internal value.
2. **Follow the value to a sink.** Trace assignments, calls, returns, concatenation and formatting, and record each
   step as an `llm_inferred` edge. If you read the whole path to the sink's interpreting argument, grade
   **INFERRED**. If the path breaks at dynamic dispatch, an ORM wrapper, framework plumbing or a callee outside the
   read scope, **infer** the missing edge (also `llm_inferred`); grade **INFERRED** if the inference is well
   supported by the code you read, otherwise **AGENT_PROPOSED** with the gap in `unresolved`.
3. **Confirm the sink channel.** The dangerous argument differs per sink — do **not** assume "the first argument":
   - `cursor.execute` / `executemany` / `connection|engine|session.execute`: the **query string** argument.
   - Django `Model.objects.raw(...)` / `RawSQL(...)`: the first argument.
   - Django `.extra(where=[...], select={...})`: the **keyword** arguments carry the SQL.
   - SQLAlchemy `text(...)`: the string argument — but `text()` is **construction only**; it is a sink **only if
     its result is consumed by an execute path**. An unused `text()` is not a sink.
   - Command: `os.system`, `subprocess.*` with `shell=True`, `os.popen` — the command string.
   - Code: `eval`, `exec`, `compile` — the evaluated argument.

## What to cite

For a `taint_flow` claim, cite one locus for each required role:
- `entry_locus` — where the attacker-controlled value enters the flow.
- `sink_locus` — the sink call **and** the position of the tainted interpreting argument.
- `flow_support` — the connecting step(s) (assignment, call, return, concatenation, formatting).

## Common false positives — exclude these

- **Parameterized queries.** If the value reaches the sink as a *bound parameter* (`execute(sql, params)`, a
  `:name` / `%s` placeholder plus a params argument) rather than through string concatenation, it is **not**
  vulnerable — the value never joins the SQL text. The Critique agent will look for exactly this; if the tainted
  value travels a parameter-binding channel (not the statement body), the hypothesis does not stand.
- **Safe ORM methods** (`.filter(col=val)`, `.get(pk=val)`): the value never becomes SQL text — no flow.
- **Construction without execution** (building a `text()` / `RawSQL` and never running it): not a sink.
- **Sanitized / typed values**: an idiom like `int(...)` or an explicit bind is a *hint* of safety, not proof —
  judge the actual channel, and if a neutralizing step genuinely applies, do not raise the candidate.

## Grading and honesty

All edges are `llm_inferred` and the highest grade is `INFERRED`: the cited code shows the
source→interpreting-argument path. A plausible-but-unsubstantiated flow is `AGENT_PROPOSED` with the gap stated in
`unresolved`. Presence-based: if you find no path, emit no candidate —
never a claim of safety.
