#!/usr/bin/env python3
"""Validate ai-feature-flow delivery artifacts.

Checks the filled-in baseline.md, plan.md and ledger.md under the workspace
directory (default: <repo>/.claude/ai). The parser is line-oriented and
matches the templates; it is intentionally not a general Markdown parser.

Phases:
  plan      baseline and plan are structurally complete
  delivery  additionally requires every plan task and manual acceptance item
            to be closed, and the ledger review provenance/findings to be
            filled and independent

Warnings do not fail the run unless --strict is given.
Exit codes: 0 PASS, 1 FAIL, 2 usage/config.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

PLACEHOLDER_RE = re.compile(r"<[^<>]*>")
CHECKBOX_RE = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.*)$")
UNFILLED_VALUES = {"", "-", "--", "—", "todo", "tbd", "pending", "..."}
HEADER_FIRST_CELLS = {"#", "no", "id", "file", "path"}
ACCEPTED_RE = re.compile(r"accepted by|risk acceptor|风险接受", re.IGNORECASE)
NO_FINDINGS_RE = re.compile(r"未发现|no findings|no defect|none", re.IGNORECASE)


def _clean(value: str) -> str:
    value = (value or "").strip()
    if len(value) >= 2 and value.startswith("`") and value.endswith("`"):
        value = value[1:-1].strip()
    return value


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _unfilled(value: str) -> bool:
    value = _clean(value)
    if value.lower() in UNFILLED_VALUES:
        return True
    return bool(PLACEHOLDER_RE.search(value))


def _section(text: str, heading: str) -> str | None:
    pattern = r"^##\s+%s\s*$" % re.escape(heading)
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        return None
    start = match.end()
    following = re.search(r"^##\s+", text[start:], re.MULTILINE)
    end = start + following.start() if following else len(text)
    return text[start:end]


def _bullets(section: str) -> list[str]:
    items = []
    for line in section.splitlines():
        match = re.match(r"^\s*[-*]\s+(.*)$", line)
        if match:
            items.append(match.group(1).strip())
    return items


def _bullet_fields(section: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for item in _bullets(section):
        if ":" not in item:
            continue
        key, value = item.split(":", 1)
        fields[key.strip().lower()] = value.strip()
    return fields


def _table_rows(section: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells:
            continue
        if all(re.fullmatch(r":?-{2,}:?", cell or "") for cell in cells):
            continue
        rows.append(cells)
    if rows and rows[0][0].strip().lower() in HEADER_FIRST_CELLS:
        rows = rows[1:]
    return rows


def _checkboxes(section: str) -> list[dict]:
    items = []
    for line in section.splitlines():
        match = CHECKBOX_RE.match(line)
        if match:
            items.append(
                {
                    "checked": match.group(1).lower() == "x",
                    "text": match.group(2).strip(),
                }
            )
    return items


def _has_content(section: str) -> bool:
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("|") or stripped.startswith("#"):
            continue
        if not _unfilled(stripped):
            return True
    return False


def _filled_bullets(section: str) -> tuple[list[str], list[str]]:
    filled = []
    empty = []
    for item in _bullets(section):
        if _unfilled(item):
            empty.append(item)
        else:
            filled.append(item)
    return filled, empty


def _status(value: str) -> str:
    low = _clean(value).lower()
    for status in ("done", "doing", "todo", "blocked", "skipped"):
        if low.startswith(status):
            return status
    return low


def _model_part(value: str) -> str:
    text = _clean(value)
    if "/" in text:
        text = text.split("/", 1)[0]
    return text.strip().lower()


def _finding_verified(value: str) -> bool:
    low = _clean(value).lower()
    if _unfilled(value):
        return False
    if low in {"no", "none", "n/a", "false", "unverified", "pending"}:
        return False
    return not low.startswith(
        ("no ", "not ", "false ", "unverified", "pending")
    )


def _finding_disposition(value: str) -> bool:
    low = _clean(value).lower()
    if _unfilled(value):
        return False
    return not low.startswith(("todo", "pending"))


def _default_dir() -> Path:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        root = result.stdout.strip()
        if root:
            return Path(root) / ".claude" / "ai"
    except OSError:
        pass
    return Path.cwd() / ".claude" / "ai"


class Checker:
    def __init__(self, directory: Path, phase: str, strict: bool):
        self.directory = directory
        self.phase = phase
        self.strict = strict
        self.checks: list[dict] = []

    def add(self, check_id: str, status: str, message: str) -> None:
        self.checks.append({"id": check_id, "status": status, "message": message})

    def ok(self, check_id: str, message: str) -> None:
        self.add(check_id, "PASS", message)

    def warn(self, check_id: str, message: str) -> None:
        self.add(check_id, "WARN", message)

    def fail(self, check_id: str, message: str) -> None:
        self.add(check_id, "FAIL", message)

    def result(self) -> str:
        statuses = {item["status"] for item in self.checks}
        if "FAIL" in statuses:
            return "FAIL"
        if self.strict and "WARN" in statuses:
            return "FAIL"
        return "PASS"

    def _read(self, name: str) -> str | None:
        prefix = name.split(".", 1)[0]
        path = self.directory / name
        if not path.is_file():
            self.fail("%s.file" % prefix, "missing artifact: %s" % path)
            return None
        try:
            return path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            self.fail("%s.file" % prefix, "cannot read %s (%s)" % (path, exc))
            return None

    def _log_exists(self, value: str) -> bool:
        path = Path(value)
        candidates = [path] if path.is_absolute() else [
            self.directory / path,
            self.directory.parent.parent / path,
        ]
        return any(candidate.is_file() for candidate in candidates)

    def check_baseline(self) -> None:
        text = self._read("baseline.md")
        if text is None:
            return

        section = _section(text, "Baseline verification")
        if section is None:
            self.fail(
                "baseline.verification",
                "missing section: ## Baseline verification",
            )
        else:
            fields = _bullet_fields(section)
            # Accept the older labels used by 0.2.x workspaces.
            if "cases / assertions" not in fields and "tests" in fields:
                fields["cases / assertions"] = fields["tests"]
            if "log path" not in fields and "log" in fields:
                fields["log path"] = fields["log"]
            required = (
                ("command", "command"),
                ("exit code", "exit code"),
                ("cases / assertions", "cases / assertions"),
                ("known red", "known red"),
                ("log path", "log path"),
            )
            for key, label in required:
                value = fields.get(key, "")
                slug = _slug(key)
                if _unfilled(value):
                    self.fail(
                        "baseline.%s" % slug,
                        "missing or unfilled: %s" % label,
                    )
                elif key == "exit code":
                    continue
                else:
                    self.ok("baseline.%s" % slug, "%s present" % label)

            exit_value = _clean(fields.get("exit code", ""))
            leading = re.match(r"^`?([01])`?(?:\s|$)", exit_value)
            if leading:
                exit_value = leading.group(1)
            if exit_value and exit_value not in {"0", "1"}:
                self.fail(
                    "baseline.exit_code",
                    "exit code must be 0 or 1, got %r" % exit_value,
                )
            elif exit_value:
                self.ok("baseline.exit_code", "exit code %s" % exit_value)
            cases_value = _clean(fields.get("cases / assertions", ""))
            if (
                cases_value
                and not _unfilled(cases_value)
                and not re.search(r"\d", cases_value)
                and "n/a" not in cases_value.lower()
            ):
                self.warn(
                    "baseline.cases",
                    "cases / assertions has no number: %r" % cases_value,
                )
            log_value = _clean(fields.get("log path", ""))
            if log_value and not _unfilled(log_value) and not self._log_exists(log_value):
                self.warn(
                    "baseline.log",
                    "log path does not exist: %s" % log_value,
                )

        contract = _section(text, "Behavior contract (must not change)")
        if contract is None:
            self.fail(
                "baseline.contract",
                "missing section: ## Behavior contract (must not change)",
            )
        else:
            filled, empty = _filled_bullets(contract)
            if not filled:
                self.fail("baseline.contract", "behavior contract is unfilled")
            else:
                self.ok(
                    "baseline.contract",
                    "%d contract item(s) recorded" % len(filled),
                )
            if empty:
                self.warn(
                    "baseline.contract.placeholders",
                    "%d unfilled contract bullet(s)" % len(empty),
                )

        whitelist = _section(text, "Module boundary whitelist")
        if whitelist is None:
            self.fail(
                "baseline.whitelist",
                "missing section: ## Module boundary whitelist",
            )
        else:
            filled, empty = _filled_bullets(whitelist)
            if not filled:
                self.fail("baseline.whitelist", "module whitelist is unfilled")
            else:
                self.ok(
                    "baseline.whitelist",
                    "%d whitelist item(s) recorded" % len(filled),
                )
            if empty:
                self.warn(
                    "baseline.whitelist.placeholders",
                    "%d unfilled whitelist bullet(s)" % len(empty),
                )

        probes = _section(text, "Real-data probes (read-only)")
        if probes is None or not _has_content(probes):
            self.warn(
                "baseline.probes",
                "no real-data probe record; acceptable only if the change has no data/config surface",
            )

    def check_plan(self) -> None:
        text = self._read("plan.md")
        if text is None:
            return

        goal = _section(text, "Goal")
        if goal is None or not _has_content(goal):
            self.fail("plan.goal", "missing or unfilled: ## Goal")
        else:
            self.ok("plan.goal", "goal recorded")

        scope = _section(text, "Scope / non-goals")
        if scope is None:
            self.fail("plan.scope", "missing section: ## Scope / non-goals")
        else:
            fields = _bullet_fields(scope)
            for key, label in (("in scope", "in scope"), ("non-goals", "non-goals")):
                if _unfilled(fields.get(key, "")):
                    self.fail("plan.scope", "missing or unfilled: %s" % label)
                else:
                    self.ok("plan.scope.%s" % key.replace(" ", "_"), "%s recorded" % label)

        frozen = _section(text, "Frozen interfaces")
        if frozen is None:
            self.fail("plan.interfaces", "missing section: ## Frozen interfaces")
        else:
            filled, empty = _filled_bullets(frozen)
            if not filled:
                self.fail("plan.interfaces", "frozen interfaces are unfilled")
            else:
                self.ok(
                    "plan.interfaces",
                    "%d frozen interface item(s) recorded" % len(filled),
                )
            if empty:
                self.warn(
                    "plan.interfaces.placeholders",
                    "%d unfilled interface bullet(s)" % len(empty),
                )

        tasks_section = _section(text, "Tasks")
        if tasks_section is None:
            self.fail("plan.tasks", "missing section: ## Tasks")
        else:
            rows = _table_rows(tasks_section)
            if not rows:
                self.fail("plan.tasks", "no task rows")
            else:
                open_tasks = []
                malformed = 0
                for row in rows:
                    if len(row) < 4:
                        malformed += 1
                        continue
                    task = row[1]
                    command = row[2]
                    status = _status(row[3])
                    if _unfilled(task):
                        self.fail(
                            "plan.tasks.%s" % (row[0] or "?"),
                            "task description is unfilled",
                        )
                    if _unfilled(command):
                        self.fail(
                            "plan.tasks.%s.command" % (row[0] or "?"),
                            "test / verification command is unfilled",
                        )
                    if status not in {"done", "doing", "todo", "blocked", "skipped"}:
                        self.warn(
                            "plan.tasks.%s.status" % (row[0] or "?"),
                            "unknown status %r" % row[3],
                        )
                    if self.phase == "delivery" and status != "done":
                        open_tasks.append(row[0] or task)
                if malformed:
                    self.fail(
                        "plan.tasks.malformed",
                        "%d task row(s) do not have 4 columns" % malformed,
                    )
                if open_tasks:
                    self.fail(
                        "plan.tasks.open",
                        "%d task(s) not done: %s"
                        % (len(open_tasks), ", ".join(open_tasks)),
                    )
                elif not malformed:
                    self.ok(
                        "plan.tasks",
                        "%d task(s) recorded%s"
                        % (
                            len(rows),
                            "; all done" if self.phase == "delivery" else "",
                        ),
                    )

        acceptance = _section(text, "Manual acceptance")
        if acceptance is None:
            self.fail("plan.acceptance", "missing section: ## Manual acceptance")
        else:
            boxes = _checkboxes(acceptance)
            if not boxes:
                self.fail("plan.acceptance", "no checklist items")
            else:
                open_items = [
                    item["text"]
                    for item in boxes
                    if not item["checked"] and not ACCEPTED_RE.search(item["text"])
                ]
                if self.phase == "delivery" and open_items:
                    self.fail(
                        "plan.acceptance.open",
                        "%d acceptance item(s) open: %s"
                        % (len(open_items), "; ".join(open_items)),
                    )
                else:
                    self.ok(
                        "plan.acceptance",
                        "%d acceptance item(s) recorded%s"
                        % (
                            len(boxes),
                            "; all closed" if self.phase == "delivery" else "",
                        ),
                    )

        risks = _section(text, "Risks")
        risk_rows = _table_rows(risks) if risks is not None else []
        filled_risks = [
            row
            for row in risk_rows
            if not all(_clean(cell).lower() in UNFILLED_VALUES for cell in row)
        ]
        if not filled_risks:
            self.warn("plan.risks", "no risk register recorded")

    def check_ledger(self) -> None:
        text = self._read("ledger.md")
        if text is None:
            return

        tasks_section = _section(text, "Tasks")
        if tasks_section is None:
            self.fail("ledger.tasks", "missing section: ## Tasks")
        else:
            rows = _table_rows(tasks_section)
            if not rows:
                self.fail("ledger.tasks", "no ledger task rows")
            else:
                malformed = 0
                for row in rows:
                    if len(row) < 5:
                        malformed += 1
                        continue
                    if _unfilled(row[1]):
                        self.fail(
                            "ledger.tasks.%s" % (row[0] or "?"),
                            "ledger task description is unfilled",
                        )
                    if _unfilled(row[3]):
                        self.fail(
                            "ledger.tasks.%s.evidence" % (row[0] or "?"),
                            "ledger task evidence is unfilled",
                        )
                    if _unfilled(row[4]):
                        self.fail(
                            "ledger.tasks.%s.status" % (row[0] or "?"),
                            "ledger task status is unfilled",
                        )
                if malformed:
                    self.fail(
                        "ledger.tasks.malformed",
                        "%d ledger task row(s) do not have 5 columns" % malformed,
                    )
                elif rows:
                    self.ok("ledger.tasks", "%d ledger task(s) recorded" % len(rows))

        provenance = _section(text, "Review provenance")
        if provenance is None:
            self.fail("ledger.provenance", "missing section: ## Review provenance")
        else:
            fields = _bullet_fields(provenance)
            implementer = fields.get("implementer model / session", "")
            reviewer = fields.get("reviewer model / session", "")
            review_date = fields.get("review date", "")
            review_input = fields.get("review input", "")
            provenance_failed = False
            for key, label, value in (
                ("implementer", "implementer model / session", implementer),
                ("reviewer", "reviewer model / session", reviewer),
                ("date", "review date", review_date),
                ("input", "review input", review_input),
            ):
                if _unfilled(value):
                    self.fail(
                        "ledger.provenance.%s" % key,
                        "missing or unfilled: %s" % label,
                    )
                    provenance_failed = True
            if "pending" in _clean(reviewer).lower():
                self.fail(
                    "ledger.provenance.reviewer",
                    "reviewer is still pending",
                )
                provenance_failed = True
            implementer_model = _model_part(implementer)
            reviewer_model = _model_part(reviewer)
            if (
                implementer_model
                and reviewer_model
                and implementer_model == reviewer_model
            ):
                self.fail(
                    "ledger.provenance.independent",
                    "implementer and reviewer use the same model: %s"
                    % implementer_model,
                )
                provenance_failed = True
            elif (
                implementer_model
                and reviewer_model
                and not provenance_failed
            ):
                self.ok(
                    "ledger.provenance",
                    "implementer %s / reviewer %s"
                    % (implementer_model, reviewer_model),
                )

        findings = _section(text, "Review findings")
        if findings is None:
            self.fail("ledger.findings", "missing section: ## Review findings")
        else:
            rows = _table_rows(findings)
            if not rows:
                if NO_FINDINGS_RE.search(findings):
                    self.ok("ledger.findings", "no findings recorded")
                else:
                    self.warn(
                        "ledger.findings",
                        "no finding rows and no 'none' note",
                    )
            else:
                malformed = 0
                for row in rows:
                    if len(row) < 5:
                        malformed += 1
                        continue
                    if row[2].lower() not in {"critical", "important", "minor"}:
                        self.warn(
                            "ledger.findings.%s.severity" % (row[0] or "?"),
                            "unknown severity %r" % row[2],
                        )
                    if not _finding_verified(row[3]):
                        self.fail(
                            "ledger.findings.%s.verified" % (row[0] or "?"),
                            "finding is not verified: %r" % row[3],
                        )
                    if not _finding_disposition(row[4]):
                        self.fail(
                            "ledger.findings.%s.disposition" % (row[0] or "?"),
                            "finding disposition is unfilled or pending",
                        )
                if malformed:
                    self.fail(
                        "ledger.findings.malformed",
                        "%d finding row(s) do not have 5 columns" % malformed,
                    )
                elif rows:
                    self.ok(
                        "ledger.findings",
                        "%d finding(s) verified and disposed" % len(rows),
                    )

        deviations = _section(text, "Deviations")
        if deviations is None:
            self.warn("ledger.deviations", "missing section: ## Deviations")
        else:
            rows = _table_rows(deviations)
            for row in rows:
                if len(row) < 4:
                    self.fail(
                        "ledger.deviations.malformed",
                        "deviation row does not have 4 columns",
                    )
                    continue
                if all(_clean(cell).lower() in UNFILLED_VALUES for cell in row):
                    continue
                if _unfilled(row[3]):
                    self.fail(
                        "ledger.deviations.approver",
                        "deviation for %r has no approver" % row[0],
                    )

        metrics = _section(text, "Metrics (Phase 6)")
        if metrics is None:
            self.warn("ledger.metrics", "missing section: ## Metrics (Phase 6)")
        else:
            fields = _bullet_fields(metrics)
            if not any(not _unfilled(value) for value in fields.values()):
                self.warn("ledger.metrics", "metrics are not filled yet")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate ai-feature-flow baseline, plan and ledger artifacts."
    )
    parser.add_argument(
        "--dir",
        help="workspace directory (default: <repo>/.claude/ai)",
    )
    parser.add_argument(
        "--phase",
        choices=("plan", "delivery"),
        default="delivery",
        help="plan checks structure only; delivery also requires closed gates",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="treat warnings as failures",
    )
    parser.add_argument("--json-out", help="write machine-readable results")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    directory = Path(args.dir) if args.dir else _default_dir()
    if not directory.is_dir():
        print("missing workspace directory: %s" % directory, file=sys.stderr)
        return EXIT_USAGE

    checker = Checker(directory, args.phase, args.strict)
    checker.check_baseline()
    checker.check_plan()
    if args.phase == "delivery":
        checker.check_ledger()

    for item in checker.checks:
        print("[%s] %s: %s" % (item["status"], item["id"], item["message"]))

    status = checker.result()
    payload = {
        "status": status,
        "phase": args.phase,
        "strict": bool(args.strict),
        "directory": str(directory),
        "checks": checker.checks,
    }
    if args.json_out:
        out = Path(args.json_out)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            print("cannot write json-out %s: %s" % (out, exc), file=sys.stderr)
            return EXIT_USAGE

    print("RESULT: %s" % status)
    return EXIT_PASS if status == "PASS" else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
