from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def run(cmd, cwd, env=None, timeout=90):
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

    def test_skips_without_commands(self):
        self.config.write_text("TEST_EXES=()\n", encoding="utf-8")
        result = run(["bash", str(self.script), "full"], self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        self.assertIn("skipped", result.stdout)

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
        (self.root / "a.cpp").write_text("// changed\nint main() {\n  return 0;\n}\n", encoding="utf-8")

    def git(self, *args):
        result = run(["git", *args], self.root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dry_run(self):
        result = run([PYTHON, str(ROOT / "scripts" / "format_changed.py"), "--dry-run"], self.root)
        if result.returncode == 2 and "clang-format not found" in (result.stderr + result.stdout):
            self.skipTest("clang-format not installed")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class PluginManifestTest(unittest.TestCase):
    def test_manifest(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "ai-workflow")
        self.assertRegex(plugin["version"], r"^\d+\.\d+\.\d+$")
        listed = {item["name"]: item for item in market["plugins"]}
        self.assertIn(plugin["name"], listed)
        self.assertEqual(listed[plugin["name"]]["version"], plugin["version"])

    def test_skills_have_frontmatter(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(len(skills), 3)
        for path in skills:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---"), path)
            frontmatter = text.split("---", 2)[1]
            self.assertIn("name:", frontmatter, path)
            self.assertIn("description:", frontmatter, path)


if __name__ == "__main__":
    unittest.main()
