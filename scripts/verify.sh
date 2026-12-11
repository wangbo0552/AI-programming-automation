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
for arg in "$@"; do
    case "$arg" in
        --allow-empty)
            ALLOW_EMPTY=1
            ;;
        -h|--help)
            printf 'usage: %s [full|quick|run|lib|gui] [--allow-empty]\n' "$0"
            exit 0
            ;;
        -*)
            printf 'unknown option: %s\n' "$arg" >&2
            printf 'usage: %s [full|quick|run|lib|gui] [--allow-empty]\n' "$0" >&2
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
TEST_EXES=()
TEST_RESULT_REGEX="test cases:|assertions:"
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

SUMMARY="$LOG_DIR/summary-$(date '+%Y%m%d-%H%M%S')-$$.md"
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

finish()
{
    local result="$1"
    local rc="$2"
    printf '\nRESULT: %s\n' "$result"
    printf 'RESULT: %s\n' "$result" >>"$SUMMARY"
    printf 'summary: %s\n' "$SUMMARY"
    exit "$rc"
}

run_cmd()
{
    local name="$1"
    local cmd="${2:-}"
    local log="$LOG_DIR/$name.log"
    if [ -z "$cmd" ]; then
        printf '[%s] skipped (not configured)\n' "$name"
        return 0
    fi
    RAN=$((RAN + 1))
    printf '[%s] %s\n' "$name" "$cmd"
    bash -c "$cmd" >"$log" 2>&1
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        printf '  FAIL exit=%s log=%s\n' "$rc" "$log"
        grep -E "${ERROR_PATTERN}" "$log" | head -20
        tail -20 "$log"
        FAIL=1
        summary_step "$name" "$cmd" "$rc" "FAIL" "$log"
    else
        printf '  OK\n'
        summary_step "$name" "$cmd" "$rc" "OK" "$log"
    fi
}

run_tests()
{
    if [ "${#TEST_EXES[@]}" -eq 0 ]; then
        printf '[tests] skipped (no TEST_EXES configured)\n'
        return 0
    fi
    local exe
    for exe in "${TEST_EXES[@]}"; do
        local full="$ROOT/$exe"
        local log="$LOG_DIR/test-$(basename "$exe").log"
        RAN=$((RAN + 1))
        printf '[test] %s\n' "$exe"
        if [ ! -f "$full" ]; then
            printf '  FAIL missing %s\n' "$full"
            FAIL=1
            summary_step "test-$(basename "$exe")" "$exe" "missing" "FAIL" "$log"
            continue
        fi
        "$full" >"$log" 2>&1
        local rc=$?
        grep -E "${TEST_RESULT_REGEX}" "$log" | tail -2
        if [ "$rc" -ne 0 ]; then
            printf '  FAIL exit=%s log=%s\n' "$rc" "$log"
            tail -20 "$log"
            FAIL=1
            summary_step "test-$(basename "$exe")" "$exe" "$rc" "FAIL" "$log"
        else
            printf '  OK\n'
            summary_step "test-$(basename "$exe")" "$exe" "$rc" "OK" "$log"
        fi
    done
}

case "$MODE" in
    full)
        run_cmd lib "${BUILD_LIB_CMD:-}"
        run_cmd app "${BUILD_APP_CMD:-}"
        run_cmd tests "${BUILD_TESTS_CMD:-}"
        run_tests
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
    *)
        printf 'usage: %s [full|quick|run|lib|gui] [--allow-empty]\n' "$0"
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
