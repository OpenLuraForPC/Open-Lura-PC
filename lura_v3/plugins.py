"""Система плагінів Лури (API v2).

Плагін — папка з manifest.json і main.py (функція register(api)). Він може додати:
  • панелі й вікна          api.add_panel(...)
  • сторінку налаштувань    api.add_settings(схема або віджет)
  • інструменти для ШІ      api.add_tool(...)        — модель сама їх викликає
  • команди чату            api.add_command("/ім'я")
  • дії в меню та гарячі клавіші  api.add_action / api.add_hotkey_action
  • ноди для шаблонів       api.add_node(...)
  • реакції на події        api.on("message" | "reply" | "startup" | "shutdown" | "emotion" | "theme"), api.every(сек, fn)
  • усе, що робить Лура     api.say / ask / speak / show_image / show_file / notify / emotion / screenshot / complete
  • мережу, конфіг, сховище api.http_json / api.config / api.data_dir()

Дозволи (manifest "permissions") показуються користувачеві перед першим запуском:
  ui · storage · network · tools · events · chat · screen · model · files
УВАГА: це не пісочниця. Плагін працює з правами Лури — ставте лише те, чому довіряєте.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QWidget

API_VERSION = 2
PERMISSIONS = ("ui", "storage", "network", "tools", "events", "chat", "screen", "model", "files")
PERM_TEXT = {
    "ui": {"uk": "додає панелі, налаштування, команди, клавіші й ноди", "ru": "добавляет панели, настройки, команды, клавиши и ноды", "en": "adds panels, settings, commands, hotkeys and nodes"},
    "storage": {"uk": "зберігає власні дані й налаштування", "ru": "хранит собственные данные и настройки", "en": "stores its own data and settings"},
    "network": {"uk": "ходить в інтернет", "ru": "выходит в интернет", "en": "uses the internet"},
    "tools": {"uk": "дає ШІ нові інструменти", "ru": "даёт ИИ новые инструменты", "en": "gives the AI new tools"},
    "events": {"uk": "бачить повідомлення й відповіді чату", "ru": "видит сообщения и ответы чата", "en": "sees chat messages and replies"},
    "chat": {"uk": "пише в чат, озвучує, показує файли", "ru": "пишет в чат, озвучивает, показывает файлы", "en": "writes to the chat, speaks, shows files"},
    "screen": {"uk": "робить знімок екрана", "ru": "делает снимок экрана", "en": "takes screenshots"},
    "model": {"uk": "викликає вашу ШІ-модель", "ru": "вызывает вашу ИИ-модель", "en": "calls your AI model"},
    "files": {"uk": "працює з файлами на комп'ютері", "ru": "работает с файлами на компьютере", "en": "works with files on your computer"},
}
EVENTS = ("message", "reply", "startup", "shutdown", "emotion", "theme")
USER_DATA = Path.home() / ".lura" / "v3"
TRUST_FILE = USER_DATA / "trusted_plugins.json"
UA = "Mozilla/5.0 (Lura plugin)"


def localized(value: Any, language: str) -> str:
    """Рядок або {uk,ru,en}-словник → рядок потрібною мовою."""
    if isinstance(value, dict):
        return str(value.get(language) or value.get("en") or value.get("uk") or next(iter(value.values()), ""))
    return str(value or "")


def fingerprint(folder: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(folder.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc" and f.name != "config.json":
            h.update(str(f.relative_to(folder)).encode("utf-8"))
            h.update(f.read_bytes())
    return h.hexdigest()


# ───────────────────────── дані плагіна
class PluginConfig:
    """Прості налаштування плагіна: api.config.get("ключ", типове) / api.config.set("ключ", значення)."""

    def __init__(self, path: Path):
        self.path = path
        self._d: dict = {}
        self._lock = threading.Lock()
        self._cbs: list = []
        try:
            self._d = json.loads(path.read_text("utf-8"))
        except Exception:
            self._d = {}

    def get(self, key, default=None):
        return self._d.get(key, default)

    def on_change(self, callback):
        """callback(key, value) — коли налаштування змінили у формі плагіна."""
        self._cbs.append(callback)

    def set(self, key, value):
        with self._lock:
            self._d[key] = value
            self.save()
        for cb in list(self._cbs):
            try:
                cb(key, value)
            except Exception:
                pass

    def all(self) -> dict:
        return dict(self._d)

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._d, ensure_ascii=False, indent=1), "utf-8")
        except Exception:
            pass


@dataclass
class PluginInfo:
    id: str
    folder: Path
    name: Any
    description: Any
    version: str = "1.0"
    author: str = ""
    entry: Path | None = None
    permissions: list = field(default_factory=list)
    api_version: int = 2
    enabled: bool = True
    author_mode: str = "auto"       # як задумав автор: "auto" — інструменти працюють завжди; "manual" — лише коли викликали командою
    mode_override: str = ""         # вибір користувача в налаштуваннях (має пріоритет над автором)
    command: str = ""               # команда виклику в чаті, яку вказав автор (без «/»)
    command_help: Any = ""
    trusted: bool = False
    loaded: bool = False
    error: str = ""
    module: Any = None
    # реєстри
    panels: list = field(default_factory=list)          # (slot, title, factory)
    actions: list = field(default_factory=list)         # (title, callback)
    commands: dict = field(default_factory=dict)        # name -> (callback, help)
    hotkeys: dict = field(default_factory=dict)         # action_id -> (title, callback)
    tools: dict = field(default_factory=dict)           # name -> (spec, callback)
    nodes: dict = field(default_factory=dict)           # type -> def
    settings: Any = None                                # схема (list) або factory(parent)->QWidget
    listeners: dict = field(default_factory=dict)       # event -> [callbacks]
    timers: list = field(default_factory=list)
    api: Any = None
    logs: list = field(default_factory=list)

    @property
    def mode(self) -> str:
        return self.mode_override if self.mode_override in ("auto", "manual") else self.author_mode
    def title(self, language="uk") -> str:
        return localized(self.name, language) or self.id


# ───────────────────────── API для автора плагіна
class PluginAPI:
    """Єдиний об'єкт, який отримує register(api). Усе, що може плагін, — тут."""

    version = API_VERSION

    def __init__(self, host: "PluginHost", info: PluginInfo):
        self._host, self._info = host, info
        self.id = info.id
        self.config = PluginConfig(self._cfg_path())

    # ── службове
    def _cfg_path(self) -> Path:
        return self._host.data_root / self._info.id / "config.json"

    def _need(self, perm: str):
        if perm not in self._info.permissions:
            raise PermissionError(f"плагін «{self._info.id}» не оголосив дозвіл «{perm}» у manifest.json")

    @property
    def language(self) -> str:
        return self._host.language

    def t(self, value) -> str:
        """Локалізація: api.t({"uk": "Привіт", "en": "Hello"})."""
        return localized(value, self.language)

    def log(self, *parts):
        line = time.strftime("%H:%M:%S ") + " ".join(str(p) for p in parts)
        self._info.logs.append(line)
        del self._info.logs[:-200]

    def data_dir(self) -> Path:
        """Власна тека плагіна для даних (створюється сама). Потрібен дозвіл storage."""
        self._need("storage")
        d = self._host.data_root / self._info.id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def require(self, permission: str):
        self._need(permission)

    def ui(self, fn: Callable[[], None]):
        """Виконати fn у GUI-потоці. Усе, що чіпає віджети, з інструментів/таймерів/мережі викликайте через це."""
        self._host.bridge["ui"](fn)

    # ── інтерфейс
    def add_panel(self, slot: str, title, factory: Callable[[QWidget], QWidget]):
        """Панель плагіна. slot: "window" (також "main") — окреме вікно; "left"/"right" — панель збоку поверх чату
        (у режимі «Вікно»; в плаваючому режимі відкривається окремим вікном). factory(parent) → QWidget."""
        self._need("ui")
        self._info.panels.append((slot, title, factory))

    def add_settings(self, schema_or_factory):
        """Сторінка налаштувань плагіна. Схема: [{"key","type","label","default","choices","hint"}], type: bool|text|password|number|choice|path|button|info.
        Або factory(parent) → QWidget, якщо потрібен власний вигляд."""
        self._need("ui")
        self._info.settings = schema_or_factory

    def add_action(self, title, callback: Callable[[], None]):
        """Пункт у списку дій плагіна (картка плагіна → кнопка)."""
        self._need("ui")
        self._info.actions.append((title, callback))

    def add_command(self, name: str, callback: Callable[[str], Any], help: Any = ""):
        """Команда чату /ім'я аргументи. callback(args: str) → рядок (покажеться як відповідь) або None."""
        self._need("ui")
        name = re.sub(r"[^a-z0-9_\-]", "", name.lower().lstrip("/"))
        if not name:
            raise ValueError("порожнє ім'я команди")
        self._info.commands[name] = (callback, help)

    def add_hotkey_action(self, action_id: str, title, callback: Callable[[], None]):
        """Дія, яку користувач зможе призначити на гарячу клавішу (з'явиться у списку дій)."""
        self._need("ui")
        self._info.hotkeys[re.sub(r"[^a-z0-9_]", "", action_id.lower())] = (title, callback)

    def add_node(self, type_id: str, title, fields: list, run: Callable[[dict, dict], Any], category: str = "action"):
        """Нода для шаблонів. fields: [{"key","kind": text|multiline|number|bool|choice,"default","label","choices"}].
        run(ctx: dict змінних, data: dict полів) → None або dict змінних, що додадуться в ctx (напр. {"result": "…"})."""
        self._need("ui")
        self._info.nodes[re.sub(r"[^a-z0-9_]", "", type_id.lower())] = {"title": title, "fields": fields, "run": run, "category": category}

    # ── інструменти для ШІ
    def add_tool(self, name: str, description: str, parameters: dict | None, callback: Callable[..., Any]):
        """Інструмент, який може викликати модель.
        parameters: {"prompt": {"type": "string", "description": "…"}, …} (JSON-схема властивостей); обов'язкові — ключ "_required": [..].
        callback(**args) → рядок-результат. Виконується у ФОНОВОМУ потоці — для віджетів використовуйте api.ui()."""
        self._need("tools")
        props = dict(parameters or {})
        req = list(props.pop("_required", []))
        tname = re.sub(r"[^a-zA-Z0-9_]", "_", f"{self._info.id}_{name}")[:60]
        spec = {"type": "function", "function": {"name": tname, "description": description,
                                                 "parameters": {"type": "object", "properties": props, "required": req}}}
        self._info.tools[tname] = (spec, callback)
        return tname

    def update_tool_description(self, tool_name: str, description: str):
        """Змінити опис уже зареєстрованого інструмента (напр., коли користувач перемкнув режим у налаштуваннях)."""
        self._need("tools")
        if tool_name in self._info.tools:
            self._info.tools[tool_name][0]["function"]["description"] = description

    # ── події й таймери
    def on(self, event: str, callback: Callable[..., None]):
        """event: message(текст користувача) · reply(текст Лури) · startup · shutdown · emotion(ім'я) · theme(ім'я). Викликаються у GUI-потоці."""
        self._need("events")
        if event not in EVENTS:
            raise ValueError(f"невідома подія «{event}». Є: {', '.join(EVENTS)}")
        self._info.listeners.setdefault(event, []).append(callback)

    def every(self, seconds: float, callback: Callable[[], None]):
        """Викликати callback кожні N секунд (GUI-потік). Зупиняється, коли плагін вимкнено."""
        self._need("events")
        t = QTimer()
        t.setInterval(max(1000, int(seconds * 1000)))
        t.timeout.connect(lambda: self._host._safe(self._info, callback))
        t.start()
        self._info.timers.append(t)

    # ── дії в чаті
    def say(self, text: str, voice: bool = False):
        """Лура пише в чат (і, якщо voice=True та озвучення ввімкнене, говорить)."""
        self._need("chat")
        self._host.bridge["say"](str(text), bool(voice))

    def ask(self, text: str):
        """Надіслати моделі повідомлення від імені користувача (як ніби він сам його написав)."""
        self._need("chat")
        self._host.bridge["ask"](str(text))

    def speak(self, text: str):
        self._need("chat")
        self._host.bridge["speak"](str(text))

    def show_image(self, path, caption: str = ""):
        """Показати картинку в чаті."""
        self._need("chat")
        self._host.bridge["show_image"](str(path), str(caption))

    def show_file(self, path, caption: str = ""):
        self._need("chat")
        self._host.bridge["show_file"](str(path), str(caption))

    def notify(self, text: str, ms: int = 3500):
        self._need("chat")
        self._host.bridge["notify"](str(text), int(ms))

    def emotion(self, name: str, seconds: float = 3):
        self._need("chat")
        self._host.bridge["emotion"](str(name), float(seconds))

    def screenshot(self) -> str:
        """Знімок екрана → шлях до PNG/JPG."""
        self._need("screen")
        return self._host.bridge["screenshot"]()

    def complete(self, prompt: str, system: str = "") -> str:
        """Одноразовий запит до обраної в Лурі моделі (блокує — викликайте з інструмента/потоку, не з GUI)."""
        self._need("model")
        return self._host.bridge["complete"](str(prompt), str(system))

    # ── мережа
    def http_json(self, url: str, data: Any = None, headers: dict | None = None, method: str | None = None, timeout: float = 60):
        """HTTP-запит із JSON-відповіддю. data (dict) надсилається як JSON. Кидає RuntimeError із текстом сервера."""
        self._need("network")
        body = None if data is None else json.dumps(data).encode("utf-8")
        h = {"User-Agent": UA, "Accept": "application/json"}
        if body is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        raw = self._open(url, body, h, method, timeout)
        return json.loads(raw.decode("utf-8", "replace") or "null")

    def http_bytes(self, url: str, headers: dict | None = None, timeout: float = 120) -> bytes:
        self._need("network")
        return self._open(url, None, {"User-Agent": UA, **(headers or {})}, None, timeout)

    @staticmethod
    def _open(url, body, headers, method, timeout) -> bytes:
        req = urllib.request.Request(url, data=body, headers=headers, method=method or ("POST" if body is not None else "GET"))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{exc.code}: {exc.read().decode('utf-8', 'replace')[:400]}") from exc
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc


