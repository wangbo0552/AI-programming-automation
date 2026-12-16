#!/usr/bin/env python3
"""Merge E2E case results and evidence into a Markdown/JSON report.

Results format (JSON): either a list of cases or {"title": ..., "cases": [...]}.
JSON Lines input (--results-jsonl) accepts one case object per line.
Each case: id, status (pass|fail|skip|blocked), optional layer, expected,
actual, classification (product|environment|expected), evidence, notes.
When classification is omitted it is derived from the status: blocked ->
environment, skip -> expected, pass/fail -> product.

Exit codes: 0 PASS, 1 FAIL, 2 usage, 3 BLOCKED (no failures, but blocked
cases) or SKIP (no cases, or no case passed). A run where every case was
skipped is not a pass unless --allow-all-skip is given.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import sys
import time
from pathlib import Path

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_SKIP = 3

STATUSES = {"pass", "fail", "skip", "blocked"}
DEFAULT_CLASSIFICATIONS = {
    "pass": "product",
    "fail": "product",
    "skip": "expected",
    "blocked": "environment",
}


def _normalize(results: dict | list) -> tuple[str, list[dict]]:
    if isinstance(results, list):
        return "e2e", results
    if not isinstance(results, dict):
        raise ValueError("results must be a list or an object")
    cases = results.get("cases", [])
    if not isinstance(cases, list):
        raise ValueError("'cases' must be a list")
    return str(results.get("title", "e2e")), cases


def _normalize_case(case: dict, index: int) -> dict:
    if not isinstance(case, dict):
        raise ValueError("case %d must be an object" % index)
    case_id = str(case.get("id") or "case-%d" % (index + 1))
    status = str(case.get("status", "")).lower()
    if status not in STATUSES:
        raise ValueError("case %s has invalid status %r" % (case_id, status))
    evidence = case.get("evidence", []) or []
    if isinstance(evidence, str):
        evidence = [evidence]
    explicit_classification = str(case.get("classification", "") or "").strip().lower()
    classification = explicit_classification or DEFAULT_CLASSIFICATIONS[status]
    return {
        "id": case_id,
        "title": str(case.get("title", "")),
        "layer": str(case.get("layer", "")),
        "status": status,
        "classification": classification,
        "classification_source": (
            "explicit" if explicit_classification else "default"
        ),
        "expected": str(case.get("expected", "")),
        "actual": str(case.get("actual", "")),
        "evidence": [str(item) for item in evidence],
        "notes": str(case.get("notes", "")),
        "duration_ms": int(case.get("duration_ms", 0) or 0),
    }


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _evidence_index(directory: Path, excludes: list[str] | None = None) -> list[dict]:
    if not directory.is_dir():
        return []
    patterns = list(excludes or [])
    items = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(directory).as_posix()
        if any(fnmatch.fnmatch(relative, pattern) for pattern in patterns):
            continue
        items.append({"path": relative, "size": path.stat().st_size})
    return items


def _load_results_jsonl(path: Path) -> list[dict]:
    cases = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except ValueError as exc:
            raise ValueError("line %d: %s" % (line_number, exc))
        if not isinstance(item, dict):
            raise ValueError("line %d: case must be an object" % line_number)
        cases.append(item)
    return cases


def _write_markdown(
    out: Path,
    title: str,
    source: str,
    cases: list[dict],
    totals: dict,
    evidence: list[dict],
    warnings: list[str],
) -> None:
    lines = [
        "# Test report - %s" % title,
        "",
        "- generated: %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
        "- source: `%s`" % source,
        "- totals: %(total)d total, %(pass)d pass, %(fail)d fail, "
        "%(skip)d skip, %(blocked)d blocked" % totals,
    ]
    for warning in warnings:
        lines.append("- warning: %s" % warning)
    lines.extend(
        [
            "",
            "## Cases",
            "",
            "| id | layer | status | classification | expected | actual | evidence |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for case in cases:
        evidence_text = ", ".join("`%s`" % item for item in case["evidence"])
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s |"
            % (
                _cell(case["id"]),
                _cell(case["layer"]),
                case["status"].upper(),
                _cell(case["classification"]),
                _cell(case["expected"]),
                _cell(case["actual"]),
                _cell(evidence_text),
            )
        )

    failures = [case for case in cases if case["status"] == "fail"]
    if failures:
        lines.extend(["", "## Failures", ""])
        for case in failures:
            lines.append(
                "- **%s** (%s): expected `%s`, actual `%s`. %s"
                % (
                    case["id"],
                    case["classification"],
                    case["expected"],
                    case["actual"],
                    case["notes"],
                )
            )

    blocked = [case for case in cases if case["status"] == "blocked"]
    if blocked:
        lines.extend(["", "## Blocked", ""])
        for case in blocked:
            lines.append(
                "- **%s** (%s): %s %s"
                % (case["id"], case["classification"], case["actual"], case["notes"])
            )

    if evidence:
        lines.extend(["", "## Evidence", ""])
        for item in evidence:
            lines.append("- `%s` (%d bytes)" % (item["path"], item["size"]))

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a Markdown/JSON report from E2E case results."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--results", help="results JSON file")
    source.add_argument(
        "--results-jsonl",
        help="results JSON Lines file (one case object per line)",
    )
    parser.add_argument("--out-dir", required=True, help="report output directory")
    parser.add_argument("--evidence-dir", help="index evidence files under this directory")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="omit evidence paths matching this glob (repeatable)",
    )
    parser.add_argument("--title", help="override the report title")
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="treat an empty case list as PASS instead of SKIP",
    )
    parser.add_argument(
        "--allow-all-skip",
        action="store_true",
        help="treat a run with zero passed cases as PASS instead of SKIP",
    )
    args = parser.parse_args(argv)

    results_path = Path(args.results) if args.results else Path(args.results_jsonl)
    if not results_path.is_file():
        print("missing results: %s" % results_path, file=sys.stderr)
        return EXIT_USAGE
    try:
        if args.results_jsonl:
            inferred_title = "e2e"
            raw_cases = _load_results_jsonl(results_path)
        else:
            raw = json.loads(results_path.read_text(encoding="utf-8-sig"))
            inferred_title, raw_cases = _normalize(raw)
        cases = [
            _normalize_case(case, index) for index, case in enumerate(raw_cases)
        ]
    except (OSError, ValueError) as exc:
        print("invalid results: %s" % exc, file=sys.stderr)
        return EXIT_USAGE

    title = args.title or inferred_title
    totals = {"total": len(cases), "pass": 0, "fail": 0, "skip": 0, "blocked": 0}
    for case in cases:
        totals[case["status"]] += 1

    warnings = []
    if totals["total"] == 0:
        if args.allow_empty:
            status = "PASS"
            exit_code = EXIT_PASS
            warnings.append("no cases; --allow-empty was given")
        else:
            status = "SKIP"
            exit_code = EXIT_SKIP
    elif totals["fail"]:
        status = "FAIL"
        exit_code = EXIT_FAIL
    elif totals["blocked"]:
        status = "BLOCKED"
        exit_code = EXIT_BLOCKED
    elif totals["pass"] == 0:
        if args.allow_all_skip:
            status = "PASS"
            exit_code = EXIT_PASS
            warnings.append("no case passed; --allow-all-skip was given")
        else:
            status = "SKIP"
            exit_code = EXIT_SKIP
            warnings.append(
                "no case passed (%d skipped); result is SKIP, "
                "pass --allow-all-skip to accept" % totals["skip"]
            )
    else:
        status = "PASS"
        exit_code = EXIT_PASS

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    evidence = (
        _evidence_index(Path(args.evidence_dir), args.exclude)
        if args.evidence_dir
        else []
    )
    _write_markdown(
        out_dir / "report.md",
        title,
        str(results_path),
        cases,
        totals,
        evidence,
        warnings,
    )
    payload = {
        "title": title,
        "status": status,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": str(results_path),
        "totals": totals,
        "warnings": warnings,
        "cases": cases,
        "evidence": evidence,
    }
    (out_dir / "report.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(
        "cases: %(total)d | pass: %(pass)d | fail: %(fail)d | "
        "skip: %(skip)d | blocked: %(blocked)d" % totals
    )
    for warning in warnings:
        print("warning: %s" % warning)
    print("report: %s" % (out_dir / "report.md"))
    print("RESULT: %s" % status)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
