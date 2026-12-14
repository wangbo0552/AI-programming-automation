#!/usr/bin/env bash
# Initialize the ai-workflow workspace inside a repository.
#
# Usage:
#   bash scripts/init_workspace.sh [target-repo] [--force] [--force-config] [--with-skeletons]
#
# Copies the generic helper scripts into <repo>/.claude/ai/, creates
# workflow.env from the template when missing, and excludes only the generated
# .claude/ai/ directory from git locally. Idempotent: existing files are kept
# unless --force (scripts) or --force-config (workflow.env) is given.
# --with-skeletons also creates baseline.md, plan.md and ledger.md when missing.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
EXCLUDE_ENTRY=".claude/ai/"

usage()
{
    printf 'usage: %s [target-repo] [--force] [--force-config] [--with-skeletons]\n' "$0"
}

FORCE=0
FORCE_CONFIG=0
WITH_SKELETONS=0
TARGET=""
TARGET_COUNT=0
for arg in "$@"; do
    case "$arg" in
        --force)
            FORCE=1
            ;;
        --force-config)
            FORCE_CONFIG=1
            ;;
        --with-skeletons)
            WITH_SKELETONS=1
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        -*)
            printf 'unknown option: %s\n' "$arg" >&2
            usage >&2
            exit 2
            ;;
        *)
            TARGET="$arg"
            TARGET_COUNT=$((TARGET_COUNT + 1))
            ;;
    esac
done

if [ "$TARGET_COUNT" -gt 1 ]; then
    printf 'only one target repository is supported\n' >&2
    exit 2
fi

if [ -z "$TARGET" ]; then
    TARGET="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
fi

if [ ! -d "$TARGET" ]; then
    printf 'target directory does not exist: %s\n' "$TARGET" >&2
    exit 1
fi

WORK_DIR="$TARGET/.claude/ai"
if ! mkdir -p "$WORK_DIR"; then
    printf 'cannot create workspace: %s\n' "$WORK_DIR" >&2
    exit 1
fi

copy_file()
{
    local src="$1"
    local dst="$2"
    local overwrite="$3"

    if [ ! -f "$src" ]; then
        printf 'missing source: %s\n' "$src" >&2
        return 1
    fi
    if [ -L "$dst" ]; then
        printf 'refuse to write through symlink: %s\n' "$dst" >&2
        return 1
    fi
    if [ -f "$dst" ] && [ "$overwrite" -ne 1 ]; then
        printf '  keep   %s\n' "$dst"
        return 0
    fi
    if ! cp "$src" "$dst"; then
        printf 'copy failed: %s -> %s\n' "$src" "$dst" >&2
        return 1
    fi
    printf '  copy   %s\n' "$dst"
    return 0
}

STATUS=0
for name in verify.sh behavior_diff.py format_changed.py session_metrics.py \
    preflight.py e2e_report.py db_snapshot.py package_verify.py flow_check.py; do
    copy_file "$SCRIPT_DIR/$name" "$WORK_DIR/$name" "$FORCE" || STATUS=1
done
copy_file \
    "$PLUGIN_ROOT/templates/workflow.env.example" \
    "$WORK_DIR/workflow.env" "$FORCE_CONFIG" || STATUS=1

if [ "$WITH_SKELETONS" -eq 1 ]; then
    for name in baseline.md plan.md ledger.md; do
        copy_file "$PLUGIN_ROOT/templates/$name" "$WORK_DIR/$name" 0 || STATUS=1
    done
fi

for name in verify.sh preflight.py e2e_report.py db_snapshot.py package_verify.py \
    flow_check.py; do
    if [ -f "$WORK_DIR/$name" ]; then
        chmod +x "$WORK_DIR/$name" 2>/dev/null || true
    fi
done

if git -C "$TARGET" rev-parse --git-dir >/dev/null 2>&1; then
    exclude="$(git -C "$TARGET" rev-parse --git-path info/exclude)"
    case "$exclude" in
        /*|[A-Za-z]:*)
            ;;
        *)
            exclude="$TARGET/$exclude"
            ;;
    esac
    exclude_dir="$(dirname "$exclude")"
    if ! mkdir -p "$exclude_dir"; then
        printf 'cannot create git exclude directory: %s\n' "$exclude_dir" >&2
        STATUS=1
    elif [ -L "$exclude" ]; then
        printf 'refuse to write through symlink: %s\n' "$exclude" >&2
        STATUS=1
    elif [ ! -f "$exclude" ] || ! grep -qxF "$EXCLUDE_ENTRY" "$exclude"; then
        if printf '%s\n' "$EXCLUDE_ENTRY" >>"$exclude"; then
            printf '  exclude %s in %s\n' "$EXCLUDE_ENTRY" "$exclude"
        else
            printf 'cannot write git exclude: %s\n' "$exclude" >&2
            STATUS=1
        fi
    else
        printf '  keep   %s already contains %s\n' "$exclude" "$EXCLUDE_ENTRY"
    fi
else
    printf '  skip   git exclude (not a git repository)\n'
fi

if [ "$STATUS" -ne 0 ]; then
    printf '\nRESULT: FAIL\n' >&2
    exit 1
fi

printf '\nRESULT: PASS\n'
printf 'workspace: %s\n' "$WORK_DIR"
printf 'next: cd "%s" && bash .claude/ai/verify.sh full\n' "$TARGET"
