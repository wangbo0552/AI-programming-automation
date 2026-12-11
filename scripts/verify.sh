#!/usr/bin/env bash
# Generic verification runner.
# Configure commands in .claude/ai/workflow.env
# (copy templates/workflow.env.example to <repo>/.claude/ai/workflow.env).
set -uo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
CONFIG="${WORKFLOW_ENV:-$ROOT/.claude/ai/workflow.env}"
LOG_DIR="$ROOT/.claude/ai/logs"
MODE="${1:-full}"
FAIL=0

BUILD_LIB_CMD=""
BUILD_APP_CMD=""
BUILD_TESTS_CMD=""
GUI_SMOKE_CMD=""
TEST_EXES=()
TEST_RESULT_REGEX="test cases:|assertions:"

if [ ! -f "$CONFIG" ]; then
    printf 'missing config: %s\n' "$CONFIG"
    printf 'copy templates/workflow.env.example to .claude/ai/workflow.env and edit it\n'
    exit 2
fi

# shellcheck disable=SC1090
source "$CONFIG"
mkdir -p "$LOG_DIR"

run_cmd()
{
    local name="$1"
    local cmd="${2:-}"
    if [ -z "$cmd" ]; then
        printf '[%s] skipped (not configured)\n' "$name"
        return 0
    fi
    printf '[%s] %s\n' "$name" "$cmd"
    bash -c "$cmd" >"$LOG_DIR/$name.log" 2>&1
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        printf '  FAIL exit=%s log=%s\n' "$rc" "$LOG_DIR/$name.log"
        grep -E "error (C|LNK|MSB)[0-9]+|error:|错误" "$LOG_DIR/$name.log" | head -20
        FAIL=1
    else
        printf '  OK\n'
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
        printf '[test] %s\n' "$exe"
        if [ ! -f "$full" ]; then
            printf '  FAIL missing %s\n' "$full"
            FAIL=1
            continue
        fi
        "$full" >"$log" 2>&1
        local rc=$?
        grep -E "${TEST_RESULT_REGEX}" "$log" | tail -2
        if [ "$rc" -ne 0 ]; then
            printf '  FAIL exit=%s log=%s\n' "$rc" "$log"
            tail -20 "$log"
            FAIL=1
        else
            printf '  OK\n'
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
            exit 2
        fi
        run_cmd gui "${GUI_SMOKE_CMD}"
        ;;
    *)
        printf 'usage: %s [full|quick|run|lib|gui]\n' "$0"
        exit 2
        ;;
esac

if [ "$FAIL" -ne 0 ]; then
    printf '\nRESULT: FAIL\n'
    exit 1
fi
printf '\nRESULT: PASS\n'
