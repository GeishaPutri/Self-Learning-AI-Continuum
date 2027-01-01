from __future__ import annotations

import json
import os
import secrets
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from .provider import validate_base_url


class ProviderStore:
    def __init__(self, directory: str | os.PathLike[str] | None = None) -> None:
        self.directory = Path(directory or os.getenv("AI_AGENT_DATA_DIR", "./data")).resolve()
        self.key_path = self.directory / ".provider.key"
        self.store_path = self.directory / "providers.enc"
        self.lock = threading.RLock()
        self.providers: dict[str, dict[str, Any]] = {}
        self._ensure_key()
        self._load()

    def _ensure_key(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.key_path.exists():
            self.key_path.write_bytes(Fernet.generate_key())
            try:
                os.chmod(self.key_path, 0o600)
            except OSError:
                pass
        self.cipher = Fernet(self.key_path.read_bytes())

    def _load(self) -> None:
        if not self.store_path.exists():
            self.providers = {}
            return
        payload = json.loads(self.cipher.decrypt(self.store_path.read_bytes()).decode())
        self.providers = payload if isinstance(payload, dict) else {}

    def _save(self) -> None:
        encrypted = self.cipher.encrypt(json.dumps(self.providers, ensure_ascii=False).encode())
        temporary = self.store_path.with_suffix(".tmp")
        temporary.write_bytes(encrypted)
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self.store_path)

    def list_public(self) -> list[dict[str, Any]]:
        with self.lock:
            return [
                {
                    "id": provider["id"],
                    "name": provider["name"],
                    "base_url": provider["base_url"],
                    "model": provider["model"],
                    "status": provider.get("status", "unknown"),
                    "configured": True,
                    "has_key": bool(provider.get("api_key")),
                }
                for provider in self.providers.values()
            ]

    def add(self, name: str, base_url: str, api_key: str, model: str) -> dict[str, Any]:
        if not name.strip() or not base_url.strip() or not api_key.strip() or not model.strip():
            raise ValueError("Name, base URL, API key, and model are required.")
        validated_url = validate_base_url(base_url)
        provider_id = secrets.token_hex(8)
        with self.lock:
            self.providers[provider_id] = {
                "id": provider_id,
                "name": name.strip(),
                "base_url": validated_url,
                "api_key": api_key.strip(),
                "model": model.strip(),
                "status": "unverified",
            }
            self._save()
        return self.public(provider_id)

    def public(self, provider_id: str) -> dict[str, Any]:
        with self.lock:
            provider = self.providers.get(provider_id)
            if not provider:
                raise KeyError("Provider not found.")
            return {
                "id": provider["id"],
                "name": provider["name"],
                "base_url": provider["base_url"],
                "model": provider["model"],
                "status": provider.get("status", "unknown"),
                "configured": True,
                "has_key": bool(provider.get("api_key")),
            }

    def get_secret(self, provider_id: str) -> dict[str, Any]:
        with self.lock:
            provider = self.providers.get(provider_id)
            if not provider:
                raise KeyError("Provider not found.")
            return dict(provider)

    def test(self, provider_id: str) -> dict[str, Any]:
        provider = self.get_secret(provider_id)
        validate_base_url(provider["base_url"])
        request = urllib.request.Request(
            f"{provider['base_url']}/models",
            headers={"Authorization": f"Bearer {provider['api_key']}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode())
            models = [
                model.get("id")
                for model in payload.get("data", [])
                if isinstance(model.get("id"), str)
            ]
            status = "online"
            error = None
        except urllib.error.HTTPError as exception:
            status = "offline"
            error = f"Provider returned HTTP {exception.code}"
            models = []
        except urllib.error.URLError as exception:
            status = "offline"
            error = str(exception.reason)
            models = []
        with self.lock:
            provider_record = self.providers[provider_id]
            provider_record["status"] = status
            provider_record["last_test_error"] = error
            self._save()
        return {"status": status, "models": models[:50], "error": error}

    def delete(self, provider_id: str) -> None:
        with self.lock:
            if provider_id not in self.providers:
                raise KeyError("Provider not found.")
            del self.providers[provider_id]
            self._save()
