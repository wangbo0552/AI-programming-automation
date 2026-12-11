from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
        self.assertEqual(len(skills), 3)
        for path in skills:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---"), path)
            frontmatter = text.split("---", 2)[1]
            self.assertIn("name:", frontmatter, path)
            self.assertIn("description:", frontmatter, path)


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
            "workflow.env",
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
        for name in ("baseline.md", "plan.md", "ledger.md"):
            self.assertTrue((work / name).is_file(), name)

        ledger = work / "ledger.md"
        ledger.write_text("# custom ledger\n", encoding="utf-8")
        result = self.run_init(str(self.root), "--with-skeletons")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(ledger.read_text(encoding="utf-8"), "# custom ledger\n")


if __name__ == "__main__":
    unittest.main()
