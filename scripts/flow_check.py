#!/usr/bin/env python3
"""Validate ai-feature-flow delivery artifacts.

Checks the filled-in baseline.md, plan.md and ledger.md under the workspace
directory (default: <repo>/.claude/ai). Tier 1 workspaces use tier1.md.
The parser is line-oriented and matches the templates; it is intentionally
not a general Markdown parser.

Modes:
  --phase plan      baseline and plan are structurally complete
  --phase delivery  additionally requires every plan task and manual acceptance
                    item to be closed, and the ledger review provenance/findings
                    to be filled; model diversity is recorded, not required
  --tier 1          validate tier1.md only (small changes)
  --status          print a compact "where am I / what next" summary

Tier 1 risk flags (data/concurrency/contract/security) require a filled
## Review; a missing review is a warning, or a failure with --strict.

Optional verification:
  --check-git       verify commit hashes in baseline.md and ledger.md exist
  --check-review    read the reviewer transcript and verify it matches the
                    ledger's recorded reviewer model
  --behavior-base   baseline ref for the behavior diff summary (default:
                    origin/main); tier 2 delivery summarizes behavior_diff.py
                    public-api/header/large/base-changed flags

Utility modes:
  --tier 1 --init   create a tier1.md skeleton when it does not exist
  --archive         move baseline/plan/ledger/tier1 into history/<stamp>-<slug>/

Warnings do not fail the run unless --strict is given.
Exit codes: 0 PASS, 1 FAIL, 2 usage/config. --status exits 0 when the
workspace can be read, even when the delivery gates are not ready.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

SCHEMA_VERSION = "1"
PLACEHOLDER_RE = re.compile(r"<[^<>]*>")
CHECKBOX_RE = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.*)$")
COMMIT_RE = re.compile(r"\b([0-9a-fA-F]{7,40})\b")
UNFILLED_VALUES = {"", "-", "--", "—", "todo", "tbd", "pending", "..."}
HEADER_FIRST_CELLS = {"#", "no", "id", "file", "path"}
ACCEPTED_RE = re.compile(r"accepted by|risk acceptor|风险接受", re.IGNORECASE)
NO_FINDINGS_RE = re.compile(r"未发现|no findings|no defect|none", re.IGNORECASE)
TRUTHY_VALUES = {"yes", "true", "1", "y", "required"}
RISK_FLAGS = ("data", "concurrency", "contract", "security")
TIER1_SKELETON = """---
schema: 1
artifact: tier1
tier: 1
---

# Tier 1 change — `<short title>`

## Change

- What: `<one or two sentences>`
- Why: `<user-visible reason>`
- Files: `<paths>`

## Targeted verification

- Command: `<targeted test command>`
- Exit code: `<0 | 1>`
- Cases / assertions: `<n> / <n>`
- Log path: `<path>`

## Risk flags

- data: `no`
- concurrency: `no`
- contract: `no`
- security: `no`
- Notes: `none`

## Behavior changes

- Behavior: `<none | user-visible contract, error timing or error-code change>`
- Compatibility: `<impact on existing data, packages or old versions>`

## Test evidence

- Report path: `<test-runs/.../report.md, or n/a>`
- Real-data coverage: `<yes/no + fixture scale vs claimed scenario, or n/a>`

## Review

Required when any risk flag above is `yes`.

- Reviewer / model: `<name / model>`
- Findings: `<none | finding + file:line>`
- Result: `<pass | fixed>`

## Review delta

Required when code changes after the focused review.

- Changes after review: `<none | change + file:line + delta review result>`

## Risk / rollback

- Risk: `<what could break>`
- Rollback: `<revert commit / restore command>`

## Commit

