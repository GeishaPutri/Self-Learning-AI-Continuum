from __future__ import annotations

import json
import os
import ipaddress
import socket
import urllib.request
import urllib.error
from urllib.parse import urlparse
from typing import Any


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def validate_base_url(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Base URL must be a public HTTP(S) URL without embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Base URL cannot contain a query or fragment.")
    allow_private = os.getenv("AI_AGENT_ALLOW_PRIVATE_PROVIDERS", "").lower() in {"1", "true", "yes"}
    if allow_private:
        return base_url.rstrip("/")
    try:
        addresses = {socket.gethostbyname(parsed.hostname)}
    except socket.gaierror as error:
        raise ValueError("Provider hostname could not be resolved.") from error
    if any(ipaddress.ip_address(address).is_private or ipaddress.ip_address(address).is_loopback or ipaddress.ip_address(address).is_link_local for address in addresses):
        raise ValueError("Private or loopback provider URLs are disabled. Set AI_AGENT_ALLOW_PRIVATE_PROVIDERS=true only for trusted local providers.")
    return base_url.rstrip("/")


class Provider:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("AI_AGENT_API_KEY")
        self.base_url = validate_base_url(base_url or os.getenv("AI_AGENT_BASE_URL", "https://api.openai.com/v1"))
        self.model = model or os.getenv("AI_AGENT_MODEL", "gpt-4o-mini")
        if not self.api_key:
            raise ValueError("AI_AGENT_API_KEY is not set.")

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "Provider":
        return cls(
            api_key=record["api_key"],
            base_url=record["base_url"],
            model=record["model"],
        )

    def chat(self, messages: list[dict[str, str]]) -> str:
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps({"model": self.model, "messages": messages, "temperature": 0.25}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload: dict[str, Any] = json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            try:
                payload = json.loads(error.read().decode())
            except Exception:
                payload = {}
            raise ApiError(payload.get("error", {}).get("message", f"API request failed ({error.code})"), error.code) from error
        except urllib.error.URLError as error:
            raise ApiError(f"API connection failed: {error.reason}") from error

        content = payload.get("choices", [{}])[0].get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise ApiError("The API did not return a message.")
        return content.strip()
