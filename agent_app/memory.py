from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STOP_WORDS = {
    "the", "a", "an", "and", "or", "for", "from", "to", "of", "is", "in", "on", "with",
    "i", "me", "my", "you", "your", "we", "our", "it", "this", "that", "what", "how",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower().strip())


def tokens(text: Any) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9_]+", normalize(text))
        if len(token) > 1 and token not in STOP_WORDS
    ]


class LocalMemory:
    def __init__(self, file_path: str | os.PathLike[str] | None = None) -> None:
        legacy = Path(file_path or os.getenv("AI_AGENT_MEMORY_FILE", "./data/memory.json")).resolve()
        self.db_path = legacy.with_suffix(".db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.entries: list[dict[str, Any]] = []
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    prompt TEXT DEFAULT '',
                    response TEXT DEFAULT '',
                    lesson TEXT DEFAULT '',
                    source TEXT DEFAULT '',
                    score INTEGER DEFAULT 0,
                    feedback_count INTEGER DEFAULT 0,
                    use_count INTEGER DEFAULT 0,
                    tags TEXT DEFAULT '[]',
                    provider TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    scope TEXT DEFAULT 'short',
                    confidence REAL DEFAULT 0,
                    promoted INTEGER DEFAULT 0,
                    learning_stage TEXT DEFAULT 'observing',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_used_at TEXT,
                    feedback_note TEXT DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS memories_type_updated ON memories(type, updated_at);
                CREATE TABLE IF NOT EXISTS learning_events (
                    id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    entry_id TEXT,
                    reason TEXT,
                    details TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS learning_events_created ON learning_events(created_at);
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(memories)").fetchall()
            }
            if "learning_stage" not in columns:
                connection.execute(
                    "ALTER TABLE memories ADD COLUMN learning_stage TEXT DEFAULT 'observing'"
                )

    def load(self) -> None:
        with self.lock, closing(self._connect()) as connection, connection:
            rows = connection.execute("SELECT * FROM memories ORDER BY created_at").fetchall()
            self.entries = [self._row(row) for row in rows]
            self._migrate_legacy_json(connection)
            rows = connection.execute("SELECT * FROM memories ORDER BY created_at").fetchall()
            self.entries = [self._row(row) for row in rows]

    def _migrate_legacy_json(self, connection: sqlite3.Connection) -> None:
        legacy = self.db_path.with_suffix(".json")
        if not legacy.exists():
            return
        try:
            payload = json.loads(legacy.read_text(encoding="utf-8"))
            entries = payload.get("entries", [])
            if not isinstance(entries, list) or connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0]:
                return
            for entry in entries:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO memories
                    (id,type,prompt,response,lesson,source,score,feedback_count,use_count,tags,provider,model,scope,
                     confidence,promoted,learning_stage,created_at,updated_at,last_used_at,feedback_note)
                    VALUES (:id,:type,:prompt,:response,:lesson,:source,:score,:feedback_count,:use_count,:tags,
                            :provider,:model,:scope,:confidence,:promoted,:learning_stage,:created_at,:updated_at,:last_used_at,:feedback_note)
                    """,
                    {
                        "id": entry.get("id", str(uuid.uuid4())),
                        "type": entry.get("type", "interaction"),
                        "prompt": entry.get("prompt", ""),
                        "response": entry.get("response", ""),
                        "lesson": entry.get("lesson", ""),
                        "source": entry.get("source", "legacy"),
                        "score": entry.get("score", 0),
                        "feedback_count": entry.get("feedback_count", 0),
                        "use_count": entry.get("use_count", 1),
                        "tags": json.dumps(entry.get("tags", [])),
                        "provider": entry.get("provider", ""),
                        "model": entry.get("model", ""),
                        "scope": entry.get("scope", "long" if entry.get("type") == "lesson" else "short"),
                        "confidence": entry.get("confidence", 0),
                        "promoted": int(entry.get("promoted", False)),
                        "learning_stage": entry.get("learning_stage", "observing"),
                        "created_at": entry.get("created_at", utc_now()),
                        "updated_at": entry.get("updated_at", utc_now()),
                        "last_used_at": entry.get("last_used_at"),
                        "feedback_note": entry.get("feedback_note", ""),
                    },
                )
            legacy.rename(legacy.with_suffix(".json.migrated"))
        except (OSError, ValueError, json.JSONDecodeError):
            return

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        value["tags"] = json.loads(value.get("tags") or "[]")
        value["promoted"] = bool(value.get("promoted"))
        return value

    def save(self) -> None:
        with self.lock:
            with closing(self._connect()) as connection, connection:
                for entry in self.entries:
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO memories
                        (id,type,prompt,response,lesson,source,score,feedback_count,use_count,tags,provider,model,scope,
                         confidence,promoted,learning_stage,created_at,updated_at,last_used_at,feedback_note)
                        VALUES (:id,:type,:prompt,:response,:lesson,:source,:score,:feedback_count,:use_count,:tags,
                                :provider,:model,:scope,:confidence,:promoted,:learning_stage,:created_at,:updated_at,:last_used_at,:feedback_note)
                        """,
                        {
                            **entry,
                            "tags": json.dumps(entry.get("tags", [])),
                            "promoted": int(entry.get("promoted", False)),
                            "scope": entry.get("scope", "short"),
                            "confidence": entry.get("confidence", 0),
                            "feedback_note": entry.get("feedback_note", ""),
                            "learning_stage": entry.get("learning_stage", "observing"),
                        },
                    )

    def remember(
        self,
        *,
        type_: str,
        prompt: str = "",
        response: str = "",
        lesson: str = "",
        source: str = "interaction",
        score: int = 0,
        provider: str = "",
        model: str = "",
        scope: str | None = None,
    ) -> dict[str, Any]:
        normalized_lesson = normalize(lesson)
        normalized_prompt = normalize(prompt)
        with self.lock:
            existing = next(
                (
                    entry
                    for entry in self.entries
                    if (normalized_lesson and normalize(entry.get("lesson")) == normalized_lesson)
                    or (
                        normalized_prompt
                        and normalize(entry.get("prompt")) == normalized_prompt
                        and normalize(entry.get("response")) == normalize(response)
                    )
                ),
                None,
            )
            if existing:
                existing["use_count"] = int(existing.get("use_count", 0)) + 1
                existing["updated_at"] = utc_now()
                existing["tags"] = self._tags(f"{existing.get('lesson', '')} {existing.get('prompt', '')}")
                self.save()
                return existing
            entry = {
                "id": str(uuid.uuid4()),
                "type": type_,
                "prompt": prompt,
                "response": response,
                "lesson": lesson,
                "source": source,
                "provider": provider,
                "model": model,
                "scope": scope or ("long" if type_ == "lesson" else "short"),
                "score": score,
                "feedback_count": 0,
                "use_count": 1,
                "tags": self._tags(f"{lesson} {prompt}"),
                "confidence": 0.0,
                "promoted": False,
                "learning_stage": "observing",
                "created_at": utc_now(),
                "updated_at": utc_now(),
                "last_used_at": None,
                "feedback_note": "",
            }
            self.entries.append(entry)
            self.save()
            self._event("memory_created", entry["id"], "new candidate accepted", f"type={type_}; source={source}")
            return entry

    @staticmethod
    def _tags(text: str) -> list[str]:
        return list(dict.fromkeys(tokens(text)))[:12]

    def update(self, entry_id: str, lesson: str, reason: str = "user edit") -> dict[str, Any]:
        with self.lock:
            entry = next((item for item in self.entries if item.get("id") == entry_id), None)
            if entry is None:
                raise KeyError(f"Memory not found: {entry_id}")
            old = entry.get("lesson", "")
            entry["lesson"] = lesson
            entry["tags"] = self._tags(lesson)
            entry["updated_at"] = utc_now()
            entry["confidence"] = max(float(entry.get("confidence", 0)), 0.5)
            self.save()
            self._event("memory_updated", entry_id, reason, f"previous={old[:500]}")
            return entry

    def feedback(self, entry_id: str, rating: str, note: str = "", correction: str = "") -> dict[str, Any]:
        if rating not in {"positive", "negative", "neutral"}:
            raise ValueError("Rating must be positive, negative, or neutral.")
        with self.lock:
            entry = next((item for item in self.entries if item.get("id") == entry_id), None)
            if entry is None:
                raise KeyError(f"Memory or interaction not found: {entry_id}")
            entry["score"] = int(entry.get("score", 0)) + {"positive": 1, "negative": -1, "neutral": 0}[rating]
            entry["feedback_count"] = int(entry.get("feedback_count", 0)) + 1
            entry["feedback_note"] = note
            entry["confidence"] = max(-1.0, min(1.0, int(entry["score"]) / max(1, int(entry["feedback_count"]))))
            entry["updated_at"] = utc_now()
            if correction.strip():
                correction_lesson = f"Correction to '{entry.get('prompt', '')[:200]}': {correction.strip()}"
                self.remember(type_="lesson", lesson=correction_lesson, source="user-correction", score=2)
                entry["response"] = correction.strip()
            self.save()
            self._event("feedback", entry_id, rating, note[:500])
            return entry

    def forget(self, entry_id: str) -> None:
        with self.lock:
            before = len(self.entries)
            self.entries = [entry for entry in self.entries if entry.get("id") != entry_id]
            if len(self.entries) == before:
                raise KeyError(f"Memory not found: {entry_id}")
            self.save()
            self._event("memory_deleted", entry_id, "user deletion", "")

    def retrieve(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        query_set = set(tokens(query))
        if not query_set:
            return []
        document_frequency: dict[str, int] = {}
        for entry in self.entries:
            for token in set(tokens(f"{entry.get('prompt', '')} {entry.get('response', '')} {entry.get('lesson', '')}")):
                document_frequency[token] = document_frequency.get(token, 0) + 1
        ranked: list[tuple[float, dict[str, Any]]] = []
        now = datetime.now(timezone.utc)
        for entry in self.entries:
            entry_tokens = tokens(f"{entry.get('prompt', '')} {entry.get('response', '')} {entry.get('lesson', '')}")
            frequencies: dict[str, int] = {}
            for token in entry_tokens:
                frequencies[token] = frequencies.get(token, 0) + 1
            relevance = 0.0
            for token in query_set:
                frequency = frequencies.get(token, 0)
                if frequency:
                    inverse_document_frequency = math.log((len(self.entries) + 1) / (document_frequency.get(token, 0) + 1)) + 1
                    relevance += inverse_document_frequency * (frequency * 2.2) / (frequency + 1.2)
            if relevance <= 0:
                continue
            try:
                age_days = max(0.0, (now - datetime.fromisoformat(entry["updated_at"])).total_seconds() / 86400)
            except (KeyError, ValueError):
                age_days = 30.0
            recency = math.exp(-age_days / (21 if entry.get("scope") == "short" else 90))
            reinforcement = math.tanh(int(entry.get("score", 0)) / 3)
            repetition = min(1.0, int(entry.get("use_count", 1)) / 5)
            penalty = 0.35 if int(entry.get("score", 0)) < 0 else 1.0
            type_boost = 1.35 if entry.get("type") == "lesson" else 1.0
            scope_boost = 1.15 if entry.get("scope") == "long" else 1.0
            rank = relevance * type_boost * scope_boost * penalty + reinforcement * 2 + recency * 0.75 + repetition * 0.25
            ranked.append((rank, entry))
        ranked.sort(key=lambda item: item[0], reverse=True)
        results = [entry for _, entry in ranked[:limit]]
        with self.lock:
            for entry in results:
                entry["use_count"] = int(entry.get("use_count", 0)) + 1
                entry["last_used_at"] = utc_now()
            self.save()
        return results

    def recent(self, type_: str = "interaction", limit: int = 5) -> list[dict[str, Any]]:
        return sorted(
            (entry for entry in self.entries if entry.get("type") == type_),
            key=lambda entry: entry.get("updated_at", ""),
            reverse=True,
        )[:limit]

    def promote_reinforced_interactions(self) -> int:
        promoted = 0
        with self.lock:
            candidates = [
                entry for entry in self.entries
                if entry.get("type") == "interaction"
                and not entry.get("promoted")
                and int(entry.get("score", 0)) >= 1
                and int(entry.get("feedback_count", 0)) >= 1
            ]
            for candidate in candidates:
                lesson = f"When asked: {candidate.get('prompt', '')[:500]}\nVerified response pattern: {candidate.get('response', '')[:1000]}"
                self.remember(type_="lesson", lesson=lesson, source=f"promoted:{candidate['id']}", score=1, scope="long")
                candidate["promoted"] = True
                promoted += 1
            self.save()
        return promoted

    def consolidate(self) -> int:
        with self.lock:
            seen: set[str] = set()
            entries: list[dict[str, Any]] = []
            for entry in sorted(self.entries, key=lambda item: item.get("updated_at", ""), reverse=True):
                key = normalize(entry.get("lesson")) or f"{normalize(entry.get('prompt'))}::{normalize(entry.get('response'))}"
                if key in seen:
                    original = next(
                        (item for item in entries if normalize(item.get("lesson")) == normalize(entry.get("lesson"))
                         or (not normalize(entry.get("lesson")) and normalize(item.get("prompt")) == normalize(entry.get("prompt")))),
                        None,
                    )
                    if original:
                        original["use_count"] = int(original.get("use_count", 0)) + int(entry.get("use_count", 1))
                        original["score"] = int(original.get("score", 0)) + int(entry.get("score", 0))
                    continue
                seen.add(key)
                entries.append(entry)
            self.entries = entries
            self.save()
            self._event("memory_consolidated", None, "automatic maintenance", f"entries={len(entries)}")
            return len(entries)

    def clear(self) -> None:
        with self.lock:
            self.entries = []
            with closing(self._connect()) as connection, connection:
                connection.execute("DELETE FROM memories")
            self._event("memory_cleared", None, "user request", "")

    def events(self, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute("SELECT * FROM learning_events ORDER BY created_at DESC LIMIT ?", (limit,))
            return [dict(row) for row in rows]

    def _event(self, event_type: str, entry_id: str | None, reason: str, details: str) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO learning_events (id,event_type,entry_id,reason,details,created_at) VALUES (?,?,?,?,?,?)",
                (str(uuid.uuid4()), event_type, entry_id, reason, details, utc_now()),
            )
