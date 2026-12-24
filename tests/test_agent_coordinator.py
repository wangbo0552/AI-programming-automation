import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.agent_coordinator import (
    CoordinatorError, _format_command, _load_adapter, complete_task, run_next,
)
from scripts.agent_runtime import initialize, snapshot

ROOT = Path(__file__).resolve().parents[1]


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    return result.stdout.strip()


class AgentCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        git(self.repo, "config", "user.name", "Test User")
        git(self.repo, "config", "user.email", "test@example.com")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-m", "initial")
        git(self.repo, "branch", "-M", "main")

        self.tasks = [
            {"id": "camera", "depends_on": [], "paths": ["src/camera/**"]},
            {"id": "integration", "depends_on": ["camera"], "paths": ["src/app/**"]},
        ]
        self.plan = self.root / "agent-plan.json"
        self.plan.write_text(json.dumps({"schema": 1, "tasks": self.tasks}), encoding="utf-8")
        self.state_dir = self.root / "runtime"
        initialize(self.state_dir, self.tasks)
        self.brief_dir = self.root / "briefs"
        self.brief_dir.mkdir()
        for task_id in ("camera", "integration"):
            (self.brief_dir / (task_id + ".md")).write_text("Implement " + task_id, encoding="utf-8")
        self.worktree_root = self.root / "worktrees"
        self.adapter_config = self.root / "adapter.json"
        self.worker = self.root / "worker.py"
        self.write_worker()
        self.adapter_config.write_text(json.dumps({
            "schema": 1, "adapter_id": "test-worker",
            "command": [sys.executable, str(self.worker), "{workdir}"],
        }), encoding="utf-8")

    def write_worker(self, body=None):
        body = body or (
            "import pathlib, subprocess, sys\n"
            "root = pathlib.Path(sys.argv[1])\n"
            "target = root / 'src' / 'camera' / 'camera.cpp'\n"
            "target.parent.mkdir(parents=True, exist_ok=True)\n"
            "target.write_text('// implemented\\n', encoding='utf-8')\n"
            "subprocess.run(['git', 'add', '.'], cwd=root, check=True)\n"
            "subprocess.run(['git', 'commit', '-m', 'implement camera'], cwd=root, check=True)\n"
        )
        self.worker.write_text(body, encoding="utf-8")

    def dispatch(self):
        return run_next(
            repo=self.repo, plan_path=self.plan, state_dir=self.state_dir,
            adapter_config=self.adapter_config, brief_dir=self.brief_dir,
            worktree_root=self.worktree_root, lease_seconds=12,
            poll_interval=0.05, dag_script=ROOT / "scripts" / "agent_dag.py",
            runtime_script=ROOT / "scripts" / "agent_runtime.py",
        )

    def test_argv_template_is_shell_free_and_rejects_unknown_fields(self):
        command = _format_command(
            ["agent", "--prompt", "{prompt_file}", "{task_id};literal"],
            {"prompt_file": "brief.md", "task_id": "camera"},
        )
        self.assertEqual(command, ["agent", "--prompt", "brief.md", "camera;literal"])
        with self.assertRaisesRegex(CoordinatorError, "unsupported adapter placeholder"):
            _format_command(["agent", "{secret}"], {})

    def test_adapter_config_schema(self):
        self.assertEqual(_load_adapter(self.adapter_config).adapter_id, "test-worker")
        bad = self.root / "bad.json"
        bad.write_text(json.dumps({"schema": 2, "adapter_id": "bad", "command": ["x"]}), encoding="utf-8")
        with self.assertRaisesRegex(CoordinatorError, "schema"):
            _load_adapter(bad)

    def test_worker_waits_for_review_and_integration_before_unlocking_dependency(self):
        report, code = self.dispatch()
        self.assertEqual(code, 0, report)
        self.assertEqual(report["status"], "REVIEWING")
        state = snapshot(self.state_dir)
        self.assertEqual(state["tasks"]["camera"]["status"], "REVIEWING")
        self.assertEqual(state["tasks"]["integration"]["status"], "PENDING")

        artifact = self.root / "camera-review.md"
        artifact.write_text("Independent review: approved.\n", encoding="utf-8")
        record = self.root / "review.json"
        record.write_text(json.dumps({
            "schema": 1, "status": "APPROVED", "task_id": "camera",
            "reviewer_id": "independent-review-session",
            "reviewed_commit_sha": report["source_commit_sha"],
            "integrated_commit_sha": report["source_commit_sha"],
            "review_artifact": str(artifact),
        }), encoding="utf-8")
        with self.assertRaisesRegex(CoordinatorError, "not contained in selected base"):
            complete_task(repo=self.repo, state_dir=self.state_dir, task_id="camera", review_record=record,
                          runtime_script=ROOT / "scripts" / "agent_runtime.py")

        git(self.repo, "merge", "--no-ff", "agent/camera", "-m", "integrate camera")
        integrated = git(self.repo, "rev-parse", "HEAD")
        approval = json.loads(record.read_text(encoding="utf-8"))
        approval["integrated_commit_sha"] = integrated
        record.write_text(json.dumps(approval), encoding="utf-8")
        result = complete_task(repo=self.repo, state_dir=self.state_dir, task_id="camera", review_record=record,
                               runtime_script=ROOT / "scripts" / "agent_runtime.py")
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(snapshot(self.state_dir)["tasks"]["integration"]["status"], "READY")

    def test_out_of_scope_change_fails_task(self):
        self.write_worker(
            "import pathlib, subprocess, sys\n"
            "root = pathlib.Path(sys.argv[1])\n"
            "(root / 'outside.txt').write_text('no\\n', encoding='utf-8')\n"
            "subprocess.run(['git', 'add', '.'], cwd=root, check=True)\n"
            "subprocess.run(['git', 'commit', '-m', 'out of scope'], cwd=root, check=True)\n"
        )
        report, code = self.dispatch()
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("outside.txt", report["failure_reason"])

    def test_success_without_commit_is_failed(self):
        self.write_worker("raise SystemExit(0)\n")
        report, code = self.dispatch()
        self.assertEqual(code, 1)
        self.assertIn("without_creating_a_commit", report["failure_reason"])

    def test_nonzero_exit_fails(self):
        self.write_worker("raise SystemExit(9)\n")
        report, code = self.dispatch()
        self.assertEqual(code, 1)
        self.assertEqual(report["exit_code"], 9)
        self.assertEqual(snapshot(self.state_dir)["tasks"]["camera"]["status"], "FAILED")

    def test_dirty_primary_repo_rejected_before_claim(self):
        (self.repo / "dirty.txt").write_text("dirty", encoding="utf-8")
        with self.assertRaisesRegex(CoordinatorError, "uncommitted changes"):
            self.dispatch()
        self.assertEqual(snapshot(self.state_dir)["tasks"]["camera"]["status"], "READY")

    def test_missing_brief_rejected_before_claim(self):
        (self.brief_dir / "camera.md").unlink()
        with self.assertRaisesRegex(CoordinatorError, "missing or unsafe task brief"):
            self.dispatch()
        self.assertEqual(snapshot(self.state_dir)["tasks"]["camera"]["status"], "READY")


if __name__ == "__main__":
    unittest.main()
