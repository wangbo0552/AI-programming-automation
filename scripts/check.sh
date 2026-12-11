#!/usr/bin/env bash
# Run the same local checks as CI.
# Optional tools (shellcheck, claude) are skipped with a notice when absent.
set -uo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT" || exit 2

FAIL=0
SHELL_FILES=(
    scripts/init_workspace.sh
    scripts/verify.sh
    scripts/check.sh
    templates/personal-test/run.example.sh
)

run_step()
{
    local name="$1"
    shift
    printf '[%s] %s\n' "$name" "$*"
    "$@"
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        printf '[%s] FAIL exit=%s\n' "$name" "$rc"
        FAIL=1
    else
        printf '[%s] OK\n' "$name"
    fi
}

skip_step()
{
    printf '[%s] skipped (%s)\n' "$1" "$2"
}

for file in "${SHELL_FILES[@]}"; do
    run_step "shell-syntax:$(basename "$file")" bash -n "$file"
done

if command -v shellcheck >/dev/null 2>&1; then
    run_step shellcheck shellcheck -S error "${SHELL_FILES[@]}"
else
    skip_step shellcheck "not installed"
fi

run_step python-syntax python -m compileall -q scripts tests
run_step tests python -m unittest discover -s tests -v

if command -v claude >/dev/null 2>&1; then
    run_step plugin claude plugin validate .
else
    skip_step plugin "claude CLI not found"
fi

if [ "$FAIL" -ne 0 ]; then
    printf '\nRESULT: FAIL\n'
    exit 1
fi
printf '\nRESULT: PASS\n'
