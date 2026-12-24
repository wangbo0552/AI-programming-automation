import json
import tempfile
import unittest
from pathlib import Path

from scripts.agent_dag import load_plan, schedule, validate


class AgentDagTests(unittest.TestCase):
    def test_independent_tasks_share_wave(self):
        tasks = validate([
            {"id": "a", "paths": ["src/a.cpp"]},
            {"id": "b", "paths": ["src/b.cpp"]},
            {"id": "c", "depends_on": ["a"]},
        ])
        self.assertEqual(schedule(tasks), [["a", "b"], ["c"]])

    def test_overlapping_paths_are_serialized(self):
        tasks = validate([
            {"id": "a", "paths": ["include/shared.h"]},
            {"id": "b", "paths": ["include/shared.h"]},
        ])
        self.assertEqual(schedule(tasks), [["a"], ["b"]])

    def test_unknown_write_set_is_serialized(self):
        tasks = validate([{"id": "unknown"}, {"id": "known", "paths": ["src/a.cpp"]}])
        self.assertEqual(schedule(tasks), [["unknown"], ["known"]])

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

    def test_load_json_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"tasks": [{"id": "a"}]}), encoding="utf-8")
            self.assertEqual(list(load_plan(path)), ["tasks"])


if __name__ == "__main__":
    unittest.main()
