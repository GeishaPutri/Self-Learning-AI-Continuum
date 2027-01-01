import tempfile
import unittest
from pathlib import Path

from agent_app.knowledge import KnowledgeStore
from agent_app.provider_store import ProviderStore


class KnowledgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.knowledge = KnowledgeStore(Path(self.directory.name) / "memory.json")

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_chunks_persist_and_semantically_retrieve(self) -> None:
        source = self.knowledge.add_source(
            "Project handbook",
            "The deployment procedure requires a database backup before release.",
            "md",
            "project.md",
        )
        hits = self.knowledge.search("database backup deployment", 3)
        self.assertEqual(hits[0]["source_id"], source["id"])
        self.assertIn("database backup", hits[0]["text"])

        reloaded = KnowledgeStore(Path(self.directory.name) / "memory.json")
        self.assertEqual(len(reloaded.sources()), 1)

    def test_provider_public_view_never_contains_api_key(self) -> None:
        store = ProviderStore(Path(self.directory.name))
        provider = store.add("Test", "https://api.openai.com/v1", "sk-secret", "test-model")
        self.assertNotIn("sk-secret", str(provider))
        self.assertNotIn("api_key", provider)


if __name__ == "__main__":
    unittest.main()
