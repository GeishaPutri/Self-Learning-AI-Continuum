from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]{2,}", text.lower())


def embedding(text: str, dimensions: int = 384) -> list[float]:
    vector = [0.0] * dimensions
    for token in tokens(text):
        digest = hashlib.sha256(token.encode()).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 else -1.0
        vector[index] += sign * (1.0 + math.log1p(len(token)))
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


def chunk_text(text: str, size: int = 800, overlap: int = 120) -> list[str]:
    cleaned = re.sub(r"\r\n?", "\n", text).strip()
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        if end < len(cleaned):
            boundary = cleaned.rfind("\n", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = max(end - overlap, start + 1)
    return chunks


class KnowledgeStore:
    def __init__(self, file_path: str | os.PathLike[str] | None = None) -> None:
        memory = Path(file_path or os.getenv("AI_AGENT_MEMORY_FILE", "./data/memory.json")).resolve()
        self.db_path = memory.with_suffix(".db")
        self.lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_sources (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_uri TEXT DEFAULT '',
                    content TEXT DEFAULT '',
                    status TEXT DEFAULT 'indexed',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(source_id) REFERENCES knowledge_sources(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS knowledge_chunks_source ON knowledge_chunks(source_id);
                """
            )

    def add_source(self, name: str, content: str, source_type: str = "text", source_uri: str = "") -> dict[str, Any]:
        name = name.strip()
        content = content.strip()
        if not name or not content:
            raise ValueError("Knowledge name and content are required.")
        with self.lock, self._connect() as connection:
            existing = connection.execute(
                "SELECT id FROM knowledge_sources WHERE name=? AND content=?", (name, content)
            ).fetchone()
            if existing:
                return self.source(existing["id"])
            source_id = str(uuid.uuid4())
            now = utc_now()
            connection.execute(
                "INSERT INTO knowledge_sources (id,name,source_type,source_uri,content,status,created_at) VALUES (?,?,?,?,?,?,?)",
                (source_id, name, source_type, source_uri, content, "indexed", now),
            )
            chunks = chunk_text(content)
            for index, chunk in enumerate(chunks):
                connection.execute(
                    "INSERT INTO knowledge_chunks (id,source_id,chunk_index,text,embedding,created_at) VALUES (?,?,?,?,?,?)",
                    (str(uuid.uuid4()), source_id, index, chunk, json.dumps(embedding(chunk)), now),
                )
        return self.source(source_id)

    def source(self, source_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id,name,source_type,source_uri,status,created_at FROM knowledge_sources WHERE id=?", (source_id,)
            ).fetchone()
            if not row:
                raise KeyError("Knowledge source not found.")
            chunk_count = connection.execute("SELECT COUNT(*) FROM knowledge_chunks WHERE source_id=?", (source_id,)).fetchone()[0]
            result = dict(row)
            result["chunks"] = chunk_count
            return result

    def sources(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id,name,source_type,source_uri,status,created_at FROM knowledge_sources ORDER BY created_at DESC"
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["chunks"] = connection.execute(
                    "SELECT COUNT(*) FROM knowledge_chunks WHERE source_id=?", (item["id"],)
                ).fetchone()[0]
                result.append(item)
            return result

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        query_vector = embedding(query)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT c.id,c.source_id,c.chunk_index,c.text,c.embedding,s.name,s.source_type
                FROM knowledge_chunks c JOIN knowledge_sources s ON s.id=c.source_id
                """
            ).fetchall()
        ranked = []
        for row in rows:
            try:
                score = cosine(query_vector, json.loads(row["embedding"]))
            except (TypeError, ValueError):
                continue
            if score > 0.05:
                ranked.append((score, dict(row)))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "chunk_id": item[1]["id"],
                "source_id": item[1]["source_id"],
                "source_name": item[1]["name"],
                "source_type": item[1]["source_type"],
                "chunk_index": item[1]["chunk_index"],
                "text": item[1]["text"],
                "score": round(item[0], 4),
            }
            for item in ranked[:limit]
        ]

    def delete(self, source_id: str) -> None:
        with self.lock, self._connect() as connection:
            cursor = connection.execute("DELETE FROM knowledge_sources WHERE id=?", (source_id,))
            connection.execute("DELETE FROM knowledge_chunks WHERE source_id=?", (source_id,))
            if cursor.rowcount == 0:
                raise KeyError("Knowledge source not found.")
