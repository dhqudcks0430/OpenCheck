# Insecure configuration — playbook

> Reasoning guidance for the **config** domain, sent to the Analysis agent after the harness and threat model.
> Class-general; names no target. Claim kind: `insecure_config` — a **presence** claim about an effective
> configuration value.

## The class

**Insecure application / deploy configuration** (CWE-16, CWE-319, CWE-489, CWE-614, CWE-295): a framework or
deployment setting whose **effective value** is a dangerous literal — debug enabled in production, cleartext
transport, an exposed admin/console, an insecure-cookie flag, disabled certificate verification.

## How to reason

1. Within the settings file globs, anchor each **setting locus** and determine its **effective literal** — the
   last assignment / override that wins.
2. If the effective value matches an `insecure_value`, raise a candidate. The grade depends on how deterministically
   the setting's application is established.

## What to cite

`setting_locus` (where the setting name is set) and `value_locus` (where the effective value is).

## Grading

- `OBSERVED` (max = HIGH): the effective literal matches an insecure value **and** its application condition
  (see the TLS note) is deterministically satisfied.
- `AGENT_PROPOSED`: the effective value is not statically determinable (a runtime override), or the role/condition
  is unclear.
- A value that positively matches a known **safe** value does not stand (an unregistered/unknown value is *not*
  automatically safe → `AGENT_PROPOSED`, not a claim of safety).

## TLS note — avoid a false HIGH

Do **not** judge an effective TLS policy from a PROTOCOL constant's spelling alone: `PROTOCOL_SSLv23` /
`PROTOCOL_TLS` mean "negotiate the best version" and are **not** vulnerable by themselves. The real danger signals
are an **explicit pin to an old version** (`SSLv3` / `TLSv1` / `TLSv1_1`) and **disabled verification**. But
`CERT_NONE` / `check_hostname=False` / `verify=False` are vulnerable only in a **client role** (outbound, verifying
a server) → `OBSERVED`; a **server socket** usually does not require a client certificate (ordinary server-auth
TLS) and is not a violation. If the role (client/server, mTLS requirement) is statically unclear, do not raise to
`OBSERVED` — use `AGENT_PROPOSED`. An old-version pin is `OBSERVED` regardless of role.

## Common false positives — exclude

Runtime env overrides (`DEBUG = os.environ.get(...)`) — effective value undetermined → `AGENT_PROPOSED`;
dev/test-only settings files (not prod) — adjust severity/applicability by file context; commented-out or dead
code. Entry may be module-level.
