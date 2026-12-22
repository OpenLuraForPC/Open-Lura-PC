#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lura_ai.py — спільне ядро файлових агентів Лури.

Користувачі:
    • code_agent.py    — генерація та редагування кодових проєктів
    • document_agent.py — генерація та редагування документів/презентацій/таблиць
    • ai_file_agent.py — універсальний фасад (клас UltimateAIAgent)

Принципи, заради яких файл існує:
  1. Нуль залежностей поза стандартною бібліотекою (urllib, json, re, pathlib).
     Жодного `requests` / `openai` / `pydantic` — модуль має працювати там, де
     встановлено тільки те, що потрібне самій Лурі.
  2. Працює з будь-яким OpenAI-сумісним ендпоїнтом (llama.cpp, LM Studio, Ollama,
     OpenRouter, Groq, Mistral, DeepSeek, OpenAI), а також з Google Gemini REST
     та Anthropic Messages.
  3. Модель — не довіряємо: JSON видобувається надійно (ламалки, проза навколо,
     обрізані відповіді), код очищається від обгорток ```.
  4. Усе, що пишеться на диск, проходить валідацію; код перевіряється на синтаксис
     і за потреби автоматично чиниться моделлю (цикл «згенерувати → перевірити → виправити»).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "LLMError", "LLMClient", "safe_filename", "unique_path", "read_text_file",
    "write_text_file", "backup_file", "validate_content", "syntax_check",
    "extract_json", "strip_code_fences", "slugify", "now_stamp", "truncate",
    "http_json", "http_text", "LANG_NAMES", "lang_rule",
]

USER_AGENT = "Mozilla/5.0 (Lura file agents)"
DEFAULT_TIMEOUT = 240

LANG_NAMES = {"uk": "українською", "ru": "російською", "en": "англійською"}


def lang_rule(language: str = "uk") -> str:
    """Правило мови для системного промту."""
    name = LANG_NAMES.get(str(language or "uk").lower(), "українською")
    return f"Мова відповіді: {name}. Увесь текст, код-коментарі та підписи — {name}."


class LLMError(RuntimeError):
    """Помилка спілкування з моделлю (мережа, HTTP, порожня відповідь, кривий JSON)."""


# ──────────────────────────────────────────────────────────────────────────────
# HTTP (urllib — без зовнішніх залежностей)
# ──────────────────────────────────────────────────────────────────────────────
def http_json(url: str, payload: Any = None, headers: Optional[dict] = None,
              timeout: int = 60, method: Optional[str] = None) -> Any:
    """POST/GET з JSON. Повертає розпарсений JSON або кидає LLMError."""
    data = None
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs,
                                 method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as ex:
        detail = ""
        try:
            detail = ex.read().decode("utf-8", "replace")[:600]
        except Exception:
            pass
        raise LLMError(f"HTTP {ex.code} від {url}: {detail}") from ex
    except urllib.error.URLError as ex:
        raise LLMError(f"Не вдалося з'єднатися з {url}: {getattr(ex, 'reason', ex)}") from ex
    except socket.timeout:
        raise LLMError(f"Час очікування від {url} минув") from None
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception as ex:
        raise LLMError(f"Сервер повернув не-JSON: {body[:300]!r}") from ex


def http_bytes(url: str, headers: Optional[dict] = None, timeout: int = 60,
               max_bytes: int = 20_000_000) -> bytes:
    """GET, що повертає бінарні дані (зображення, архіви)."""
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(max_bytes)
    except urllib.error.HTTPError as ex:
        raise LLMError(f"HTTP {ex.code} від {url}") from ex
    except urllib.error.URLError as ex:
        raise LLMError(f"Не вдалося завантажити {url}: {getattr(ex, 'reason', ex)}") from ex


def http_text(url: str, headers: Optional[dict] = None, timeout: int = 60,
              max_bytes: int = 4_000_000) -> str:
    """GET, що повертає текст (для веб-сторінок)."""
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(max_bytes)
    except urllib.error.HTTPError as ex:
        raise LLMError(f"HTTP {ex.code} від {url}") from ex
    except urllib.error.URLError as ex:
        raise LLMError(f"Не вдалося завантажити {url}: {getattr(ex, 'reason', ex)}") from ex
    return body.decode("utf-8", "replace")


# ──────────────────────────────────────────────────────────────────────────────
# Надійне витягування JSON / коду з відповіді моделі
# ──────────────────────────────────────────────────────────────────────────────
_FENCE_RE = re.compile(r"```([A-Za-z0-9_+\-.]*)\s*\n(.*?)(?:```|\Z)", re.S)


def _balanced_slice(text: str, start: int) -> Optional[str]:
    """Вирізає JSON-фрагмент, враховуючи вкладені дужки та рядки."""
    opener = text[start]
    closer = {"{": "}", "[": "]"}.get(opener)
    if not closer:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def extract_json(text: Any) -> Any:
    """
    Дістає JSON з відповіді моделі.

    Обробляє: чистий JSON, ```json ... ```, JSON із текстом навколо,
    «обрізані» відповіді (повертає найбільший коректний префікс — зазвичай не потрібно).
    """
    if text is None:
        raise LLMError("Модель не повернула текст")
    if isinstance(text, (dict, list)):
        return text
    raw = str(text).strip()
    if not raw:
        raise LLMError("Модель повернула порожню відповідь")
    try:
        return json.loads(raw)
    except Exception:
        pass
    # Прибираємо обгортки ```json ... ```
    for match in _FENCE_RE.finditer(raw):
        candidate = match.group(2).strip()
        if not candidate:
            continue
        try:
            return json.loads(candidate)
        except Exception:
            try:
                return json.loads(re.sub(r",\s*([}\]])", r"\1", candidate))
            except Exception:
                continue
    # Шукаємо найперший збалансований { або [ у тексті
    for idx, ch in enumerate(raw):
        if ch in "{[":
            chunk = _balanced_slice(raw, idx)
            if not chunk:
                continue
            try:
                return json.loads(chunk)
            except Exception:
                try:
                    return json.loads(re.sub(r",\s*([}\]])", r"\1", chunk))
                except Exception:
                    continue
    raise LLMError("У відповіді моделі не знайдено JSON")


def strip_code_fences(text: Any, language: str = "") -> str:
    """
    Чистить код від markdown-обгорток та вступних фраз.

    • якщо є блоки ``` — беремо найдовший (або той, що відповідає мові);
    • якщо блоків немає — прибираємо типові вступники («Ось код:», «Sure, here is…»).
    """
    raw = ("" if text is None else str(text)).replace("\r\n", "\n").strip()
    if not raw:
        return ""
    blocks = list(_FENCE_RE.finditer(raw))
    if blocks:
        if language:
            for match in blocks:
                if (match.group(1) or "").lower().startswith(language.lower()):
                    return match.group(2).strip("\n")
        best = max(blocks, key=lambda m: len(m.group(2)))
        return best.group(2).strip("\n")
    # Немає обгорток — прибираємо вступний текст до першого рядка коду.
    lines = raw.split("\n")
    if len(lines) > 1:
        prose_markers = ("ось", "отже", "готово", "ось код", "here is", "sure", "of course",
                         "certainly", "below is", "це готовий", "готовий код")
        first = lines[0].strip().lower()
        if first and not re.match(r"^(#!|from |import |def |class |<\?xml|<!doctype|package |use |//|/\*|#|\{|\[)", first) \
                and any(first.startswith(m) or m in first for m in prose_markers):
            lines = lines[1:]
        raw = "\n".join(lines).strip()
    return raw


def slugify(name: str, fallback: str = "file") -> str:
    """Створює безпечну назву каталогу/файлу без пробілів і шляху."""
    raw = str(name or "").strip().replace("\\", "/").split("/")[-1]
    raw = re.sub(r'[<>:"|?*\x00-\x1f]', "_", raw)
    raw = re.sub(r"[^\w\s.-]", "", raw, flags=re.U).strip(" .")
    raw = re.sub(r"[\s_]+", "_", raw).strip("_")
    return raw[:80] or fallback


def safe_filename(name: str, default: str = "file", default_ext: str = "") -> str:
    """
    Безпечна назва файлу: без шляху, без .., без службових символів.
    Розширення зберігається, якщо воно «нормальне».
    """
    raw = str(name or "").strip().replace("\\", "/").split("/")[-1]
    raw = raw.replace("\x00", "")
    raw = re.sub(r'[<>:"|?*]', "_", raw).strip(" .")
    if raw in ("", ".", ".."):
        raw = default
    stem, dot, ext = raw.rpartition(".")
    ext = (dot + ext).lower()
    if not dot or not re.fullmatch(r"\.[A-Za-z0-9]{1,12}", ext):
        stem, ext = raw, (default_ext or "")
    stem = re.sub(r"\s+", " ", stem).strip(" .") or default
    return f"{stem}{ext}"


def unique_path(folder: Path, name: str, default_ext: str = "") -> Path:
    """Шлях у папці; якщо файл існує — додає мітку часу (файл ніколи не перезаписується мовчки)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    clean = safe_filename(name, default="file", default_ext=default_ext)
    candidate = folder / clean
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    ext = candidate.suffix
    for i in range(1, 100):
        alt = folder / f"{stem}_{i}{ext}"
        if not alt.exists():
            return alt
    return folder / f"{stem}_{now_stamp()}{ext}"


def now_stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def truncate(text: str, limit: int = 4000) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + f"\n…[обрізано, всього {len(text)} символів]"


# ──────────────────────────────────────────────────────────────────────────────
# Робота з файлами
# ──────────────────────────────────────────────────────────────────────────────
def read_text_file(path: Path) -> str:
    """Читає текстовий файл, вгадуючи кодування (utf-8 → utf-16 → cp1251)."""
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for enc in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def write_text_file(path: Path, content: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(content), encoding="utf-8")
    return path


def backup_file(path: Path, backup_dir: Optional[Path] = None) -> Optional[Path]:
    """Копіює файл у каталог бекапів (перед редагуванням)."""
    path = Path(path)
    if not path.is_file():
        return None
    target_dir = Path(backup_dir) if backup_dir else path.parent / ".lura_backup"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{path.stem}_{now_stamp()}{path.suffix}"
    try:
        shutil.copy2(str(path), str(target))
    except Exception:
        return None
    return target


def file_info(path: Path) -> Dict[str, Any]:
    path = Path(path)
    try:
        size = path.stat().st_size
    except Exception:
        size = 0
    return {"path": str(path), "name": path.name, "bytes": size}


# ──────────────────────────────────────────────────────────────────────────────
# Валідація згенерованого коду
# ──────────────────────────────────────────────────────────────────────────────
def validate_content(ext: str, content: str) -> Tuple[bool, str]:
    """
    Перевіряє вміст файлу без запису на диск.
    Повертає (ok, повідомлення). Для мов без синтаксичного аналізатора — завжди ok.
    """
    ext = (ext or "").lower().lstrip(".")
    if not content or not content.strip():
        return False, "файл порожній"
    try:
        if ext == "py":
            import ast
            ast.parse(content, filename="<generated>")
            return True, "синтаксис Python валідний"
        if ext == "json":
            json.loads(content)
            return True, "JSON валідний"
        if ext in ("js", "mjs", "cjs"):
            node = shutil.which("node")
            if node:
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
                    fh.write(content)
                    tmp = fh.name
                try:
                    proc = subprocess.run([node, "--check", tmp], capture_output=True, text=True, timeout=25)
                finally:
                    os.unlink(tmp)
                if proc.returncode != 0:
                    return False, (proc.stderr or proc.stdout).strip()[:600]
                return True, "синтаксис JavaScript валідний"
            return True, "JavaScript (перевірку синтаксису пропущено — немає Node.js)"
        if ext in ("ts", "tsx"):
            return True, "TypeScript (швидка перевірка синтаксису недоступна)"
        if ext == "yaml" or ext == "yml":
            try:
                import yaml  # type: ignore
                yaml.safe_load(content)
                return True, "YAML валідний"
            except ImportError:
                return True, "YAML (PyYAML не встановлено — перевірку пропущено)"
            except Exception as ex:
                return False, f"помилка YAML: {ex}"
        if ext == "html" or ext == "htm":
            opens = len(re.findall(r"<([a-zA-Z][\w-]*)(?:\s[^>]*)?>", content))
            closes = len(re.findall(r"</([a-zA-Z][\w-]*)>", content))
            if closes > opens + 2:
                return False, "HTML: більше закриваючих, ніж відкриваючих тегів"
            return True, "HTML (базова перевірка)"
        if ext == "css":
            if content.count("{") != content.count("}"):
                return False, "CSS: кількість { та } не збігається"
            return True, "CSS валідний"
    except SyntaxError as ex:
        return False, f"помилка синтаксису: {ex}"
    except Exception as ex:
        return False, f"помилка перевірки: {ex}"
    return True, "перевірку не застосовано"


def syntax_check(path: Path) -> Tuple[bool, str]:
    """Те саме, але для готового файлу на диску."""
    path = Path(path)
    if path.suffix.lower() in (".docx", ".pptx", ".xlsx", ".zip", ".pdf"):
        return True, "бінарний формат — перевірку синтаксису не застосовано"
    try:
        return validate_content(path.suffix, read_text_file(path))
    except Exception as ex:
        return False, str(ex)


# ──────────────────────────────────────────────────────────────────────────────
# Клієнт моделі
# ──────────────────────────────────────────────────────────────────────────────
class LLMClient:
    """
    Єдиний спосіб говорити з моделлю.

    kind:
        "openai"     — OpenAI-сумісний /chat/completions (llama.cpp, LM Studio, Ollama,
                       OpenRouter, Groq, Mistral, DeepSeek, OpenAI, власний проксі)
        "google"     — Gemini REST :generateContent
        "anthropic"  — Anthropic /v1/messages
    """

    def __init__(self, url: str, key: Optional[str] = None, model: Optional[str] = None,
                 kind: str = "openai", language: str = "uk", timeout: int = DEFAULT_TIMEOUT,
                 temperature: float = 0.3, extra_headers: Optional[dict] = None,
                 max_tokens: Optional[int] = None, logger=None):
        self.url = str(url or "").strip()
        self.key = str(key or "").strip()
        self.model = str(model or "").strip()
        self.kind = (kind or "openai").lower()
        self.language = language or "uk"
        self.timeout = int(timeout or DEFAULT_TIMEOUT)
        self.temperature = float(temperature)
        self.extra_headers = dict(extra_headers or {})
        self.cancel_ev = threading.Event()      # кнопка «Зупинити» у Лурі ставить цей прапор
        self.max_tokens = max_tokens
        self.logger = logger
        self._supports_json = True          # локальні сервери інколи не вміють response_format
        self.last_error = ""

    # ── внутрішнє ────────────────────────────────────────────────────────────
    def _log(self, message: str) -> None:
        if self.logger:
            try:
                self.logger(message)
            except Exception:
                pass

    def _openai_base(self) -> str:
        """Нормалізує базу до вигляду …/v1 (або …/v1beta), прибирає хвост /chat/completions."""
        base = self.url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base[: -len("/chat/completions")]
        if not base:
            raise LLMError("Не задано адресу моделі (url)")
        if not re.search(r"/v\d+[a-z]*(?=/|$)", base):
            base = base + "/v1"
        return base

    def _chat_url(self) -> str:
        base = self._openai_base()
        return base if base.endswith("/chat/completions") else base + "/chat/completions"

    # ── основні методи ──────────────────────────────────────────────────────
    def chat(self, messages: Sequence[dict], system: Optional[str] = None,
             temperature: Optional[float] = None, json_mode: bool = False,
             max_tokens: Optional[int] = None) -> str:
        """Один запит до моделі → текст відповіді."""
        if self.cancel_ev.is_set(): raise LLMError("Зупинено користувачем")
        if max_tokens is None and self.max_tokens is None and re.match(r"https?://(127\.|localhost|192\.168\.|10\.)", self.url or ""):
            max_tokens = 3500          # локальна модель, що зациклилась, не генерує вічно: стеля на один запит
        msgs = [dict(m) for m in messages]
        if system:
            msgs = [{"role": "system", "content": system}] + [m for m in msgs if m.get("role") != "system"]
        temp = self.temperature if temperature is None else float(temperature)
        try:
            if self.kind == "google":
                return self._google(msgs, temp, json_mode, max_tokens)
            if self.kind == "anthropic":
                return self._anthropic(msgs, temp, json_mode, max_tokens)
            return self._openai(msgs, temp, json_mode, max_tokens)
        except LLMError as ex:
            self.last_error = str(ex)
            raise

    def chat_json(self, messages: Sequence[dict], system: Optional[str] = None,
                  hint: str = "", temperature: float = 0.2, retries: int = 2,
                  expect: Optional[type] = dict) -> Any:
        """
        Запит, що повертає JSON.

        Надійність: json_mode → розбір → якщо модель дала не-JSON, просимо
        виправити (одна й та сама відповідь повертається в чат разом із помилкою).
        """
        msgs = [dict(m) for m in messages]
        hint_text = f"\nОчікувана структура JSON: {hint}" if hint else ""
        last_raw, last_err = "", "невідома помилка"
        for attempt in range(int(retries) + 1):
            raw = self.chat(msgs, system=system, temperature=temperature, json_mode=True)
            last_raw = raw or ""
            try:
                data = extract_json(raw)
            except Exception as ex:
                last_err = str(ex)
                data = None
            if data is not None and (expect is None or isinstance(data, expect)):
                return data
            if data is not None:
                last_err = f"очікувався {getattr(expect, '__name__', expect)}, отримано {type(data).__name__}"
            self._log(f"[lura_ai] JSON не розпізнано ({last_err}), спроба {attempt + 1}/{retries + 1}")
            msgs = msgs + [
                {"role": "assistant", "content": truncate(last_raw, 3000)},
                {"role": "user", "content": (
                    "Твоя попередня відповідь — не валідний JSON (" + last_err + "). "
                    "Поверни ТІЛЬКИ валідний JSON без пояснень, без обгорток ```." + hint_text)},
            ]
        raise LLMError(f"Модель не повернула коректний JSON: {last_err}")

    def chat_code(self, messages: Sequence[dict], system: Optional[str] = None,
                  language: str = "", temperature: float = 0.1,
                  max_tokens: Optional[int] = None) -> str:
        """Запит, що повертає чистий код (без markdown-обгорток)."""
        raw = self.chat(messages, system=system, temperature=temperature, json_mode=False,
                        max_tokens=max_tokens)
        return strip_code_fences(raw, language)

    # ── провайдери ──────────────────────────────────────────────────────────
    def _openai(self, messages: List[dict], temperature: float, json_mode: bool,
                max_tokens: Optional[int]) -> str:
        body: Dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature}
        limit = max_tokens or self.max_tokens
        if limit:
            body["max_tokens"] = int(limit)
        use_json = bool(json_mode and self._supports_json)
        if use_json:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        headers.update(self.extra_headers)
        try:
            data = http_json(self._chat_url(), body, headers, self.timeout)
        except LLMError as ex:
            if use_json and re.search(r"400|response_format|json_object", str(ex), re.I):
                self._supports_json = False
                self._log("[lura_ai] Сервер не підтримує response_format — повтор без нього")
                return self._openai(messages, temperature, json_mode, max_tokens)
            raise
        choices = data.get("choices") or []
        if not choices:
            raise LLMError(f"Модель не повернула жодної відповіді: {str(data)[:200]}")
        msg = choices[0].get("message") or {}
        text = msg.get("content")
        if not isinstance(text, str) or not text.strip():
            for key in ("reasoning_content", "reasoning", "text"):
                alt = msg.get(key)
                if isinstance(alt, str) and alt.strip():
                    text = alt
                    break
        return (text or "").strip()

    def _google(self, messages: List[dict], temperature: float, json_mode: bool,
                max_tokens: Optional[int]) -> str:
        base = self.url.rstrip("/")
        if not re.search(r"/v\d+(beta)?$", base):
            base = base + "/v1beta"
        model = self.model or "gemini-2.0-flash"
        url = f"{base}/models/{model}:generateContent"
        if self.key:
            url += "?" + urllib.parse.urlencode({"key": self.key})
        contents, system = [], None
        for m in messages:
            role = m.get("role")
            text = str(m.get("content") or "")
            if role == "system":
                system = text if system is None else system + "\n" + text
                continue
            contents.append({"role": "model" if role == "assistant" else "user",
                            "parts": [{"text": text}]})
        gen: Dict[str, Any] = {"temperature": temperature}
        if json_mode:
            gen["responseMimeType"] = "application/json"
        if max_tokens or self.max_tokens:
            gen["maxOutputTokens"] = int(max_tokens or self.max_tokens)
        body: Dict[str, Any] = {"contents": contents, "generationConfig": gen}
        if system:
            body["system_instruction"] = {"parts": [{"text": system}]}
        data = http_json(url, body, self.extra_headers, self.timeout)
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError(f"Gemini не повернула відповіді: {str(data)[:200]}")
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(str(p.get("text") or "") for p in parts)
        if not text.strip():
            feedback = candidates[0].get("promptFeedback") or {}
            raise LLMError(f"Gemini повернула порожню відповідь: {feedback or str(data)[:200]}")
        return text.strip()

    def _anthropic(self, messages: List[dict], temperature: float, json_mode: bool,
                   max_tokens: Optional[int]) -> str:
        base = self.url.rstrip("/")
        url = base if base.endswith("/messages") else base + "/v1/messages"
        system = "\n".join(str(m.get("content") or "") for m in messages if m.get("role") == "system")
        convo = [{"role": "assistant" if m.get("role") == "assistant" else "user",
                  "content": str(m.get("content") or "")}
                 for m in messages if m.get("role") != "system"]
        body: Dict[str, Any] = {"model": self.model, "max_tokens": int(max_tokens or self.max_tokens or 4096),
                                "messages": convo, "temperature": temperature}
        if system:
            body["system"] = system
        headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
        headers.update(self.extra_headers)
        data = http_json(url, body, headers, self.timeout)
        blocks = data.get("content") or []
        text = "".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")
        if not text.strip():
            raise LLMError(f"Anthropic повернула порожню відповідь: {str(data)[:200]}")
        return text.strip()


def client_from_config(url: str, key: str, model: str, language: str = "uk", **kwargs) -> LLMClient:
    """Проміжний конструктор — зручно для сумісності зі старим кодом."""
    return LLMClient(url=url, key=key, model=model, language=language, **kwargs)
