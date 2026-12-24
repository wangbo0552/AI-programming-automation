import json
import tempfile
import threading
import unittest
from pathlib import Path

from scripts.agent_runtime import (
    heartbeat, initialize, reconcile, snapshot, transition,
)


class AgentRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state_dir = Path(self.temp.name) / "runtime"

    def plan(self):
        # Deliberately put the dependent task first to cover forward references.
        return [
            {"id": "integration", "depends_on": ["camera", "storage"]},
            {"id": "camera", "depends_on": []},
            {"id": "storage", "depends_on": []},
        ]

    def test_initial_state_and_forward_dependencies(self):
        state = initialize(self.state_dir, self.plan())
        self.assertEqual(state["tasks"]["camera"]["status"], "READY")
        self.assertEqual(state["tasks"]["storage"]["status"], "READY")
        self.assertEqual(state["tasks"]["integration"]["status"], "PENDING")

    def test_dependencies_unlock_only_after_completion(self):
        initialize(self.state_dir, self.plan())
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker-1")
        transition(self.state_dir, "camera", "REVIEWING")
        transition(self.state_dir, "camera", "COMPLETED", commit_sha="a" * 40)
        state = snapshot(self.state_dir)
        self.assertEqual(state["tasks"]["integration"]["status"], "PENDING")
        transition(self.state_dir, "storage", "RUNNING", agent_id="worker-2")
        transition(self.state_dir, "storage", "REVIEWING")
        transition(self.state_dir, "storage", "COMPLETED", commit_sha="b" * 40)
        state = snapshot(self.state_dir)
        self.assertEqual(state["tasks"]["integration"]["status"], "READY")

    def test_invalid_transition_and_missing_agent_rejected(self):
        initialize(self.state_dir, self.plan())
        with self.assertRaisesRegex(ValueError, "agent_id is required"):
            transition(self.state_dir, "camera", "RUNNING")
        with self.assertRaisesRegex(ValueError, "not allowed"):
            transition(self.state_dir, "camera", "COMPLETED", commit_sha="a" * 40)

    def test_retry_increments_attempt(self):
        initialize(self.state_dir, self.plan())
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        transition(self.state_dir, "camera", "FAILED", reason="test failure")
        transition(self.state_dir, "camera", "READY")
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker-retry")
        state = snapshot(self.state_dir)
        self.assertEqual(state["tasks"]["camera"]["attempt"], 2)
        self.assertEqual(state["tasks"]["camera"]["agent_id"], "worker-retry")

    def test_start_creates_lease_before_first_heartbeat(self):
        initialize(self.state_dir, [{"id": "camera"}])
        state = transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        self.assertIsNotNone(state["tasks"]["camera"]["lease_expires_at"])
        state = reconcile(self.state_dir, now_epoch=4102444800)
        self.assertEqual(state["tasks"]["camera"]["status"], "FAILED")
        self.assertEqual(state["tasks"]["camera"]["last_error"], "lease_expired")

    def test_concurrent_claim_allows_only_one_worker(self):
        initialize(self.state_dir, [{"id": "camera"}])
        outcomes = []
        barrier = threading.Barrier(2)

        def claim(agent_id):
            barrier.wait()
            try:
                transition(self.state_dir, "camera", "RUNNING", agent_id=agent_id)
                outcomes.append("claimed")
            except ValueError:
                outcomes.append("rejected")

        workers = [
            threading.Thread(target=claim, args=("worker-a",)),
            threading.Thread(target=claim, args=("worker-b",)),
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertCountEqual(outcomes, ["claimed", "rejected"])
        self.assertEqual(snapshot(self.state_dir)["tasks"]["camera"]["attempt"], 1)

    def test_reviewing_waits_for_review_without_an_execution_lease(self):
        initialize(self.state_dir, [{"id": "camera"}])
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        state = transition(self.state_dir, "camera", "REVIEWING")
        self.assertIsNone(state["tasks"]["camera"]["lease_expires_at"])
        state = reconcile(self.state_dir, now_epoch=4102444800)
        self.assertEqual(state["tasks"]["camera"]["status"], "REVIEWING")
        self.assertEqual(state["expired_tasks"], [])

    def test_fixing_starts_a_new_worker_lease(self):
        initialize(self.state_dir, [{"id": "camera"}])
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        transition(self.state_dir, "camera", "REVIEWING")
        state = transition(self.state_dir, "camera", "FIXING", agent_id="fixer")
        self.assertIsNotNone(state["tasks"]["camera"]["lease_expires_at"])
        self.assertEqual(state["tasks"]["camera"]["agent_id"], "fixer")

    def test_heartbeat_and_expired_lease_reconciliation(self):
        initialize(self.state_dir, [{"id": "camera"}])
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        heartbeat(self.state_dir, "camera", 60)
        state = snapshot(self.state_dir)
        self.assertIsNotNone(state["tasks"]["camera"]["lease_expires_at"])
        state = reconcile(self.state_dir, now_epoch=4102444800)
        self.assertEqual(state["expired_tasks"], ["camera"])
        self.assertEqual(state["tasks"]["camera"]["status"], "FAILED")
        self.assertEqual(state["tasks"]["camera"]["last_error"], "lease_expired")

    def test_state_projection_rebuilt_from_event_log(self):
        initialize(self.state_dir, [{"id": "camera"}])
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        (self.state_dir / "state.json").write_text("stale", encoding="utf-8")
        state = snapshot(self.state_dir)
        self.assertEqual(state["tasks"]["camera"]["status"], "RUNNING")
        self.assertEqual(json.loads((self.state_dir / "state.json").read_text())["seq"], state["seq"])

    def test_existing_runtime_is_never_overwritten(self):
        initialize(self.state_dir, [{"id": "camera"}])
        with self.assertRaisesRegex(ValueError, "already initialized"):
            initialize(self.state_dir, [{"id": "other"}])
        self.assertIn("camera", snapshot(self.state_dir)["tasks"])

    def test_invalid_dag_rejected_before_runtime_created(self):
        with self.assertRaisesRegex(ValueError, "cycle"):
            initialize(self.state_dir, [
                {"id": "a", "depends_on": ["b"]},
                {"id": "b", "depends_on": ["a"]},
            ])
        self.assertFalse((self.state_dir / "events.jsonl").exists())

    def test_completed_requires_commit_sha(self):
        initialize(self.state_dir, [{"id": "camera"}])
        transition(self.state_dir, "camera", "RUNNING", agent_id="worker")
        transition(self.state_dir, "camera", "REVIEWING")
        with self.assertRaisesRegex(ValueError, "40-character commit SHA"):
            transition(self.state_dir, "camera", "COMPLETED", commit_sha="bad")


if __name__ == "__main__":
    unittest.main()
