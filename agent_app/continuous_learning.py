from __future__ import annotations

import os
import threading

from .memory import LocalMemory


class ContinuousLearner:
    """Maintains learned memory without using API credits or modifying model weights."""

    def __init__(self, memory: LocalMemory, interval_seconds: int | None = None) -> None:
        self.memory = memory
        self.interval_seconds = interval_seconds or int(os.getenv("AI_AGENT_LEARN_INTERVAL", "60"))
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="continuous-memory-learning", daemon=True)

    def start(self) -> None:
        if not self.thread.is_alive():
            self.thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            self.run_cycle()

    def run_cycle(self) -> int:
        before = len(self.memory.entries)
        count = self.memory.consolidate()
        promoted = self.memory.promote_reinforced_interactions()
        with self.memory.lock:
            for entry in self.memory.entries:
                entry["tags"] = list(dict.fromkeys(entry.get("tags", [])))[:12]
                if int(entry.get("feedback_count", 0)) > 0:
                    entry["confidence"] = max(
                        -1.0,
                        min(
                            1.0,
                            int(entry.get("score", 0)) / max(1, int(entry.get("feedback_count", 0))),
                        ),
                    )
                if entry.get("type") == "lesson" or entry.get("promoted"):
                    stage = "consolidated"
                elif int(entry.get("feedback_count", 0)) > 0:
                    stage = "reinforced" if int(entry.get("score", 0)) >= 0 else "correcting"
                else:
                    stage = "observing"
                if entry.get("learning_stage") != stage:
                    entry["learning_stage"] = stage
                    self.memory._event(
                        "learning_stage_changed",
                        entry.get("id"),
                        f"memory is now {stage}",
                        f"type={entry.get('type')}; confidence={entry.get('confidence', 0)}",
                    )
        self.memory.save()
        return before - count + promoted
