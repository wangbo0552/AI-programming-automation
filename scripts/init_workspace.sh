#!/usr/bin/env bash
# Initialize the ai-workflow workspace inside a repository.
#
# Usage:
#   bash scripts/init_workspace.sh [target-repo] [--force] [--force-config]
#       [--with-skeletons] [--profile auto|cmake-qt|qmake-qt|msbuild-qt|generic]
#   bash scripts/init_workspace.sh [target-repo] --check
#
# Copies the generic helper scripts into <repo>/.claude/ai/, creates
# workflow.env from a profile or the template when missing, and excludes only
# the generated .claude/ai/ directory from git locally. Idempotent: existing
# files are kept unless --force (scripts) or --force-config (workflow.env and
# preflight.json) is given. --with-skeletons also creates baseline.md, plan.md,
# ledger.md and tier1.md when missing.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
EXCLUDE_ENTRY=".claude/ai/"
SCRIPTS=(
    verify.sh
    behavior_diff.py
    format_changed.py
    session_metrics.py
    preflight.py
    e2e_report.py
    db_snapshot.py
    package_verify.py
    flow_check.py
    doctor.py
    uia_to_cases.py
    agent_dag.py
    agent_runtime.py
    agent_coordinator.py
)

usage()
{
    printf 'usage: %s [target-repo] [--force] [--force-config] [--with-skeletons]\n' "$0"
    printf '       [--profile auto|cmake-qt|qmake-qt|msbuild-qt|generic] [--check]\n'
}

plugin_version()
{
    if [ -f "$PLUGIN_ROOT/.claude-plugin/plugin.json" ]; then
        python -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["version"])' \
            "$PLUGIN_ROOT/.claude-plugin/plugin.json" 2>/dev/null || printf 'unknown'
        return 0
    fi
    printf 'unknown'
}

FORCE=0
FORCE_CONFIG=0
WITH_SKELETONS=0
CHECK_ONLY=0
PROFILE=""
PROFILE_SET=0
EXPECT_PROFILE=0
TARGET=""
TARGET_COUNT=0
for arg in "$@"; do
    if [ "$EXPECT_PROFILE" -eq 1 ]; then
        PROFILE="$arg"
        PROFILE_SET=1
        EXPECT_PROFILE=0
        continue
    fi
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
        --check)
            CHECK_ONLY=1
            ;;
        --profile)
            EXPECT_PROFILE=1
            ;;
        --profile=*)
            PROFILE="${arg#*=}"
            PROFILE_SET=1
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

if [ "$EXPECT_PROFILE" -eq 1 ]; then
    printf 'missing value for --profile\n' >&2
    usage >&2
    exit 2
fi

if [ "$PROFILE_SET" -eq 1 ]; then
    case "$PROFILE" in
        auto|cmake-qt|qmake-qt|msbuild-qt|generic)
            ;;
        *)
            printf 'unknown profile: %s\n' "$PROFILE" >&2
            usage >&2
            exit 2
            ;;
    esac
fi

if [ "$CHECK_ONLY" -eq 1 ] && [ "$PROFILE_SET" -eq 1 ]; then
    printf '--check cannot be combined with --profile\n' >&2
    exit 2
fi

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
EXPECTED_VERSION="$(plugin_version)"

if [ "$CHECK_ONLY" -eq 1 ]; then
    STATUS=0
    for name in "${SCRIPTS[@]}"; do
        src="$SCRIPT_DIR/$name"
        dst="$WORK_DIR/$name"
        if [ ! -f "$dst" ]; then
            printf '[missing]  %s\n' "$name"
            STATUS=1
        elif ! cmp -s "$src" "$dst"; then
            printf '[outdated] %s\n' "$name"
            STATUS=1
        else
            printf '[ok]       %s\n' "$name"
        fi
    done
    WORK_VERSION="$(cat "$WORK_DIR/VERSION" 2>/dev/null || printf 'missing')"
    printf 'version: workspace %s / plugin %s\n' "$WORK_VERSION" "$EXPECTED_VERSION"
    if [ "$STATUS" -ne 0 ] || [ "$WORK_VERSION" != "$EXPECTED_VERSION" ]; then
        printf '\nRESULT: FAIL\n'
        printf 'next: bash %s "%s" --force\n' "$0" "$TARGET"
        exit 1
    fi
    printf '\nRESULT: PASS\n'
    exit 0
fi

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
for name in "${SCRIPTS[@]}"; do
    copy_file "$SCRIPT_DIR/$name" "$WORK_DIR/$name" "$FORCE" || STATUS=1
done

if [ "$PROFILE_SET" -eq 1 ]; then
    if [ -f "$WORK_DIR/workflow.env" ] && [ "$FORCE_CONFIG" -ne 1 ]; then
        printf '  keep   %s (profile not applied; use --force-config)\n' \
            "$WORK_DIR/workflow.env"
    else
        PROFILE_ARGS=(
            --root "$TARGET"
            --profile "$PROFILE"
            --out-env "$WORK_DIR/workflow.env"
        )
        if [ ! -f "$WORK_DIR/preflight.json" ] || [ "$FORCE_CONFIG" -eq 1 ]; then
            PROFILE_ARGS+=(--out-preflight "$WORK_DIR/preflight.json")
        fi
        if python "$SCRIPT_DIR/project_profile.py" "${PROFILE_ARGS[@]}"; then
            :
        else
            printf 'profile generation failed\n' >&2
            STATUS=1
        fi
    fi
else
    copy_file \
        "$PLUGIN_ROOT/templates/workflow.env.example" \
        "$WORK_DIR/workflow.env" "$FORCE_CONFIG" || STATUS=1
fi

if [ "$WITH_SKELETONS" -eq 1 ]; then
    for name in baseline.md plan.md ledger.md tier1.md; do
        copy_file "$PLUGIN_ROOT/templates/$name" "$WORK_DIR/$name" 0 || STATUS=1
    done
fi

for name in "${SCRIPTS[@]}"; do
    if [ -f "$WORK_DIR/$name" ]; then
        chmod +x "$WORK_DIR/$name" 2>/dev/null || true
    fi
done

if ! printf '%s\n' "$EXPECTED_VERSION" >"$WORK_DIR/VERSION"; then
    printf 'cannot write workspace version\n' >&2
    STATUS=1
fi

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
printf 'version: %s\n' "$EXPECTED_VERSION"
printf 'next: cd "%s" && python .claude/ai/doctor.py\n' "$TARGET"
