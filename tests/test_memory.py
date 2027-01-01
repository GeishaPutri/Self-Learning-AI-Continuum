import tempfile
import unittest
from pathlib import Path

from agent_app.continuous_learning import ContinuousLearner
from agent_app.memory import LocalMemory
from agent_app.provider import validate_base_url


class MemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.memory = LocalMemory(Path(self.directory.name) / "memory.json")
        self.memory.load()

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_deduplicate_feedback_retrieve_and_consolidate(self) -> None:
        first = self.memory.remember(type_="lesson", lesson="Always answer with an example.", source="user")
        duplicate = self.memory.remember(type_="lesson", lesson="Always answer with an example.", source="user")
        self.assertEqual(first["id"], duplicate["id"])
        self.assertEqual(len(self.memory.entries), 1)
        self.assertEqual(self.memory.entries[0]["use_count"], 2)

        self.memory.feedback(first["id"], "positive")
        self.assertEqual(self.memory.entries[0]["score"], 1)
        self.assertEqual(self.memory.retrieve("answer example")[0]["id"], first["id"])
        self.assertEqual(self.memory.consolidate(), 1)

    def test_continuous_learning_promotes_reinforced_interaction(self) -> None:
        interaction = self.memory.remember(
            type_="interaction",
            prompt="How should JSON responses be formatted?",
            response="Use valid JSON and include a short example.",
            source="local-agent",
        )
        self.memory.feedback(interaction["id"], "positive")

        learner = ContinuousLearner(self.memory, interval_seconds=60)
        learner.run_cycle()

        lessons = [entry for entry in self.memory.entries if entry["type"] == "lesson"]
        self.assertEqual(len(lessons), 1)
        self.assertIn("Verified response pattern", lessons[0]["lesson"])
        self.assertTrue(interaction["promoted"])

    def test_continuous_learning_tracks_memory_stage(self) -> None:
        interaction = self.memory.remember(
            type_="interaction",
            prompt="How should direct answers be structured?",
            response="Lead with the answer, then explain briefly.",
        )
        self.memory.feedback(interaction["id"], "positive")

        learner = ContinuousLearner(self.memory, interval_seconds=60)
        learner.run_cycle()

        self.assertEqual(interaction["learning_stage"], "consolidated")
        events = self.memory.events(20)
        self.assertTrue(any(event["event_type"] == "learning_stage_changed" for event in events))

    def test_sqlite_persists_across_instances(self) -> None:
        entry = self.memory.remember(type_="lesson", lesson="Persistent preference.", source="user", scope="long")
        reloaded = LocalMemory(Path(self.directory.name) / "memory.json")
        reloaded.load()
        self.assertEqual(reloaded.entries[0]["id"], entry["id"])

    def test_correction_creates_durable_lesson(self) -> None:
        interaction = self.memory.remember(type_="interaction", prompt="What is X?", response="Wrong.")
        self.memory.feedback(interaction["id"], "negative", correction="X is a verified value.")
        lessons = [entry for entry in self.memory.entries if entry["type"] == "lesson"]
        self.assertEqual(len(lessons), 1)
        self.assertIn("verified value", lessons[0]["lesson"])

    def test_private_provider_urls_are_rejected_by_default(self) -> None:
        with self.assertRaises(ValueError):
            validate_base_url("http://127.0.0.1:11434/v1")


if __name__ == "__main__":
    unittest.main()
