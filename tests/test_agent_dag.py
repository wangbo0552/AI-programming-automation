import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.agent_dag import (
    create_worktree,
    load_plan,
    schedule,
    validate,
)


def init_git_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    (root / "README.md").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-m", "initial"], check=True, capture_output=True)
    return root


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


class AgentDagTests(unittest.TestCase):
    def test_independent_tasks_share_wave_and_dependencies_wait(self):
        tasks = validate([
            {"id": "camera", "paths": ["src/camera/**"]},
            {"id": "storage", "paths": ["src/storage/**"]},
            {"id": "integration", "depends_on": ["camera", "storage"], "paths": ["src/app/**"]},
        ])
        self.assertEqual(schedule(tasks), [["camera", "storage"], ["integration"]])

    def test_parent_child_and_glob_paths_are_serialized(self):
        tasks = validate([
            {"id": "broad", "paths": ["src/**"]},
            {"id": "nested", "paths": ["src/camera/device.cpp"]},
            {"id": "sibling", "paths": ["tests/test_camera.cpp"]},
        ])
        waves = schedule(tasks)
        self.assertTrue(any("broad" in wave and "sibling" in wave for wave in waves))
        self.assertNotEqual(
            next(i for i, wave in enumerate(waves) if "broad" in wave),
            next(i for i, wave in enumerate(waves) if "nested" in wave),
        )

    def test_unknown_write_set_is_serialized_without_order_assumption(self):
        tasks = validate([
            {"id": "unknown"},
            {"id": "known", "paths": ["src/a.cpp"]},
        ])
        waves = schedule(tasks)
        self.assertEqual(len(waves), 2)
        self.assertTrue(any(wave == ["unknown"] for wave in waves))
        self.assertTrue(any(wave == ["known"] for wave in waves))

    def test_unknown_dependency_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown dependencies"):
            validate([{"id": "a", "depends_on": ["missing"]}])

    def test_cycle_rejected(self):
        tasks = validate([
            {"id": "a", "depends_on": ["b"]},
            {"id": "b", "depends_on": ["a"]},
        ])
        with self.assertRaisesRegex(ValueError, "cycle"):
            schedule(tasks)

    def test_duplicate_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate([{"id": "a"}, {"id": "a"}])

    def test_original_path_case_is_preserved_for_agents(self):
        tasks = validate([{"id": "a", "paths": ["src/MyCamera/Camera.cpp"]}])
        self.assertEqual(tasks["a"]["paths"], ["src/MyCamera/Camera.cpp"])
        self.assertEqual(tasks["a"]["_normalized_paths"], ["src/mycamera/camera.cpp"])

    def test_unknown_fields_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown task fields"):
            validate([{"id": "a", "depens_on": []}])

    def test_path_traversal_rejected(self):
        with self.assertRaisesRegex(ValueError, "cannot contain"):
            validate([{"id": "a", "paths": ["src/../outside"]}])

    def test_absolute_path_rejected(self):
        with self.assertRaisesRegex(ValueError, "repository-relative"):
            validate([{"id": "a", "paths": ["C:/outside/file.cpp"]}])

    def test_load_json_plan_requires_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(
                json.dumps({"schema": 1, "tasks": [{"id": "a", "paths": ["src/a.cpp"]}]}),
                encoding="utf-8",
            )
            self.assertEqual(load_plan(path)["schema"], 1)

    def test_load_json_plan_rejects_unknown_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"schema": 2, "tasks": [{"id": "a"}]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema"):
                load_plan(path)

    def test_worktree_create_and_idempotent_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            base = git(repo, "rev-parse", "HEAD")
            worktree_root = root / "worktrees"
            task = {"id": "camera"}
            first = create_worktree(repo, task, base, worktree_root)
            second = create_worktree(repo, task, base, worktree_root)
            self.assertEqual(first, second)
            self.assertTrue((first / "README.md").is_file())
            worktree_paths = [
                Path(line[len("worktree "):]).resolve()
                for line in git(repo, "worktree", "list", "--porcelain").splitlines()
                if line.startswith("worktree ")
            ]
            self.assertIn(first.resolve(), worktree_paths)

    def test_worktree_rejects_dirty_primary_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            base = git(repo, "rev-parse", "HEAD")
            (repo / "uncommitted.txt").write_text("dirty\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "uncommitted changes"):
                create_worktree(repo, {"id": "camera"}, base, root / "worktrees")

    def test_worktree_uses_explicit_integrated_base_for_dependent_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            (repo / "dependency.txt").write_text("integrated\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "dependency.txt"], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "commit", "-m", "integrate dependency"],
                check=True,
                capture_output=True,
            )
            integrated = git(repo, "rev-parse", "HEAD")
            worktree = create_worktree(
                repo,
                {"id": "integration", "branch": "agent/integration"},
                integrated,
                root / "worktrees",
            )
            self.assertEqual((worktree / "dependency.txt").read_text(encoding="utf-8"), "integrated\n")

    def test_worktree_rejects_existing_branch_not_attached_to_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            base = git(repo, "rev-parse", "HEAD")
            git(repo, "branch", "agent/camera")
            with self.assertRaisesRegex(ValueError, "branch already exists"):
                create_worktree(repo, {"id": "camera"}, base, root / "worktrees")


    def test_cli_prepares_only_first_ready_wave(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            base = git(repo, "rev-parse", "HEAD")
            plan = root / "agent-plan.json"
            plan.write_text(
                json.dumps({
                    "schema": 1,
                    "tasks": [
                        {"id": "camera", "paths": ["src/camera/**"]},
                        {"id": "storage", "paths": ["src/storage/**"]},
                        {"id": "integration", "depends_on": ["camera", "storage"],
                         "paths": ["src/app/**"]},
                    ],
                }),
                encoding="utf-8",
            )
            script = Path(__file__).resolve().parents[1] / "scripts" / "agent_dag.py"
            result = subprocess.run(
                [
                    sys.executable, str(script), str(plan),
                    "--repo", str(repo), "--base", base,
                    "--worktree-root", str(root / "worktrees"),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(set(data["prepared_tasks"]), {"camera", "storage"})
            self.assertNotIn("integration", data["worktrees"])

    def test_cli_requires_base_for_worktree_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            plan = root / "agent-plan.json"
            plan.write_text(
                json.dumps({"schema": 1, "tasks": [{"id": "camera", "paths": ["src/camera/**"]}]}),
                encoding="utf-8",
            )
            script = Path(__file__).resolve().parents[1] / "scripts" / "agent_dag.py"
            result = subprocess.run(
                [
                    sys.executable, str(script), str(plan),
                    "--repo", str(repo),
                    "--worktree-root", str(root / "worktrees"),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("--base is required", result.stderr)


if __name__ == "__main__":
    unittest.main()
