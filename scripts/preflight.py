#!/usr/bin/env python3
"""Environment preflight checks for the ai-test-flow skill.

The checks are generic and configured in JSON. Relative paths resolve against
the configuration file's directory so a workspace can be moved as a whole.

Exit codes follow verify.sh: 0 PASS, 1 FAIL, 2 config/usage, 3 SKIP.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_SKIP = 3

PROBE_TABLE = "__ai_preflight_probe__"


class ConfigError(Exception):
    """Raised for a malformed or unusable configuration."""


def _within(path: Path, base: Path) -> Path:
    if path.is_absolute():
        return path
    return (base / path).resolve()


def _check_file_exists(spec: dict, base: Path) -> str:
    path = _within(Path(spec["path"]), base)
    if not path.is_file():
        raise AssertionError("missing file: %s" % path)
    return "file exists: %s" % path


def _check_dir_exists(spec: dict, base: Path) -> str:
    path = _within(Path(spec["path"]), base)
    if not path.is_dir():
        raise AssertionError("missing directory: %s" % path)
    return "directory exists: %s" % path


def _check_files_exist(spec: dict, base: Path) -> str:
    missing = [
        str(_within(Path(item), base))
        for item in spec.get("paths", [])
        if not _within(Path(item), base).is_file()
    ]
    if missing:
        raise AssertionError("missing files: %s" % ", ".join(missing))
    return "%d file(s) present" % len(spec.get("paths", []))


def _check_disk_space(spec: dict, base: Path) -> str:
    path = _within(Path(spec["path"]), base)
    minimum = int(spec.get("min_free_mb", 0))
    if not path.exists():
        raise AssertionError("path does not exist: %s" % path)
    free_mb = shutil.disk_usage(path).free // (1024 * 1024)
    if free_mb < minimum:
        raise AssertionError("free space %d MiB < %d MiB" % (free_mb, minimum))
    return "free space %d MiB (>= %d)" % (free_mb, minimum)


def _check_dir_writable(spec: dict, base: Path) -> str:
    path = _within(Path(spec["path"]), base)
    if not path.is_dir():
        raise AssertionError("missing directory: %s" % path)
    probe = path / (".preflight-probe-%d" % os.getpid())
    try:
        probe.write_text("probe", encoding="utf-8")
    except OSError as exc:
        raise AssertionError("directory is not writable: %s (%s)" % (path, exc))
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
    return "directory is writable: %s" % path


def _check_sqlite_writable(spec: dict, base: Path) -> str:
    path = _within(Path(spec["path"]), base)
    if not path.is_file():
        raise AssertionError("missing database: %s" % path)
    connection = None
    try:
        connection = sqlite3.connect(str(path), isolation_level=None)
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS %s (value INTEGER)" % PROBE_TABLE
        )
        connection.execute("INSERT INTO %s (value) VALUES (1)" % PROBE_TABLE)
        connection.execute("ROLLBACK")
    except sqlite3.Error as exc:
        raise AssertionError("database is not writable: %s (%s)" % (path, exc))
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass
    return "database is writable: %s" % path


def _latest_mtime(path: Path) -> tuple[float, Path]:
    if path.is_file():
        return path.stat().st_mtime, path
    newest = (0.0, path)
    for item in path.rglob("*"):
        if item.is_file():
            mtime = item.stat().st_mtime
            if mtime > newest[0]:
                newest = (mtime, item)
    return newest


def _check_build_freshness(spec: dict, base: Path) -> str:
    artifact = _within(Path(spec["artifact"]), base)
    if not artifact.is_file():
        raise AssertionError("missing artifact: %s" % artifact)
    artifact_mtime = artifact.stat().st_mtime
    newest = (0.0, None)
    for source in spec.get("sources", []):
        path = _within(Path(source), base)
        if not path.exists():
            raise AssertionError("missing source: %s" % path)
        candidate = _latest_mtime(path)
        if candidate[0] > newest[0]:
            newest = candidate
    if newest[1] is not None and newest[0] > artifact_mtime:
        raise AssertionError(
            "artifact is stale: %s is newer than %s" % (newest[1], artifact)
        )
    return "artifact is newer than sources: %s" % artifact


def _process_names() -> set[str]:
    names: set[str] = set()
    try:
        if os.name == "nt":
            output = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            ).stdout
            for line in output.splitlines():
                if line.startswith('"'):
                    names.add(line.split('","', 1)[0].strip('"').lower())
        else:
            output = subprocess.run(
                ["ps", "-A", "-o", "comm="],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            ).stdout
            for line in output.splitlines():
                names.add(os.path.basename(line.strip()).lower())
    except (OSError, subprocess.SubprocessError):
        pass
    return names


def _check_process(spec: dict, base: Path, present: bool) -> str:
    name = str(spec["name"]).lower()
    variants = {name, name + ".exe"}
    found = bool(_process_names() & variants)
    if present and not found:
        raise AssertionError("process is not running: %s" % name)
    if not present and found:
        raise AssertionError("process is running: %s" % name)
    return "process %s: %s" % ("present" if present else "absent", name)


def _check_port(spec: dict, base: Path, should_be_free: bool) -> str:
    host = spec.get("host", "127.0.0.1")
    port = int(spec["port"])
    if should_be_free:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((host, port))
        except OSError as exc:
            raise AssertionError("port is in use: %s:%d (%s)" % (host, port, exc))
        finally:
            sock.close()
        return "port is free: %s:%d" % (host, port)
    timeout = float(spec.get("timeout_ms", 1000)) / 1000.0
    try:
        with socket.create_connection((host, port), timeout=timeout):
            pass
    except OSError as exc:
        raise AssertionError("cannot connect to %s:%d (%s)" % (host, port, exc))
    return "port is reachable: %s:%d" % (host, port)


def _run_command(spec: dict, base: Path) -> subprocess.CompletedProcess:
    command = spec["command"]
    cwd = _within(Path(spec.get("cwd", ".")), base)
    timeout = float(spec.get("timeout_s", 30))
    if isinstance(command, list):
        return subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    return subprocess.run(
        command,
        cwd=str(cwd),
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _check_command(spec: dict, base: Path) -> str:
    result = _run_command(spec, base)
    expected_exit = int(spec.get("expect_exit", 0))
    if result.returncode != expected_exit:
        raise AssertionError(
            "command exit %d != %d: %s"
            % (result.returncode, expected_exit, spec["command"])
        )
    pattern = spec.get("expect_regex")
    if pattern:
        combined = (result.stdout or "") + (result.stderr or "")
        if re.search(pattern, combined) is None:
            raise AssertionError("command output does not match %r" % pattern)
    return "command exit %d: %s" % (result.returncode, spec["command"])


def _check_env(spec: dict, base: Path) -> str:
    name = spec["name"]
    if name not in os.environ:
        raise AssertionError("environment variable is missing: %s" % name)
    value = os.environ[name]
    expected = spec.get("equals")
    if expected is not None and value != expected:
        raise AssertionError("%s=%r != %r" % (name, value, expected))
    pattern = spec.get("matches")
    if pattern and re.search(pattern, value) is None:
        raise AssertionError("%s=%r does not match %r" % (name, value, pattern))
    return "environment variable present: %s" % name


def _is_admin() -> bool:
    if os.name == "nt":
        import ctypes

        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _check_elevation(spec: dict, base: Path) -> str:
    expected = str(spec.get("expect", "admin")).lower()
    admin = _is_admin()
    if expected == "admin" and not admin:
        raise AssertionError("administrator privileges are required")
    if expected == "user" and admin:
        raise AssertionError("run as a normal user, not an administrator")
    return "elevation: %s" % ("admin" if admin else "user")


CHECKERS = {
    "file_exists": _check_file_exists,
    "dir_exists": _check_dir_exists,
    "files_exist": _check_files_exist,
    "disk_space": _check_disk_space,
    "dir_writable": _check_dir_writable,
    "sqlite_writable": _check_sqlite_writable,
    "build_freshness": _check_build_freshness,
    "process_present": lambda spec, base: _check_process(spec, base, True),
    "process_absent": lambda spec, base: _check_process(spec, base, False),
    "port_free": lambda spec, base: _check_port(spec, base, True),
    "port_open": lambda spec, base: _check_port(spec, base, False),
    "command": _check_command,
    "env": _check_env,
    "elevation": _check_elevation,
}


def load_config(path: Path) -> dict:
    if not path.is_file():
        raise ConfigError("missing config: %s" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ConfigError("invalid config: %s (%s)" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("checks", []), list):
        raise ConfigError("invalid config: 'checks' must be a list")
    if not all(isinstance(item, dict) for item in data.get("checks", [])):
        raise ConfigError("invalid config: every check must be an object")
    return data


def run_checks(checks: list, base: Path) -> list[dict]:
    results = []
    for index, spec in enumerate(checks):
        if not isinstance(spec, dict) or "id" not in spec or "type" not in spec:
            raise ConfigError("invalid check at index %d: id and type are required" % index)
        check_id = str(spec["id"])
        check_type = str(spec["type"])
        if check_type not in CHECKERS:
            raise ConfigError("unknown check type: %s" % check_type)
        started = time.time()
        try:
            message = CHECKERS[check_type](spec, base)
            status = "PASS"
        except AssertionError as exc:
            message = str(exc)
            status = "SKIP" if spec.get("optional") else "FAIL"
        except (
            KeyError,
            TypeError,
            ValueError,
            OSError,
            re.error,
            subprocess.SubprocessError,
        ) as exc:
            message = "invalid check %s: %s" % (check_id, exc)
            status = "FAIL"
        results.append(
            {
                "id": check_id,
                "type": check_type,
                "status": status,
                "message": message,
                "optional": bool(spec.get("optional")),
                "duration_ms": int((time.time() - started) * 1000),
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run ai-test-flow environment preflight checks."
    )
    parser.add_argument("--config", required=True, help="preflight JSON file")
    parser.add_argument("--json-out", help="write machine-readable results")
    parser.add_argument("--only", help="comma-separated check ids")
    args = parser.parse_args(argv)

    config_path = Path(args.config).resolve()
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    checks = config.get("checks", [])
    if args.only:
        wanted = [item.strip() for item in args.only.split(",") if item.strip()]
        checks = [item for item in checks if str(item.get("id")) in wanted]
        missing = sorted(set(wanted) - {str(item.get("id")) for item in checks})
        if missing:
            print("unknown check id(s): %s" % ", ".join(missing), file=sys.stderr)
            return EXIT_USAGE

    started = time.time()
    try:
        results = run_checks(checks, config_path.parent)
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    for item in results:
        print(
            "[%s] %s (%s): %s"
            % (item["status"], item["id"], item["type"], item["message"])
        )

    failed = any(item["status"] == "FAIL" for item in results)
    blocking = [item for item in results if not item["optional"]]
    if failed:
        status = "FAIL"
    elif not blocking:
        # Only optional checks ran; there is no blocking evidence to pass.
        status = "SKIP"
    else:
        status = "PASS"
    payload = {
        "status": status,
        "checks": results,
        "source": str(config_path),
        "duration_ms": int((time.time() - started) * 1000),
    }
    if args.json_out:
        out = Path(args.json_out)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            print("cannot write json-out %s: %s" % (out, exc), file=sys.stderr)
            return EXIT_USAGE

    if not results:
        print("RESULT: SKIP (no checks configured)")
        return EXIT_SKIP
    print("RESULT: %s" % status)
    if status == "SKIP":
        return EXIT_SKIP
    return EXIT_FAIL if failed else EXIT_PASS


if __name__ == "__main__":
    sys.exit(main())
