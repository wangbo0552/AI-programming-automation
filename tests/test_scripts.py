from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def find_bash() -> str:
    """Return a bash executable that subprocess can actually run.

    On Windows, CreateProcess searches System32 before PATH, so a bare
    "bash" resolves to the WSL stub on GitHub runners instead of Git Bash.
    Prefer the Git for Windows install explicitly.
    """
    if os.name != "nt":
        return "bash"
    candidates = []
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(variable)
        if base:
            candidates.append(Path(base) / "Git" / "bin" / "bash.exe")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Git" / "bin" / "bash.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("bash")
    return found or "bash"


BASH = find_bash()


def run(cmd, cwd, env=None, timeout=90):
    if isinstance(cmd, (list, tuple)) and cmd and cmd[0] == "bash":
        cmd = [BASH, *cmd[1:]]
    full_env = os.environ.copy()
    full_env.setdefault("PYTHONIOENCODING", "utf-8")
    if env:
        full_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=full_env,
        timeout=timeout,
    )


class VerifyShTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude" / "ai").mkdir(parents=True)
        self.config = self.root / ".claude" / "ai" / "workflow.env"
        self.script = ROOT / "scripts" / "verify.sh"
        init = run(["git", "init", "-q"], self.root)
        self.assertEqual(init.returncode, 0, init.stderr)

    def test_skips_without_commands(self):
        self.config.write_text("TEST_EXES=()\n", encoding="utf-8")
        result = run(["bash", str(self.script), "full"], self.root)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)
        self.assertIn("skipped", result.stdout)

    def test_allow_empty_passes(self):
        self.config.write_text("TEST_EXES=()\n", encoding="utf-8")
        result = run(["bash", str(self.script), "full", "--allow-empty"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        self.assertIn("--allow-empty", result.stdout)

    def test_runs_from_repository_root(self):
        self.config.write_text('BUILD_LIB_CMD="pwd > pwd.txt"\nTEST_EXES=()\n', encoding="utf-8")
        sub = self.root / "sub"
        sub.mkdir()
        result = run(["bash", str(self.script), "lib"], sub)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.root / "pwd.txt").is_file(), result.stdout)
        self.assertFalse((sub / "pwd.txt").exists(), result.stdout)

    def test_writes_summary_artifact(self):
        self.config.write_text('BUILD_LIB_CMD="true"\nTEST_EXES=()\n', encoding="utf-8")
        result = run(["bash", str(self.script), "lib"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summaries = sorted(
            (self.root / ".claude" / "ai" / "logs").glob("summary-*.md")
        )
        self.assertEqual(len(summaries), 1, result.stdout)
        text = summaries[0].read_text(encoding="utf-8")
        self.assertIn("# Verification summary", text)
        self.assertIn("- mode: lib", text)
        self.assertIn("`true`", text)
        self.assertIn("RESULT: PASS", text)

    def test_error_pattern_is_configurable(self):
        self.config.write_text(
            'BUILD_LIB_CMD="echo CUSTOM_ERROR && false"\n'
            'ERROR_PATTERN="CUSTOM_ERROR"\n'
            "TEST_EXES=()\n",
            encoding="utf-8",
        )
        result = run(["bash", str(self.script), "lib"], self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("CUSTOM_ERROR", result.stdout)

    def test_fails_when_build_fails(self):
        self.config.write_text('BUILD_LIB_CMD="false"\nTEST_EXES=()\n', encoding="utf-8")
        result = run(["bash", str(self.script), "full"], self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_test_cmds_and_counts(self):
        self.config.write_text(
            "TEST_EXES=()\n"
            'TEST_CMDS=("printf \'test cases: 3\\nassertions: 7\\n\'")\n',
            encoding="utf-8",
        )
        result = run(["bash", str(self.script), "quick"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        logs = self.root / ".claude" / "ai" / "logs"
        jsons = sorted(logs.glob("summary-*.json"))
        self.assertEqual(len(jsons), 1, result.stdout)
        data = json.loads(jsons[0].read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["totals"]["cases"], 3)
        self.assertEqual(data["totals"]["assertions"], 7)
        self.assertEqual(data["steps"][0]["name"], "test-cmd-1")
        self.assertIn("test cases: 3", result.stdout)
        self.assertIn("assertions: 7", result.stdout)

    def test_json_out_and_failure_recorded(self):
        self.config.write_text(
            'BUILD_LIB_CMD="false"\nTEST_EXES=()\n', encoding="utf-8"
        )
        out = self.root / "out.json"
        result = run(
            ["bash", str(self.script), "lib", "--json-out", str(out)],
            self.root,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "FAIL")
        self.assertEqual(data["steps"][0]["exit"], 1)
        self.assertEqual(data["steps"][0]["name"], "lib")

    def commit_all(self):
        self.assertEqual(
            run(
                ["git", "config", "user.email", "test@example.com"], self.root
            ).returncode,
            0,
        )
        self.assertEqual(
            run(["git", "config", "user.name", "test"], self.root).returncode,
            0,
        )
        self.assertEqual(run(["git", "add", "-A"], self.root).returncode, 0)
        result = run(["git", "commit", "-q", "-m", "base"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def summary_text(self, result):
        match = re.search(r"^summary: (.+)$", result.stdout, re.MULTILINE)
        self.assertIsNotNone(match, result.stdout)
        return Path(match.group(1).strip()).read_text(encoding="utf-8")

    def test_step_logs_are_isolated_per_run(self):
        self.config.write_text(
            'BUILD_LIB_CMD="echo run"\nTEST_EXES=()\n', encoding="utf-8"
        )
        first = run(["bash", str(self.script), "lib"], self.root)
        second = run(["bash", str(self.script), "lib"], self.root)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        logs = self.root / ".claude" / "ai" / "logs"
        lib_logs = sorted(logs.glob("*/lib.log"))
        self.assertEqual(len(lib_logs), 2, first.stdout + second.stdout)
        summaries = sorted(logs.glob("summary-*.md"))
        self.assertEqual(len(summaries), 2)
        text = "\n".join(path.read_text(encoding="utf-8") for path in summaries)
        stamps = {path.parent.name for path in lib_logs}
        self.assertEqual(len(stamps), 2)
        for stamp in stamps:
            self.assertIn(stamp, text)

    def _auto_config(self):
        return (
            'BUILD_LIB_CMD="true"\n'
            'BUILD_APP_CMD="true"\n'
            'BUILD_TESTS_CMD="true"\n'
            'AUTO_LIB_PATHS="apparatus/"\n'
            'AUTO_APP_PATHS="client/"\n'
            "TEST_EXES=()\n"
        )

    def _prepare_auto_repo(self, config_text=None):
        (self.root / "apparatus").mkdir()
        (self.root / "apparatus" / "a.cpp").write_text("v1\n", encoding="utf-8")
        (self.root / "client").mkdir()
        (self.root / "client" / "b.cpp").write_text("v1\n", encoding="utf-8")
        (self.root / "README.md").write_text("# demo\n", encoding="utf-8")
        self.config.write_text(
            config_text or self._auto_config(), encoding="utf-8"
        )
        self.commit_all()
        # A real repository has a fetched baseline ref; the old tests only
        # passed by accident because AUTO_BASE was never resolved.
        ref = run(
            ["git", "update-ref", "refs/remotes/origin/main", "HEAD"],
            self.root,
        )
        self.assertEqual(ref.returncode, 0, ref.stderr)

    def test_auto_routes_library_only(self):
        self._prepare_auto_repo()
        (self.root / "apparatus" / "a.cpp").write_text("v2\n", encoding="utf-8")
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = self.summary_text(result)
        self.assertIn("## lib", summary)
        self.assertNotIn("## app", summary)
        self.assertIn("- mode: auto", summary)

    def test_auto_routes_app_to_full(self):
        self._prepare_auto_repo()
        (self.root / "client" / "b.cpp").write_text("v2\n", encoding="utf-8")
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = self.summary_text(result)
        self.assertIn("## lib", summary)
        self.assertIn("## app", summary)

    def test_auto_skips_docs_only(self):
        self._prepare_auto_repo()
        (self.root / "README.md").write_text("# demo v2\n", encoding="utf-8")
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)
        self.assertIn("no build-affecting changes", result.stdout)

    def test_auto_falls_back_to_full_when_unconfigured(self):
        config = (
            'BUILD_LIB_CMD="true"\n'
            'BUILD_APP_CMD="true"\n'
            "TEST_EXES=()\n"
        )
        self._prepare_auto_repo(config)
        (self.root / "apparatus" / "a.cpp").write_text("v2\n", encoding="utf-8")
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("path prefixes not configured", result.stdout)
        summary = self.summary_text(result)
        self.assertIn("## lib", summary)
        self.assertIn("## app", summary)

    def test_auto_keeps_committed_change_when_docs_are_dirty(self):
        self._prepare_auto_repo()
        branch = run(["git", "checkout", "-q", "-b", "feature"], self.root)
        self.assertEqual(branch.returncode, 0, branch.stderr)
        (self.root / "apparatus" / "a.cpp").write_text("v2\n", encoding="utf-8")
        added = run(["git", "add", "apparatus/a.cpp"], self.root)
        self.assertEqual(added.returncode, 0, added.stderr)
        committed = run(
            ["git", "commit", "-q", "-m", "source change"], self.root
        )
        self.assertEqual(
            committed.returncode, 0, committed.stdout + committed.stderr
        )
        # An uncommitted docs edit must not mask the committed source change.
        (self.root / "README.md").write_text("# demo v2\n", encoding="utf-8")
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("no build-affecting changes", result.stdout)
        summary = self.summary_text(result)
        self.assertIn("## lib", summary)
        self.assertNotIn("## app", summary)

    def test_auto_sees_untracked_source_file(self):
        self._prepare_auto_repo()
        (self.root / "apparatus" / "new_feature.cpp").write_text(
            "v1\n", encoding="utf-8"
        )
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("no build-affecting changes", result.stdout)
        summary = self.summary_text(result)
        self.assertIn("## lib", summary)
        self.assertNotIn("## app", summary)

    def test_auto_falls_back_to_full_when_base_ref_is_missing(self):
        self._prepare_auto_repo()
        removed = run(
            ["git", "update-ref", "-d", "refs/remotes/origin/main"], self.root
        )
        self.assertEqual(removed.returncode, 0, removed.stderr)
        result = run(["bash", str(self.script), "auto"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("cannot resolve AUTO_BASE origin/main", result.stdout)
        self.assertNotIn("no build-affecting changes", result.stdout)
        summary = self.summary_text(result)
        self.assertIn("## lib", summary)
        self.assertIn("## app", summary)

    def test_notes_when_tests_do_not_grow(self):
        (self.root / "src").mkdir()
        (self.root / "src" / "a.cpp").write_text("v1\n", encoding="utf-8")
        self.config.write_text(
            "TEST_EXES=()\n"
            'TEST_CMDS=("printf \'test cases: 2\\nassertions: 3\\n\'")\n',
            encoding="utf-8",
        )
        self.commit_all()
        (self.root / "src" / "a.cpp").write_text("v2\n", encoding="utf-8")
        first = run(["bash", str(self.script), "quick"], self.root)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertNotIn("note: test cases/assertions", first.stdout)
        time.sleep(0.05)
        second = run(["bash", str(self.script), "quick"], self.root)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("note: test cases/assertions unchanged", second.stdout)
        self.assertIn("2/3 -> 2/3", second.stdout)


class BehaviorDiffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        (self.root / "include").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "include" / "api.h").write_text("// v1\n", encoding="utf-8")
        (self.root / "tests" / "test_a.cpp").write_text("// v1\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        self.git("branch", "-M", "main")
        self.git("checkout", "-q", "-b", "feature")
        (self.root / "include" / "api.h").write_text("// v2\n", encoding="utf-8")
        (self.root / "tests" / "test_a.cpp").write_text("// v2\n", encoding="utf-8")
        (self.root / "src").mkdir()
        (self.root / "src" / "big.cpp").write_text(
            "\n".join(f"int v{i};" for i in range(250)) + "\n", encoding="utf-8"
        )
        self.git("add", ".")
        self.git("commit", "-q", "-m", "change")

    def git(self, *args):
        result = run(["git", *args], self.root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_flags(self):
        result = run([PYTHON, str(ROOT / "scripts" / "behavior_diff.py"), "--base", "main"], self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("public-api", result.stdout)
        self.assertIn("test", result.stdout)
        self.assertIn("large", result.stdout)


class SessionMetricsTest(unittest.TestCase):
    def test_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            records = [
                {"type": "cost-state", "totalCostUSD": 1.5, "timestamp": "2026-01-01T00:00:00Z"},
                {
                    "type": "system",
                    "subtype": "turn_duration",
                    "durationMs": 3600000,
                    "timestamp": "2026-01-01T00:00:01Z",
                },
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "tool_use", "name": "Bash", "input": {"command": "msbuild x"}}
                        ]
                    },
                    "timestamp": "2026-01-01T00:00:02Z",
                },
                {
                    "type": "user",
                    "origin": {"kind": "human"},
                    "message": {"content": "hello"},
                    "timestamp": "2026-01-01T00:00:03Z",
                },
            ]
            (root / "session.jsonl").write_text(
                "\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8"
            )
            result = run(
                [PYTHON, str(ROOT / "scripts" / "session_metrics.py"), "--root", str(root)], ROOT
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("sessions: 1", result.stdout)
            self.assertIn("$1.50", result.stdout)
            self.assertIn("1.00 h", result.stdout)


def load_session_metrics():
    spec = importlib.util.spec_from_file_location(
        "session_metrics", ROOT / "scripts" / "session_metrics.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_format_changed():
    spec = importlib.util.spec_from_file_location(
        "format_changed", ROOT / "scripts" / "format_changed.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SessionMetricsCategoryTest(unittest.TestCase):
    def test_build_requires_real_command(self):
        metrics = load_session_metrics()
        self.assertEqual(metrics.category("where msbuild"), "other")
        self.assertEqual(metrics.category("grep -i qtmsbuild build.log"), "search")
        self.assertEqual(metrics.category("cat build.log | grep msbuild"), "search")
        self.assertEqual(metrics.category("msbuild foo.sln"), "build")
        self.assertEqual(
            metrics.category("export X=1 && '/c/VS/MSBuild.exe' foo.sln"), "build"
        )
        self.assertEqual(
            metrics.category('"/c/Program Files/VS/MSBuild.exe" foo.sln'), "build"
        )
        self.assertEqual(metrics.category("C:/VS/MSBuild.exe foo.sln"), "build")
        self.assertEqual(metrics.category("cmake --build build"), "build")
        self.assertEqual(metrics.category("cd build\nmake"), "build")
        self.assertEqual(metrics.category("cd build && cmake --build ."), "build")
        self.assertEqual(metrics.category("mingw32-make"), "build")
        self.assertEqual(metrics.category("gmake"), "build")
        self.assertEqual(metrics.category("make.exe"), "build")
        self.assertEqual(metrics.category("ninja.exe"), "build")
        self.assertEqual(metrics.category("env CC=gcc make"), "build")
        self.assertEqual(metrics.category("time make"), "build")
        self.assertEqual(metrics.category("cmd /c msbuild foo"), "build")
        self.assertEqual(metrics.category('powershell -c "msbuild foo"'), "build")
        # Quoted separators must not create fake command segments.
        self.assertEqual(
            metrics.category('git commit -m "fix; make it work"'), "git"
        )
        self.assertEqual(metrics.category('echo "note; make sure"'), "other")


class SessionMetricsSubagentTest(unittest.TestCase):
    def test_subagents_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "s1" / "subagents").mkdir(parents=True)
            main_records = [
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "tool_use", "name": "Read", "input": {"file_path": "a"}}
                        ]
                    },
                    "timestamp": "2026-01-01T00:00:00Z",
                }
            ]
            (root / "s1.jsonl").write_text(
                "\n".join(json.dumps(record) for record in main_records) + "\n",
                encoding="utf-8",
            )
            agent_records = [
                {
                    "type": "assistant",
                    "isSidechain": True,
                    "message": {
                        "content": [
                            {"type": "tool_use", "name": "Bash", "input": {"command": "msbuild x"}}
                        ],
                        "usage": {"output_tokens": 123, "cache_read_input_tokens": 456},
                    },
                    "timestamp": "2026-01-01T00:00:01Z",
                }
            ]
            (root / "s1" / "subagents" / "agent-abc.jsonl").write_text(
                "\n".join(json.dumps(record) for record in agent_records) + "\n",
                encoding="utf-8",
            )
            result = run(
                [PYTHON, str(ROOT / "scripts" / "session_metrics.py"), "--root", str(root)],
                ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("subagent runs: 1", result.stdout)
            self.assertIn("subagent tool calls: 1", result.stdout)
            self.assertIn("## Subagents", result.stdout)
            section = result.stdout.split("## Subagents", 1)[1]
            rows = [line for line in section.splitlines() if "`s1`" in line]
            self.assertTrue(rows, result.stdout)
            self.assertIn("`abc`", rows[0])
            self.assertIn("123", rows[0])
            self.assertIn("## Tokens", result.stdout)
            self.assertIn("cache create", result.stdout)

            filtered = run(
                [
                    PYTHON,
                    str(ROOT / "scripts" / "session_metrics.py"),
                    "--root",
                    str(root),
                    "--since",
                    "2026-01-02",
                ],
                ROOT,
            )
            self.assertEqual(filtered.returncode, 0, filtered.stderr)
            self.assertNotIn("## Subagents", filtered.stdout)


class FormatChangedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        (self.root / ".clang-format").write_text("{ BasedOnStyle: LLVM }\n", encoding="utf-8")
        (self.root / "a.cpp").write_text("int main() {\n  return 0;\n}\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        self.git("branch", "-M", "main")
        (self.root / "a.cpp").write_text("// changed\nint main() {\n  return 0;\n}\n", encoding="utf-8")

    def git(self, *args):
        result = run(["git", *args], self.root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dry_run(self):
        result = run([PYTHON, str(ROOT / "scripts" / "format_changed.py"), "--dry-run"], self.root)
        if result.returncode == 2 and "clang-format not found" in (result.stderr + result.stdout):
            self.skipTest("clang-format not installed")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_detects_staged_change(self):
        self.git("add", "a.cpp")
        ranges = load_format_changed().changed_ranges(str(self.root))
        self.assertIn("a.cpp", ranges)

    def test_detects_committed_branch_change_against_base(self):
        self.git("checkout", "-q", "-b", "feature")
        self.git("add", "a.cpp")
        self.git("commit", "-q", "-m", "change")
        ranges = load_format_changed().changed_ranges(str(self.root), base="main")
        self.assertIn("a.cpp", ranges)


class PluginManifestTest(unittest.TestCase):
    def test_manifest(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "ai-workflow")
        self.assertRegex(plugin["version"], r"^\d+\.\d+\.\d+$")
        listed = {item["name"]: item for item in market["plugins"]}
        self.assertIn(plugin["name"], listed)
        self.assertEqual(listed[plugin["name"]]["version"], plugin["version"])

    def test_changelog_has_current_version(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## {plugin['version']}", changelog)

    def test_skills_have_frontmatter(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(len(skills), 8)
        names = set()
        for path in skills:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---"), path)
            frontmatter = text.split("---", 2)[1]
            self.assertIn("name:", frontmatter, path)
            self.assertIn("description:", frontmatter, path)
            names.add(frontmatter.split("name:", 1)[1].splitlines()[0].strip())
        self.assertEqual(
            names,
            {
                "ai-feature-flow",
                "ai-test-flow",
                "ai-verify",
                "ai-risk-review",
                "ai-brainstorm",
                "ai-tdd",
                "ai-debug",
                "ai-subagent-dev",
            },
        )

    def test_debug_skill_assets_exist(self):
        assets = [
            ROOT / "skills" / "ai-debug" / "SKILL.md",
            ROOT / "skills" / "ai-debug" / "references" / "root-cause-tracing.md",
            ROOT / "skills" / "ai-debug" / "references" / "defense-in-depth.md",
            ROOT / "skills" / "ai-debug" / "references" / "condition-based-waiting.md",
        ]
        for path in assets:
            self.assertTrue(path.is_file(), path)
        text = assets[0].read_text(encoding="utf-8")
        for token in (
            "NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST",
            "Phase 1 根因调查",
            "Phase 4 实现与验证",
            "诊断报告",
            "file:line",
            "回归测试",
            "3 次",
            "root-cause-tracing.md",
            "defense-in-depth.md",
            "condition-based-waiting.md",
        ):
            self.assertIn(token, text)

    def test_debug_handoffs_are_wired(self):
        feature = (ROOT / "skills" / "ai-feature-flow" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        test_flow = (ROOT / "skills" / "ai-test-flow" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        verify = (ROOT / "skills" / "ai-verify" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        for name, text in (
            ("ai-feature-flow", feature),
            ("ai-test-flow", test_flow),
            ("ai-verify", verify),
        ):
            self.assertIn("ai-debug", text, name)
        self.assertNotIn("systematic-debugging", feature)
        self.assertNotIn("systematic-debugging", verify)
        self.assertIn("blocked(environment)", test_flow)

    def test_method_skill_assets_exist(self):
        assets = [
            ROOT / "skills" / "ai-brainstorm" / "SKILL.md",
            ROOT / "skills" / "ai-tdd" / "SKILL.md",
            ROOT / "skills" / "ai-tdd" / "references" / "writing-good-tests.md",
            ROOT / "skills" / "ai-subagent-dev" / "SKILL.md",
            ROOT / "skills" / "ai-subagent-dev" / "prompts" / "implementer.md",
            ROOT / "skills" / "ai-subagent-dev" / "prompts" / "task-reviewer.md",
            ROOT / "skills" / "ai-subagent-dev" / "prompts" / "re-review.md",
        ]
        for path in assets:
            self.assertTrue(path.is_file(), path)
        tdd = assets[1].read_text(encoding="utf-8")
        for token in (
            "NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST",
            "验证 RED",
            "GREEN",
            "REFACTOR",
            "QTRY_VERIFY",
            "writing-good-tests.md",
        ):
            self.assertIn(token, tdd)
        brainstorm = assets[0].read_text(encoding="utf-8")
        for token in ("需求决策记录", "一轮集中提问", "ai-feature-flow"):
            self.assertIn(token, brainstorm)
        subagent = assets[3].read_text(encoding="utf-8")
        for token in (
            "task brief",
            "review package",
            "最多 3 轮",
            "ai-risk-review",
            "Review provenance",
            "flow_check.py",
        ):
            self.assertIn(token, subagent)

    def test_method_skills_are_wired_without_external_plugins(self):
        feature = (ROOT / "skills" / "ai-feature-flow" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        debug = (ROOT / "skills" / "ai-debug" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        for token in ("ai-brainstorm", "ai-tdd", "ai-subagent-dev"):
            self.assertIn(token, feature)
        self.assertIn("ai-tdd", debug)
        scanned = list((ROOT / "skills").rglob("*.md")) + [
            ROOT / "templates" / "CLAUDE.snippet.md"
        ]
        for path in scanned:
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("superpowers", text, path)
            self.assertNotIn("systematic-debugging", text, path)

    def test_test_flow_assets_exist(self):
        assets = [
            ROOT / "skills" / "ai-test-flow" / "SKILL.md",
            ROOT / "templates" / "e2e" / "test-plan.md",
            ROOT / "templates" / "e2e" / "cases.example.json",
            ROOT / "templates" / "e2e" / "preflight.example.json",
            ROOT / "templates" / "data-migration" / "README.md",
            ROOT / "templates" / "data-migration" / "cases.example.json",
            ROOT / "templates" / "tier1.md",
            ROOT / "scripts" / "uia_to_cases.py",
            ROOT / "scripts" / "doctor.py",
            ROOT / "docs" / "TESTING.md",
            ROOT / "docs" / "CONTRACTS.md",
        ]
        for path in assets:
            self.assertTrue(path.is_file(), path)

    def test_ui_smoke_has_test_actions(self):
        text = (ROOT / "templates" / "ui-smoke" / "uia_smoke.ps1").read_text(
            encoding="utf-8"
        )
        for action in (
            "wait_for",
            "assert_text",
            "expect_dialog",
            "dismiss_dialog",
            "process_alive",
            "crash_check",
            "click_at",
            "refresh",
            "ELEVATION_MISMATCH",
            "Elevate",
        ):
            self.assertIn(action, text, action)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / ".claude" / "ai"
        self.work.mkdir(parents=True)
        shutil.copyfile(
            ROOT / "scripts" / "flow_check.py", self.work / "flow_check.py"
        )
        self.script = ROOT / "scripts" / "session_status.py"

    def run_hook(self, cwd, extra_env=None):
        full_env = os.environ.copy()
        for name in ("PYTHONIOENCODING", "PYTHONUTF8"):
            full_env.pop(name, None)
        if extra_env:
            full_env.update(extra_env)
        return subprocess.run(
            [PYTHON, str(self.script)],
            cwd=str(self.root),
            input=json.dumps({"cwd": str(cwd)}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=full_env,
        )

    def test_hooks_json_points_to_session_status(self):
        data = json.loads(
            (ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8")
        )
        entries = data["hooks"]["SessionStart"]
        self.assertTrue(entries)
        command = entries[0]["hooks"][0]
        self.assertEqual(command["type"], "command")
        self.assertIn("session_status.py", json.dumps(command))
        self.assertIn("${CLAUDE_PLUGIN_ROOT}", json.dumps(command))

    def test_quiet_without_artifacts(self):
        result = self.run_hook(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "")

    def test_prints_status_when_artifacts_exist(self):
        (self.work / "tier1.md").write_text(
            "---\nschema: 1\nartifact: tier1\ntier: 1\n---\n\n## Change\n\n- What: x\n",
            encoding="utf-8",
        )
        result = self.run_hook(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[ai-workflow]", result.stdout)
        self.assertIn("tier: 1", result.stdout)


    def test_prints_chinese_status_under_gbk_stdio(self):
        (self.work / "plan.md").write_text(
            "---\nschema: 1\nartifact: plan\ntier: 2\n---\n\n"
            "# Plan\n\n"
            "## Manual acceptance\n\n"
            "- [ ] 引用图片/记录删除弹窗出现“Delete source files”勾选项\n",
            encoding="utf-8",
        )
        result = self.run_hook(self.root, extra_env={"PYTHONIOENCODING": "gbk"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("引用图片/记录删除弹窗出现“Delete source files”勾选项", result.stdout)


class InitWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.script = ROOT / "scripts" / "init_workspace.sh"
        self.git("init", "-q")

    def git(self, *args, cwd=None):
        result = run(["git", *args], cwd or self.root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def run_init(self, *args):
        return run(["bash", str(self.script), *args], ROOT)

    def test_copies_scripts_and_config(self):
        result = self.run_init(str(self.root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        work = self.root / ".claude" / "ai"
        for name in (
            "verify.sh",
            "behavior_diff.py",
            "format_changed.py",
            "session_metrics.py",
            "preflight.py",
            "e2e_report.py",
            "db_snapshot.py",
            "package_verify.py",
            "flow_check.py",
            "doctor.py",
            "uia_to_cases.py",
            "agent_dag.py",
            "agent_runtime.py",
            "agent_coordinator.py",
            "workflow.env",
            "VERSION",
        ):
            self.assertTrue((work / name).is_file(), name)
        lines = (self.root / ".git" / "info" / "exclude").read_text(
            encoding="utf-8"
        ).splitlines()
        self.assertIn(".claude/ai/", lines)
        self.assertNotIn(".claude/", lines)

    def test_idempotent(self):
        self.assertEqual(self.run_init(str(self.root)).returncode, 0)
        result = self.run_init(str(self.root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        exclude = (self.root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertEqual(exclude.count(".claude/ai/"), 1)

    def test_target_with_spaces(self):
        target = self.root / "my repo"
        target.mkdir()
        self.git("init", "-q", cwd=target)
        result = self.run_init(str(target))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((target / ".claude" / "ai" / "verify.sh").is_file())
        exclude = (target / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn(".claude/ai/", exclude)

    def test_force_only_overwrites_scripts(self):
        work = self.root / ".claude" / "ai"
        work.mkdir(parents=True)
        config = work / "workflow.env"
        config.write_text("# custom\n", encoding="utf-8")

        self.assertEqual(self.run_init(str(self.root)).returncode, 0)
        self.assertEqual(config.read_text(encoding="utf-8"), "# custom\n")

        self.assertEqual(self.run_init(str(self.root), "--force").returncode, 0)
        self.assertEqual(config.read_text(encoding="utf-8"), "# custom\n")

        self.assertEqual(
            self.run_init(str(self.root), "--force-config").returncode, 0
        )
        self.assertIn("BUILD_LIB_CMD", config.read_text(encoding="utf-8"))

    def test_fails_when_exclude_cannot_be_written(self):
        exclude = self.root / ".git" / "info" / "exclude"
        if exclude.exists():
            exclude.unlink()
        exclude.mkdir()
        result = self.run_init(str(self.root))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: FAIL", result.stdout + result.stderr)

    def test_rejects_unknown_option(self):
        result = self.run_init("--frce")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_non_git_target_is_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_init(tmp)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("not a git repository", result.stdout)
            self.assertTrue((Path(tmp) / ".claude" / "ai" / "verify.sh").is_file())

    def test_with_skeletons_copies_templates_and_keeps_existing(self):
        result = self.run_init(str(self.root), "--with-skeletons")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        work = self.root / ".claude" / "ai"
        for name in ("baseline.md", "plan.md", "ledger.md", "tier1.md"):
            self.assertTrue((work / name).is_file(), name)

        ledger = work / "ledger.md"
        ledger.write_text("# custom ledger\n", encoding="utf-8")
        result = self.run_init(str(self.root), "--with-skeletons")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(ledger.read_text(encoding="utf-8"), "# custom ledger\n")

    def test_profile_cmake_qt(self):
        (self.root / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.20)\n", encoding="utf-8"
        )
        result = self.run_init(str(self.root), "--profile", "cmake-qt")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        work = self.root / ".claude" / "ai"
        env_text = (work / "workflow.env").read_text(encoding="utf-8")
        self.assertIn("cmake --build", env_text)
        self.assertIn("ctest", env_text)
        preflight = json.loads(
            (work / "preflight.json").read_text(encoding="utf-8")
        )
        self.assertTrue(preflight["checks"])

    def test_profile_keeps_existing_config(self):
        work = self.root / ".claude" / "ai"
        work.mkdir(parents=True)
        config = work / "workflow.env"
        config.write_text("# custom\n", encoding="utf-8")
        result = self.run_init(str(self.root), "--profile", "cmake-qt")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(config.read_text(encoding="utf-8"), "# custom\n")
        result = self.run_init(
            str(self.root), "--profile", "cmake-qt", "--force-config"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("cmake --build", config.read_text(encoding="utf-8"))

    def test_profile_unknown_exits_2(self):
        result = self.run_init(str(self.root), "--profile", "nope")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_check_reports_outdated(self):
        self.assertEqual(self.run_init(str(self.root)).returncode, 0)
        script = self.root / ".claude" / "ai" / "verify.sh"
        script.write_text(
            script.read_text(encoding="utf-8") + "\n# local edit\n",
            encoding="utf-8",
        )
        result = self.run_init(str(self.root), "--check")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("[outdated] verify.sh", result.stdout)

    def test_check_clean(self):
        self.assertEqual(self.run_init(str(self.root)).returncode, 0)
        result = self.run_init(str(self.root), "--check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)


class PreflightTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.script = ROOT / "scripts" / "preflight.py"

    def write_config(self, checks):
        path = self.root / "preflight.json"
        path.write_text(json.dumps({"checks": checks}), encoding="utf-8")
        return path

    def run_preflight(self, config, *args):
        return run(
            [PYTHON, str(self.script), "--config", str(config), *args], self.root
        )

    def test_missing_config_exits_2(self):
        result = self.run_preflight(self.root / "missing.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("missing config", (result.stdout + result.stderr).lower())

    def test_invalid_config_exits_2(self):
        path = self.root / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        result = self.run_preflight(path)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("invalid config", (result.stdout + result.stderr).lower())

    def test_empty_checks_skip(self):
        result = self.run_preflight(self.write_config([]))
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)

    def test_file_and_optional_checks(self):
        present = self.root / "present.txt"
        present.write_text("x", encoding="utf-8")
        checks = [
            {"id": "present", "type": "file_exists", "path": str(present)},
            {
                "id": "optional",
                "type": "file_exists",
                "path": str(self.root / "missing.txt"),
                "optional": True,
            },
        ]
        out = self.root / "out.json"
        result = self.run_preflight(
            self.write_config(checks), "--json-out", str(out)
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "PASS")
        statuses = {item["id"]: item["status"] for item in data["checks"]}
        self.assertEqual(statuses["present"], "PASS")
        self.assertEqual(statuses["optional"], "SKIP")

    def test_blocking_failure(self):
        checks = [
            {
                "id": "missing",
                "type": "file_exists",
                "path": str(self.root / "nope"),
            }
        ]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_only_optional_checks_skip(self):
        checks = [
            {
                "id": "optional",
                "type": "file_exists",
                "path": str(self.root / "nope"),
                "optional": True,
            }
        ]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)

    def test_sqlite_writable(self):
        db = self.root / "a.db"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE t(x)")
        conn.commit()
        conn.close()
        checks = [{"id": "db", "type": "sqlite_writable", "path": str(db)}]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        checks = [
            {
                "id": "db",
                "type": "sqlite_writable",
                "path": str(self.root / "missing.db"),
            }
        ]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def test_build_freshness(self):
        artifact = self.root / "app.exe"
        source = self.root / "src.c"
        artifact.write_text("bin", encoding="utf-8")
        source.write_text("src", encoding="utf-8")
        now = time.time()
        os.utime(source, (now - 10, now - 10))
        os.utime(artifact, (now, now))
        checks = [
            {
                "id": "fresh",
                "type": "build_freshness",
                "artifact": str(artifact),
                "sources": [str(source)],
            }
        ]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        os.utime(source, (now + 10, now + 10))
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def test_command_check(self):
        checks = [
            {
                "id": "ok",
                "type": "command",
                "command": [PYTHON, "-c", "print('ok')"],
                "expect_exit": 0,
                "expect_regex": "ok",
            }
        ]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_elevation_match_checks_driver_against_target(self):
        checks = [
            {
                "id": "ui-elevation",
                "type": "elevation_match",
                "pid": os.getpid(),
            }
        ]
        result = self.run_preflight(self.write_config(checks))
        combined = result.stdout + result.stderr
        if os.name == "nt":
            self.assertEqual(result.returncode, 0, combined)
            self.assertIn("elevation compatible", result.stdout)
        else:
            self.assertEqual(result.returncode, 1, combined)
            self.assertIn("requires Windows", combined)

    def test_relative_paths_resolve_against_repo_root(self):
        self.assertEqual(run(["git", "init", "-q"], self.root).returncode, 0)
        config_dir = self.root / ".claude" / "ai"
        config_dir.mkdir(parents=True)
        path = config_dir / "preflight.json"
        path.write_text(
            json.dumps(
                {
                    "checks": [
                        {
                            "id": "ai-dir",
                            "type": "dir_exists",
                            "path": ".claude/ai",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        result = self.run_preflight(path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    @unittest.skipUnless(os.name == "nt", "Windows process tokens only")
    def test_elevation_match_requires_target(self):
        checks = [{"id": "ui-elevation", "type": "elevation_match"}]
        result = self.run_preflight(self.write_config(checks))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("requires 'process' or 'pid'", result.stdout + result.stderr)


class E2EReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.script = ROOT / "scripts" / "e2e_report.py"

    def write_results(self, cases, title="smoke"):
        path = self.root / "cases.json"
        path.write_text(
            json.dumps({"title": title, "cases": cases}), encoding="utf-8"
        )
        return path

    def run_report(self, results, out_dir):
        return run(
            [
                PYTHON,
                str(self.script),
                "--results",
                str(results),
                "--out-dir",
                str(out_dir),
            ],
            self.root,
        )

    def test_pass_report(self):
        results = self.write_results(
            [
                {
                    "id": "a",
                    "status": "pass",
                    "layer": "e2e",
                    "expected": "ok",
                    "actual": "ok",
                    "classification": "product",
                }
            ]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        self.assertTrue((out / "report.md").is_file())
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["totals"]["pass"], 1)

    def test_fail_exit_1(self):
        results = self.write_results(
            [{"id": "b", "status": "fail", "classification": "product"}]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: FAIL", result.stdout)
        self.assertIn("b", (out / "report.md").read_text(encoding="utf-8"))

    def test_blocked_exit_3(self):
        results = self.write_results(
            [{"id": "c", "status": "blocked", "classification": "environment"}]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: BLOCKED", result.stdout)

    def test_default_classification_follows_status(self):
        results = self.write_results(
            [
                {"id": "skip", "status": "skip"},
                {"id": "blocked", "status": "blocked"},
            ]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        by_id = {case["id"]: case for case in data["cases"]}
        self.assertEqual(by_id["skip"]["classification"], "expected")
        self.assertEqual(by_id["blocked"]["classification"], "environment")
        self.assertEqual(by_id["skip"]["classification_source"], "default")
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertNotIn("BLOCKED | product", report)

    def test_explicit_classification_is_kept(self):
        results = self.write_results(
            [{"id": "a", "status": "pass", "classification": "custom"}]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["cases"][0]["classification"], "custom")
        self.assertEqual(data["cases"][0]["classification_source"], "explicit")

    def test_all_skip_is_skip(self):
        results = self.write_results(
            [{"id": "a", "status": "skip", "expected": "blocked"}]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)
        self.assertIn("no case passed", result.stdout)

    def test_allow_all_skip_passes(self):
        results = self.write_results([{"id": "a", "status": "skip"}])
        out = self.root / "out"
        result = run(
            [
                PYTHON,
                str(self.script),
                "--results",
                str(results),
                "--out-dir",
                str(out),
                "--allow-all-skip",
            ],
            self.root,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(data["warnings"])

    def test_mixed_pass_and_skip_passes(self):
        results = self.write_results(
            [
                {"id": "a", "status": "pass"},
                {"id": "b", "status": "skip"},
            ]
        )
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_empty_results_skip(self):
        results = self.write_results([])
        out = self.root / "out"
        result = self.run_report(results, out)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)

    def test_allow_empty_passes(self):
        results = self.write_results([])
        out = self.root / "out"
        result = run(
            [
                PYTHON,
                str(self.script),
                "--results",
                str(results),
                "--out-dir",
                str(out),
                "--allow-empty",
            ],
            self.root,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_utf8_bom_results_are_accepted(self):
        path = self.root / "cases-bom.json"
        path.write_text(
            json.dumps({"cases": [{"id": "a", "status": "pass"}]}),
            encoding="utf-8-sig",
        )
        out = self.root / "out"
        result = self.run_report(path, out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_results_jsonl(self):
        path = self.root / "results.jsonl"
        path.write_text(
            json.dumps({"id": "a", "status": "pass"})
            + "\n\n"
            + json.dumps({"id": "b", "status": "skip"})
            + "\n",
            encoding="utf-8",
        )
        out = self.root / "out"
        result = run(
            [
                PYTHON,
                str(self.script),
                "--results-jsonl",
                str(path),
                "--out-dir",
                str(out),
                "--title",
                "jsonl",
            ],
            self.root,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["title"], "jsonl")
        self.assertEqual(data["totals"]["total"], 2)
        self.assertEqual(data["totals"]["pass"], 1)

    def test_results_jsonl_invalid_line_exits_2(self):
        path = self.root / "bad.jsonl"
        path.write_text('{"id": "a", "status": "pass"}\nnot-json\n', encoding="utf-8")
        result = run(
            [PYTHON, str(self.script), "--results-jsonl", str(path), "--out-dir", str(self.root / "out")],
            self.root,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("line 2", result.stderr)

    def test_exclude_omits_evidence(self):
        results = self.write_results([{"id": "a", "status": "pass"}])
        evidence = self.root / "evidence"
        (evidence / "gui-backup").mkdir(parents=True)
        (evidence / "gui-backup" / "db.bak").write_text("x", encoding="utf-8")
        (evidence / "shot.png").write_text("x", encoding="utf-8")
        out = self.root / "out"
        result = run(
            [
                PYTHON,
                str(self.script),
                "--results",
                str(results),
                "--out-dir",
                str(out),
                "--evidence-dir",
                str(evidence),
                "--exclude",
                "gui-backup/*",
            ],
            self.root,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn("shot.png", report)
        self.assertNotIn("db.bak", report)
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual([item["path"] for item in data["evidence"]], ["shot.png"])

    def test_usage_exit_2(self):
        result = run([PYTHON, str(self.script)], self.root)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class FlowCheckTest(unittest.TestCase):
    BASELINE = """# Baseline - test

## Repository state

- Base ref / commit: `origin/main @ abc1234`
- Worktree clean: yes
- Branch: `feat/test`

## Baseline verification

- Command: `bash scripts/check.sh`
- Exit code: `0`
- Cases / assertions: `24 / 0`
- Known red: `none`
- Flaky: `none`
- Log path: `.claude/ai/logs/baseline-check.log`

## Behavior contract (must not change)

- Public API: `none`
- Directory layout: `none`
- Error codes: `none`
- Deletion / recovery semantics: `none`
- Message language: `Chinese`

## Module boundary whitelist

- Existing modules allowed to change: `src/main.cpp` - `entry wiring`
- New files: `src/feature.cpp` - `new feature`

## Real-data probes (read-only)

- Configuration authority: `config/app.json`
- Probes run: `naming, permissions`
- Findings: `none`
"""

    PLAN = """# Plan - test

## Goal

Ship a small feature.

## Scope / non-goals

- In scope: `src/feature.cpp`
- Non-goals: `no API change`

## Frozen interfaces

- Public API: `none`
- Error codes: `none`
- State machine / lifecycle: `none`

## Tasks

| # | Task | Test / verification command | Status |
|---|---|---|---|
| 1 | Add feature | `bash scripts/check.sh` | done |
| 2 | Add regression test | `python -m unittest` | done |

## Risks

| Risk | Trigger | Mitigation |
|---|---|---|
| build break | `new file` | `check.sh` |

## Manual acceptance

- [x] feature appears in the UI
- [x] cancel path leaves no orphan
"""

    LEDGER = """# Ledger - test

## Tasks

| # | Task | Commit | Evidence | Status |
|---|---|---|---|---|
| 1 | Add feature | `abc1234` | `check.sh PASS` | done |
| 2 | Add test | `abc1234` | `unittest OK` | done |

## Review provenance

- Implementer model / session: `deepseek-flash / session-a`
- Reviewer model / session: `sonnet / session-b`
- Reviewer agent / transcript: `tests/reviewer.jsonl`
- Review date: `2026-12-14`
- Review input: `branch diff + baseline.md + plan.md`

## Review findings

| # | Finding | Severity | Verified | Disposition |
|---|---|---|---|---|
| 1 | `src/feature.cpp:10` null check | Important | WinForms self-test | fixed |

## Deviations

| File | Change | Reason | Approved by |
|---|---|---|---|
| — | — | — | — |

## Metrics (Phase 6)

- Builds per task: `1 / 2`
- Review findings per 1k changed lines: `1 / 0.2`
- Post-completion fix ratio: `0.2`
- Manual acceptance closure: `2 / 2`
- Token/cost note: `tokens only`
"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / ".claude" / "ai"
        self.work.mkdir(parents=True)
        logs = self.work / "logs"
        logs.mkdir()
        (logs / "baseline-check.log").write_text("PASS\n", encoding="utf-8")
        reviewer_dir = self.root / "tests"
        reviewer_dir.mkdir()
        (reviewer_dir / "reviewer.jsonl").write_text(
            '{"type": "assistant", "message": {"model": "claude-sonnet-4-5"}}\n',
            encoding="utf-8",
        )
        self.script = ROOT / "scripts" / "flow_check.py"

    def write(self, name, text):
        (self.work / name).write_text(text, encoding="utf-8")

    def write_all(self):
        self.write("baseline.md", self.BASELINE)
        self.write("plan.md", self.PLAN)
        self.write("ledger.md", self.LEDGER)

    def run_check(self, *args):
        return run(
            [PYTHON, str(self.script), "--dir", str(self.work), *args],
            self.root,
        )

    def tier1_doc(
        self,
        data="no",
        concurrency="no",
        contract="no",
        security="no",
        include_flags=True,
        review=None,
    ):
        lines = [
            "---",
            "schema: 1",
            "artifact: tier1",
            "tier: 1",
            "---",
            "",
            "## Change",
            "",
            "- What: small fix",
            "- Why: fix a bug",
            "- Files: `src/main.cpp`",
            "",
            "## Targeted verification",
            "",
            "- Command: `bash scripts/check.sh`",
            "- Exit code: `0`",
            "- Cases / assertions: `1 / 1`",
            "- Log path: `.claude/ai/logs/baseline-check.log`",
            "",
        ]
        if include_flags:
            lines.extend(
                [
                    "## Risk flags",
                    "",
                    "- data: `%s`" % data,
                    "- concurrency: `%s`" % concurrency,
                    "- contract: `%s`" % contract,
                    "- security: `%s`" % security,
                    "- Notes: `none`",
                    "",
                ]
            )
        if review:
            lines.extend(review.splitlines())
            lines.append("")
        lines.extend(
            [
                "## Risk / rollback",
                "",
                "- Risk: none",
                "- Rollback: revert",
                "",
                "## Commit",
                "",
                "- Commit: `abc1234`",
                "",
            ]
        )
        return "\n".join(lines)

    def test_complete_delivery_passes(self):
        self.write_all()
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_json_out(self):
        self.write_all()
        out = self.root / "flow.json"
        result = self.run_check("--json-out", str(out))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "PASS")
        self.assertTrue(data["checks"])

    def test_missing_ledger_fails_delivery(self):
        self.write("baseline.md", self.BASELINE)
        self.write("plan.md", self.PLAN)
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing artifact", result.stdout)

    def test_open_task_fails_delivery_but_passes_plan(self):
        self.write_all()
        self.write(
            "plan.md",
            self.PLAN.replace(
                "| 2 | Add regression test | `python -m unittest` | done |",
                "| 2 | Add regression test | `python -m unittest` | todo |",
            ),
        )
        delivery = self.run_check()
        self.assertEqual(delivery.returncode, 1, delivery.stdout + delivery.stderr)
        self.assertIn("not done", delivery.stdout)
        planning = self.run_check("--phase", "plan")
        self.assertEqual(planning.returncode, 0, planning.stdout + planning.stderr)

    def test_open_acceptance_fails_delivery(self):
        self.write_all()
        self.write(
            "plan.md",
            self.PLAN.replace(
                "- [x] cancel path leaves no orphan",
                "- [ ] cancel path leaves no orphan",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("acceptance item", result.stdout)

    def test_accepted_risk_closes_acceptance(self):
        self.write_all()
        self.write(
            "plan.md",
            self.PLAN.replace(
                "- [x] cancel path leaves no orphan",
                "- [ ] cancel path leaves no orphan - risk accepted by QA",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_same_reviewer_model_is_allowed(self):
        self.write_all()
        self.write(
            "ledger.md",
            self.LEDGER.replace(
                "`sonnet / session-b`",
                "`deepseek-flash / session-b`",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[PASS] ledger.provenance", result.stdout)
        self.assertIn("same model", result.stdout)
        self.assertIn("allowed", result.stdout)

    def test_pending_reviewer_fails(self):
        self.write_all()
        self.write(
            "ledger.md",
            self.LEDGER.replace(
                "`sonnet / session-b`",
                "`sonnet / pending result`",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("pending", result.stdout)

    def test_unverified_finding_fails(self):
        self.write_all()
        self.write(
            "ledger.md",
            self.LEDGER.replace(
                "| Important | WinForms self-test | fixed |",
                "| Important | no | fixed |",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not verified", result.stdout)

    def test_placeholders_fail(self):
        self.write_all()
        self.write(
            "baseline.md",
            self.BASELINE.replace(
                "`bash scripts/check.sh`",
                "`<build/test command>`",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing or unfilled: command", result.stdout)

    def test_unfilled_metrics_warn_only(self):
        self.write_all()
        self.write(
            "ledger.md",
            self.LEDGER.replace("## Metrics (Phase 6)", "## Metrics"),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] ledger.metrics", result.stdout)

    def test_strict_turns_warning_into_failure(self):
        self.write_all()
        self.write(
            "ledger.md",
            self.LEDGER.replace("## Metrics (Phase 6)", "## Metrics"),
        )
        normal = self.run_check()
        self.assertEqual(normal.returncode, 0, normal.stdout + normal.stderr)
        strict = self.run_check("--strict")
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)
        self.assertIn("RESULT: FAIL", strict.stdout)

    def test_legacy_baseline_labels_are_accepted(self):
        self.write_all()
        self.write(
            "baseline.md",
            self.BASELINE.replace(
                "- Cases / assertions: `24 / 0`",
                "- Tests: `24` cases, `0` failures",
            )
            .replace(
                "- Log path: `.claude/ai/logs/baseline-check.log`",
                "- Log: `.claude/ai/logs/baseline-check.log`",
            )
            .replace(
                "- Exit code: `0`",
                "- Exit code: `0` (`RESULT: PASS`)",
            ),
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_schema_warns(self):
        self.write_all()
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] plan.schema", result.stdout)

    def test_wrong_schema_fails(self):
        self.write_all()
        self.write(
            "plan.md",
            "---\nschema: 99\nartifact: plan\n---\n" + self.PLAN,
        )
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("unsupported schema", result.stdout)

    def test_status_reports_next_action(self):
        self.write_all()
        self.write(
            "plan.md",
            self.PLAN.replace(
                "| 2 | Add regression test | `python -m unittest` | done |",
                "| 2 | Add regression test | `python -m unittest` | todo |",
            ),
        )
        result = self.run_check("--status")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("delivery: NOT READY", result.stdout)
        self.assertIn("plan: 1/2 done", result.stdout)
        self.assertIn("not done", result.stdout)

    def test_tier1_complete_passes(self):
        self.write(
            "tier1.md",
            """---
schema: 1
artifact: tier1
tier: 1
---

## Change

- What: small fix
- Why: fix a typo
- Files: `src/main.cpp`

## Targeted verification

- Command: `bash scripts/check.sh`
- Exit code: `0`
- Cases / assertions: `1 / 1`
- Log path: `.claude/ai/logs/baseline-check.log`

## Risk / rollback

- Risk: none
- Rollback: revert

## Commit

- Commit: `abc1234`
""",
        )
        result = self.run_check("--tier", "1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_status_autodetects_tier1(self):
        (self.work / "tier1.md").write_text(
            """---
schema: 1
artifact: tier1
tier: 1
---

## Change

- What: small fix

## Targeted verification

- Command: `true`
- Exit code: `0`
- Cases / assertions: `1 / 1`
- Log path: `.claude/ai/logs/baseline-check.log`

## Commit

- Commit: `abc1234`
""",
            encoding="utf-8",
        )
        result = self.run_check("--status")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("tier: 1", result.stdout)
        self.assertIn("tier1: exit 0", result.stdout)

    def test_tier1_missing_command_fails(self):
        self.write(
            "tier1.md",
            """---
schema: 1
artifact: tier1
tier: 1
---

## Change

- What: small fix
- Why: fix a typo

## Targeted verification

- Command: `<command>`
- Exit code: `0`
- Cases / assertions: `1 / 1`
- Log path: `.claude/ai/logs/baseline-check.log`

## Risk / rollback

- Risk: none
- Rollback: revert

## Commit

- Commit: `abc1234`
""",
        )
        result = self.run_check("--tier", "1")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing or unfilled: command", result.stdout)

    def test_tier1_risk_flag_without_review_warns(self):
        self.write("tier1.md", self.tier1_doc(data="yes"))
        normal = self.run_check("--tier", "1")
        self.assertEqual(normal.returncode, 0, normal.stdout + normal.stderr)
        self.assertIn("tier1.review", normal.stdout)
        strict = self.run_check("--tier", "1", "--strict")
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)

    def test_tier1_risk_flag_with_review_passes_strict(self):
        review = (
            "## Review\n\n"
            "- Reviewer / model: `sonnet / s2`\n"
            "- Findings: `none`\n"
            "- Result: `pass`"
        )
        self.write("tier1.md", self.tier1_doc(data="yes", review=review))
        result = self.run_check("--tier", "1", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_tier1_no_risk_flags_passes_strict(self):
        self.write("tier1.md", self.tier1_doc())
        result = self.run_check("--tier", "1", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_tier1_legacy_without_risk_flags_warns_under_strict(self):
        self.write("tier1.md", self.tier1_doc(include_flags=False))
        result = self.run_check("--tier", "1", "--strict")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tier1.risk_flags", result.stdout)
        status = self.run_check("--tier", "1", "--status")
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn("risk ?", status.stdout)

    def test_tier1_fixed_review_requires_review_delta(self):
        review = (
            "## Review\n\n"
            "- Reviewer / model: `sonnet / s2`\n"
            "- Findings: `none`\n"
            "- Result: `fixed`"
        )
        self.write("tier1.md", self.tier1_doc(data="yes", review=review))
        strict = self.run_check("--tier", "1", "--strict")
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)
        self.assertIn("tier1.review_delta", strict.stdout)
        with_delta = (
            review
            + "\n\n## Review delta\n\n"
            + "- Changes after review: `none`"
        )
        self.write("tier1.md", self.tier1_doc(data="yes", review=with_delta))
        result = self.run_check("--tier", "1", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_git_diff_check_fails_on_whitespace(self):
        self.assertEqual(self.git("init", "-q").returncode, 0)
        tracked = self.root / "tracked.txt"
        tracked.write_text("ok\n", encoding="utf-8")
        self.assertEqual(self.git("add", "tracked.txt").returncode, 0)
        commit = self.git(
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=test",
            "commit",
            "-m",
            "init",
            "-q",
        )
        self.assertEqual(commit.returncode, 0, commit.stderr)
        tracked.write_text("ok \n", encoding="utf-8")
        self.write("tier1.md", self.tier1_doc())
        result = self.run_check("--tier", "1")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("git.diff-check", result.stdout)

    def git(self, *args):
        return run(["git", *args], self.root)

    def test_check_git_verifies_commits(self):
        self.assertEqual(self.git("init", "-q").returncode, 0)
        self.assertEqual(
            self.git(
                "-c",
                "user.email=test@example.com",
                "-c",
                "user.name=test",
                "commit",
                "--allow-empty",
                "-m",
                "init",
                "-q",
            ).returncode,
            0,
        )
        sha = self.git("rev-parse", "--short", "HEAD").stdout.strip()
        self.write_all()
        self.write("baseline.md", self.BASELINE.replace("abc1234", sha))
        self.write("ledger.md", self.LEDGER.replace("abc1234", sha))
        result = self.run_check("--check-git")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[PASS] ledger.commits", result.stdout)
        self.assertIn("[PASS] baseline.base_commit", result.stdout)

        self.write("baseline.md", self.BASELINE.replace("abc1234", "deadbee"))
        self.write("ledger.md", self.LEDGER.replace("abc1234", "deadbee"))
        result = self.run_check("--check-git")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("commit not found", result.stdout)

    def test_check_review_accepts_different_model(self):
        self.write_all()
        result = self.run_check("--check-review")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[PASS] ledger.review", result.stdout)

    def test_check_review_accepts_same_model_in_separate_context(self):
        self.write_all()
        self.write(
            "ledger.md",
            self.LEDGER.replace(
                "`sonnet / session-b`",
                "`deepseek-flash / session-b`",
            ),
        )
        (self.root / "tests" / "reviewer.jsonl").write_text(
            '{"type": "assistant", "message": {"model": "deepseek-flash"}}\n',
            encoding="utf-8",
        )
        result = self.run_check("--check-review")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[PASS] ledger.review", result.stdout)
        self.assertIn("matches ledger reviewer model", result.stdout)

    def test_check_review_rejects_transcript_model_mismatch(self):
        self.write_all()
        (self.root / "tests" / "reviewer.jsonl").write_text(
            '{"type": "assistant", "message": {"model": "deepseek-flash"}}\n',
            encoding="utf-8",
        )
        result = self.run_check("--check-review")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("does not match ledger reviewer model", result.stdout)

    def test_check_review_missing_transcript_fails(self):
        self.write_all()
        (self.root / "tests" / "reviewer.jsonl").unlink()
        result = self.run_check("--check-review")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not found", result.stdout)

    def test_init_creates_tier1_skeleton(self):
        result = self.run_check("--tier", "1", "--init")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        path = self.work / "tier1.md"
        self.assertTrue(path.is_file())
        self.assertIn("## Change", path.read_text(encoding="utf-8"))
        again = self.run_check("--tier", "1", "--init")
        self.assertEqual(again.returncode, 2, again.stdout + again.stderr)

    def test_init_requires_tier1_flag(self):
        result = self.run_check("--init")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_archive_moves_artifacts_into_history(self):
        self.write_all()
        result = self.run_check("--archive")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in ("baseline.md", "plan.md", "ledger.md"):
            self.assertFalse((self.work / name).exists(), name)
        archived = sorted((self.work / "history").glob("*/plan.md"))
        self.assertEqual(len(archived), 1, result.stdout)
        self.assertTrue((archived[0].parent / "baseline.md").is_file())
        self.assertTrue((archived[0].parent / "ledger.md").is_file())
        self.assertIn("archived:", result.stdout)
        again = self.run_check("--archive")
        self.assertEqual(again.returncode, 2, again.stdout + again.stderr)

    def test_behavior_diff_summary_warns_on_public_api(self):
        shutil.copyfile(
            ROOT / "scripts" / "behavior_diff.py",
            self.work / "behavior_diff.py",
        )
        self.write_all()
        self.assertEqual(self.git("init", "-q").returncode, 0)
        include = self.root / "include"
        include.mkdir()
        api = include / "api.h"
        api.write_text("#pragma once\n", encoding="utf-8")
        self.assertEqual(self.git("add", "-A").returncode, 0)
        self.assertEqual(
            self.git(
                "-c",
                "user.email=test@example.com",
                "-c",
                "user.name=test",
                "commit",
                "-q",
                "-m",
                "base",
            ).returncode,
            0,
        )
        self.assertEqual(self.git("tag", "base-ref").returncode, 0)
        api.write_text("#pragma once\nint f();\n", encoding="utf-8")
        self.assertEqual(self.git("add", "-A").returncode, 0)
        self.assertEqual(
            self.git(
                "-c",
                "user.email=test@example.com",
                "-c",
                "user.name=test",
                "commit",
                "-q",
                "-m",
                "change",
            ).returncode,
            0,
        )
        result = self.run_check("--behavior-base", "base-ref")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] behavior.diff", result.stdout)
        self.assertIn("include/api.h", result.stdout)


class TemplateContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / ".claude" / "ai"
        self.work.mkdir(parents=True)
        (self.work / "logs").mkdir()
        (self.work / "logs" / "baseline-check.log").write_text(
            "PASS\n", encoding="utf-8"
        )
        self.script = ROOT / "scripts" / "flow_check.py"

    def copy_templates(self):
        for name in ("baseline.md", "plan.md", "ledger.md"):
            shutil.copyfile(ROOT / "templates" / name, self.work / name)

    def run_check(self):
        return run(
            [PYTHON, str(self.script), "--dir", str(self.work)],
            self.root,
        )

    def fill_templates(self):
        baseline = (ROOT / "templates" / "baseline.md").read_text(
            encoding="utf-8"
        )
        plan = (ROOT / "templates" / "plan.md").read_text(encoding="utf-8")
        ledger = (ROOT / "templates" / "ledger.md").read_text(encoding="utf-8")

        plan = plan.replace(
            "| 1 | `<task>` | `<command>` | `<todo/doing/done>` |",
            "| 1 | Add feature | `check.sh` | done |",
        ).replace("- [ ] ", "- [x] ")
        ledger = ledger.replace(
            "| 1 | `<task>` | `<sha>` | `<command + result>` | "
            "`<todo/doing/done>` |",
            "| 1 | Add feature | `—` | `check.sh OK` | done |",
        ).replace(
            "| 1 | `<path:line summary>` | `<Critical/Important/Minor>` | "
            "`<yes/no + evidence>` | `<fixed/accepted/rolled back>` |",
            "| 1 | `src/file.cpp:10` issue | Important | self-test | fixed |",
        )

        baseline = re.sub(r"<[^<>]*>", "filled", baseline)
        plan = re.sub(r"<[^<>]*>", "filled", plan)
        ledger = re.sub(r"<[^<>]*>", "filled", ledger)

        baseline = baseline.replace(
            "- Exit code: `filled`", "- Exit code: `0`"
        ).replace(
            "- Cases / assertions: `filled`", "- Cases / assertions: `1 / 1`"
        ).replace(
            "- Log path: `filled`",
            "- Log path: `.claude/ai/logs/baseline-check.log`",
        )
        ledger = ledger.replace(
            "- Implementer model / session: `filled`",
            "- Implementer model / session: `deepseek-flash / s1`",
        ).replace(
            "- Reviewer model / session: `filled`",
            "- Reviewer model / session: `sonnet / s2`",
        ).replace(
            "- Reviewer agent / transcript: `filled`",
            "- Reviewer agent / transcript: `tests/reviewer.jsonl`",
        ).replace(
            "- Review date: `filled`", "- Review date: `2026-12-14`"
        )

        (self.work / "baseline.md").write_text(baseline, encoding="utf-8")
        (self.work / "plan.md").write_text(plan, encoding="utf-8")
        (self.work / "ledger.md").write_text(ledger, encoding="utf-8")

    def test_raw_templates_fail(self):
        self.copy_templates()
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_filled_templates_pass(self):
        self.fill_templates()
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_templates_have_schema_frontmatter(self):
        for name, artifact in (
            ("baseline.md", "baseline"),
            ("plan.md", "plan"),
            ("ledger.md", "ledger"),
            ("tier1.md", "tier1"),
        ):
            text = (ROOT / "templates" / name).read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---"), name)
            self.assertIn("schema: 1", text, name)
            self.assertIn("artifact: %s" % artifact, text, name)

    def run_tier1(self, *args):
        return run(
            [
                PYTHON,
                str(self.script),
                "--dir",
                str(self.work),
                "--tier",
                "1",
                *args,
            ],
            self.root,
        )

    def test_raw_tier1_template_fails(self):
        shutil.copyfile(ROOT / "templates" / "tier1.md", self.work / "tier1.md")
        result = self.run_tier1()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_filled_tier1_template_passes(self):
        tier1 = (ROOT / "templates" / "tier1.md").read_text(encoding="utf-8")
        tier1 = re.sub(r"<[^<>]*>", "filled", tier1)
        tier1 = tier1.replace("- Exit code: `filled`", "- Exit code: `0`")
        tier1 = tier1.replace(
            "- Cases / assertions: `filled`", "- Cases / assertions: `1 / 1`"
        )
        tier1 = tier1.replace(
            "- Log path: `filled`",
            "- Log path: `.claude/ai/logs/baseline-check.log`",
        )
        (self.work / "tier1.md").write_text(tier1, encoding="utf-8")
        result = self.run_tier1()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_filled_tier1_template_with_risk_passes_strict(self):
        tier1 = (ROOT / "templates" / "tier1.md").read_text(encoding="utf-8")
        tier1 = tier1.replace("- data: `no`", "- data: `yes`")
        tier1 = re.sub(r"<[^<>]*>", "filled", tier1)
        tier1 = tier1.replace("- Exit code: `filled`", "- Exit code: `0`")
        tier1 = tier1.replace(
            "- Cases / assertions: `filled`", "- Cases / assertions: `1 / 1`"
        )
        tier1 = tier1.replace(
            "- Log path: `filled`",
            "- Log path: `.claude/ai/logs/baseline-check.log`",
        )
        (self.work / "tier1.md").write_text(tier1, encoding="utf-8")
        result = self.run_tier1("--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)


class ProjectProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.script = ROOT / "scripts" / "project_profile.py"

    def run_profile(self, *args):
        return run(
            [
                PYTHON,
                str(self.script),
                "--root",
                str(self.root),
                "--out-env",
                str(self.root / "workflow.env"),
                *args,
            ],
            self.root,
        )

    def env_text(self):
        return (self.root / "workflow.env").read_text(encoding="utf-8")

    def source_env(self):
        return run(
            [
                "bash",
                "-c",
                'source ./workflow.env; printf "%s\\n%s\\n" '
                '"$BUILD_LIB_CMD" "${TEST_CMDS[0]:-}"',
            ],
            self.root,
        )

    def test_auto_detects_cmake(self):
        (self.root / "CMakeLists.txt").write_text("project(x)\n", encoding="utf-8")
        result = self.run_profile()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("profile: cmake-qt", result.stdout)
        self.assertIn("cmake --build", self.env_text())
        self.assertIn("ctest", self.env_text())
        sourced = self.source_env()
        self.assertEqual(sourced.returncode, 0, sourced.stderr)
        self.assertIn("cmake --build", sourced.stdout)
        self.assertIn("ctest", sourced.stdout)

    def test_auto_detects_qmake(self):
        (self.root / "app.pro").write_text("TEMPLATE = app\n", encoding="utf-8")
        result = self.run_profile()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("profile: qmake-qt", result.stdout)
        self.assertIn("qmake", self.env_text())

    def test_auto_detects_msbuild(self):
        (self.root / "app.sln").write_text("Microsoft Visual Studio\n", encoding="utf-8")
        result = self.run_profile()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("profile: msbuild-qt", result.stdout)
        self.assertIn("msbuild", self.env_text())
        self.assertIn("app.sln", self.env_text())
        sourced = self.source_env()
        self.assertEqual(sourced.returncode, 0, sourced.stderr)
        self.assertIn("msbuild", sourced.stdout)
        self.assertIn('app.sln', sourced.stdout)

    def test_generic_when_unknown(self):
        result = self.run_profile()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("profile: generic", result.stdout)
        self.assertIn('BUILD_LIB_CMD=""', self.env_text())

    def test_preflight_json(self):
        (self.root / "CMakeLists.txt").write_text("project(x)\n", encoding="utf-8")
        out = self.root / "preflight.json"
        result = self.run_profile("--out-preflight", str(out))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(out.read_text(encoding="utf-8"))
        ids = [item["id"] for item in data["checks"]]
        self.assertIn("workspace-writable", ids)
        self.assertIn("cmake", ids)

    def test_unknown_profile_exits_2(self):
        result = self.run_profile("--profile", "nope")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class DoctorTest(unittest.TestCase):
    REQUIRED = (
        "verify.sh",
        "preflight.py",
        "e2e_report.py",
        "db_snapshot.py",
        "package_verify.py",
        "flow_check.py",
        "doctor.py",
        "uia_to_cases.py",
        "agent_dag.py",
        "agent_runtime.py",
        "agent_coordinator.py",
    )

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / ".claude" / "ai"
        self.work.mkdir(parents=True)
        (self.work / "logs").mkdir()
        (self.work / "workflow.env").write_text(
            'BUILD_LIB_CMD="cmake --build build"\n', encoding="utf-8"
        )
        (self.work / "VERSION").write_text("0.5.0\n", encoding="utf-8")
        for name in self.REQUIRED:
            (self.work / name).write_text("", encoding="utf-8")
        self.script = ROOT / "scripts" / "doctor.py"
        self.assertEqual(
            run(["git", "init", "-q"], self.root).returncode, 0
        )
        exclude = self.root / ".git" / "info" / "exclude"
        exclude.write_text(".claude/ai/\n", encoding="utf-8")

    def run_doctor(self, *args, env=None):
        return run(
            [PYTHON, str(self.script), "--root", str(self.root), *args],
            self.root,
            env=env,
        )

    def test_healthy_workspace_passes(self):
        result = self.run_doctor()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[PASS] script.flow_check.py", result.stdout)
        self.assertIn("[PASS] git-exclude", result.stdout)

    def test_missing_script_fails(self):
        (self.work / "flow_check.py").unlink()
        result = self.run_doctor()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing", result.stdout)

    def test_missing_agent_dag_fails(self):
        (self.work / "agent_dag.py").unlink()
        result = self.run_doctor()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("script.agent_dag.py", result.stdout)

    def test_missing_agent_runtime_fails(self):
        (self.work / "agent_runtime.py").unlink()
        result = self.run_doctor()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("script.agent_runtime.py", result.stdout)

    def test_missing_agent_coordinator_fails(self):
        (self.work / "agent_coordinator.py").unlink()
        result = self.run_doctor()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("script.agent_coordinator.py", result.stdout)

    def test_clang_format_env_is_detected(self):
        fake = self.root / ("clang-format.exe" if os.name == "nt" else "clang-format")
        fake.write_text("", encoding="utf-8")
        result = self.run_doctor(env={"CLANG_FORMAT": str(fake)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[PASS] tool.clang-format", result.stdout)

    def test_empty_config_warns(self):
        (self.work / "workflow.env").write_text("", encoding="utf-8")
        result = self.run_doctor()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] config", result.stdout)
        strict = self.run_doctor("--strict")
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)

    def test_regex_only_config_warns(self):
        (self.work / "workflow.env").write_text(
            'TEST_RESULT_REGEX="test cases:"\n'
            'TEST_CASES_REGEX="test cases:[0-9]+"\n',
            encoding="utf-8",
        )
        result = self.run_doctor()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] config", result.stdout)

    def test_missing_exclude_warns(self):
        (self.root / ".git" / "info" / "exclude").write_text(
            "# empty\n", encoding="utf-8"
        )
        result = self.run_doctor()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] git-exclude", result.stdout)

    def test_json_out(self):
        out = self.root / "doctor.json"
        result = self.run_doctor("--json-out", str(out))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "PASS")
        self.assertTrue(data["checks"])

    def test_prune_logs(self):
        old = self.work / "logs" / "old.log"
        recent = self.work / "logs" / "recent.log"
        old.write_text("old\n", encoding="utf-8")
        recent.write_text("recent\n", encoding="utf-8")
        old_time = time.time() - 40 * 86400
        os.utime(old, (old_time, old_time))
        result = self.run_doctor("--prune-logs", "30")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertIn("removed 1 log file", result.stdout)

    def test_prune_logs_rejects_nonpositive(self):
        result = self.run_doctor("--prune-logs", "0")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_claude_rules_warns_when_missing_snippet(self):
        (self.root / "CLAUDE.md").write_text(
            "# Project\n\nUses ai-feature-flow and ai-verify.\n", encoding="utf-8"
        )
        result = self.run_doctor()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[WARN] claude-rules", result.stdout)
        self.assertIn("ai-debug", result.stdout)
        (self.root / "CLAUDE.md").write_text(
            "ai-feature-flow ai-debug ai-verify ai-test-flow\n", encoding="utf-8"
        )
        ok = self.run_doctor()
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn("[PASS] claude-rules", ok.stdout)

    def test_prune_logs_removes_run_dirs(self):
        run_dir = self.work / "logs" / "20260101-000000-123"
        run_dir.mkdir()
        (run_dir / "lib.log").write_text("old\n", encoding="utf-8")
        old_time = time.time() - 40 * 86400
        os.utime(run_dir, (old_time, old_time))
        result = self.run_doctor("--prune-logs", "30")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(run_dir.exists())
        self.assertIn("removed 1 log file", result.stdout)

    def test_prune_runs(self):
        runs = self.work / "test-runs"
        old = runs / "20260101-000000-old"
        recent = runs / "20990101-000000-recent"
        old.mkdir(parents=True)
        recent.mkdir(parents=True)
        (old / "report.md").write_text("old\n", encoding="utf-8")
        old_time = time.time() - 40 * 86400
        os.utime(old, (old_time, old_time))
        result = self.run_doctor("--prune-runs", "30")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertIn("removed 1 test run dir", result.stdout)
        rejected = self.run_doctor("--prune-runs", "0")
        self.assertEqual(rejected.returncode, 2, rejected.stdout + rejected.stderr)


class UiToCasesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.report = self.root / "uia-report.json"
        self.out = self.root / "cases.json"
        self.script = ROOT / "scripts" / "uia_to_cases.py"

    def write_report(self, payload, encoding="utf-8"):
        self.report.write_text(
            json.dumps(payload), encoding=encoding
        )

    def run_convert(self, *args):
        return run(
            [
                PYTHON,
                str(self.script),
                "--report",
                str(self.report),
                "--out",
                str(self.out),
                *args,
            ],
            self.root,
        )

    def test_converts_statuses(self):
        self.write_report(
            {
                "result": "FAIL",
                "steps": [
                    {"index": 1, "label": "launch", "action": "launch", "status": "OK"},
                    {"index": 2, "label": "dialog", "action": "expect", "status": "SKIP"},
                    {"index": 3, "label": "save", "action": "click", "status": "FAIL"},
                ],
            }
        )
        result = self.run_convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        by_id = {case["id"]: case for case in data["cases"]}
        self.assertEqual(by_id["step-1"]["status"], "pass")
        self.assertEqual(by_id["step-2"]["status"], "skip")
        self.assertEqual(by_id["step-2"]["classification"], "expected")
        self.assertEqual(by_id["step-3"]["status"], "fail")
        self.assertTrue(by_id["step-1"]["evidence"])

    def test_failed_report_without_failed_step_adds_synthetic(self):
        self.write_report(
            {
                "result": "FAIL",
                "steps": [
                    {"index": 1, "label": "launch", "action": "launch", "status": "OK"}
                ],
            }
        )
        result = self.run_convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertTrue(
            any(case["id"] == "report-result" and case["status"] == "fail"
                for case in data["cases"])
        )

    def test_blocked_status_maps_to_environment(self):
        self.write_report(
            {
                "result": "BLOCKED",
                "steps": [
                    {
                        "index": 1,
                        "label": "elevation",
                        "action": "blocked",
                        "status": "BLOCKED",
                        "detail": "ELEVATION_MISMATCH",
                    }
                ],
            }
        )
        result = self.run_convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(data["cases"][0]["status"], "blocked")
        self.assertEqual(data["cases"][0]["classification"], "environment")

    def test_blocked_report_without_blocked_step_adds_synthetic(self):
        self.write_report(
            {
                "result": "BLOCKED",
                "steps": [
                    {"index": 1, "label": "launch", "action": "launch", "status": "OK"}
                ],
            }
        )
        result = self.run_convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertTrue(
            any(case["id"] == "report-result" and case["status"] == "blocked"
                for case in data["cases"])
        )

    def test_bom_report_is_accepted(self):
        self.write_report(
            {"result": "PASS", "steps": [{"index": 1, "status": "OK"}]},
            encoding="utf-8-sig",
        )
        result = self.run_convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unknown_status_becomes_fail(self):
        self.write_report(
            {"result": "PASS", "steps": [{"index": 1, "status": "WEIRD"}]}
        )
        result = self.run_convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(data["cases"][0]["status"], "fail")
        self.assertIn("unexpected status", data["cases"][0]["notes"])

    def test_missing_report_exits_2(self):
        result = self.run_convert()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_invalid_steps_exits_2(self):
        self.write_report({"result": "PASS", "steps": "nope"})
        result = self.run_convert()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class DbSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "test.db"
        self.script = ROOT / "scripts" / "db_snapshot.py"
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT)")
        conn.executemany(
            "INSERT INTO items(id, name) VALUES(?, ?)", [(1, "a"), (2, "b")]
        )
        conn.commit()
        conn.close()

    def snapshot(self, out, *args):
        return run(
            [
                PYTHON,
                str(self.script),
                "snapshot",
                "--db",
                str(self.db),
                "--out",
                str(out),
                *args,
            ],
            self.root,
        )

    def diff(self, before, after):
        return run(
            [
                PYTHON,
                str(self.script),
                "diff",
                "--before",
                str(before),
                "--after",
                str(after),
            ],
            self.root,
        )

    def test_same_snapshot(self):
        first = self.root / "a.json"
        second = self.root / "b.json"
        self.assertEqual(self.snapshot(first).returncode, 0)
        self.assertEqual(self.snapshot(second).returncode, 0)
        result = self.diff(first, second)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: SAME", result.stdout)

    def test_detects_change(self):
        before = self.root / "a.json"
        after = self.root / "b.json"
        self.assertEqual(self.snapshot(before).returncode, 0)
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO items(id, name) VALUES(3, 'c')")
        conn.commit()
        conn.close()
        self.assertEqual(self.snapshot(after).returncode, 0)
        result = self.diff(before, after)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("items", result.stdout)
        self.assertIn("RESULT: DIFFERENT", result.stdout)

    def test_full_rows_report_added_row(self):
        before = self.root / "a.json"
        after = self.root / "b.json"
        self.assertEqual(self.snapshot(before, "--full").returncode, 0)
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO items(id, name) VALUES(4, 'd')")
        conn.commit()
        conn.close()
        self.assertEqual(self.snapshot(after, "--full").returncode, 0)
        result = self.diff(before, after)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("added", result.stdout)

    def test_detects_new_table(self):
        before = self.root / "a.json"
        after = self.root / "b.json"
        self.assertEqual(self.snapshot(before).returncode, 0)
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE extra(x)")
        conn.commit()
        conn.close()
        self.assertEqual(self.snapshot(after).returncode, 0)
        result = self.diff(before, after)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("extra", result.stdout)

    def test_detects_column_rename(self):
        before = self.root / "a.json"
        after = self.root / "b.json"
        self.assertEqual(self.snapshot(before).returncode, 0)
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("ALTER TABLE items RENAME COLUMN name TO label")
        except sqlite3.OperationalError as exc:
            conn.close()
            self.skipTest("SQLite does not support RENAME COLUMN: %s" % exc)
        conn.commit()
        conn.close()
        self.assertEqual(self.snapshot(after).returncode, 0)
        result = self.diff(before, after)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("items", result.stdout)

    def test_full_rows_preserve_duplicate_multiplicity(self):
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE dups(x INTEGER)")
        conn.executemany("INSERT INTO dups(x) VALUES(?)", [(1,), (1,)])
        conn.commit()
        conn.close()
        before = self.root / "a.json"
        after = self.root / "b.json"
        self.assertEqual(self.snapshot(before, "--full").returncode, 0)
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO dups(x) VALUES(1)")
        conn.commit()
        conn.close()
        self.assertEqual(self.snapshot(after, "--full").returncode, 0)
        result = self.diff(before, after)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("added rows: 1", result.stdout)


class PackageVerifyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.script = ROOT / "scripts" / "package_verify.py"
        (self.root / "a.txt").write_text("alpha", encoding="utf-8")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.bin").write_bytes(b"bravo")
        self.manifest = self.root / "manifest.json"

    def generate(self):
        return run(
            [
                PYTHON,
                str(self.script),
                "--generate",
                "--root",
                str(self.root),
                "--manifest",
                str(self.manifest),
            ],
            self.root,
        )

    def verify(self, *args):
        return run(
            [
                PYTHON,
                str(self.script),
                "--root",
                str(self.root),
                "--manifest",
                str(self.manifest),
                *args,
            ],
            self.root,
        )

    def test_generate_and_verify(self):
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.manifest.is_file())
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        paths = {item["path"] for item in data["files"]}
        self.assertIn("a.txt", paths)
        self.assertIn("sub/b.bin", paths)
        self.assertNotIn("manifest.json", paths)

        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: OK", result.stdout)

    def test_detects_corruption(self):
        self.assertEqual(self.generate().returncode, 0)
        (self.root / "a.txt").write_text("ALPHA", encoding="utf-8")
        result = self.verify()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: MISMATCH", result.stdout)

    def test_detects_missing(self):
        self.assertEqual(self.generate().returncode, 0)
        (self.root / "sub" / "b.bin").unlink()
        result = self.verify()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def test_strict_extra(self):
        self.assertEqual(self.generate().returncode, 0)
        (self.root / "extra.txt").write_text("extra", encoding="utf-8")
        self.assertEqual(self.verify().returncode, 0)
        result = self.verify("--strict-extra")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("extra.txt", result.stdout)

    def test_rejects_path_escape(self):
        outside = self.root.parent / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        manifest = {
            "version": 1,
            "files": [
                {
                    "path": "../outside.txt",
                    "size": outside.stat().st_size,
                    "sha256": "0" * 64,
                }
            ],
        }
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        result = self.verify()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("path escape", result.stdout)

    def test_symlink_escape_is_skipped_by_generate(self):
        target = self.root.parent / ("outside-target-%d.txt" % os.getpid())
        target.write_text("outside", encoding="utf-8")
        self.addCleanup(lambda: target.unlink(missing_ok=True))
        link = self.root / "link.txt"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("symlink not permitted: %s" % exc)
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skipped (escapes root): link.txt", result.stdout)
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        paths = {item["path"] for item in data["files"]}
        self.assertNotIn("link.txt", paths)
        self.assertEqual(self.verify().returncode, 0)

    def test_exclude_applies_to_strict_extra(self):
        (self.root / "debug.log").write_text("log", encoding="utf-8")
        self.assertEqual(
            self.generate_with("--exclude", "*.log").returncode, 0
        )
        result = self.verify("--strict-extra", "--exclude", "*.log")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("debug.log", result.stdout)

    def generate_with(self, *args):
        return run(
            [
                PYTHON,
                str(self.script),
                "--generate",
                "--root",
                str(self.root),
                "--manifest",
                str(self.manifest),
                *args,
            ],
            self.root,
        )

    def test_usage_exit_2(self):
        result = run([PYTHON, str(self.script)], self.root)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class PersonalTestRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runner_dir = self.root / "personal"
        self.runner_dir.mkdir()
        shutil.copy(
            ROOT / "templates" / "personal-test" / "run.example.sh",
            self.runner_dir / "run.sh",
        )
        self.env = self.runner_dir / "personal-test.env"

    def write_env(self, text):
        self.env.write_text(text, encoding="utf-8")

    def run_mode(self, mode):
        return run(["bash", str(self.runner_dir / "run.sh"), mode], self.root)

    def test_modes_run_from_work_root(self):
        work = self.root / "work"
        work.mkdir()
        self.write_env(
            'WORK_ROOT="%s"\n'
            'PREFLIGHT_CMD="true"\n'
            'QUICK_CMD="pwd > quick-cwd.txt"\n'
            'PERSONAL_CMD="echo personal-ok"\n'
            'CLEANUP_CMD="pwd > cleanup-cwd.txt"\n' % work.as_posix()
        )
        for mode in ("quick", "personal", "preflight", "cleanup"):
            result = self.run_mode(mode)
            self.assertEqual(
                result.returncode, 0, mode + result.stdout + result.stderr
            )
            self.assertIn("RESULT: PASS", result.stdout)
        self.assertTrue((work / "quick-cwd.txt").is_file())
        self.assertTrue((work / "cleanup-cwd.txt").is_file())
        self.assertFalse((self.root / "cleanup-cwd.txt").exists())

    def test_unconfigured_skips(self):
        work = self.root / "work"
        work.mkdir()
        self.write_env('WORK_ROOT="%s"\n' % work.as_posix())
        result = self.run_mode("quick")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("RESULT: SKIP", result.stdout)

    def test_unknown_mode_exit_2(self):
        result = self.run_mode("bogus")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_regression_compares_baseline(self):
        work = self.root / "work"
        work.mkdir()
        baseline = self.runner_dir / "baseline"
        reports = self.runner_dir / "reports"
        baseline.mkdir()
        reports.mkdir()
        (baseline / "a.junit.xml").write_text("<ok/>\n", encoding="utf-8")
        (reports / "a.junit.xml").write_text("<ok/>\n", encoding="utf-8")
        self.write_env('WORK_ROOT="%s"\n' % work.as_posix())
        result = self.run_mode("regression")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        (reports / "a.junit.xml").write_text("<fail/>\n", encoding="utf-8")
        result = self.run_mode("regression")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("regression: a.junit.xml changed", result.stdout)


class UiSmokeParseTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows PowerShell only")
    def test_parses_with_powershell(self):
        script = ROOT / "templates" / "ui-smoke" / "uia_smoke.ps1"
        command = (
            "$errors=$null; "
            "[System.Management.Automation.Language.Parser]::ParseFile("
            "'" + str(script) + "',[ref]$null,[ref]$errors) | Out-Null; "
            "if ($errors.Count -gt 0) { "
            "$errors | ForEach-Object { $_.Message }; exit 1 }"
        )
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                command,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class DocsConsistencyTest(unittest.TestCase):
    def test_skill_descriptions_have_boundaries(self):
        for name in (
            "ai-feature-flow",
            "ai-test-flow",
            "ai-verify",
            "ai-risk-review",
            "ai-debug",
            "ai-brainstorm",
            "ai-tdd",
            "ai-subagent-dev",
        ):
            text = (ROOT / "skills" / name / "SKILL.md").read_text(
                encoding="utf-8"
            )
            frontmatter = text.split("---", 2)[1].lower()
            self.assertIn("不用于", frontmatter, name)
            self.assertIn("not for", frontmatter, name)

    def test_no_test_level_t_references(self):
        files = (
            "skills/ai-test-flow/SKILL.md",
            "docs/TESTING.md",
            "README.md",
            "templates/e2e/test-plan.md",
            "templates/data-migration/test-plan.example.md",
        )
        for name in files:
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r"\bT[012]\b", text),
                "%s still uses T0/T1/T2 for test depth" % name,
            )

    def test_contract_doc_is_complete(self):
        text = (ROOT / "docs" / "CONTRACTS.md").read_text(encoding="utf-8")
        for token in (
            "`0` = PASS",
            "SKIP",
            "BLOCKED",
            "L0",
            "Tier 0",
            "fail(product)",
            "schema: 1",
            "Reviewer agent / transcript",
        ):
            self.assertIn(token, text)

    def test_tiering_separates_feature_and_task_risk(self):
        skill = (ROOT / "skills" / "ai-feature-flow" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        contracts = (ROOT / "docs" / "CONTRACTS.md").read_text(encoding="utf-8")
        for token in ("任务级风险标记", "Tier 1（风险标记）", "commit-sized"):
            self.assertIn(token, skill)
        for token in ("Task risk flags", "Tier 1 (risk flag)", "multi-session"):
            self.assertIn(token, contracts)

    def test_flow_check_is_wired(self):
        feature = (ROOT / "skills" / "ai-feature-flow" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        verify = (ROOT / "skills" / "ai-verify" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("flow_check", feature)
        self.assertIn("flow_check", verify)

    def test_e2e_handoff_is_explicit(self):
        verify = (ROOT / "skills" / "ai-verify" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("ai-test-flow", verify)
        self.assertTrue(
            "只消费" in verify or "consumes" in verify.lower(),
            "ai-verify must state that it consumes, not re-runs, E2E evidence",
        )

    def test_skill_lists_match_directories(self):
        names = sorted(
            path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md")
        )
        self.assertEqual(len(names), 8)
        for name in names:
            for doc in (
                "README.md",
                "docs/INSTALL_TEST.md",
                "templates/CLAUDE.snippet.md",
            ):
                text = (ROOT / doc).read_text(encoding="utf-8")
                self.assertIn(name, text, "%s does not mention %s" % (doc, name))

    def test_release_command_matches_plugin_version(self):
        plugin = json.loads(
            (ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("git tag v%s" % plugin["version"], readme)

    def test_eval_cases_have_assets_and_are_listed(self):
        suite = ROOT / "evals" / "skill-routing"
        cases = sorted(path.name for path in suite.iterdir() if path.is_dir())
        self.assertEqual(len(cases), 13)
        readme = (ROOT / "evals" / "README.md").read_text(encoding="utf-8")
        for case in cases:
            self.assertTrue((suite / case / "prompt.md").is_file(), case)
            self.assertTrue(
                (suite / case / "graders" / "criteria.md").is_file(), case
            )
            self.assertIn(case, readme, case)
        self.assertIn("--case skill-routing/", readme)

    def test_docs_allow_single_model_review(self):
        for name in (
            "README.md",
            "docs/METHODOLOGY.md",
            "docs/CONTRACTS.md",
            "templates/CLAUDE.snippet.md",
            "templates/ledger.md",
            "templates/review-brief.md",
        ):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("模型必须不同", text, name)
            self.assertNotIn("models must differ", text.lower(), name)


class RuleOwnershipTest(unittest.TestCase):
    """Rules are written once, in the owning skill.

    The always-loaded snippet is a router with a hard budget; long-form docs
    explain and link instead of restating operative parameters. These tests
    fail when a rule body is copied back into a non-owner file.
    """

    SKILLS = (
        "ai-feature-flow",
        "ai-test-flow",
        "ai-verify",
        "ai-risk-review",
        "ai-brainstorm",
        "ai-tdd",
        "ai-debug",
        "ai-subagent-dev",
    )
    NON_OWNER_DOCS = (
        "templates/CLAUDE.snippet.md",
        "README.md",
        "docs/METHODOLOGY.md",
        "docs/TESTING.md",
    )
    # Detailed operative parameters that belong to a skill (or to CONTRACTS
    # for machine vocabulary). Their presence in a non-owner doc means a
    # second copy of the rule has started to grow.
    OWNED_RULE_DETAILS = (
        "$60",
        "≤300",
        "150k",
        "≤20",
        "≤ 20",
        "≤15",
        "≤ 15",
        "15 findings",
        "15 条",
        "max 3 rounds",
        "最多 3 轮",
        "10 minutes",
        "10 分钟",
        "2 falsified",
        "2 个假设",
        "commit-sized",
        "≤150",
        "≤400",
        "every 3–4",
        "every 3-4",
        "每 3~4",
        "3~4 个任务",
        "3–4 tasks",
    )

    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_snippet_is_router_only_within_budget(self):
        text = self.read("templates/CLAUDE.snippet.md")
        self.assertLessEqual(len(text.splitlines()), 50)
        self.assertLessEqual(len(text.encode("utf-8")), 3500)
        self.assertIn("## Routing", text)
        self.assertIn("## Non-negotiables", text)
        self.assertIn("owning skill", text)
        for name in self.SKILLS:
            self.assertIn(name, text)

    def test_long_form_docs_stay_within_budget(self):
        budgets = {
            "README.md": (250, 18000),
            "docs/METHODOLOGY.md": (210, 12500),
            "docs/TESTING.md": (120, 8000),
            "docs/ARCHITECTURE.md": (130, 8000),
        }
        for name, (max_lines, max_bytes) in budgets.items():
            text = self.read(name)
            self.assertLessEqual(
                len(text.splitlines()), max_lines, "%s is over its line budget" % name
            )
            self.assertLessEqual(
                len(text.encode("utf-8")),
                max_bytes,
                "%s is over its byte budget" % name,
            )

    def test_non_owner_docs_do_not_copy_rule_bodies(self):
        for name in self.NON_OWNER_DOCS:
            text = self.read(name)
            for detail in self.OWNED_RULE_DETAILS:
                self.assertNotIn(
                    detail,
                    text,
                    "%s copies rule detail %r; link to the owning skill instead"
                    % (name, detail),
                )

    def test_ownership_table_lists_every_owner(self):
        contracts = self.read("docs/CONTRACTS.md")
        start = contracts.index("## 7. Rule ownership")
        end = contracts.index("## 8. Change policy")
        section = contracts[start:end]
        owners = ["skills/%s/SKILL.md" % name for name in self.SKILLS] + [
            "templates/CLAUDE.snippet.md",
            "docs/CONTRACTS.md",
            "docs/REFERENCE.md",
            "docs/TESTING.md",
            "docs/METHODOLOGY.md",
            "README.md",
            "templates/baseline.md",
        ]
        for owner in owners:
            self.assertIn(owner, section)
            self.assertTrue((ROOT / owner).is_file(), owner)

    def test_non_owner_docs_link_to_owning_skills(self):
        readme = self.read("README.md")
        methodology = self.read("docs/METHODOLOGY.md")
        testing = self.read("docs/TESTING.md")
        for name in self.SKILLS:
            link = "skills/%s/SKILL.md" % name
            self.assertIn(link, readme)
            self.assertIn(link, methodology)
        self.assertIn("skills/ai-test-flow/SKILL.md", testing)
        self.assertIn("CONTRACTS.md", testing)
        self.assertIn("REFERENCE.md", testing)


if __name__ == "__main__":
    unittest.main()
