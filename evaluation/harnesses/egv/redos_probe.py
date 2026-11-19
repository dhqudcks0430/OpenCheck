"""Isolated ReDoS timing probe (spec §4.3, §7-2). Run as: python3 -I -S redos_probe.py <json-arg>.

Executes ONLY the given regex pattern with the standard ``re`` engine on generated attack strings and
prints JSON lines. Never imports or reads target code. The parent applies rlimits, a new session,
mandatory network isolation and a wall-clock timeout (process-group kill).
Arg: {"pattern", "flags", "api", "prefix", "pump", "suffix", "ns": [int], "repeats": int}
Output lines: {"t": [[n, min_seconds], ...]} after each n, then {"accepted": bool} for prefix-accepting APIs.
"""

import json
import re
import resource
import sys
import time

PREFIX_ACCEPTING = ("match", "search", "findall", "finditer", "sub", "subn", "split")


def _call(compiled, api, s):
    if api == "finditer":
        return list(compiled.finditer(s))
    if api in ("sub", "subn"):
        return getattr(compiled, api)("", s)
    return getattr(compiled, api)(s)


def main() -> None:
    arg = json.loads(sys.argv[1])
    resource.setrlimit(resource.RLIMIT_CPU, (arg["cpu_s"], arg["cpu_s"] + 1))  # self-imposed before any matching
    resource.setrlimit(resource.RLIMIT_AS, (arg["as_bytes"], arg["as_bytes"]))
    compiled = re.compile(arg["pattern"], arg.get("flags", 0))
    api = arg["api"]
    out = []
    last = ""
    for n in arg["ns"]:
        last = arg["prefix"] + arg["pump"] * n + arg["suffix"]
        best = None
        for _ in range(arg.get("repeats", 3)):
            t0 = time.perf_counter()
            _call(compiled, api, last)
            dt = time.perf_counter() - t0
            best = dt if best is None else min(best, dt)
        out.append([n, round(best, 6)])
        print(json.dumps({"t": out}), flush=True)  # progressive: the parent keeps the last line on timeout
    if api in PREFIX_ACCEPTING:
        # Forced rejection is impossible when the first attempt at the attack position already succeeds.
        m = compiled.match(last) if api == "match" else compiled.search(last)
        print(json.dumps({"accepted": bool(m is not None and m.start() <= len(arg["prefix"]))}), flush=True)


if __name__ == "__main__":
    main()
