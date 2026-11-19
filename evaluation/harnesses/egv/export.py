"""Exports (spec §4.6): canonical-scorer rows and Semgrep-format JSON (CONFIRMED only)."""

from __future__ import annotations


def scorer_rows(results: list[dict]) -> dict:
    return {
        "results": [
            {"method": r["claim"]["function"], "loc": f"{r['claim']['file']}:{r['claim']['line']}", "verdict": r["verdict"]}
            for r in results
        ]
    }


def semgrep_json(results: list[dict], tool: str = "egv") -> dict:
    out = []
    for r in results:
        if r["verdict"] != "CONFIRMED":
            continue
        c = r["claim"]
        out.append(
            {
                "check_id": f"{tool}/{c['cwe']}",
                "path": c["file"],
                "start": {"line": c["line"]},
                "end": {"line": c["line"]},
                "extra": {
                    "message": f"{c['vuln_class']}: {c['sink']['code']} ({r.get('evidence_grade', '')})",
                    "severity": "high",
                    "metadata": {"cwe": [c["cwe"]], "evidence_grade": r.get("evidence_grade")},
                },
            }
        )
    return {"results": out, "errors": []}
