#!/usr/bin/env bash
# Generic verification runner.
# Configure commands in .claude/ai/workflow.env
# (copy templates/workflow.env.example to <repo>/.claude/ai/workflow.env).
#
# Exit codes: 0 = PASS, 1 = FAIL, 2 = config/usage error, 3 = SKIP (nothing ran).
set -uo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
MODE=""
ALLOW_EMPTY=0
JSON_OUT=""
EXPECT_JSON=0
for arg in "$@"; do
    if [ "$EXPECT_JSON" -eq 1 ]; then
        JSON_OUT="$arg"
        EXPECT_JSON=0
        continue
    fi
    case "$arg" in
        --allow-empty)
            ALLOW_EMPTY=1
            ;;
        --json-out)
            EXPECT_JSON=1
            ;;
        --json-out=*)
            JSON_OUT="${arg#*=}"
            ;;
        -h|--help)
            printf 'usage: %s [full|quick|run|lib|gui|auto] [--allow-empty] [--json-out <path>]\n' "$0"
            exit 0
            ;;
        -*)
            printf 'unknown option: %s\n' "$arg" >&2
            printf 'usage: %s [full|quick|run|lib|gui|auto] [--allow-empty] [--json-out <path>]\n' "$0" >&2
            exit 2
            ;;
        *)
            if [ -n "$MODE" ]; then
                printf 'unexpected argument: %s\n' "$arg" >&2
                exit 2
            fi
            MODE="$arg"
            ;;
    esac
done
if [ "$EXPECT_JSON" -eq 1 ]; then
    printf 'missing value for --json-out\n' >&2
    exit 2
fi
MODE="${MODE:-full}"

