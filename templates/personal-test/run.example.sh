#!/usr/bin/env bash
# Personal test runner template.
#
# Copy this directory outside the product repository (for example to
# .claude/personal/test/), edit personal-test.env, and adapt the commands to
# your build system. Modes:
#   quick       every task: preflight + fast tests
#   personal    end of batch / before delivery: preflight + full suite
#   preflight   environment checks only
#   report      list the latest reports
#   regression  compare stable report files against a baseline directory
#   cleanup     remove test data/processes
#   sync-check  run the configured drift check
#
# Exit codes: 0 OK, 1 FAIL, 2 usage/config, 3 SKIP (nothing executed).
set -uo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-quick}"
ARG="${2:-}"

REPORTS="${REPORTS:-$ROOT/reports}"
BASELINE="${BASELINE:-$ROOT/baseline}"
REGRESSION_PATTERN="${REGRESSION_PATTERN:-*.junit.xml}"

# Optional configuration file next to this script.
# shellcheck disable=SC1091
if [ -f "$ROOT/personal-test.env" ]; then
    # shellcheck disable=SC1090
    . "$ROOT/personal-test.env"
fi

# Resolve relative paths against the runner directory, not the caller's cwd.
case "$REPORTS" in
    /*|[A-Za-z]:*) ;;
    *) REPORTS="$ROOT/$REPORTS" ;;
esac
case "$BASELINE" in
    /*|[A-Za-z]:*) ;;
    *) BASELINE="$ROOT/$BASELINE" ;;
esac

# Commands run from WORK_ROOT (default: the product repository root), not the
# caller's current directory. This prevents a cleanup command from deleting a
# same-named subtree in the wrong place.
if [ -z "${WORK_ROOT:-}" ]; then
    WORK_ROOT="$(git -C "$ROOT" rev-parse --show-toplevel 2>/dev/null || true)"
fi
if [ -z "${WORK_ROOT:-}" ]; then
    WORK_ROOT="$ROOT"
fi
if [ ! -d "$WORK_ROOT" ]; then
    printf 'missing WORK_ROOT: %s\n' "$WORK_ROOT" >&2
    exit 2
fi
cd "$WORK_ROOT" || exit 2

mkdir -p "$REPORTS"
FAIL=0
RAN=0

usage()
{
    printf 'usage: %s [quick|personal|preflight|report|regression|cleanup|sync-check] [baseline]\n' "$0"
}

run_cmd()
{
    local name="$1"
    local cmd="${2:-}"
    if [ -z "$cmd" ]; then
        printf '[%s] skipped (not configured)\n' "$name"
        return 0
    fi
    RAN=$((RAN + 1))
    local stamp
    stamp="$(date '+%Y%m%d-%H%M%S')"
    local log="$REPORTS/$name-$stamp.log"
    printf '[%s] %s\n' "$name" "$cmd"
    bash -c "$cmd" >"$log" 2>&1
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        printf '[%s] FAIL exit=%s log=%s\n' "$name" "$rc" "$log"
        tail -20 "$log"
        FAIL=1
    else
        printf '[%s] OK log=%s\n' "$name" "$log"
    fi
}

run_preflight()
{
    if [ -z "${PREFLIGHT_CMD:-}" ]; then
        printf '[preflight] skipped (not configured)\n'
        return 0
    fi
    run_cmd preflight "$PREFLIGHT_CMD"
    if [ "$FAIL" -ne 0 ]; then
        printf '[preflight] blocking failure; test steps will not run\n'
        return 1
    fi
    return 0
}

regression()
{
    local base="${ARG:-$BASELINE}"
    if [ ! -d "$base" ]; then
        printf 'missing baseline directory: %s\n' "$base" >&2
        usage >&2
        exit 2
    fi
    local found=0
    local rel
    local list
    list="$(mktemp)"
    find "$base" -type f -name "$REGRESSION_PATTERN" | sort >"$list"
    while IFS= read -r file; do
        found=1
        rel="${file#"$base"/}"
        if [ ! -f "$REPORTS/$rel" ]; then
            printf 'missing report: %s\n' "$rel"
            FAIL=1
        elif ! diff -q "$file" "$REPORTS/$rel" >/dev/null 2>&1; then
            printf 'regression: %s changed\n' "$rel"
            FAIL=1
        fi
    done <"$list"
    rm -f "$list"
    if [ "$found" -eq 0 ]; then
        printf 'no baseline reports matching %s under %s\n' \
            "$REGRESSION_PATTERN" "$base"
        exit 3
    fi
    RAN=$((RAN + 1))
}

case "$MODE" in
    quick)
        run_preflight && run_cmd quick "${QUICK_CMD:-}"
        ;;
    personal)
        run_preflight && run_cmd personal "${PERSONAL_CMD:-}"
        ;;
    preflight)
        run_preflight
        ;;
    report)
        printf 'reports: %s\n' "$REPORTS"
        if compgen -G "$REPORTS/*" >/dev/null; then
            ls -1t "$REPORTS" | head -20
        else
            printf 'no reports yet\n'
        fi
        RAN=1
        ;;
    regression)
        regression
        ;;
    cleanup)
        run_cmd cleanup "${CLEANUP_CMD:-}"
        ;;
    sync-check)
        run_cmd sync-check "${SYNC_CHECK_CMD:-}"
        ;;
    -h|--help)
        usage
        exit 0
        ;;
    *)
        printf 'unknown mode: %s\n' "$MODE" >&2
        usage >&2
        exit 2
        ;;
esac

if [ "$FAIL" -ne 0 ]; then
    printf '\nRESULT: FAIL\n'
    exit 1
fi
if [ "$RAN" -eq 0 ]; then
    printf '\nRESULT: SKIP (no commands configured)\n'
    exit 3
fi
printf '\nRESULT: PASS\n'
exit 0
