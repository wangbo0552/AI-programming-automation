#!/usr/bin/env bash
# Personal test runner skeleton. Copy outside the product repository and adapt.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-quick}"
FILTER="${2:-}"
REPORTS="$ROOT/reports"
mkdir -p "$REPORTS"

build_and_run()
{
    local name="$1"
    local build_cmd="$2"
    local test_exe="$3"
    local args="${4:-}"

    printf '[%s] build\n' "$name"
    bash -c "$build_cmd" >"$REPORTS/$name-build.log" 2>&1 || {
        printf '[%s] build failed: %s\n' "$name" "$REPORTS/$name-build.log"
        return 1
    }

    if [ ! -f "$test_exe" ]; then
        printf '[%s] missing test executable: %s\n' "$name" "$test_exe"
        return 1
    fi

    printf '[%s] run %s\n' "$name" "$test_exe"
    "$test_exe" $args >"$REPORTS/$name.log" 2>&1
    local rc=$?
    grep -E "test cases:|assertions:" "$REPORTS/$name.log" | tail -2
    if [ "$rc" -ne 0 ]; then
        printf '[%s] FAIL exit=%s log=%s\n' "$name" "$rc" "$REPORTS/$name.log"
        tail -20 "$REPORTS/$name.log"
        return 1
    fi
    printf '[%s] OK\n' "$name"
}

case "$MODE" in
    quick)
        # build_and_run unit "<build command>" "<path to unit tests>"
        ;;
    personal)
        # build_and_run unit "<build command>" "<path to unit tests>"
        # build_and_run project "<build command>" "<path to project tests>" "$FILTER"
        ;;
    report)
        printf 'write JUnit or text reports under %s\n' "$REPORTS"
        ;;
    regression)
        printf 'compare %s against the baseline directory given as $2\n' "$REPORTS"
        ;;
    sync-check)
        printf 'check drift between this copy and the product repository\n'
        ;;
    *)
        printf 'usage: %s [quick|personal|report|regression|sync-check]\n' "$0"
        exit 2
        ;;
esac
