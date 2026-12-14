#!/usr/bin/env python3
"""SQLite snapshot/diff helper for data-integrity tests.

snapshot: write table counts and row digests (optionally full rows) to JSON.
diff:     compare two snapshots and exit 0 (same) or 1 (different).

Exit codes: 0 same, 1 different, 2 usage/config.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

EXIT_SAME = 0
EXIT_DIFFERENT = 1
EXIT_USAGE = 2

FORMAT_VERSION = 1


def _connect_readonly(path: Path) -> sqlite3.Connection:
    uri = "file:%s?mode=ro" % quote(path.resolve().as_posix(), safe="/:")
    return sqlite3.connect(uri, uri=True)


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table_names(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [row[0] for row in rows]


def _serialize_row(row: tuple) -> str:
    return json.dumps(list(row), ensure_ascii=False, default=str)


def _snapshot_table(
    connection: sqlite3.Connection, name: str, include_rows: bool
) -> dict:
    columns = [
        row[1]
        for row in connection.execute(
            "PRAGMA table_info(%s)" % _quote_identifier(name)
        ).fetchall()
    ]
    rows = connection.execute(
        "SELECT * FROM %s" % _quote_identifier(name)
    ).fetchall()
    encoded = sorted(_serialize_row(row) for row in rows)
    digest = hashlib.sha256("\n".join(encoded).encode("utf-8")).hexdigest()
    data = {
        "columns": columns,
        "rows": len(encoded),
        "digest": digest,
    }
    if include_rows:
        data["rows_data"] = encoded
    return data


def command_snapshot(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    if not db_path.is_file():
        print("missing database: %s" % db_path, file=sys.stderr)
        return EXIT_USAGE
    try:
        connection = _connect_readonly(db_path)
    except sqlite3.Error as exc:
        print("cannot open database: %s (%s)" % (db_path, exc), file=sys.stderr)
        return EXIT_USAGE

    try:
        available = _table_names(connection)
        if args.tables:
            wanted = [item.strip() for item in args.tables.split(",") if item.strip()]
            missing = [item for item in wanted if item not in available]
            if missing:
                print("missing table(s): %s" % ", ".join(missing), file=sys.stderr)
                return EXIT_USAGE
            selected = wanted
        else:
            selected = available
        tables = {
            name: _snapshot_table(connection, name, args.full) for name in selected
        }
    except sqlite3.Error as exc:
        print("snapshot failed: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    finally:
        connection.close()

    payload = {
        "version": FORMAT_VERSION,
        "database": str(db_path),
        "full": bool(args.full),
        "tables": tables,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("tables: %d | rows: %d" % (len(tables), sum(t["rows"] for t in tables.values())))
    print("snapshot: %s" % out)
    print("RESULT: OK")
    return EXIT_SAME


def _load_snapshot(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("missing snapshot: %s" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid snapshot %s: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("tables"), dict):
        raise ValueError("invalid snapshot %s: 'tables' must be an object" % path)
    return data


def _compare_tables(before: dict, after: dict) -> tuple[list[str], list[str], list[str]]:
    before_names = set(before)
    after_names = set(after)
    added = sorted(after_names - before_names)
    removed = sorted(before_names - after_names)
    changed = []
    for name in sorted(before_names & after_names):
        left = before[name]
        right = after[name]
        if (
            left.get("rows") != right.get("rows")
            or left.get("digest") != right.get("digest")
            or left.get("columns") != right.get("columns")
        ):
            changed.append(name)
    return added, removed, changed


def _row_diff(name: str, before: dict, after: dict) -> tuple[list[str], list[str]]:
    # Counter preserves duplicate-row multiplicity; a plain set would hide
    # "the same row was inserted again".
    left = Counter(before.get("rows_data", []))
    right = Counter(after.get("rows_data", []))
    added = sorted((right - left).elements())
    removed = sorted((left - right).elements())
    return added, removed


def command_diff(args: argparse.Namespace) -> int:
    try:
        before_data = _load_snapshot(Path(args.before))
        after_data = _load_snapshot(Path(args.after))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    before = before_data["tables"]
    after = after_data["tables"]
    added, removed, changed = _compare_tables(before, after)

    lines = []
    if added:
        lines.append("added tables: %s" % ", ".join(added))
    if removed:
        lines.append("removed tables: %s" % ", ".join(removed))
    for name in changed:
        left = before[name]
        right = after[name]
        lines.append(
            "changed table %s: rows %s -> %s" % (name, left.get("rows"), right.get("rows"))
        )
        if "rows_data" in left and "rows_data" in right:
            added_rows, removed_rows = _row_diff(name, left, right)
            if added_rows:
                lines.append("  added rows: %d" % len(added_rows))
                for row in added_rows:
                    lines.append("    + %s" % row)
            if removed_rows:
                lines.append("  removed rows: %d" % len(removed_rows))
                for row in removed_rows:
                    lines.append("    - %s" % row)

    different = bool(added or removed or changed)
    for line in lines:
        print(line)
    print("RESULT: %s" % ("DIFFERENT" if different else "SAME"))

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        markdown = ["# Database snapshot diff", ""]
        if lines:
            markdown.extend("- %s" % line for line in lines)
        else:
            markdown.append("- no differences")
        markdown.extend(["", "RESULT: %s" % ("DIFFERENT" if different else "SAME")])
        out.write_text("\n".join(markdown) + "\n", encoding="utf-8")
        print("diff: %s" % out)

    return EXIT_DIFFERENT if different else EXIT_SAME


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Snapshot and diff SQLite databases for data-integrity tests."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    snap = subparsers.add_parser("snapshot", help="write a snapshot JSON file")
    snap.add_argument("--db", required=True)
    snap.add_argument("--out", required=True)
    snap.add_argument("--tables", help="comma-separated table names")
    snap.add_argument("--full", action="store_true", help="store sorted rows")
    snap.set_defaults(func=command_snapshot)

    diff = subparsers.add_parser("diff", help="compare two snapshots")
    diff.add_argument("--before", required=True)
    diff.add_argument("--after", required=True)
    diff.add_argument("--out", help="write a Markdown diff")
    diff.set_defaults(func=command_diff)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
