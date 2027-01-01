from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .agent import Agent
from .continuous_learning import ContinuousLearner
from .knowledge import KnowledgeStore
from .memory import LocalMemory
from .provider import Provider
from .provider_store import ProviderStore
from .skills import BUILTIN_SKILLS

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
MEMORY = LocalMemory()
MEMORY.load()
PROVIDERS = ProviderStore()
KNOWLEDGE = KnowledgeStore()
LEARNER = ContinuousLearner(MEMORY)
LEARNER.start()
REQUESTS: dict[str, deque[float]] = defaultdict(deque)

CONTENT_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: object) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    handler.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalAgent/2.0"

    def check_request(self) -> bool:
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin:
            try:
                origin_host = urlparse(origin).netloc
            except ValueError:
                origin_host = ""
            if origin_host != host:
                json_response(self, 403, {"error": "Cross-origin requests are not allowed."})
                return False
        now = time.monotonic()
        key = self.client_address[0]
        window = REQUESTS[key]
        while window and now - window[0] > 60:
            window.popleft()
        limit = 30 if urlparse(self.path).path == "/api/chat" else 120
        if len(window) >= limit:
            json_response(self, 429, {"error": "Too many requests. Please wait and retry."})
            return False
        window.append(now)
        return True

    def do_GET(self) -> None:
        if not self.check_request():
            return
        path = urlparse(self.path).path
        if path == "/api/health":
            json_response(self, 200, {"status": "ok", "skills": len(BUILTIN_SKILLS)})
            return
        if path == "/api/skills":
            json_response(self, 200, {"skills": [{"name": skill.name, "description": skill.description} for skill in BUILTIN_SKILLS]})
            return
        if path == "/api/memory":
            json_response(self, 200, {"entries": MEMORY.entries})
            return
        if path == "/api/knowledge":
            json_response(self, 200, {"sources": KNOWLEDGE.sources()})
            return
        if path == "/api/learning/events":
            query = urlparse(self.path).query
            limit = 100
            if "limit=" in query:
                try:
                    limit = min(500, max(1, int(query.split("limit=", 1)[1].split("&", 1)[0])))
                except ValueError:
                    limit = 100
            json_response(self, 200, {"events": MEMORY.events(limit)})
            return
        if path == "/api/providers":
            json_response(self, 200, {"providers": PROVIDERS.list_public()})
            return
        if path == "/api/analytics":
            interactions = [entry for entry in MEMORY.entries if entry.get("type") in {"interaction", "skill"}]
            lessons = [entry for entry in MEMORY.entries if entry.get("type") == "lesson"]
            knowledge_sources = KNOWLEDGE.sources()
            events = MEMORY.events(500)
            by_model: dict[str, int] = {}
            by_type: dict[str, int] = {}
            for entry in interactions:
                model = str(entry.get("model") or "unknown")
                by_model[model] = by_model.get(model, 0) + 1
                kind = str(entry.get("type") or "unknown")
                by_type[kind] = by_type.get(kind, 0) + 1
            timeline = { (datetime.now(timezone.utc).date() - timedelta(days=offset)).isoformat(): 0 for offset in range(13, -1, -1) }
            for entry in MEMORY.entries:
                try:
                    day = datetime.fromisoformat(entry.get("created_at", "")).date().isoformat()
                    if day in timeline:
                        timeline[day] += 1
                except ValueError:
                    continue
            json_response(self, 200, {
                "conversations": len([entry for entry in interactions if entry.get("type") == "interaction"]),
                "interactions": len(interactions),
                "memory_entries": len(MEMORY.entries),
                "lessons": len(lessons),
                "feedback": sum(int(entry.get("feedback_count", 0)) for entry in MEMORY.entries),
                "knowledge_sources": len(knowledge_sources),
                "knowledge_chunks": sum(int(source.get("chunks", 0)) for source in knowledge_sources),
                "learning_events": len(events),
                "retrieval_success": sum(int(entry.get("use_count", 0)) for entry in interactions),
                "model_usage": by_model,
                "activity": by_type,
                "timeline": timeline,
            })
            return
        self._serve_static(path)

    def do_POST(self) -> None:
        if not self.check_request():
            return
        path = urlparse(self.path).path
        try:
            if path == "/api/knowledge/upload":
                if not self.headers.get("Content-Type", "").startswith("multipart/form-data"):
                    raise ValueError("Multipart form data is required.")
                name, content, source_type = self._read_upload()
                source = KNOWLEDGE.add_source(name, content, source_type, name)
                MEMORY._event("knowledge_uploaded", None, "document indexed", f"{name}; chunks={source['chunks']}")
                json_response(self, 201, source)
                return
            payload = self._read_json()
            if path == "/api/chat":
                prompt = payload.get("prompt")
                if not isinstance(prompt, str) or not prompt.strip():
                    raise ValueError("A prompt is required.")
                provider_id = payload.get("provider_id")
                if provider_id:
                    record = PROVIDERS.get_secret(provider_id)
                    provider_factory = lambda: Provider.from_record(record)
                else:
                    api_key = self.headers.get("X-API-Key")
                    provider_factory = lambda: Provider(api_key=api_key)
                agent = Agent(MEMORY, provider_factory=provider_factory, skills=BUILTIN_SKILLS, knowledge=KNOWLEDGE)
                json_response(self, 200, agent.ask(prompt.strip()))
                return
            if path == "/api/knowledge":
                name = str(payload.get("name", "")).strip()
                content = str(payload.get("content", "")).strip()
                if not name or not content:
                    raise ValueError("Knowledge name and content are required.")
                source = KNOWLEDGE.add_source(name, content, str(payload.get("source_type", "text")), str(payload.get("source_uri", "")))
                MEMORY._event("knowledge_added", None, "knowledge source indexed", f"{name}; chunks={source['chunks']}")
                json_response(self, 201, source)
                return
            if path == "/api/providers":
                provider = PROVIDERS.add(
                    str(payload.get("name", "")),
                    str(payload.get("base_url", "")),
                    str(payload.get("api_key", "")),
                    str(payload.get("model", "")),
                )
                json_response(self, 201, provider)
                return
            if path.startswith("/api/providers/") and path.endswith("/test"):
                provider_id = path.split("/")[3]
                json_response(self, 200, PROVIDERS.test(provider_id))
                return
            if path == "/api/learn":
                lesson = payload.get("lesson")
                if not isinstance(lesson, str) or not lesson.strip():
                    raise ValueError("A lesson is required.")
                entry = MEMORY.remember(
                    type_="lesson",
                    lesson=lesson.strip(),
                    source=str(payload.get("source", "user")),
                    score=1,
                )
                json_response(self, 201, entry)
                return
            if path == "/api/feedback":
                entry_id = payload.get("id")
                rating = payload.get("rating")
                if not isinstance(entry_id, str) or not isinstance(rating, str):
                    raise ValueError("An interaction ID and rating are required.")
                json_response(self, 200, MEMORY.feedback(
                    entry_id,
                    rating,
                    str(payload.get("note", "")),
                    str(payload.get("correction", "")),
                ))
                return
            if path.startswith("/api/memory/") and path.endswith("/edit"):
                entry_id = path.split("/")[3]
                lesson = payload.get("lesson")
                if not isinstance(lesson, str) or not lesson.strip():
                    raise ValueError("Lesson text is required.")
                json_response(self, 200, MEMORY.update(entry_id, lesson.strip(), str(payload.get("reason", "user edit"))))
                return
            if path == "/api/memory/consolidate":
                json_response(self, 200, {"entries": MEMORY.consolidate()})
                return
            json_response(self, 404, {"error": "Not found."})
        except (ValueError, KeyError) as error:
            json_response(self, 400, {"error": str(error)})
        except Exception as error:
            status = getattr(error, "status", 500)
            json_response(self, status, {"error": str(error)})

    def do_DELETE(self) -> None:
        if not self.check_request():
            return
        path = urlparse(self.path).path
        if path == "/api/memory":
            MEMORY.clear()
            json_response(self, 200, {"cleared": True})
            return
        if path.startswith("/api/providers/"):
            PROVIDERS.delete(path.split("/")[3])
            json_response(self, 200, {"deleted": True})
            return
        if path.startswith("/api/memory/"):
            MEMORY.forget(path.split("/")[3])
            json_response(self, 200, {"deleted": True})
            return
        if path.startswith("/api/knowledge/"):
            KNOWLEDGE.delete(path.split("/")[3])
            json_response(self, 200, {"deleted": True})
            return
        json_response(self, 404, {"error": "Not found."})

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1_000_000:
            raise ValueError("Request is too large.")
        payload = json.loads(self.rfile.read(length).decode() or "{}")
        if not isinstance(payload, dict):
            raise ValueError("Invalid JSON body.")
        return payload

    def _read_upload(self) -> tuple[str, str, str]:
        content_type = self.headers.get("Content-Type", "")
        boundary = content_type.split("boundary=", 1)[1].strip().strip('"')
        length = int(self.headers.get("Content-Length", "0"))
        if length > 20_000_000:
            raise ValueError("Upload exceeds the 20 MB limit.")
        raw = self.rfile.read(length)
        marker = f"--{boundary}".encode()
        parts = raw.split(marker)
        filename = "uploaded-knowledge"
        content = b""
        for part in parts:
            if b'name="file"' not in part:
                continue
            header, _, body = part.partition(b"\r\n\r\n")
            disposition = header.decode("utf-8", "replace")
            match = __import__("re").search(r'filename="([^"]*)"', disposition)
            if match:
                filename = match.group(1)
            content = body.rstrip(b"\r\n")
            break
        if not content:
            raise ValueError("No file content was provided.")
        extension = Path(filename).suffix.lower()
        if extension not in {".txt", ".md", ".csv", ".json"}:
            raise ValueError("Only TXT, MD, CSV, and JSON uploads are supported.")
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("Uploaded file must be UTF-8 text.") from error
        return filename, text, extension.lstrip(".")

    def _serve_static(self, path: str) -> None:
        requested = "index.html" if path == "/" else path.lstrip("/")
        target = (PUBLIC / requested).resolve()
        try:
            target.relative_to(PUBLIC.resolve())
        except ValueError:
            json_response(self, 403, {"error": "Forbidden."})
            return
        if not target.is_file():
            json_response(self, 404, {"error": "Not found."})
            return
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix, "application/octet-stream"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        print(f"[http] {format % args}")


def main() -> None:
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "3000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Agent web app: http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
