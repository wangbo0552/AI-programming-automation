#!/usr/bin/env python3
"""Convert a uia_smoke.ps1 -Report JSON file into e2e_report cases.json.

Step mapping:
  OK / PASS  -> pass(product)
  SKIP       -> skip(expected)
  FAIL       -> fail(product)
  BLOCKED    -> blocked(environment)
  anything   -> fail(product) with a note

If the report's result is FAIL but no step failed, or BLOCKED but no step was
blocked, a synthetic case is added so the conversion cannot silently turn the
run into a pass or drop the environment block.
Exit codes: 0 converted, 2 usage/parse.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_USAGE = 2

STATUS_MAP = {
    "OK": ("pass", "product"),
    "PASS": ("pass", "product"),
    "SKIP": ("skip", "expected"),
    "FAIL": ("fail", "product"),
    "ERROR": ("fail", "product"),
    "BLOCKED": ("blocked", "environment"),
}


def _cases_from_steps(steps: list, evidence: list[str]) -> list[dict]:
    cases = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            cases.append(
                {
                    "id": "step-%d" % (index + 1),
                    "title": "invalid step",
                    "layer": "ui",
                    "status": "fail",
                    "classification": "product",
                    "expected": "step object",
                    "actual": "step is not an object",
                    "evidence": list(evidence),
                }
            )
            continue
        raw_status = str(step.get("status", "")).upper()
        status, classification = STATUS_MAP.get(
            raw_status, ("fail", "product")
        )
        step_index = step.get("index") or (index + 1)
        case_id = "step-%s" % step_index
        if any(case["id"] == case_id for case in cases):
            case_id = "%s-%d" % (case_id, index + 1)
        notes = []
        if raw_status not in STATUS_MAP:
            notes.append("unexpected status %r" % step.get("status"))
        if step.get("time"):
            notes.append("time %s" % step["time"])
        cases.append(
            {
                "id": case_id,
                "title": str(step.get("label") or step.get("action") or case_id),
                "layer": "ui",
                "status": status,
                "classification": classification,
                "expected": str(step.get("action", "step succeeds")),
                "actual": str(step.get("detail", raw_status)),
                "evidence": list(evidence),
                "notes": "; ".join(notes),
            }
        )
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert a UI Automation smoke report to e2e cases.json."
    )
    parser.add_argument("--report", required=True, help="uia_smoke.ps1 -Report JSON")
    parser.add_argument("--out", required=True, help="cases.json output path")
    parser.add_argument("--title", help="report title")
    parser.add_argument(
        "--evidence",
        action="append",
        default=[],
        help="evidence path to attach to every case (repeatable)",
    )
    args = parser.parse_args(argv)

    report_path = Path(args.report)
    if not report_path.is_file():
        print("missing report: %s" % report_path, file=sys.stderr)
        return EXIT_USAGE
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print("invalid report: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(payload, dict):
        print("invalid report: expected an object", file=sys.stderr)
        return EXIT_USAGE

    steps = payload.get("steps", [])
    if not isinstance(steps, list):
        print("invalid report: 'steps' must be a list", file=sys.stderr)
        return EXIT_USAGE

    evidence = [str(item) for item in args.evidence]
    evidence.append(report_path.as_posix())
    cases = _cases_from_steps(steps, evidence)

    result = str(payload.get("result", "")).upper()
    if result == "FAIL" and not any(case["status"] == "fail" for case in cases):
        cases.append(
            {
                "id": "report-result",
                "title": "UI smoke report result",
                "layer": "ui",
                "status": "fail",
                "classification": "product",
                "expected": "report PASS",
                "actual": "report FAIL with no failed step",
                "evidence": evidence,
                "notes": "synthetic failure from report.result",
            }
        )
    if result == "BLOCKED" and not any(
        case["status"] == "blocked" for case in cases
    ):
        cases.append(
            {
                "id": "report-result",
                "title": "UI smoke report result",
                "layer": "ui",
                "status": "blocked",
                "classification": "environment",
                "expected": "report PASS",
                "actual": "report BLOCKED with no blocked step",
                "evidence": evidence,
                "notes": "synthetic block from report.result",
            }
        )

    title = args.title or "UI smoke (%s)" % report_path.name
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"title": title, "cases": cases}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print("cases: %d -> %s" % (len(cases), out))
    print("RESULT: OK")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