- Commit: `<sha or suggested commit message>`
"""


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


def _display(value: str) -> str:
    return "?" if _unfilled(value) else _clean(value)


def _truthy(value: str) -> bool:
    return _clean(value).lower() in TRUTHY_VALUES


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip().lower()] = _clean(value)
    return {}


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


def _models_equivalent(left: str, right: str) -> bool:
    left = left.strip().lower()
    right = right.strip().lower()
    if not left or not right:
        return False
    return left == right or left in right or right in left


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
    def __init__(
        self,
        directory: Path,
        phase: str,
        strict: bool,
        tier: int = 2,
        check_git: bool = False,
        check_review: bool = False,
        behavior_base: str | None = None,
    ):
        self.directory = directory
        self.phase = phase
        self.strict = strict
        self.tier = tier
        self.check_git = check_git
        self.check_review = check_review
        self.behavior_base = behavior_base
        self.checks: list[dict] = []
        self.meta: dict[str, dict[str, str]] = {}
        self.summary: dict = {
            "tier": tier,
            "schema": {},
            "baseline": {},
            "plan": {},
            "ledger": {},
            "tier1": {},
            "blocking": [],
        }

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
        self.summary["blocking"] = [
            item for item in self.checks if item["status"] == "FAIL"
        ]
        if "FAIL" in statuses:
            return "FAIL"
        if self.strict and "WARN" in statuses:
            return "FAIL"
        return "PASS"

    def _read(self, name: str, artifact: str) -> str | None:
        prefix = name.split(".", 1)[0]
        path = self.directory / name
        if not path.is_file():
            self.fail("%s.file" % prefix, "missing artifact: %s" % path)
            return None
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            self.fail("%s.file" % prefix, "cannot read %s (%s)" % (path, exc))
            return None

        meta = _frontmatter(text)
        self.meta[name] = meta
        schema = meta.get("schema")
        self.summary["schema"][artifact] = schema or "missing"
        if schema is None:
            self.warn(
                "%s.schema" % prefix,
                "missing schema frontmatter; add schema: %s" % SCHEMA_VERSION,
            )
        elif schema != SCHEMA_VERSION:
            self.fail(
                "%s.schema" % prefix,
                "unsupported schema %r (expected %s)" % (schema, SCHEMA_VERSION),
            )
        declared = meta.get("artifact")
        if declared is None:
            self.warn(
                "%s.artifact" % prefix,
                "missing artifact frontmatter; add artifact: %s" % artifact,
            )
        elif declared != artifact:
            self.fail(
                "%s.artifact" % prefix,
                "artifact is %r, expected %r" % (declared, artifact),
            )
        return text

    def _repo_root(self) -> Path:
        return self.directory.parent.parent

    def _git(self, *args: str) -> subprocess.CompletedProcess | None:
        try:
            return subprocess.run(
                ["git", "-C", str(self._repo_root()), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError:
            return None

    def _commit_exists(self, token: str) -> bool | None:
        result = self._git("cat-file", "-e", token + "^{commit}")
        if result is None:
            return None
        return result.returncode == 0

    def _resolve(self, value: str) -> Path | None:
        path = Path(value)
        candidates = [path] if path.is_absolute() else [
            self.directory / path,
            self.directory.parent.parent / path,
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    def _log_exists(self, value: str) -> bool:
        return self._resolve(value) is not None

    def _commit_token(self, value: str) -> str | None:
        match = COMMIT_RE.search(_clean(value))
        return match.group(1) if match else None

    def _check_commit(self, check_id: str, value: str, label: str) -> None:
        token = self._commit_token(value)
        if token is None:
            self.warn(check_id, "%s has no commit hash: %r" % (label, value))
            return
        exists = self._commit_exists(token)
        if exists is None:
            self.warn(check_id, "cannot run git to verify %s" % token)
        elif exists:
            self.ok(check_id, "%s commit exists: %s" % (label, token))
        else:
            self.fail(check_id, "%s commit not found: %s" % (label, token))

    def _reviewer_models(self, path: Path) -> set[str]:
        models: set[str] = set()
        try:
            handle = path.open(encoding="utf-8-sig", errors="replace")
        except OSError:
            return models
        with handle:
            for line in handle:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                message = obj.get("message") or {}
                model = message.get("model") or obj.get("model")
                if model:
                    models.add(str(model).strip().lower())
        return models

    def check_baseline(self) -> None:
        text = self._read("baseline.md", "baseline")
        if text is None:
            return

        repo = _section(text, "Repository state")
        repo_fields = _bullet_fields(repo) if repo is not None else {}
        base_ref = _clean(repo_fields.get("base ref / commit", ""))
        branch = _clean(repo_fields.get("branch", ""))
        self.summary["baseline"].update(
            {"base": _display(base_ref), "branch": _display(branch)}
        )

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
            self.summary["baseline"].update(
                {
                    "exit": _display(exit_value),
                    "cases": _display(cases_value),
                    "known_red": _display(fields.get("known red", "")),
                    "log": _display(log_value),
                }
            )

        if self.check_git and base_ref:
            self._check_commit("baseline.base_commit", base_ref, "base ref / commit")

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
        text = self._read("plan.md", "plan")
        if text is None:
            return

        declared_tier = self.meta.get("plan.md", {}).get("tier")
        if declared_tier:
            self.summary["tier"] = declared_tier
            if declared_tier not in {"1", "2"}:
                self.warn(
                    "plan.tier",
                    "unexpected tier %r (expected 1 or 2)" % declared_tier,
                )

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
                    self.ok("plan.scope.%s" % _slug(key), "%s recorded" % label)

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
                done_count = 0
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
                    if status == "done":
                        done_count += 1
                    else:
                        open_tasks.append(row[0] or task)
                if malformed:
                    self.fail(
                        "plan.tasks.malformed",
                        "%d task row(s) do not have 4 columns" % malformed,
                    )
                if self.phase == "delivery" and open_tasks:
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
                self.summary["plan"].update(
                    {
                        "tasks": len(rows),
                        "done": done_count,
                        "open": open_tasks,
                    }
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
                self.summary["plan"].update(
                    {
                        "acceptance": len(boxes),
                        "acceptance_open": len(open_items),
                    }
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
        text = self._read("ledger.md", "ledger")
        if text is None:
            return

        tasks_section = _section(text, "Tasks")
        commits: list[str] = []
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
                    token = self._commit_token(row[2])
                    if token:
                        commits.append(token)
                if malformed:
                    self.fail(
                        "ledger.tasks.malformed",
                        "%d ledger task row(s) do not have 5 columns" % malformed,
                    )
                elif rows:
                    self.ok("ledger.tasks", "%d ledger task(s) recorded" % len(rows))
                self.summary["ledger"]["tasks"] = len(rows)

        if self.check_git:
            if not commits:
                self.warn(
                    "ledger.commits",
                    "no commit hashes recorded in the ledger",
                )
            else:
                missing = [
                    token for token in commits
                    if self._commit_exists(token) is False
                ]
                if missing:
                    self.fail(
                        "ledger.commits",
                        "commit(s) not found: %s" % ", ".join(missing),
                    )
                elif self._commit_exists(commits[0]) is None:
                    self.warn(
                        "ledger.commits",
                        "cannot run git to verify %d commit(s)" % len(commits),
                    )
                else:
                    self.ok(
                        "ledger.commits",
                        "%d commit(s) verified" % len(commits),
                    )

        provenance = _section(text, "Review provenance")
        if provenance is None:
            self.fail("ledger.provenance", "missing section: ## Review provenance")
        else:
            fields = _bullet_fields(provenance)
            implementer = fields.get("implementer model / session", "")
            reviewer = fields.get("reviewer model / session", "")
            review_date = fields.get("review date", "")
            review_input = fields.get("review input", "")
            reviewer_agent = fields.get("reviewer agent / transcript", "")
            provenance_failed = False
            for key, label, value in (
                ("implementer", "implementer model / session", implementer),
                ("reviewer", "reviewer model / session", reviewer),
                ("date", "review date", review_date),
                ("input", "review input", review_input),
                ("agent", "reviewer agent / transcript", reviewer_agent),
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
                and _models_equivalent(implementer_model, reviewer_model)
                and not provenance_failed
            ):
                self.ok(
                    "ledger.provenance",
                    "implementer and reviewer use the same model: %s "
                    "(allowed; independence relies on a separate context and "
                    "reviewer transcript)" % implementer_model,
                )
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
            self.summary["ledger"].update(
                {
                    "implementer": _display(implementer),
                    "reviewer": _display(reviewer),
                }
            )

            if self.check_review:
                if _unfilled(reviewer_agent):
                    self.fail(
                        "ledger.review",
                        "reviewer transcript is required by --check-review",
                    )
                else:
                    path = self._resolve(_clean(reviewer_agent))
                    if path is None:
                        self.fail(
                            "ledger.review",
                            "reviewer transcript not found: %s"
                            % _clean(reviewer_agent),
                        )
                    else:
                        models = self._reviewer_models(path)
                        if not models:
                            self.fail(
                                "ledger.review",
                                "cannot extract a model from %s" % path,
                            )
                        elif not reviewer_model:
                            self.fail(
                                "ledger.review",
                                "cannot compare transcript to a missing reviewer model",
                            )
                        elif any(
                            _models_equivalent(reviewer_model, model)
                            for model in models
                        ):
                            self.ok(
                                "ledger.review",
                                "reviewer transcript matches ledger reviewer model: %s"
                                % ", ".join(sorted(models)),
                            )
                        else:
                            self.fail(
                                "ledger.review",
                                "reviewer transcript model does not match ledger "
                                "reviewer model %s: %s"
                                % (reviewer_model, ", ".join(sorted(models))),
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
                self.summary["ledger"]["findings"] = 0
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
                self.summary["ledger"]["findings"] = len(rows)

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

        open_items = _section(text, "Open items")
        open_count = 0
        if open_items is not None:
            open_count = len(
                [item for item in _bullets(open_items) if not _unfilled(item)]
            )
        self.summary["ledger"]["open_items"] = open_count

        metrics = _section(text, "Metrics (Phase 6)")
        if metrics is None:
            self.warn("ledger.metrics", "missing section: ## Metrics (Phase 6)")
        else:
            fields = _bullet_fields(metrics)
            if not any(not _unfilled(value) for value in fields.values()):
                self.warn("ledger.metrics", "metrics are not filled yet")

    def check_tier1(self) -> None:
        text = self._read("tier1.md", "tier1")
        if text is None:
            return

        change = _section(text, "Change")
        if change is None or not _has_content(change):
            self.fail("tier1.change", "missing or unfilled: ## Change")
        else:
            self.ok("tier1.change", "change recorded")

        section = _section(text, "Targeted verification")
        if section is None:
            self.fail(
                "tier1.verification",
                "missing section: ## Targeted verification",
            )
        else:
            fields = _bullet_fields(section)
            for key in ("command", "exit code", "cases / assertions", "log path"):
                if _unfilled(fields.get(key, "")):
                    self.fail(
                        "tier1.%s" % _slug(key),
                        "missing or unfilled: %s" % key,
                    )
                else:
                    self.ok("tier1.%s" % _slug(key), "%s present" % key)
            exit_value = _clean(fields.get("exit code", ""))
            leading = re.match(r"^`?([01])`?(?:\s|$)", exit_value)
            if leading:
                exit_value = leading.group(1)
            if exit_value and exit_value not in {"0", "1"}:
                self.fail(
                    "tier1.exit_code",
                    "exit code must be 0 or 1, got %r" % exit_value,
                )
            log_value = _clean(fields.get("log path", ""))
            if log_value and not _unfilled(log_value) and not self._log_exists(log_value):
                self.warn("tier1.log", "log path does not exist: %s" % log_value)
            self.summary["tier1"].update(
                {
                    "exit": _display(exit_value),
                    "log": _display(log_value),
                }
            )

        risk = _section(text, "Risk / rollback")
        if risk is None or not _has_content(risk):
            self.warn(
                "tier1.risk",
                "no risk / rollback note; acceptable only for trivial changes",
            )

        risk_flags = _section(text, "Risk flags")
        active_risks: list[str] = []
        risk_value = "?"
        if risk_flags is None:
            self.warn(
                "tier1.risk_flags",
                "missing section: ## Risk flags (legacy tier1.md)",
            )
        else:
            fields = _bullet_fields(risk_flags)
            for key in RISK_FLAGS:
                value = _clean(fields.get(key, ""))
                if _unfilled(value):
                    self.warn(
                        "tier1.risk_flags.%s" % key,
                        "missing or unfilled: %s risk flag" % key,
                    )
                elif _truthy(value):
                    active_risks.append(key)
            risk_value = ",".join(active_risks) or "none"
            if active_risks:
                review = _section(text, "Review")
                if review is None or not _has_content(review):
                    self.warn(
                        "tier1.review",
                        "risk flags %s require ## Review"
                        % ", ".join(active_risks),
                    )
                else:
                    review_fields = _bullet_fields(review)
                    for key in ("reviewer / model", "findings", "result"):
                        if _unfilled(review_fields.get(key, "")):
                            self.warn(
                                "tier1.review.%s" % _slug(key),
                                "missing or unfilled: %s" % key,
                            )
                    result_value = _clean(review_fields.get("result", "")).lower()
                    if "fixed" in result_value:
                        delta = _section(text, "Review delta")
                        delta_fields = (
                            _bullet_fields(delta) if delta is not None else {}
                        )
                        if _unfilled(delta_fields.get("changes after review", "")):
                            self.warn(
                                "tier1.review_delta",
                                "review result is fixed; record post-review changes "
                                "in ## Review delta (or state none)",
                            )
        self.summary["tier1"]["risk"] = risk_value

        commit = _section(text, "Commit")
        commit_fields = _bullet_fields(commit) if commit is not None else {}
        commit_value = commit_fields.get("commit", "")
        if _unfilled(commit_value):
            self.fail("tier1.commit", "missing or unfilled: commit")
        elif self.check_git:
            self._check_commit("tier1.commit", commit_value, "commit")
        self.summary["tier1"]["commit"] = _display(commit_value)

    def check_behavior_diff(self) -> None:
        script = self.directory / "behavior_diff.py"
        if not script.is_file():
            self.ok("behavior.diff", "skipped: behavior_diff.py not found")
            return
        base = self.behavior_base or "origin/main"
        probe = self._git("rev-parse", "--verify", "--quiet", "%s^{commit}" % base)
        if probe is None or probe.returncode != 0:
            self.ok("behavior.diff", "skipped: baseline ref %s not found" % base)
            return
        try:
            result = subprocess.run(
                [sys.executable, str(script), "--base", base],
                cwd=str(self._repo_root()),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            self.warn("behavior.diff", "cannot run behavior_diff.py (%s)" % exc)
            return
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().splitlines()
            self.ok(
                "behavior.diff",
                "skipped: %s" % (detail[0] if detail else "no merge-base"),
            )
            return
        flagged: list[str] = []
        interesting = {"public-api", "header", "large", "base-changed"}
        for line in result.stdout.splitlines():
            if not line.startswith("| `"):
                continue
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) < 4:
                continue
            path = cells[0].strip("`")
            hits = [
                flag.strip()
                for flag in cells[3].split(",")
                if flag.strip() in interesting
            ]
            if hits:
                flagged.append("%s (%s)" % (path, ",".join(hits)))
        if flagged:
            shown = "; ".join(flagged[:8])
            more = "" if len(flagged) <= 8 else "; ... %d more" % (len(flagged) - 8)
            self.warn(
                "behavior.diff",
                "%d file(s) need caller/behavior audit: %s%s"
                % (len(flagged), shown, more),
            )
        else:
            self.ok("behavior.diff", "no public-api/header/large/base-changed flags")

    def check_workspace_diff(self) -> None:
        probe = self._git("rev-parse", "--is-inside-work-tree")
        if probe is None or probe.returncode != 0:
            return
        result = self._git("diff", "HEAD", "--check")
        if result is not None and result.returncode != 0:
            stderr = (result.stderr or "").lower()
            if "ambiguous argument 'head'" in stderr or "unknown revision" in stderr:
                result = self._git("diff", "--check")
        if result is None:
            return
        if result.returncode == 0:
            self.ok("git.diff-check", "git diff --check clean")
            return
        lines = [
            line.strip()
            for line in (result.stdout + "\n" + result.stderr).splitlines()
            if line.strip()
        ]
        detail = lines[0] if lines else "whitespace error"
        self.fail("git.diff-check", "git diff --check failed: %s" % detail)

    def print_status(self) -> None:
        status = self.result()
        print("workspace: %s" % self.directory)
        print("tier: %s" % self.summary.get("tier", "?"))
        schema = self.summary.get("schema", {})
        if schema:
            print(
                "schema: %s"
                % ", ".join(
                    "%s=%s" % (name, value) for name, value in sorted(schema.items())
                )
            )
        if self.tier == 1:
            tier1 = self.summary.get("tier1", {})
            print(
                "tier1: exit %s | commit %s | risk %s"
                % (
                    tier1.get("exit", "?"),
                    tier1.get("commit", "?"),
                    tier1.get("risk", "?"),
                )
            )
        else:
            baseline = self.summary.get("baseline", {})
            if baseline:
                print(
                    "baseline: %s | exit %s | cases %s | known red %s"
                    % (
                        baseline.get("base", "?"),
                        baseline.get("exit", "?"),
                        baseline.get("cases", "?"),
                        baseline.get("known_red", "?"),
                    )
                )
            else:
                print("baseline: missing")
            plan = self.summary.get("plan", {})
            if plan:
                print(
                    "plan: %d/%d done | acceptance %d/%d closed"
                    % (
                        plan.get("done", 0),
                        plan.get("tasks", 0),
                        plan.get("acceptance", 0) - plan.get("acceptance_open", 0),
                        plan.get("acceptance", 0),
                    )
                )
                open_tasks = plan.get("open", [])
                if open_tasks:
                    print("  open tasks: %s" % ", ".join(open_tasks[:12]))
            else:
                print("plan: missing")
            ledger = self.summary.get("ledger", {})
            if ledger:
                print(
                    "ledger: %d tasks | reviewer %s | findings %d | open items %d"
                    % (
                        ledger.get("tasks", 0),
                        ledger.get("reviewer", "?"),
                        ledger.get("findings", 0),
                        ledger.get("open_items", 0),
                    )
                )
            else:
                print("ledger: missing")

        blocking = self.summary.get("blocking", [])
        if status == "FAIL" and blocking:
            print("delivery: NOT READY (%d blocking)" % len(blocking))
            for item in blocking[:6]:
                print("  - %s: %s" % (item["id"], item["message"]))
            if len(blocking) > 6:
                print("  - ... %d more" % (len(blocking) - 6))
            print("next: %s" % blocking[0]["message"])
        elif status == "FAIL":
            warnings = [
                item for item in self.checks if item["status"] == "WARN"
            ]
            print("delivery: NOT READY (warnings treated as failures)")
            for item in warnings[:6]:
                print("  - %s: %s" % (item["id"], item["message"]))
            print("next: resolve warnings or rerun without --strict")
        else:
            print("delivery: READY")
            print("next: run full verification, then deliver")


def _tier1_template() -> str:
    candidate = Path(__file__).resolve().parent.parent / "templates" / "tier1.md"
    if candidate.is_file():
        try:
            return candidate.read_text(encoding="utf-8")
        except OSError:
            pass
    return TIER1_SKELETON


def init_tier1(directory: Path) -> int:
    path = directory / "tier1.md"
    if path.exists():
        print("tier1.md already exists: %s" % path, file=sys.stderr)
        return EXIT_USAGE
    try:
        path.write_text(_tier1_template(), encoding="utf-8", newline="\n")
    except OSError as exc:
        print("cannot write %s: %s" % (path, exc), file=sys.stderr)
        return EXIT_USAGE
    print("created: %s" % path)
    print(
        "next: fill ## Change, ## Targeted verification and ## Commit, "
        "then run flow_check.py --tier 1"
    )
    return EXIT_PASS


def _archive_slug(directory: Path, override: str | None) -> str:
    source = override or ""
    if not source:
        for name in ("plan.md", "ledger.md", "tier1.md", "baseline.md"):
            path = directory / name
            if not path.is_file():
                continue
            try:
                lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                if not line.startswith("# "):
                    continue
                title = line[2:].strip()
                title = re.sub(
                    r"^(?:Plan|Ledger|Baseline|Tier 1 change)\s*[—\-:：]*\s*",
                    "",
                    title,
                )
                source = title
                break
            if source:
                break
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", source).strip("-").lower()
    slug = re.sub(r"-{2,}", "-", slug)[:40].strip("-")
    return slug


def archive_artifacts(directory: Path, override: str | None = None) -> int:
    names = [
        name
        for name in ("baseline.md", "plan.md", "ledger.md", "tier1.md")
        if (directory / name).is_file()
    ]
    if not names:
        print("nothing to archive in %s" % directory, file=sys.stderr)
        return EXIT_USAGE
    stamp = time.strftime("%Y%m%d-%H%M%S")
    slug = _archive_slug(directory, override)
    folder = "%s-%s" % (stamp, slug) if slug else stamp
    target = directory / "history" / folder
    try:
        target.mkdir(parents=True, exist_ok=False)
        for name in names:
            shutil.move(str(directory / name), str(target / name))
    except OSError as exc:
        print("archive failed: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    print("archived: %s -> %s" % (", ".join(names), target))
    return EXIT_PASS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate ai-feature-flow baseline, plan, ledger or tier1 artifacts."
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
        "--tier",
        choices=("1", "2"),
        default=None,
        help="artifact set: tier 1 uses tier1.md, tier 2 uses baseline/plan/ledger (default: auto-detect)",
    )
    parser.add_argument(
        "--behavior-base",
        default="origin/main",
        help="baseline ref for the behavior diff summary (default: origin/main)",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="create a tier1.md skeleton (requires --tier 1)",
    )
    parser.add_argument(
        "--archive",
        action="store_true",
        help="move workspace artifacts into history/<stamp>-<slug>/",
    )
    parser.add_argument(
        "--archive-name",
        help="slug override used by --archive",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="print a compact status and next action (exit 0 when readable)",
    )
    parser.add_argument(
        "--check-git",
        action="store_true",
        help="verify commit hashes in baseline.md and ledger.md",
    )
    parser.add_argument(
        "--check-review",
        action="store_true",
        help="verify the reviewer transcript exists and matches the ledger reviewer model",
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

    if args.init:
        if args.tier != "1":
            print("--init requires --tier 1", file=sys.stderr)
            return EXIT_USAGE
        return init_tier1(directory)
    if args.archive:
        return archive_artifacts(directory, args.archive_name)

    if args.tier:
        tier = int(args.tier)
    elif (directory / "tier1.md").is_file() and not (directory / "plan.md").is_file():
        tier = 1
    else:
        tier = 2
    checker = Checker(
        directory,
        args.phase,
        args.strict,
        tier=tier,
        check_git=args.check_git,
        check_review=args.check_review,
        behavior_base=args.behavior_base,
    )
    if tier == 1:
        checker.check_tier1()
    else:
        checker.check_baseline()
        checker.check_plan()
        if args.phase == "delivery":
            checker.check_ledger()
            checker.check_behavior_diff()
    checker.check_workspace_diff()

    if args.status:
        checker.print_status()
    else:
        for item in checker.checks:
            print("[%s] %s: %s" % (item["status"], item["id"], item["message"]))

    status = checker.result()
    payload = {
        "status": status,
        "phase": args.phase,
        "tier": tier,
        "strict": bool(args.strict),
        "check_git": bool(args.check_git),
        "check_review": bool(args.check_review),
        "behavior_base": args.behavior_base,
        "directory": str(directory),
        "summary": checker.summary,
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

    if args.status:
        return EXIT_PASS
    print("RESULT: %s" % status)
    return EXIT_PASS if status == "PASS" else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
