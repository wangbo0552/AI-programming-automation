#!/usr/bin/env python3
"""Environment preflight checks for the ai-test-flow skill.

The checks are generic and configured in JSON. Relative paths resolve against
the containing git repository root (falling back to the configuration file's
directory outside git), so a configuration under .claude/ai/ can use normal
project-relative paths.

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


def _resolve_base(config_path: Path) -> Path:
    try:
        result = subprocess.run(
            ["git", "-C", str(config_path.parent), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode == 0 and result.stdout.strip():
            return Path(result.stdout.strip()).resolve()
    except OSError:
        pass
    return config_path.parent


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


def _integrity_name(rid: int) -> str:
    return {
        0x0000: "untrusted",
        0x1000: "low",
        0x2000: "medium",
        0x2100: "medium-plus",
        0x3000: "high",
        0x4000: "system",
    }.get(rid, "0x%x" % rid)


def _windows_token_elevation(pid: int | None = None) -> tuple[bool, int]:
    """Return (elevated, integrity RID) for a process (current on None)."""
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x8
    TOKEN_ELEVATION = 20
    TOKEN_INTEGRITY_LEVEL = 25

    class TokenElevation(ctypes.Structure):
        _fields_ = [("TokenIsElevated", wintypes.DWORD)]

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    class TokenMandatoryLabel(ctypes.Structure):
        _fields_ = [("Label", SidAndAttributes)]

    kernel32 = ctypes.windll.kernel32
    advapi32 = ctypes.windll.advapi32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)

    if pid is None:
        process = kernel32.GetCurrentProcess()
        close_process = False
    else:
        process = kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        close_process = True
        if not process:
            raise AssertionError(
                "cannot open process %d (error %d); run the UI driver at "
                "the same or higher integrity"
                % (pid, ctypes.get_last_error())
            )

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        process, TOKEN_QUERY, ctypes.byref(token)
    ):
        if close_process:
            kernel32.CloseHandle(process)
        raise AssertionError(
            "cannot query the token of process %s (error %d); run the UI "
            "driver at the same or higher integrity"
            % ("current" if pid is None else str(pid), ctypes.get_last_error())
        )

    try:
        elevation = TokenElevation()
        size = wintypes.DWORD()
        if not advapi32.GetTokenInformation(
            token,
            TOKEN_ELEVATION,
            ctypes.byref(elevation),
            ctypes.sizeof(elevation),
            ctypes.byref(size),
        ):
            raise AssertionError("cannot query TokenElevation")

        size = wintypes.DWORD()
        advapi32.GetTokenInformation(
            token, TOKEN_INTEGRITY_LEVEL, None, 0, ctypes.byref(size)
        )
        buffer = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(
            token,
            TOKEN_INTEGRITY_LEVEL,
            buffer,
            size.value,
            ctypes.byref(size),
        ):
            raise AssertionError("cannot query TokenIntegrityLevel")

        label = ctypes.cast(
            buffer, ctypes.POINTER(TokenMandatoryLabel)
        ).contents
        count = advapi32.GetSidSubAuthorityCount(label.Label.Sid)
        rid = advapi32.GetSidSubAuthority(
            label.Label.Sid, int(count.contents.value) - 1
        ).contents.value
        return bool(elevation.TokenIsElevated), int(rid)
    finally:
        kernel32.CloseHandle(token)
        if close_process:
            kernel32.CloseHandle(process)


def _find_windows_pid(name: str) -> int | None:
    import ctypes
    from ctypes import wintypes

    TH32CS_SNAPPROCESS = 0x2

    class ProcessEntry32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    kernel32.Process32FirstW.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ProcessEntry32W),
    ]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ProcessEntry32W),
    ]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    basename = os.path.basename(name).lower()
    targets = {basename}
    if not basename.endswith(".exe"):
        targets.add(basename + ".exe")

    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise AssertionError("cannot enumerate processes")
    entry = ProcessEntry32W()
    entry.dwSize = ctypes.sizeof(entry)
    try:
        present = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while present:
            if entry.szExeFile.lower() in targets:
                return int(entry.th32ProcessID)
            present = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return None


def _check_elevation_match(spec: dict, base: Path) -> str:
    """Fail when the driver cannot drive the target through UIPI."""
    if os.name != "nt":
        raise AssertionError("elevation_match requires Windows")
    pid = spec.get("pid")
    if pid is not None:
        pid = int(pid)
    else:
        process = str(spec.get("process", "")).strip()
        if not process:
            raise AssertionError(
                "elevation_match requires 'process' or 'pid'"
            )
        pid = _find_windows_pid(process)
        if pid is None:
            raise AssertionError("process not found: %s" % process)

    driver_elevated, driver_rid = _windows_token_elevation()
    target_elevated, target_rid = _windows_token_elevation(pid)
    driver = "%s(0x%x)" % (_integrity_name(driver_rid), driver_rid)
    target = "%s(0x%x)" % (_integrity_name(target_rid), target_rid)
    if driver_rid < target_rid or (target_elevated and not driver_elevated):
        raise AssertionError(
            "elevation mismatch (UIPI): driver=%s target=%s pid=%d; run the "
            "UI driver at the same or higher integrity (uia_smoke.ps1 "
            "-Elevate, one UAC prompt)" % (driver, target, pid)
        )
    return "elevation compatible: driver=%s target=%s pid=%d" % (
        driver,
        target,
        pid,
    )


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
    "elevation_match": _check_elevation_match,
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
    base = _resolve_base(config_path)
    try:
        results = run_checks(checks, base)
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