# ───────────────────────── хост
class PluginHost(QObject):
    def __init__(self, plugins_dir: Path, bridge: dict, approve: Callable[[PluginInfo], bool] | None = None, language: str = "uk",
                 enabled: dict | None = None, on_change: Callable[[], None] | None = None, data_root: Path | None = None,
                 modes: dict | None = None):
        super().__init__()
        self.modes = modes if modes is not None else {}          # id → "auto" | "manual": вибір користувача
        self.dir = Path(plugins_dir)
        self.bridge = bridge
        self.approve = approve or (lambda info: False)
        self.language = language
        self.enabled = enabled if enabled is not None else {}
        self.on_change = on_change or (lambda: None)
        self.data_root = Path(data_root) if data_root else USER_DATA / "plugin_data"
        self.plugins: dict[str, PluginInfo] = {}
        self._wrapped_tools: dict[str, Callable] = {}

    # ── довіра
    def _trusted(self) -> dict:
        try:
            return json.loads(TRUST_FILE.read_text("utf-8"))
        except Exception:
            return {}

    def _trust(self, info: PluginInfo):
        d = self._trusted()
        d[info.id] = fingerprint(info.folder)
        TRUST_FILE.parent.mkdir(parents=True, exist_ok=True)
        TRUST_FILE.write_text(json.dumps(d, indent=1), "utf-8")

    # ── пошук
    def discover(self) -> list[PluginInfo]:
        """Знаходить плагіни (папки з manifest.json і Python-точкою входу). Уже завантажені не чіпає."""
        found = {}
        if self.dir.is_dir():
            for folder in sorted(p for p in self.dir.iterdir() if p.is_dir() and p.name not in ("examples", "__pycache__")):
                mf = folder / "manifest.json"
                if not mf.is_file():
                    continue
                try:
                    m = json.loads(mf.read_text("utf-8"))
                except Exception:
                    continue
                entry = folder / str(m.get("entrypoint") or "main.py")
                if not entry.is_file() or entry.suffix != ".py":
                    continue                                     # без Python-коду — це «промпт-скіл», не плагін
                pid = re.sub(r"[^a-zA-Z0-9_\-]", "", str(m.get("id") or folder.name)) or folder.name
                old = self.plugins.get(pid)
                if old is not None and old.loaded:
                    found[pid] = old
                    continue
                perms = [p for p in (m.get("permissions") or []) if p in PERMISSIONS]
                info = PluginInfo(id=pid, folder=folder, name=m.get("name", pid), description=m.get("description", ""),
                                  version=str(m.get("version", "1.0")), author=str(m.get("author", "")), entry=entry,
                                  permissions=perms, api_version=int(m.get("api_version", 1)))
                info.author_mode = "manual" if str(m.get("mode", "auto")).lower() in ("manual", "command", "invoke") else "auto"
                info.command = re.sub(r"[^a-zA-Z0-9_\-]", "", str(m.get("command") or "").lstrip("/"))
                info.command_help = m.get("command_help", "")
                if info.author_mode == "manual" and not info.command: info.command = re.sub(r"[^a-zA-Z0-9_\-]", "", pid) or pid
                info.mode_override = str(self.modes.get(pid, "")) if self.modes.get(pid) in ("auto", "manual") else ""
                info.enabled = bool(self.enabled.get(pid, True))
                info.trusted = self._trusted().get(pid) == fingerprint(folder)
                if info.api_version > API_VERSION:
                    info.error = f"потрібен API v{info.api_version}, Лура підтримує v{API_VERSION}"
                found[pid] = info
        self.plugins = found
        return list(found.values())

    # ── завантаження
    def load(self, info: PluginInfo, ask: bool = True) -> bool:
        if info.loaded:
            return True
        if info.error and "API" in info.error:
            return False
        if not info.trusted:
            if not ask or not self.approve(info):
                info.error = "не підтверджено користувачем"
                return False
            self._trust(info)
            info.trusted = True
        info.error = ""
        name = f"lura_plugin_{info.id.replace('-', '_')}"
        try:
            spec = importlib.util.spec_from_file_location(name, info.entry, submodule_search_locations=[str(info.folder)])
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            if str(info.folder) not in sys.path:
                sys.path.insert(0, str(info.folder))             # щоб плагін міг імпортувати свої допоміжні файли
            spec.loader.exec_module(mod)
            reg = getattr(mod, "register", None)
            if not callable(reg):
                raise RuntimeError("у main.py немає функції register(api)")
            api = PluginAPI(self, info)
            info.api = api
            reg(api)
            info.module, info.loaded = mod, True
            self._publish(info)
            self.on_change()
            return True
        except Exception as exc:
            info.error = f"{type(exc).__name__}: {exc}"
            info.logs.append(traceback.format_exc()[-1500:])
            self._clear(info)
            return False

    def unload(self, info: PluginInfo):
        try:
            fn = getattr(info.module, "unregister", None)
            if callable(fn):
                fn()
        except Exception as exc:
            info.logs.append(f"unregister: {exc}")
        self._clear(info)
        info.loaded = False
        info.module = None
        sys.modules.pop(f"lura_plugin_{info.id.replace('-', '_')}", None)
        self.on_change()

    def _clear(self, info: PluginInfo):
        self._unpublish(info)
        for t in info.timers:
            try:
                t.stop()
            except Exception:
                pass
        info.timers.clear()
        info.panels.clear(); info.actions.clear(); info.commands.clear(); info.hotkeys.clear()
        info.tools.clear(); info.nodes.clear(); info.listeners.clear(); info.settings = None

    def set_enabled(self, info: PluginInfo, on: bool):
        info.enabled = on
        self.enabled[info.id] = on
        if on:
            self.load(info)
        elif info.loaded:
            self.unload(info)
        self.on_change()

    def load_all(self, ask: bool = False):
        """Завантажує увімкнені плагіни. Без ask — лише вже підтверджені (на старті Лура не засипає діалогами)."""
        for info in self.discover():
            if info.enabled and not info.loaded and (info.trusted or ask):
                self.load(info, ask=ask)

    def reload(self, info: PluginInfo | None = None):
        for i in ([info] if info else list(self.plugins.values())):
            if i.loaded:
                self.unload(i)
        self.discover()
        self.load_all(ask=False)

    # ── публікація в Луру (інструменти, ноди)
    def set_mode(self, info: PluginInfo, mode: str):
        """Користувач вирішує в налаштуваннях: інструменти плагіна працюють автоматично чи лише за командою."""
        mode = "manual" if mode == "manual" else "auto"
        info.mode_override = "" if mode == info.author_mode else mode
        if info.mode_override: self.modes[info.id] = mode
        else: self.modes.pop(info.id, None)
        if info.loaded:
            for tname in list(info.tools): self.bridge["unregister_tool"](tname)
            if info.mode == "auto":
                for tname, (spec, cb) in info.tools.items(): self.bridge["register_tool"](spec, self._tool_runner(info, cb))
        self.on_change()

    def effective_command(self, info: PluginInfo) -> str:
        return info.command or (re.sub(r"[^a-zA-Z0-9_\-]", "", info.id) if info.tools else "")

    def match_invoke(self, text: str):
        """«/команда запит» → (плагін, запит), якщо це команда виклику плагіна з інструментами. Прямі add_command обробляє find_command."""
        m = re.match(r"^/([a-zA-Z0-9_\-]+)(?:\s+(.*))?$", str(text or "").strip(), re.S)
        if not m: return None
        for info in self.plugins.values():
            if info.loaded and info.tools and self.effective_command(info).lower() == m.group(1).lower():
                return info, (m.group(2) or "").strip()
        return None

    def invocable(self):
        """Плагіни, які можна викликати командою (для підказок після «/»): [(команда, назва, опис, info)]."""
        out = []
        for info in self.plugins.values():
            if info.loaded and info.tools and (info.mode == "manual" or info.command):
                out.append((self.effective_command(info), info.title(self.language), info.command_help or info.description, info))
        return out

    def begin_turn(self, info: PluginInfo):
        """Викликний плагін: інструменти доступні моделі лише на цей хід."""
        self.end_turn(); self._turn = info
        if info.mode == "manual":
            for tname, (spec, cb) in info.tools.items(): self.bridge["register_tool"](spec, self._tool_runner(info, cb))

    def end_turn(self):
        info = getattr(self, "_turn", None); self._turn = None
        if info is not None and info.mode == "manual":
            for tname in list(info.tools): self.bridge["unregister_tool"](tname)

    def _publish(self, info: PluginInfo):
        for tname, (spec, cb) in info.tools.items():
            if info.mode == "auto": self.bridge["register_tool"](spec, self._tool_runner(info, cb))
        for tid, d in info.nodes.items():
            self.bridge["register_node"](f"{info.id}:{tid}", d, self._node_runner(info, d["run"]))

    def _unpublish(self, info: PluginInfo):
        for tname in list(info.tools):
            self.bridge["unregister_tool"](tname)
        for tid in list(info.nodes):
            self.bridge["unregister_node"](f"{info.id}:{tid}")

    def _tool_runner(self, info, cb):
        def run(args):
            try:
                return str(cb(**(args or {})))
            except Exception as exc:
                info.logs.append(f"tool: {exc}")
                return f"ERROR: {type(exc).__name__}: {exc}"
        return run

    def _node_runner(self, info, run):
        def go(ctx, data):
            try:
                res = run(ctx, data)
                return res if isinstance(res, dict) else {}
            except Exception as exc:
                info.logs.append(f"node: {exc}")
                return {}
        return go

    def _safe(self, info: PluginInfo, cb, *args):
        try:
            cb(*args)
        except Exception as exc:
            info.error = f"{type(exc).__name__}: {exc}"
            info.logs.append(traceback.format_exc()[-1200:])

    # ── події, команди, дії
    def emit(self, event: str, *args):
        for info in self.plugins.values():
            if info.loaded:
                for cb in info.listeners.get(event, []):
                    self._safe(info, cb, *args)

    def find_command(self, text: str):
        m = re.match(r"^/([a-zA-Z0-9_\-]+)(?:\s+(.*))?$", str(text or "").strip(), re.S)
        if not m:
            return None
        for info in self.plugins.values():
            if info.loaded and m.group(1).lower() in info.commands:
                return info, info.commands[m.group(1).lower()][0], (m.group(2) or "").strip()
        return None

    def all_commands(self):
        return [(name, info, help_) for info in self.plugins.values() if info.loaded for name, (_cb, help_) in info.commands.items()]

    def hotkey_actions(self):
        """[(action_id, title, callback, plugin)] з уніфікованими id вигляду plugin:<id>:<action>."""
        out = []
        for info in self.plugins.values():
            if info.loaded:
                for aid, (title, cb) in info.hotkeys.items():
                    out.append((f"plugin:{info.id}:{aid}", title, cb, info))
                for i, (title, cb) in enumerate(info.actions):
                    out.append((f"plugin:{info.id}:act{i}", title, cb, info))
        return out

    # ── встановлення / шаблон
    def install_zip(self, archive: Path) -> Path:
        with zipfile.ZipFile(archive) as z:
            names = [n for n in z.namelist() if n and not n.startswith("__MACOSX")]
            roots = {n.split("/")[0] for n in names}
            if len(roots) != 1 or f"{next(iter(roots))}/manifest.json" not in names:
                raise ValueError("архів має містити одну теку плагіна з manifest.json")
            root = next(iter(roots))
            target = self.dir / re.sub(r"[^a-zA-Z0-9_\-]", "", root)
            if target.exists():
                raise FileExistsError(f"плагін «{root}» уже встановлено")
            for n in names:                                       # захист від ../ у шляхах
                if ".." in Path(n).parts or Path(n).is_absolute():
                    raise ValueError("небезпечний шлях в архіві")
            z.extractall(self.dir)
        return target

    def create_template(self, name: str) -> Path:
        pid = re.sub(r"[^a-z0-9_\-]", "", name.lower().replace(" ", "-")).strip("-_")
        if not re.search(r"[a-z0-9]", pid):
            pid = "my-plugin"                                   # назва кирилицею → безпечний id
        base, n = pid, 2
        while (self.dir / pid).exists():
            pid, n = f"{base}-{n}", n + 1
        folder = self.dir / pid
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(json.dumps({
            "id": pid, "name": {"uk": name, "ru": name, "en": name},
            "description": {"uk": "Мій плагін", "ru": "Мой плагин", "en": "My plugin"},
            "version": "0.1", "author": "", "api_version": API_VERSION, "entrypoint": "main.py",
            "permissions": ["ui", "tools", "chat", "storage", "events"]}, ensure_ascii=False, indent=2), "utf-8")
        (folder / "main.py").write_text(TEMPLATE_MAIN, "utf-8")
        return folder


TEMPLATE_MAIN = '''"""Шаблон плагіна Лури. Докладно — SKILLS.md."""


def register(api):
    # 1) Інструмент для ШІ: модель сама викличе його, коли користувач попросить.
    def roll(sides=6):
        import random
        return f"Випало {random.randint(1, int(sides))}"
    api.add_tool("roll_dice", "Кинути кубик. Викликай, коли користувач просить кинути кубик.",
                 {"sides": {"type": "number", "description": "кількість граней, типово 6"}}, roll)

    # 2) Команда чату: /hello Ім'я
    api.add_command("hello", lambda args: f"Привіт, {args or 'друже'}!", {"uk": "привітатися", "en": "say hello"})

    # 3) Сторінка налаштувань (з'являється в «Налаштування → Плагіни»)
    api.add_settings([
        {"key": "name", "type": "text", "label": {"uk": "Моє ім'я", "en": "My name"}, "default": ""},
        {"key": "loud", "type": "bool", "label": {"uk": "Вигукувати", "en": "Shout"}, "default": False},
    ])

    # 4) Реакція на повідомлення
    api.on("message", lambda text: api.log("користувач написав:", text))
'''
