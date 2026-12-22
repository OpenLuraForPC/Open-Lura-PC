"""Google Gemini REST integration and key handling for Lura 3.0.

Keys are never written to Lura's JSON configuration. `keyring` is optional;
without it users can provide GEMINI_API_KEY/GOOGLE_API_KEY in the environment.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

SERVICE = "lura-3-google-gemini"
DEFAULT_MODEL = "gemini-3.8-flash"
BASE = "https://generativelanguage.googleapis.com/v1beta"

class GeminiError(RuntimeError):
    pass

def save_key(key: str) -> None:
    key = key.strip()
    if not key:
        raise GeminiError("API key is empty")
    try:
        import keyring  # type: ignore
        backend = keyring.get_keyring()
        backend_name = type(backend).__name__.casefold()
        if any(marker in backend_name for marker in ("file", "plaintext", "fail")) or getattr(backend, "priority", 1) <= 0:
            raise GeminiError("No system credential vault is available. Set GEMINI_API_KEY instead.")
        keyring.set_password(SERVICE, "default", key)
    except ImportError as exc:
        raise GeminiError("Install the optional `keyring` dependency, or set GEMINI_API_KEY.") from exc
    except Exception as exc:
        raise GeminiError(f"System credential vault unavailable: {exc}") from exc

def get_key() -> str:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(name, "").strip():
            return os.environ[name].strip()
    try:
        import keyring  # type: ignore
        backend = keyring.get_keyring()
        backend_name = type(backend).__name__.casefold()
        if any(marker in backend_name for marker in ("file", "plaintext", "fail")) or getattr(backend, "priority", 1) <= 0:
            return ""
        return keyring.get_password(SERVICE, "default") or ""
    except Exception:
        return ""

def _post(url: str, key: str, payload: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:1200]
        raise GeminiError(f"Gemini HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise GeminiError(str(exc)) from exc

def check_connection(key: str | None = None) -> list[str]:
    key = (key or get_key()).strip()
    if not key:
        raise GeminiError("No API key configured")
    request = urllib.request.Request(f"{BASE}/models", headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))
        return [str(item.get("name", "")).removeprefix("models/") for item in data.get("models", [])]
    except urllib.error.HTTPError as exc:
        raise GeminiError(f"Gemini HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:1200]}") from exc
    except Exception as exc:
        raise GeminiError(str(exc)) from exc

def generate_json(prompt: str, screenshot_jpeg: bytes, model: str = DEFAULT_MODEL,
                  correction: str = "", key: str | None = None) -> str:
    key = (key or get_key()).strip()
    if not key:
        raise GeminiError("No API key configured")
    import base64
    combined = prompt + (f"\n\nUser correction: {correction}" if correction else "")
    payload = {
        "contents": [{"role": "user", "parts": [
            {"text": combined},
            {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(screenshot_jpeg).decode("ascii")}},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    result = _post(f"{BASE}/models/{model}:generateContent", key, payload, timeout=90)
    try:
        return str(result["candidates"][0]["content"]["parts"][0]["text"])
    except (KeyError, IndexError, TypeError) as exc:
        raise GeminiError(f"Gemini returned no text: {json.dumps(result)[:1200]}") from exc
