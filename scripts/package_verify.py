#!/usr/bin/env python3
"""Verify a file bundle against a SHA-256 manifest.

Manifest format:
  {"version": 1, "files": [{"path": "...", "size": 123, "sha256": "..."}]}

Use --generate to create or refresh a manifest from the current files.

Exit codes: 0 OK, 1 mismatch, 2 usage/config.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_USAGE = 2

FORMAT_VERSION = 1


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _matches(relative: str, patterns: list[str]) -> bool:
    return any(
        fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(Path(relative).name, pattern)
        for pattern in patterns
    )


def _collect_files(
    root: Path, manifest: Path, includes: list[str], excludes: list[str]
) -> tuple[list[Path], list[str]]:
    files = []
    skipped = []
    root_resolved = root.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.resolve() == manifest.resolve():
            continue
        relative = path.relative_to(root).as_posix()
        if includes and not _matches(relative, includes):
            continue
        if excludes and _matches(relative, excludes):
            continue
        try:
            path.resolve().relative_to(root_resolved)
        except ValueError:
            skipped.append(relative)
            continue
        files.append(path)
    return files, skipped


def command_generate(args: argparse.Namespace) -> int:
    root = Path(args.root)
    manifest = Path(args.manifest)
    if not root.is_dir():
        print("missing root: %s" % root, file=sys.stderr)
        return EXIT_USAGE
    files, skipped = _collect_files(root, manifest, args.include, args.exclude)
    for relative in skipped:
        print("skipped (escapes root): %s" % relative)
    entries = []
    for path in files:
        entries.append(
            {
                "path": path.relative_to(root).as_posix(),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps(
            {"version": FORMAT_VERSION, "files": entries},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("generated: %d file(s) -> %s" % (len(entries), manifest))
    print("RESULT: OK")
    return EXIT_OK


def _load_manifest(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("missing manifest: %s" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid manifest %s: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise ValueError("invalid manifest %s: 'files' must be a list" % path)
    return data


def command_verify(args: argparse.Namespace) -> int:
    root = Path(args.root)
    manifest = Path(args.manifest)
    if not root.is_dir():
        print("missing root: %s" % root, file=sys.stderr)
        return EXIT_USAGE
    try:
        data = _load_manifest(manifest)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    problems = []
    missing = 0
    size_mismatch = 0
    hash_mismatch = 0
    path_escape = 0
    expected_paths = set()
    root_resolved = root.resolve()
    for entry in data["files"]:
        # Accept Windows-style separators in hand-written manifests.
        relative = str(entry.get("path", "")).replace("\\", "/")
        expected_paths.add(relative)
        path = (root / relative).resolve()
        try:
            path.relative_to(root_resolved)
        except ValueError:
            problems.append("path escape: %s" % relative)
            path_escape += 1
            continue
        if not path.is_file():
            problems.append("missing: %s" % relative)
            missing += 1
            continue
        actual_size = path.stat().st_size
        if actual_size != entry.get("size"):
            problems.append(
                "size mismatch: %s (expected %s, actual %s)"
                % (relative, entry.get("size"), actual_size)
            )
            size_mismatch += 1
            continue
        if sha256_file(path) != entry.get("sha256"):
            problems.append("hash mismatch: %s" % relative)
            hash_mismatch += 1

    extra = []
    if args.strict_extra:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.resolve() == manifest.resolve():
                continue
            relative = path.relative_to(root).as_posix()
            if args.exclude and _matches(relative, args.exclude):
                continue
            try:
                path.resolve().relative_to(root_resolved)
            except ValueError:
                continue
            if relative not in expected_paths:
                extra.append("extra: %s" % relative)

    problems.extend(extra)
    status = "MISMATCH" if problems else "OK"
    for line in problems:
        print(line)
    print(
        "checked: %d | missing: %d | size: %d | hash: %d | "
        "escape: %d | extra: %d"
        % (
            len(data["files"]),
            missing,
            size_mismatch,
            hash_mismatch,
            path_escape,
            len(extra),
        )
    )

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "status": status,
                    "root": str(root),
                    "manifest": str(manifest),
                    "checked": len(data["files"]),
                    "missing": missing,
                    "size_mismatch": size_mismatch,
                    "hash_mismatch": hash_mismatch,
                    "path_escape": path_escape,
                    "extra": len(extra),
                    "problems": problems,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    print("RESULT: %s" % status)
    return EXIT_OK if not problems else EXIT_MISMATCH


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify a file bundle against a SHA-256 manifest."
    )
    parser.add_argument("--root", default=".", help="bundle root directory")
    parser.add_argument("--manifest", required=True, help="manifest JSON file")
    parser.add_argument("--generate", action="store_true", help="write a manifest")
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        help="glob to include for --generate (repeatable)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="glob to exclude for --generate and --strict-extra (repeatable)",
    )
    parser.add_argument(
        "--strict-extra", action="store_true", help="fail on files not in the manifest"
    )
    parser.add_argument("--json-out", help="write machine-readable results")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.generate:
        return command_generate(args)
    return command_verify(args)


if __name__ == "__main__":
    sys.exit(main())