CONFIG="${WORKFLOW_ENV:-$ROOT/.claude/ai/workflow.env}"
case "$CONFIG" in
    /*|[A-Za-z]:*)
        ;;
    *)
        CONFIG="$PWD/$CONFIG"
        ;;
esac
LOG_DIR="$ROOT/.claude/ai/logs"
FAIL=0
RAN=0

BUILD_LIB_CMD=""
BUILD_APP_CMD=""
BUILD_TESTS_CMD=""
GUI_SMOKE_CMD=""
AUTO_LIB_PATHS="${AUTO_LIB_PATHS:-}"
AUTO_APP_PATHS="${AUTO_APP_PATHS:-}"
AUTO_TEST_PATHS="${AUTO_TEST_PATHS:-}"
AUTO_BASE="${AUTO_BASE:-origin/main}"
TEST_EXES=()
TEST_CMDS=()
TEST_RESULT_REGEX="test cases:|assertions:"
TEST_CASES_REGEX="test cases:[[:space:]]*([0-9]+)"
TEST_ASSERTIONS_REGEX="assertions:[[:space:]]*([0-9]+)"
ERROR_PATTERN="error (C|LNK|MSB)[0-9]+|error:|错误"

if [ ! -f "$CONFIG" ]; then
    printf 'missing config: %s\n' "$CONFIG"
    printf 'copy templates/workflow.env.example to .claude/ai/workflow.env and edit it\n'
    exit 2
fi

# shellcheck disable=SC1090
source "$CONFIG"
mkdir -p "$LOG_DIR"
cd "$ROOT" || exit 2

STAMP="$(date '+%Y%m%d-%H%M%S')-$$"
RUN_LOG_DIR="$LOG_DIR/$STAMP"
SUMMARY="$LOG_DIR/summary-$STAMP.md"
STEPS_FILE="$LOG_DIR/steps-$STAMP.tsv"
mkdir -p "$RUN_LOG_DIR"
: >"$STEPS_FILE"
{
    printf '# Verification summary\n\n'
    printf -- '- time: %s\n' "$(date '+%Y-%m-%d %H:%M:%S')"
    printf -- '- mode: %s\n' "$MODE"
    printf -- '- root: `%s`\n' "$ROOT"
    printf -- '- config: `%s`\n\n' "$CONFIG"
} >"$SUMMARY"

summary_step()
{
    local name="$1"
    local cmd="$2"
    local rc="$3"
    local status="$4"
    local log="$5"
    {
        printf '## %s\n\n' "$name"
        printf -- '- command: `%s`\n' "$cmd"
        printf -- '- exit: %s (%s)\n' "$rc" "$status"
        printf -- '- log: `%s`\n\n' "$log"
    } >>"$SUMMARY"
}

record_step()
{
    local name="$1"
    local kind="$2"
    local command="$3"
    local exit_code="$4"
    local step_status="$5"
    local log="$6"
    local cases="$7"
    local assertions="$8"
    local summary="$9"
    command="$(printf '%s' "$command" | tr '\t\n' '  ')"
    summary="$(printf '%s' "$summary" | tr '\t\n' '  ')"
    printf '%s\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s\n' \
        "$name" "$kind" "$command" "$exit_code" "$step_status" \
        "$log" "$cases" "$assertions" "$summary" >>"$STEPS_FILE"
}

extract_count()
{
    local pattern="${1:-}"
    local log="$2"
    local value=""
    if [ -z "$pattern" ] || [ ! -f "$log" ]; then
        printf ''
        return 0
    fi
    while IFS= read -r line || [ -n "$line" ]; do
        if [[ "$line" =~ $pattern ]]; then
            value="${BASH_REMATCH[1]}"
        fi
    done <"$log"
    printf '%s' "$value"
}

summary_lines()
{
    local log="$1"
    local joined=""
    if [ ! -f "$log" ]; then
        printf ''
        return 0
    fi
    joined="$(grep -E "${TEST_RESULT_REGEX}" "$log" 2>/dev/null | tail -3 | tr '\n' '|')"
    printf '%s' "${joined%|}"
}

write_json()
{
    local out="$1"
    local status="$2"
    python - "$STEPS_FILE" "$out" "$MODE" "$status" "$ROOT" "$CONFIG" <<'PY'
import json
import sys

steps_path, out, mode, status, root, config = sys.argv[1:7]
steps = []
total_cases = 0
total_assertions = 0
try:
    with open(steps_path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\x1f")
            if len(parts) != 9:
                continue
            name, kind, command, exit_code, step_status, log, cases, assertions, summary = parts
            case_count = int(cases) if cases.isdigit() else None
            assertion_count = int(assertions) if assertions.isdigit() else None
            if case_count:
                total_cases += case_count
            if assertion_count:
                total_assertions += assertion_count
            step = {
                "name": name,
                "kind": kind,
                "command": command,
                "exit": int(exit_code) if exit_code.isdigit() else exit_code,
                "status": step_status,
                "log": log,
                "cases": case_count,
                "assertions": assertion_count,
                "summary": summary,
            }
            steps.append(step)
except OSError:
    pass

payload = {
    "status": status,
    "mode": mode,
    "root": root,
    "config": config,
    "steps": steps,
    "totals": {
        "cases": total_cases,
        "assertions": total_assertions,
    },
}
with open(out, "w", encoding="utf-8") as handle:
    json.dump(payload, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
PY
}

# Print every path whose change can affect the build: committed branch changes
# since the merge-base with AUTO_BASE, uncommitted tracked changes and
# untracked (non-ignored) files. The three sources are unioned on purpose: an
# uncommitted docs edit must not hide committed source changes, and a new file
# that has not been staged yet is still a change. Returns non-zero when the
# baseline ref cannot be resolved so the caller can fail safe to a full run.
changed_files()
{
    local base="${AUTO_BASE:-origin/main}"
    local merge_base=""
    local committed=""
    local worktree=""
    local untracked=""
    merge_base="$(git -C "$ROOT" merge-base "$base" HEAD 2>/dev/null)"
    if [ -z "$merge_base" ]; then
        return 1
    fi
    committed="$(git -C "$ROOT" -c core.quotepath=false diff --name-only "$merge_base"..HEAD -- 2>/dev/null)"
    worktree="$(git -C "$ROOT" -c core.quotepath=false diff --name-only HEAD -- 2>/dev/null)"
    untracked="$(git -C "$ROOT" -c core.quotepath=false ls-files --others --exclude-standard 2>/dev/null)"
    printf '%s\n%s\n%s\n' "$committed" "$worktree" "$untracked" | sort -u
}

path_matches()
{
    local path="$1"
    local prefixes="$2"
    local prefix
    for prefix in $prefixes; do
        case "$path" in
            "$prefix"*)
                return 0
                ;;
        esac
    done
    return 1
}

test_growth_note()
{
    local json_path="$1"
    local note=""
    note="$(python - "$STEPS_FILE" "$LOG_DIR" "$json_path" "$ROOT" <<'PY'
import glob
import json
import os
import subprocess
import sys

steps_path, log_dir, current_json, root = sys.argv[1:5]


def totals(path):
    cases = 0
    assertions = 0
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\x1f")
                if len(parts) != 9:
                    continue
                if parts[6].isdigit():
                    cases += int(parts[6])
                if parts[7].isdigit():
                    assertions += int(parts[7])
    except OSError:
        pass
    return cases, assertions


cur_cases, cur_assertions = totals(steps_path)
if not cur_cases and not cur_assertions:
    sys.exit(0)
current_real = os.path.realpath(current_json)
candidates = [
    path
    for path in glob.glob(os.path.join(log_dir, "summary-*.json"))
    if os.path.realpath(path) != current_real
]
if not candidates:
    sys.exit(0)
previous = max(candidates, key=os.path.getmtime)
try:
    with open(previous, encoding="utf-8") as handle:
        data = json.load(handle)
except (OSError, ValueError):
    sys.exit(0)
prev = data.get("totals") or {}
prev_cases = prev.get("cases") or 0
prev_assertions = prev.get("assertions") or 0
if not prev_cases and not prev_assertions:
    sys.exit(0)
if cur_cases > prev_cases or cur_assertions > prev_assertions:
    sys.exit(0)
try:
    diff = subprocess.run(
        ["git", "-C", root, "diff", "--name-only", "HEAD", "--"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
except OSError:
    sys.exit(0)
if diff.returncode != 0 or not diff.stdout.strip():
    sys.exit(0)
print(
    "note: test cases/assertions unchanged vs previous run (%d/%d -> %d/%d); "
    "add cases when behavior changed"
    % (prev_cases, prev_assertions, cur_cases, cur_assertions)
)
PY
)"
    if [ -n "$note" ]; then
        printf '%s\n' "$note"
        printf '%s\n' "$note" >>"$SUMMARY"
    fi
}

finish()
{
    local result="$1"
    local rc="$2"
    local json_path="${JSON_OUT:-${SUMMARY%.md}.json}"
    test_growth_note "$json_path"
    printf '\nRESULT: %s\n' "$result"
    printf 'RESULT: %s\n' "$result" >>"$SUMMARY"
    if write_json "$json_path" "$result"; then
        printf 'summary: %s\n' "$SUMMARY"
        printf 'json: %s\n' "$json_path"
    else
        printf 'summary: %s\n' "$SUMMARY"
        printf 'warning: cannot write JSON summary: %s\n' "$json_path" >&2
    fi
    exit "$rc"
}

run_cmd()
{
    local name="$1"
    local cmd="${2:-}"
    local log="$RUN_LOG_DIR/$name.log"
    if [ -z "$cmd" ]; then
        printf '[%s] skipped (not configured)\n' "$name"
        return 0
    fi
    RAN=$((RAN + 1))
    printf '[%s] %s\n' "$name" "$cmd"
    bash -c "$cmd" >"$log" 2>&1
    local rc=$?
    local cases_value
    local assertions_value
    local matched
    cases_value="$(extract_count "${TEST_CASES_REGEX:-}" "$log")"
    assertions_value="$(extract_count "${TEST_ASSERTIONS_REGEX:-}" "$log")"
    matched="$(summary_lines "$log")"
    if [ "$rc" -ne 0 ]; then
        printf '  FAIL exit=%s log=%s\n' "$rc" "$log"
        grep -E "${ERROR_PATTERN}" "$log" | head -20
        tail -20 "$log"
        FAIL=1
        summary_step "$name" "$cmd" "$rc" "FAIL" "$log"
        record_step "$name" "command" "$cmd" "$rc" "FAIL" "$log" \
            "$cases_value" "$assertions_value" "$matched"
    else
        printf '  OK\n'
        summary_step "$name" "$cmd" "$rc" "OK" "$log"
        record_step "$name" "command" "$cmd" "$rc" "OK" "$log" \
            "$cases_value" "$assertions_value" "$matched"
    fi
}

run_one_test()
{
    local name="$1"
    local kind="$2"
    local command="$3"
    local runner_prefix="$4"
    local log="$RUN_LOG_DIR/$name.log"
    RAN=$((RAN + 1))
    printf '[%s] %s\n' "$name" "$command"
    if [ "$kind" = "exe" ] && [ ! -f "$command" ]; then
        printf '  FAIL missing %s\n' "$command"
        FAIL=1
        summary_step "$name" "$command" "missing" "FAIL" "$log"
        record_step "$name" "$kind" "$command" "missing" "FAIL" "$log" "" "" ""
        return 0
    fi
    if [ -n "$runner_prefix" ]; then
        bash -c "$command" >"$log" 2>&1
    else
        "$command" >"$log" 2>&1
    fi
    local rc=$?
    local cases_value
    local assertions_value
    local matched
    cases_value="$(extract_count "${TEST_CASES_REGEX:-}" "$log")"
    assertions_value="$(extract_count "${TEST_ASSERTIONS_REGEX:-}" "$log")"
    matched="$(summary_lines "$log")"
    if [ -n "$matched" ]; then
        printf '%s\n' "$matched" | tr '|' '\n' | tail -2
    fi
    if [ "$rc" -ne 0 ]; then
        printf '  FAIL exit=%s log=%s\n' "$rc" "$log"
        tail -20 "$log"
        FAIL=1
        summary_step "$name" "$command" "$rc" "FAIL" "$log"
        record_step "$name" "$kind" "$command" "$rc" "FAIL" "$log" \
            "$cases_value" "$assertions_value" "$matched"
    else
        printf '  OK\n'
        summary_step "$name" "$command" "$rc" "OK" "$log"
        record_step "$name" "$kind" "$command" "$rc" "OK" "$log" \
            "$cases_value" "$assertions_value" "$matched"
    fi
}

run_tests()
{
    local exe
    local cmd
    local index=0
    for exe in "${TEST_EXES[@]}"; do
        run_one_test "test-$(basename "$exe")" "exe" "$ROOT/$exe" ""
    done
    for cmd in "${TEST_CMDS[@]}"; do
        if [ -z "$cmd" ]; then
            continue
        fi
        index=$((index + 1))
        run_one_test "test-cmd-$index" "command" "$cmd" "bash"
    done
    if [ "${#TEST_EXES[@]}" -eq 0 ] && [ "${#TEST_CMDS[@]}" -eq 0 ]; then
        printf '[tests] skipped (no TEST_EXES or TEST_CMDS configured)\n'
    fi
}

run_full_checks()
{
    run_cmd lib "${BUILD_LIB_CMD:-}"
    run_cmd app "${BUILD_APP_CMD:-}"
    run_cmd tests "${BUILD_TESTS_CMD:-}"
    run_tests
}

case "$MODE" in
    full)
        run_full_checks
        ;;
    quick)
        run_cmd tests "${BUILD_TESTS_CMD:-}"
        run_tests
        ;;
    run)
        run_tests
        ;;
    lib)
        run_cmd lib "${BUILD_LIB_CMD:-}"
        ;;
    gui)
        if [ -z "${GUI_SMOKE_CMD:-}" ]; then
            printf '[gui] not configured (set GUI_SMOKE_CMD in %s)\n' "$CONFIG"
            summary_step "gui" "" "not configured" "SKIP" ""
            finish "SKIP" 2
        fi
        run_cmd gui "${GUI_SMOKE_CMD}"
        ;;
    auto)
        if [ -z "${AUTO_LIB_PATHS:-}" ] && [ -z "${AUTO_APP_PATHS:-}" ] && [ -z "${AUTO_TEST_PATHS:-}" ]; then
            printf '[auto] path prefixes not configured; running full\n'
            run_full_checks
        elif ! CHANGED="$(changed_files)"; then
            printf '[auto] cannot resolve AUTO_BASE %s; running full\n' "${AUTO_BASE:-origin/main}"
            run_full_checks
        else
            HAS_APP=0
            HAS_LIB=0
            HAS_TEST=0
            HAS_OTHER=0
            while IFS= read -r changed; do
                [ -z "$changed" ] && continue
                case "$changed" in
                    .claude/*|docs/*|*.md)
                        continue
                        ;;
                esac
                if path_matches "$changed" "${AUTO_APP_PATHS:-}"; then
                    HAS_APP=1
                elif path_matches "$changed" "${AUTO_LIB_PATHS:-}"; then
                    HAS_LIB=1
                elif path_matches "$changed" "${AUTO_TEST_PATHS:-}"; then
                    HAS_TEST=1
                else
                    HAS_OTHER=1
                fi
            done <<<"$CHANGED"
            if [ "$HAS_APP" -eq 1 ] || [ "$HAS_OTHER" -eq 1 ]; then
                printf '[auto] app/other paths changed; running full\n'
                run_full_checks
            elif [ "$HAS_LIB" -eq 1 ]; then
                printf '[auto] library paths changed; running lib + tests\n'
                run_cmd lib "${BUILD_LIB_CMD:-}"
                run_cmd tests "${BUILD_TESTS_CMD:-}"
                run_tests
            elif [ "$HAS_TEST" -eq 1 ]; then
                printf '[auto] test paths changed; running quick\n'
                run_cmd tests "${BUILD_TESTS_CMD:-}"
                run_tests
            else
                printf '[auto] no build-affecting changes\n'
            fi
        fi
        ;;
    *)
        printf 'usage: %s [full|quick|run|lib|gui|auto] [--allow-empty] [--json-out <path>]\n' "$0"
        exit 2
        ;;
esac

if [ "$FAIL" -ne 0 ]; then
    finish "FAIL" 1
fi
if [ "$RAN" -eq 0 ]; then
    if [ "$ALLOW_EMPTY" -eq 1 ]; then
        printf '(no checks configured; --allow-empty)\n'
        finish "PASS" 0
    fi
    printf '(no checks configured)\n'
    finish "SKIP" 3
fi
finish "PASS" 0
