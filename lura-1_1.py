
# -*- coding: utf-8 -*-
"""
Lura — мила ШІ-агентка для ПК (Windows / Linux / macOS).

Встановлення:  pip install -r requirements.txt
               (PyQt6-WebEngine потрібен для анімацій OpenLura)
Запуск:        python lura.py

Налаштування — шестерня в шапці (відкриваються всередині вікна, з плавним переходом).
Локально: llama.cpp (запускається сам, без вікна консолі, статус — внизу чату) або LM Studio.
Дані: ~/.lura  (config.json, memory.json, reminders.json, history.json, workspace/, games/, fonts/, emoji/, ping.wav)
      Папку можна змінити в налаштуваннях («Папка Лури») — застосується після перезапуску.
"""
import sys, os, re, json, time, math, random, base64, subprocess, shutil, threading, difflib, wave, struct, shlex, zipfile, traceback
import hashlib, html as htmlmod, datetime as dt, webbrowser, fnmatch, platform
from functools import partial, lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from pathlib import Path
# ... інші імпорти (os, json, PyQt тощо) ...

# --- ОСЬ ТУТ, НА ПОЧАТКУ ФАЙЛУ (після імпортів) ---

def get_app_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

APP_DIR = get_app_dir()
SKILLS_DIR = APP_DIR / "lura_skills"

def _get_search_folders():
    folders = []
    if getattr(sys, 'frozen', False):
        folders.append(Path(sys.executable).resolve().parent)
    here = Path(__file__).resolve().parent
    folders.extend([
        here,
        here / "lura_agents",
        Path.home() / ".lura" / "agents"
    ])
    if getattr(sys, 'frozen', False):
        folders.append(here / "lura_agents")
    return folders

def _load_agent(mod_name, cls_name):
    import importlib
    for folder in _get_search_folders():
        try:
            if not (folder / f"{mod_name}.py").is_file(): continue
        except Exception: continue
        if str(folder) not in sys.path: sys.path.insert(0, str(folder))
        try:
            mod = importlib.import_module(mod_name)
            return getattr(mod, cls_name)
        except Exception: pass
    return None

def _load_module(mod_name):
    import importlib
    for folder in _get_search_folders():
        try:
            if not (folder / f"{mod_name}.py").is_file(): continue
        except Exception: continue
        if str(folder) not in sys.path: sys.path.insert(0, str(folder))
        try: return importlib.import_module(mod_name)
        except Exception: pass
    return None

# Шляхи до файлів конфігурації теж задаємо тут:
PROMPTS_PATH = APP_DIR / "prompts.json"

# --- ДАЛІ ВЖЕ ЙДЕТЬСЯ ОСНОВНИЙ КОД ПРОГРАМИ ТА КЛАСИ ---
LN = _load_module("lura_nodes")
from urllib.parse import urlparse, parse_qs, quote
import requests
from PyQt6.QtCore import (Qt, QTimer, QPointF, QRectF, QRect, QPoint, QSize, QUrl, QThread, pyqtSignal, QObject,
                          QPropertyAnimation, QEasingCurve, QBuffer, QIODevice, pyqtProperty, QEvent)
from PyQt6.QtCore import QKeyCombination
from PyQt6.QtGui import (QWheelEvent, QSyntaxHighlighter, QTextCharFormat, QResizeEvent, QDesktopServices, QKeySequence, QShortcut, QPainter, QColor, QPen, QBrush, QRadialGradient, QLinearGradient, QPainterPath,
                         QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QPixmap, QImage, QFontDatabase, QTextDocument, QTextCursor)
from PyQt6.QtWidgets import (QGridLayout, QInputDialog, QKeySequenceEdit, QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
                             QPlainTextEdit, QScrollArea, QSizePolicy, QGraphicsOpacityEffect, QLineEdit,
                             QSystemTrayIcon, QMenu, QFileDialog, QMessageBox, QComboBox, QSlider, QSpinBox, QAbstractSpinBox,
                             QDialog, QCompleter, QListWidget, QListWidgetItem, QStackedWidget, QTabWidget,
                             QStyledItemDelegate, QStyle)
try: from PyQt6.QtMultimedia import QSoundEffect
except Exception: QSoundEffect = None
try: from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
except Exception: QMediaPlayer = None; QAudioOutput = None
try: from PyQt6.QtWebEngineWidgets import QWebEngineView
except Exception: QWebEngineView = None

IS_WIN, IS_MAC = sys.platform.startswith("win"), sys.platform == "darwin"


def lura_home_pointer(default_home):
    """Покажчик на головну папку Лури: у ~/.lura/config.json поле lura_home, запас — файл lura_home.txt.
    Лежить у стандартній папці, тож програма знає, де шукати дані, навіть якщо вміст перенесли."""
    ptr = ""
    try:
        _c = json.loads((default_home / "config.json").read_text("utf-8")) or {}
        ptr = str(_c.get("lura_home") or "").strip()
    except Exception: ptr = ""
    if not ptr:
        try: ptr = (default_home / "lura_home.txt").read_text("utf-8").strip()
        except Exception: ptr = ""
    return ptr


def resolve_lura_home(default_home=None):
    """Головна папка Лури: чати, робочі файли, пам'ять, налаштування.
    За замовчуванням ~/.lura, але користувач може вказати іншу — у налаштуваннях."""
    default_home = Path(default_home) if default_home else Path.home() / ".lura"
    try: default_home.mkdir(parents=True, exist_ok=True)
    except Exception: pass
    ptr = lura_home_pointer(default_home)
    if not ptr: return default_home
    try:
        p = Path(ptr).expanduser()
        try: same = p.resolve() == default_home.resolve()
        except Exception: same = str(p) == str(default_home)
        if same: return default_home
        p.mkdir(parents=True, exist_ok=True)
        # переносимо дані в нову папку, щоб чати й налаштування не загубилися
        for _n in ("config.json", "memory.json", "history.json", "chats.json", "reminders.json", "templates.json", "api_errors.json"):
            _src = default_home / _n
            if _src.exists() and not (p / _n).exists():
                try: shutil.copy2(_src, p / _n)
                except Exception: pass
        return p
    except Exception:
        return default_home


HOME = resolve_lura_home(); HOME.mkdir(exist_ok=True)
ATT_DIR = HOME / "attachments"
DENY_FILES = False        # «залишитись у спілкуванні»: на цей хід файли не створюємо
WORKSPACE = HOME / "workspace"; WORKSPACE.mkdir(exist_ok=True)
TEMPLATES = HOME / "templates"; TEMPLATES.mkdir(exist_ok=True)
TEMPLATE_DIRS = {"pptx": TEMPLATES / "presentations", "docx": TEMPLATES / "documents", "xlsx": TEMPLATES / "spreadsheets", "pdf": TEMPLATES / "pdf", "other": TEMPLATES / "other"}
for _template_dir in TEMPLATE_DIRS.values(): _template_dir.mkdir(parents=True, exist_ok=True)
API_ERRORS_P = HOME / "api_errors.json"
CFG_P, MEM_P, HIST_P, REM_P, PING_P, CHATS_P = (HOME / n for n in ("config.json", "memory.json", "history.json", "reminders.json", "ping.wav", "chats.json"))
TEMPLATES_P = HOME / "templates.json"
EMO_DIR, FONT_DIR = HOME / "emoji", HOME / "fonts"; EMO_DIR.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Lura)"}
FACE_CY = 108           # центр мордашки нижче кнопок верхньої панелі
PW, PH = 104, 44        # розмір «віконечка» з мордашкою (компактний режим)
ORB_SIZE = 84           # кружечок завжди одного розміру
MENU_W = 340            # однакова ширина лівої панелі та правого музичного плеєра
GRIP = 30               # невидима зона зміни розміру в гострому нижньому правому куті
MIN_W, MIN_H, MAX_W, MAX_H = 370, 300, 760, 1100   # MIN_W: найменша ширина, за якої всі налаштування вміщаються коректно (підписи в один рядок, кнопки в шапці не залізають на мордашку)
# Частота оновлення вікна. Менше кадрів — менше навантаження на процесор; вигляд не змінюється:
# усі переходи лишаються плавними, просто оновлення рідша.
TICK_FAST_MS = 33      # активний перехід (мордашка, палітра, налаштування)
TICK_BUSY_MS = 45      # Лура думає — пульс рамки
TICK_FACE_MS = 50      # мордашка намальована самим Qt (без WebEngine)
TICK_IDLE_MS = 150     # нічого не відбувається — вікно майже не перемальовується
LANG = "en"
LANG_NAMES = {"en": "English", "uk": "Ukrainian", "ru": "Russian"}
LANG_LABELS = {"en": "English", "uk": "Українська", "ru": "Русский"}   # як показувати в інтерфейсі
from lura_v3.ui_translations import TRANSLATIONS, TRANSLATIONS_LATE   # дані перекладів — в окремому модулі
try:
    from lura_v3 import hotkeys as HK
    TRANSLATIONS.update(HK.translations())
except Exception:
    HK = None
TRANSLATIONS.update(TRANSLATIONS_LATE)
def T(text): return TRANSLATIONS.get(text, {}).get(LANG, text)

# ── озвучення: що читати вголос і журнал помилок
CODE_BLOCK_RE = re.compile(r"```.*?```", re.S)
INLINE_CODE_RE = re.compile(r"`[^`]*`")
URL_RE = re.compile(r"https?://\S+")

def speakable_text(text, limit=1500):
    """Текст для озвучення: без коду, посилань і зайвого хвоста."""
    t = str(text or "")
    t = CODE_BLOCK_RE.sub(" ", t)
    t = INLINE_CODE_RE.sub(" ", t)
    t = URL_RE.sub(" ", t)
    t = re.sub(r"[*_#>|]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        cut = t[:limit]
        dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[:dot + 1] if dot > limit * .4 else cut
    return t.strip()

LAUGH_RE = re.compile(r"(?i)(?<!\w)(?:а?(?:ха){2,}х?|(?:ха-?){2,}|ахах\w*|х[еиі]-?х[еиі](?:-?х[еиі])*|a?(?:ha){2,}h?|(?:ha-?){2,}|lol|lmao)(?!\w)|[😂🤣😆😹]+")
LAUGH_TXT = {"uk": ("Ха-ха-ха!", "Хі-хі-хі!"), "ru": ("Ха-ха-ха!", "Хи-хи-хи!"), "en": ("Ha ha ha!", "Hee hee hee!")}

SCREEN_RE = re.compile(
    r"(?:(?:подивись|глянь|поглянь|подивися|переглянь|глянь-но|зазирни|дивись)\s+(?:на\s+)?(?:мій\s+|мого\s+|мої\s+)?(?:екран|монітор|робочий\s+стіл)"
    r"|що\s+(?:там\s+)?(?:у\s+мене\s+|в\s+мене\s+)?(?:на\s+)?(?:моєму\s+|мому\s+)?екрані"
    r"|що\s+ти\s+(?:бачиш|бачила)\s+на\s+(?:моєму\s+)?екрані|що\s+зараз\s+на\s+екрані|покажи,?\s+що\s+(?:ти\s+)?бачиш\s+на\s+екрані"
    r"|посмотри\s+(?:на\s+)?(?:мой\s+)?(?:экран|монитор|рабочий\s+стол)|глянь\s+(?:на\s+)?(?:мой\s+)?экран|взгляни\s+на\s+(?:мой\s+)?экран"
    r"|что\s+(?:там\s+)?(?:у\s+меня\s+)?на\s+(?:моём\s+|моем\s+)?экране|что\s+ты\s+видишь\s+на\s+(?:моём\s+|моем\s+)?экране|что\s+сейчас\s+на\s+экране"
    r"|(?:look|have a look|take a look|glance)\s+at\s+(?:my\s+)?(?:screen|monitor|desktop)|what(?:'s|\s+is)\s+on\s+(?:my\s+)?screen"
    r"|what\s+(?:do\s+you\s+)?see\s+on\s+(?:my\s+)?screen|check\s+(?:out\s+)?my\s+screen|see\s+my\s+screen)", re.I)
def wants_screen(text): return bool(SCREEN_RE.search(str(text or "")))

VOICE_HINT_RE = re.compile(r"^\[(?:Користувач проговорив це голосом|Пользователь проговорил это голосом|The user said this aloud)[^\]]*\]\s*", re.S)
def strip_voice_hint(text): return VOICE_HINT_RE.sub("", str(text or ""), count=1)

def laugh_prepare(text, emos, lang, enabled=True):
    """Сміх для TTS: «хахаха»/😂 → чітке «ха-ха-ха!», а якщо модель позначила емоцію laugh/giggle — додаємо сміх на початку.
    Повертає (текст, що_показати_на_обличчі або None)."""
    big, small = LAUGH_TXT.get(lang, LAUGH_TXT["en"])
    names = {str(e).split(":")[0] for e in (emos or [])}
    had = bool(LAUGH_RE.search(text))
    t = LAUGH_RE.sub(" " + big + " ", text)
    t = re.sub(r"\s+", " ", t); t = re.sub(r"\s+([,.!?])", r"\1", t).strip()
    react = "laugh" if had else None
    if enabled and not had:
        if names & {"laugh", "laughcry"}: t, react = big + " " + t, "laugh"
        elif "giggle" in names: t, react = small + " " + t, "giggle"
    return t, react

try:
    from lura_v3 import agent_view as AV
except Exception:
    AV = None
try:
    from lura_v3 import plugins as PL
except Exception as _pl_err:
    PL = None
PLUGIN_TOOLS = {}         # назва інструмента плагіна → runner(args) -> str
AGENT_MODE = False        # поточний режим чату: впливає на довжину відповіді (max_tokens)

def agent_theme():
    """Тема для карток агента: усе вже у вигляді CSS-рядків."""
    bub = rgba(TH["bub"]) if isinstance(TH.get("bub"), (tuple, list)) else str(TH.get("bub", "rgba(255,255,255,24)"))
    bor = rgba((*TH["border"], 165)) if isinstance(TH.get("border"), (tuple, list)) else str(TH.get("border", "rgba(255,255,255,70)"))
    return {"name": TH["name"], "fg": TH["fg"], "acc": TH["acc"], "bub": bub, "border": bor}
if AV is not None: AV.configure(lambda: agent_theme(), None, lambda: LANG)

AGENT_RULES = {
    "uk": ("\n\nРЕЖИМ АГЕНТА (увімкнено користувачем): працюй як агент і пиши ГРУНТОВНО та розгорнуто. Структуруй відповідь у Markdown: "
           "заголовки, списки, таблиці. Увесь код і команди — у блоках ```мова … ``` (завжди вказуй мову), щоб їх можна було скопіювати. "
           "Складні завдання розбивай на кроки й виконуй їх по черзі; для будь-яких обчислень викликай інструмент calculator, а не лічи в умі. "
           "Не скорочуй відповідь без потреби, але й не лий воду. Емоційні теги лишай, як завжди."),
    "ru": ("\n\nРЕЖИМ АГЕНТА (включён пользователем): работай как агент и пиши ОСНОВАТЕЛЬНО и развёрнуто. Структурируй ответ в Markdown: "
           "заголовки, списки, таблицы. Весь код и команды — в блоках ```язык … ``` (всегда указывай язык), чтобы их можно было скопировать. "
           "Сложные задачи разбивай на шаги и выполняй по очереди; для любых вычислений вызывай инструмент calculator, а не считай в уме. "
           "Не сокращай ответ без нужды, но и воды не лей. Эмоциональные теги оставляй, как обычно."),
    "en": ("\n\nAGENT MODE (enabled by the user): work as an agent and write THOROUGHLY and in detail. Structure the answer in Markdown: "
           "headings, lists, tables. All code and commands go in ```language … ``` blocks (always name the language) so they can be copied. "
           "Break complex tasks into steps and do them one by one; call the calculator tool for any arithmetic instead of computing in your head. "
           "Do not shorten the answer needlessly, but do not pad it either. Keep the emotion tags as usual."),
}

def voice_log(message, max_bytes=200_000):
    """Журнал голосових помилок — щоб користувач міг надіслати лог, а не вгадувати."""
    try:
        d = HOME / "logs"; d.mkdir(parents=True, exist_ok=True)
        p = d / "voice.log"
        try:                                    # не даємо журналу рости вічно
            if p.exists() and p.stat().st_size > max_bytes:
                tail = p.read_text("utf-8", "replace")[-max_bytes:]
                p.write_text(tail[tail.find("\n") + 1:], "utf-8")
        except Exception:
            pass
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} · {str(message)[:500]}\n")
        return p
    except Exception:
        return None

STARTUP_GREETINGS = {
    "en": ["Hi! I'm Lura 😊", "Hello! It's lovely to see you 💙", "Hey there! Ready to chat? ✨", "Welcome back! What shall we do today? 🌷", "Hi-hi! I’m here for you 😊", "Oh, you're here! Let's make something fun 💫"],
    "uk": ["Привіт! Я Лура 😊", "Вітаю, рада тебе бачити 💙", "Привіт-привіт! Поговоримо? ✨", "З поверненням! Що сьогодні робитимемо? 🌷", "Я тут! Розповідай, що нового 😊", "О, ти прийшов! Давай щось вигадаємо 💫"],
    "ru": ["Привет! Я Лура 😊", "Здравствуй, рада тебя видеть 💙", "Привет-привет! Поговорим? ✨", "С возвращением! Чем займёмся сегодня? 🌷", "Я здесь! Рассказывай, что нового 😊", "О, ты пришёл! Давай что-нибудь придумаем 💫"],
}
def startup_greeting(lang=None):
    return random.choice(STARTUP_GREETINGS.get(lang or LANG, STARTUP_GREETINGS["en"]))

def jload(p, d, backup=False):
    """Прочитати JSON. Якщо файл пошкоджений (напр. обрив запису через скінчилося місце
    на диску) — беремо резервну копію .bak, якщо вона є."""
    p = Path(p)
    try: return json.loads(p.read_text("utf-8"))
    except Exception:
        if backup:
            b = p.with_name(p.name + ".bak")
            try: return json.loads(b.read_text("utf-8"))
            except Exception: pass
        return d
def jsave(p, o, backup=False):
    """Зберегти JSON атомарно: пишемо у файл .tmp, потім підміняємо старий.
    Так старий файл лишається цілим, навіть якщо запис упав (напр. скінчилося місце
    на диску). Повертає True, якщо збереглося."""
    p = Path(p); tmp = p.with_name(p.name + ".tmp")
    try:
        data = json.dumps(o, ensure_ascii=False, indent=1)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data); f.flush()
            try: os.fsync(f.fileno())
            except Exception: pass
        if backup and p.exists():
            try: shutil.copy2(p, p.with_name(p.name + ".bak"))
            except Exception: pass
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            if tmp.exists(): tmp.unlink()
        except Exception: pass
        return False
def lerp(a, b, t): return a + (b - a) * t
def clamp(x, a, b): return max(a, min(b, x))
def rgba(t): return f"rgba({t[0]},{t[1]},{t[2]},{(t[3] if len(t) > 3 else 255) / 255:.3f})"

def localized_error(code, detail="", service=""):
    catalog = {
        "uk": {"api_request": "Помилка запиту до API", "connection": "Не вдалося підключитися до сервісу", "auth": "Помилка авторизації API", "timeout": "Сервіс не відповів вчасно", "tool": "Помилка інструмента", "file": "Файл не створено", "unknown": "Невідома помилка"},
        "ru": {"api_request": "Ошибка запроса к API", "connection": "Не удалось подключиться к сервису", "auth": "Ошибка авторизации API", "timeout": "Сервис не ответил вовремя", "tool": "Ошибка инструмента", "file": "Файл не создан", "unknown": "Неизвестная ошибка"},
        "en": {"api_request": "API request error", "connection": "Could not connect to the service", "auth": "API authorization error", "timeout": "The service timed out", "tool": "Tool error", "file": "File was not created", "unknown": "Unknown error"}
    }
    return catalog.get(LANG, catalog["uk"]).get(code, catalog.get(LANG, catalog["uk"])["unknown"]) + (f" [{service}]" if service else "") + (f": {detail}" if detail else "")

def template_folder_for(path):
    ext = Path(path).suffix.lower().lstrip(".")
    return TEMPLATE_DIRS.get(ext, TEMPLATE_DIRS["other"])

def template_allowed(path):
    return Path(path).suffix.lower().lstrip(".") in {"pptx", "docx", "xlsx", "pdf", "odt", "odp", "ods"}

def log_api_error(code, detail="", service="", endpoint=""):
    entry = {"time": dt.datetime.now(dt.timezone.utc).isoformat(), "language": LANG, "code": code, "service": service, "endpoint": endpoint, "message": localized_error(code, detail, service), "detail": str(detail)}
    try:
        data = jload(API_ERRORS_P, {"version": 1, "errors": []})
        if not isinstance(data, dict): data = {"version": 1, "errors": []}
        data.setdefault("version", 1); data.setdefault("errors", []).append(entry); data["errors"] = data["errors"][-500:]
        jsave(API_ERRORS_P, data)
    except Exception: pass
    return entry["message"]

DEFAULT_CFG = {"window_mode": "float", "orb_dot": True, "orb_mic": True, "screen_on_command": True, "screen_by_model": True, "show_mini_player": True, "win_w": 470, "win_h": 740, "hotkeys": {}, "hotkeys_global": False, "provider": "cloud", "cloud_provider": "openrouter", "openrouter_key": "", "openrouter_model": "google/gemini-3.8-flash",
               "api_keys": {}, "api_models": {}, "api_bases": {}, "api_models_cache": {}, "api_vision_model": {},
               "browser_port": 9222, "browser_chrome_path": "", "browser_profile_dir": "", "browser_attach": False,
               "tts_enabled": False, "tts_laugh": True, "tts_key": "",
               "tts_model": "s2.1-pro-free", "tts_base": "https://api.fish.audio/v1/tts", "tts_format": "mp3",
               "voice_engine": "local", "voice_whisper_model": "large-v3-turbo", "voice_whisper_dir": "",
               "voice_whisper_device": "auto", "voice_whisper_compute": "auto",
               "voice_threshold": 0.0,
               "voice_api_service": "openai", "voice_api_key": "", "voice_api_model": "whisper-1", "voice_api_base": "",
               "google_model": "gemini-3.8-flash", "google_api_key": "",
               "local_backend": "llamacpp", "llama_exe": "", "llama_model_path": "", "llama_vision_model": "", "llama_port": 8080, "llama_ctx": 8192,
               "llama_ngl": 99, "llama_args": "", "llama_autostart": True, "lmstudio_url": "http://127.0.0.1:1234/v1", "local_model": "local", "lmstudio_vision_model": "",
               "vision": True, "shortcuts_dir": str(HOME / "games"), "lura_home": str(HOME), "confirm_dangerous": True, "allowed_cmds": [],
               "proactive": True, "proactive_min": 25, "proactive_max": 70, "user_name": "", "theme": "dark", "sound": True,
               "font": "Nunito", "font_scale": 1.1, "emoji_set": "apple", "language": "en", "chat_w": 370, "chat_h": 580, "orb_size": 84,
               "face_rgb": [215, 104, 152], "auto_emotion_color": True, "face_base": "smile",
               "emotionality": "lively", "sarcasm": True, "hurt": True, "refine_passes": 1}
def load_cfg():
    c = dict(DEFAULT_CFG); c.update(jload(CFG_P, {}))
    c = {k: v for k, v in c.items() if not k.startswith("_")}   # службові ключі (типу _lms_resolved_model) не зберігаються
    for k in ("api_keys", "api_models", "api_bases", "api_models_cache", "api_vision_model", "allowed_cmds"):
        c[k] = dict(c.get(k) or [])        # вкладені словники — глибока копія, інакше шаряться з DEFAULT_CFG між викликами
    # Колір більше не налаштовується вручну: лишаємо рожеву базу та авто-відтінок емоції.
    c["auto_emotion_color"] = True
    # Голос: локальний Whisper знову доступний (і API, і локально).
    if str(c.get("voice_engine") or "") not in ("local", "api", "off"):
        c["voice_engine"] = "local"
    c.pop("voice_lang", None)        # мова розпізнавання — з налаштувань програми
    # 430×860 були тимчасовими розмірами; повертаємо звичне вікно 370×580.
    if (c.get("chat_w"), c.get("chat_h")) == (430, 860): c["chat_w"], c["chat_h"] = 370, 580
    c["face_rgb"] = list(DEFAULT_CFG["face_rgb"])
    # Базова мордашка — проста усмішка (без рум'янцю). Старі конфіги зберегли "warm" (усмішка + рум'янець) — міняємо один раз.
    if c.get("face_base_ver", 0) < 2:
        if str(c.get("face_base") or "warm").lower().split(":")[0] in ("warm", "happy", "calm", ""): c["face_base"] = "smile"
        c["face_base_ver"] = 2
    if c["provider"] == "llamacpp": c["provider"], c["local_backend"] = "local", "llamacpp"
    if c["provider"] in ("openrouter", "google"):
        c["cloud_provider"] = c["provider"]; c["provider"] = "cloud"
    if c.get("cloud_provider") not in CLOUD_SERVICES: c["cloud_provider"] = "openrouter"
    # старі окремі поля ключів/моделей → нові словники api_keys/api_models (сервісів тепер багато)
    keys, models = c.setdefault("api_keys", {}), c.setdefault("api_models", {})
    if c.get("openrouter_key") and not keys.get("openrouter"): keys["openrouter"] = c["openrouter_key"]
    if c.get("google_api_key") and not keys.get("google"): keys["google"] = c["google_api_key"]
    if c.get("openrouter_model") and not models.get("openrouter"): models["openrouter"] = c["openrouter_model"]
    if c.get("google_model") and not models.get("google"): models["google"] = c["google_model"]
    c.setdefault("api_bases", {}); c.setdefault("api_models_cache", {})
    # Prefer the current stable Gemini model when migrating retired defaults.
    if c.get("openrouter_model") in {"google/gemini-2.5-flash", "google/gemini-3-flash-preview"}:
        c["openrouter_model"] = DEFAULT_CFG["openrouter_model"]; models["openrouter"] = c["openrouter_model"]
    if (models.get("google") or "").startswith(("gemini-1.5", "gemini-2.0", "gemini-2.5", "gemini-3-flash-preview")):
        models["google"] = DEFAULT_CFG["google_model"]              # застарілі назви моделей Google
    c["openrouter_key"] = c.get("openrouter_key") or os.environ.get("LURA_OPENROUTER_KEY", "")
    if c["openrouter_key"] and not keys.get("openrouter"): keys["openrouter"] = c["openrouter_key"]
    return c

# ── хмарні API-сервіси: усі OpenAI-сумісні + Google + Anthropic + користувацькі
# kind: "openai" (спільний шлях /chat/completions), "google" (Gemini REST), "anthropic" (/v1/messages)
T_SYS_CUSTOM = "Свій сервер"
T_SYS_CUSTOM_SHORT = "Свій сервер"
CLOUD_SERVICES = {
    "google":     dict(title="Google Gemini", short="Google Gemini", kind="google", base="https://generativelanguage.googleapis.com/v1beta", key_ph="AIza…", default="gemini-3.8-flash"),
    "openrouter": dict(title="OpenRouter", short="OpenRouter", kind="openai", base="https://openrouter.ai/api/v1", key_ph="sk-or-…",
                       default="google/gemini-3-flash-preview",
                       extra={"HTTP-Referer": "http://localhost", "X-Title": "Lura"}),
    "groq":       dict(title="Groq", short="Groq", kind="openai", base="https://api.groq.com/openai/v1", key_ph="gsk_…",
                       default="llama-3.3-70b-versatile"),
    "mistral":    dict(title="Mistral", short="Mistral", kind="openai", base="https://api.mistral.ai/v1", key_ph="…32 chars",
                       default="mistral-small-latest"),
    "deepseek":   dict(title="DeepSeek", short="DeepSeek", kind="openai", base="https://api.deepseek.com/v1", key_ph="sk-…",
                       default="deepseek-chat"),
    "openai":     dict(title="OpenAI (GPT)", short="OpenAI GPT", kind="openai", base="https://api.openai.com/v1", key_ph="sk-proj-…",
                       default="gpt-4o-mini"),
    "anthropic":  dict(title="Anthropic (Claude)", short="Claude", kind="anthropic", base="https://api.anthropic.com", key_ph="sk-ant-…",
                       default="claude-sonnet-4-20250514"),
    "darker":     dict(title="DarkerAPI", short="DarkerAPI", kind="openai", base="https://api.darkerapi.com/v1", key_ph="sk-…",
                       default="gpt-4o-mini", base_edit=True),
    "custom":     dict(title=T_SYS_CUSTOM, short=T_SYS_CUSTOM_SHORT, kind="openai", base="", key_ph="sk-… (можна порожній)", default="", base_edit=True, key_optional=True),
}
def openai_root(base):
    """Адреса будь-якого сайту/сервера → корінь API. Приймає «my.site», «https://my.site», «…/v1», «…/v1/chat/completions»."""
    b = str(base or "").strip().rstrip("/")
    if not b: return b
    if not re.match(r"^https?://", b, re.I): b = ("http://" if re.match(r"^(localhost|127\.|192\.168\.|10\.)", b) else "https://") + b
    for suf in ("/chat/completions", "/completions"):
        if b.lower().endswith(suf): b = b[:-len(suf)].rstrip("/")
    if not urlparse(b).path.strip("/"): b += "/v1"          # лише хост — зазвичай API лежить у /v1
    return b
def svc_key(cfg, s): return str((cfg.get("api_keys") or {}).get(s) or "").strip()
def svc_model(cfg, s):
    m = str((cfg.get("api_models") or {}).get(s) or "").strip()
    return m or CLOUD_SERVICES.get(s, {}).get("default", "")
def svc_vision_model(cfg, s):
    """Обрана окрема модель зору для сервісу (порожньо — зору окремо немає)."""
    return str((cfg.get("api_vision_model") or {}).get(s) or "").strip()

def _load_v3_module(name):
    """Модуль із папки lura_v3/ (browser_control тощо) — поруч зі скриптом або в ~/.lura."""
    import importlib
    for folder in [APP_DIR] + _get_search_folders():
        for cand in (folder / "lura_v3", folder):
            try:
                if not (cand / f"{name}.py").is_file(): continue
                if str(cand) not in sys.path: sys.path.append(str(cand))   # у кінець — стандартну бібліотеку не перекриваємо
                return importlib.import_module(name)
            except Exception: continue
    return None

def _load_vision_models():
    """Модуль «хто вміє бачити» (vision_models.py) — поруч зі скриптом у lura_v3/ або в ~/.lura.
    Якщо його немає — працюємо на запасному списку нижче."""
    import importlib
    for folder in [APP_DIR] + _get_search_folders():
        for cand in (folder / "lura_v3", folder):
            try:
                if not (cand / "vision_models.py").is_file(): continue
                if str(cand) not in sys.path: sys.path.append(str(cand))   # у кінець — стандартну бібліотеку не перекриваємо
                return importlib.import_module("vision_models")
            except Exception: continue
    return None

_VISION_MODELS = _load_vision_models()

def vision_mark(model, service=""):
    """Назва моделі + 👁, якщо вона бачить зображення."""
    vm = _VISION_MODELS
    if vm is not None:
        try: return vm.mark(model, service)
        except Exception: pass
    return str(model or "") + (" 👁" if model_sees(model, service) else "")

def model_sees(model, service=""):
    """Чи бачить ця модель зображення."""
    vm = _VISION_MODELS
    if vm is not None:
        try: return bool(vm.is_vision_model(model, service))
        except Exception: pass
    s = str(model or "").lower()
    if not s: return False
    if service == "deepseek": return False
    if any(k in s for k in ("embedding", "whisper", "tts", "dall-e", "deepseek-chat", "gemma-2", "llama-3.1")): return False
    return any(k in s for k in ("gpt-4o", "gpt-4.1", "gpt-5", "gemini", "claude-3", "claude-4",
                                "vision", "llava", "pixtral", "qwen-vl", "gemma-3", "o3", "o4-mini", "llama-4"))

def svc_base(cfg, s):
    b = str((cfg.get("api_bases") or {}).get(s) or "").strip()
    return b or CLOUD_SERVICES.get(s, {}).get("base", "")

# ═══════════════════════════ ТЕМИ І ШРИФТ ═══════════════════════════
THEMES = {
 "dark": dict(bg0=(0, 0, 0), bg1=(0, 0, 0), line=(235, 225, 232), fg="#f7f3f6", fg2="#c1b4bc", bub=(255, 255, 255, 24),
              ubub="#e064a0", ufg="#ffffff", inp=(255, 255, 255, 18), inpb=(224, 100, 160, 125), icon=(244, 231, 239),
              btn=(224, 100, 160, 58), btnh=(232, 112, 169, 96), glow=122, mfill=(150, 156, 175), hatch=(255, 122, 174),
              acc="#e064a0", dlg="#19171a", dlgb="#704358", border=(90, 68, 80), white_mix=0.0, pill=(255, 255, 255, 25)),
 "light": dict(bg0=(255, 248, 251), bg1=(248, 238, 245), line=(74, 30, 50), fg="#4a2236", fg2="#a77c90", bub=(150, 60, 110, 24),
               ubub="#e8628f", ufg="#ffffff", inp=(255, 255, 255, 215), inpb=(225, 110, 155, 125), icon=(92, 42, 66),
               btn=(150, 60, 110, 24), btnh=(150, 60, 110, 52), glow=150, mfill=(255, 170, 190), hatch=(255, 110, 150),
               acc="#e8628f", dlg="#fff6fa", dlgb="#e6b3c6", border=(220, 130, 165), white_mix=0.55, pill=(255, 255, 255, 170)),
}
TH = {}
def set_theme(n): TH.clear(); TH.update(THEMES[n]); TH["name"] = n
set_theme("dark")
FONT = "Nunito"
FONT_SCALE = 1.1   # 1.0 = як зараз, 1.25 = на чверть більше, 1.5 = помітно більше
def ufont(px=14, w=500):
    f = QFont(FONT); f.setPixelSize(round(px * FONT_SCALE))
    try: f.setVariableAxis(QFont.Tag("wght"), w)
    except Exception: f.setBold(w >= 600)
    return f

APP_DIR = Path(__file__).resolve().parent
OPENLURA_DIR = APP_DIR / "openlura-engine" / "openlura-main"
def start_openlura_assets():
    if not (OPENLURA_DIR / "face-widget.html").is_file(): return None, ""
    try:
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *_): pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(OPENLURA_DIR)))
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True, name="lura-face-assets").start()
        return server, f"http://127.0.0.1:{server.server_port}/face-widget.html"
    except OSError:
        return None, ""

OPENLURA_EMOTIONS = {
    "neutral":"calm", "calm":"calm", "smile":"happy", "happy":"happy", "joy":"joy", "playful":"playful",
    "sarcastic":"sarcastic", "surprised":"surprised", "sad":"sad", "worried":"worried",
    "hurt":"hurt", "irritated":"irritated", "angry":"angry", "sleepy":"sleepy", "sleeping":"sleeping",
    "thinking":"thinking", "love":"love", "bliss":"delighted", "tender":"tender", "shy":"shy",
    "excited":"excited", "confused":"confused", "proud":"proud", "scared":"scared", "bored":"bored",
    "curious":"curious", "laugh":"laugh", "cry":"crying", "crying":"crying", "wink":"wink",
    "dizzy":"dizzy", "focused":"focused", "listening":"listening", "delighted":"delighted",
    "relieved":"relieved", "skeptical":"skeptical", "mischievous":"mischievous", "anticipates":"anticipates",
    "inquisitive":"inquisitive", "daydream":"daydream", "cozy":"cozy", "giggle":"giggle", "pout":"pout",
    "determined":"determined", "shocked":"shocked", "dreamy":"dreamy", "oops":"oops", "tired":"tired", "party":"party"
}
OPENLURA_EMOTIONS.update({     # назви зі старого набору Qt-мордашки та їхні відповідники в OpenLura
    "embarrassed":"shy", "smug":"sly", "cringe":"oops", "annoyed":"irritated", "sparkle":"excited",
    "silly":"playful", "sick":"tired", "warm":"warm", "reconciled":"reconciled", "laughcry":"laughcry",
    "sly":"sly", "yum":"yum"})
NEW_EMOTIONS = ("content", "cheerful", "hopeful", "amazed", "touched", "flirty", "grateful", "nervous", "yearning", "sassy", "teasing", "sheepish")
OPENLURA_EMOTIONS.update({n: n for n in NEW_EMOTIONS})
OPENLURA_FACE_EMOTIONS = {
    "calm", "warm", "smile", "happy", "joy", "playful", "sarcastic", "surprised", "sad", "worried", "hurt",
    "irritated", "angry", "sleepy", "sleeping", "thinking", "love", "shy", "excited", "confused",
    "proud", "scared", "bored", "curious", "laugh", "crying", "wink", "dizzy", "focused",
    "listening", "delighted", "relieved", "skeptical", "mischievous", "anticipates", "tender",
    "inquisitive", "daydream", "reconciled", "cozy", "giggle", "pout", "determined", "laughcry",
    "shocked", "dreamy", "sly", "yum", "oops", "tired", "party",
    "content", "cheerful", "hopeful", "amazed", "touched", "flirty", "grateful", "nervous", "yearning", "sassy", "teasing", "sheepish"}
FONT_DIRS = [APP_DIR, APP_DIR / "fonts", FONT_DIR]      # шрифти шукаємо поруч зі скриптом (і в ./fonts), потім у ~/.lura/fonts
def load_fonts():
    """Зареєструвати (встановити для програми) шрифти .ttf/.otf, що лежать поруч зі скриптом. Нічого не скачує.
    Повертає (усі родини, родини з папки скрипта)."""
    families, local, seen = [], [], set()
    for d in FONT_DIRS:
        if not d.is_dir(): continue
        for f in sorted(d.iterdir()):
            if f.suffix.lower() not in (".ttf", ".otf") or f.resolve() in seen: continue
            seen.add(f.resolve()); font_id = QFontDatabase.addApplicationFont(str(f))
            if font_id < 0: continue
            fam = QFontDatabase.applicationFontFamilies(font_id); families.extend(fam)
            if d in (APP_DIR, APP_DIR / "fonts"): local.extend(fam)
    return families, local

# ═══════════════════════════ МОРДАШКА: емоції ═══════════════════════════
BASE = dict(open=1.0, w=1.0, tilt=0.0, lash=1.0, lash_ang=0.0, mouth=0.2, mw=0.8, mo=0.0, my=0.0, mfill=0.0,
            blush=0.0, tear=0.0, sweat=0.0, sy=0.0, gap=1.0, shake=0.0, lo=1.0, ro=1.0, lx=0.0, ly=0.0,
            mx=0.0, mskew=0.0, hearts=0.0, r=70, g=120, b=255)
def E(style="oval", ms="line", extra="", wink=0, c=None, **kw):
    d = dict(kw)
    if c: d["r"], d["g"], d["b"] = c
    d.update(_style=style, _ms=ms, _extra=extra, _wink=wink)
    return d
PRESETS = {   # зроблено за скріншотами оригінальної Лури
 "neutral": E(),
 "happy": E(mouth=.85, mw=.95, blush=.15, c=(90, 160, 255)),
 "joy": E("arc", mouth=1, mw=2.0, mo=.5, mfill=.35, blush=.2, c=(255, 205, 90)),
 "bliss": E("arc", "cat", blush=1, hearts=.45, c=(255, 85, 150)),
 "love": E("heart", "cat", blush=.9, hearts=1, c=(255, 90, 160)),
 "laugh": E("arc", mouth=1, mw=2.2, mo=1, mfill=.35, shake=.8, tear=.3, blush=.4, c=(255, 200, 90)),
 "excited": E(open=1.12, w=1.12, mouth=1, mw=1.2, mo=.5, mfill=.35, lash=1.3, lash_ang=12, c=(255, 170, 80)),
 "sparkle": E("star", "dot", blush=.2, c=(170, 120, 255)),
 "sad": E(tilt=-13, open=.85, lash_ang=-28, mouth=-.7, mw=.7, my=.04, ly=.3, c=(60, 90, 210)),
 "cry": E(tilt=-15, open=.8, lash_ang=-30, mouth=-.9, mw=1, mo=.45, mfill=.3, tear=1, shake=.35, c=(60, 100, 230)),
 "angry": E(tilt=16, open=.7, mouth=-.7, mw=.9, lash_ang=10, c=(255, 70, 60)),
 "annoyed": E(tilt=8, open=.55, mouth=-.25, mw=.7, lash_ang=-6, c=(255, 140, 80)),
 "surprised": E(open=1.3, w=.82, mouth=0, mw=.6, lash=1.2, lash_ang=18, c=(140, 200, 255)),
 "shocked": E(open=1.4, w=.8, mo=.9, mfill=.35, mw=.7, mouth=0, shake=.5, sweat=.6, lash_ang=22, c=(170, 190, 255)),
 "scared": E(tilt=-10, open=1.2, w=.9, mouth=-.3, mo=.35, mfill=.35, mw=1, shake=1, sweat=1, c=(120, 130, 255)),
 "thinking": E(extra="q", open=.9, sy=-.1, tilt=4, mouth=0, mw=.55, my=.02, lx=.6, ly=-.6, c=(120, 150, 255)),
 # стан «думаю/пишу» — те саме обличчя, що емоція thinking у openlura-engine: ліве око менше (lt .78),
 # рот-коротка риска, зсунута вправо й нахиллена (mdx 22, mskew 14)
 "thinking_write": E(lo=.78, open=.95, mouth=0, mw=.42, my=.02, mx=5, mskew=18, sy=-.04, lx=.28, ly=-.3, c=(120, 150, 255)),
 "confused": E(extra="q", lo=.85, ro=1.2, tilt=-5, mouth=-.15, mw=.7, lx=-.3, c=(150, 130, 255)),
 "cringe": E("chevron", "blob", sweat=1, c=(70, 90, 220)),
 "embarrassed": E("chevron", "line", blush=1, sweat=.5, mouth=-.2, mw=.7, mo=.45, mfill=1, c=(255, 125, 165)),
 "shy": E("oval", "dot", open=.92, w=1.1, blush=1, lx=-.6, ly=.5, c=(255, 135, 175)),
 "wink": E("oval", "blob", wink=1, c=(155, 95, 255)),
 "smug": E(open=.6, tilt=5, mouth=.65, mw=.9, lash_ang=-8, c=(150, 100, 255)),
 "proud": E(open=.85, tilt=3, mouth=.75, mw=.9, lash=1.25, ly=-.4, blush=.2, c=(255, 200, 90)),
 "curious": E(open=1.1, lo=1.05, ro=.9, lash_ang=12, mouth=.1, mw=.6, lx=.35, c=(100, 210, 255)),
 "worried": E(tilt=-12, mouth=-.4, mw=.8, sweat=.4, lash_ang=-15, c=(110, 130, 230)),
 "bored": E(open=.5, w=1.15, mouth=-.1, mw=.6, ly=.25, lash_ang=-10, c=(110, 120, 160)),
 "silly": E(lo=.75, ro=1.25, mouth=.6, mo=.8, mfill=.35, mw=1.3, tilt=-4, c=(255, 170, 230)),
 "dizzy": E("spiral", mouth=-.1, mw=.7, mo=.2, mfill=.3, shake=.3, c=(170, 140, 255)),
 "determined": E(tilt=13, open=.85, mouth=.3, mw=.9, lash_ang=8, c=(255, 150, 60)),
 "mischievous": E(tilt=10, open=.75, mouth=.95, mw=1.2, blush=.2, c=(185, 90, 255)),
 "sick": E(open=.6, tilt=-8, mouth=-.4, mw=.7, sweat=.5, c=(120, 200, 130)),
 "tender": E(open=.75, mouth=.6, mw=.8, blush=.35, c=(120, 205, 235)),
 "sleepy": E(open=.3, lash_ang=-22, mouth=0, mo=.2, mfill=.3, mw=.5, ly=.4, c=(80, 100, 200)),
 "sleeping": E("line", extra="z", mouth=0, mo=.15, mw=.5, lash_ang=-25, c=(70, 90, 190)),
 # ── емоції з рушія (openlura-engine/src/face.js) — щоб вони працювали і без WebEngine ──
 "calm": E(open=.95, w=1, mouth=.12, mw=.55, c=(120, 170, 245)),
 "warm": E(mouth=.7, mw=.85, blush=.35, c=(255, 165, 195)),
 "playful": E(lo=.9, ro=1.05, tilt=7, mouth=.8, mw=1.1, mo=.35, mfill=.25, blush=.25, lash=6, c=(255, 175, 225)),
 "sarcastic": E(open=.55, tilt=-5, mouth=.35, mw=.9, lash_ang=-8, c=(205, 175, 255)),
 "hurt": E(tilt=-12, open=.8, lash_ang=-24, mouth=-.6, mw=.75, tear=.45, c=(95, 125, 240)),
 "irritated": E(tilt=8, open=.62, mouth=-.3, mw=.75, lash_ang=-10, sweat=.2, c=(255, 145, 85)),
 "focused": E(open=.55, w=.95, mouth=.1, mw=.7, lash_ang=4, c=(150, 190, 255)),
 "listening": E(open=.85, w=1.05, mouth=.2, mw=.65, blush=.12, lx=.2, c=(170, 210, 255)),
 "delighted": E(mouth=1, mw=1.2, mo=.35, mfill=.3, blush=.5, hearts=.25, c=(255, 150, 200)),
 "relieved": E(open=.6, mouth=.55, mw=.8, blush=.15, c=(180, 220, 235)),
 "skeptical": E(lo=.85, ro=1.15, mouth=-.1, mw=.75, tilt=-4, lash_ang=8, c=(190, 180, 255)),
 "anticipates": E(open=1.15, w=.95, mouth=.1, mw=.7, mo=.3, mfill=.25, lash=10, c=(150, 200, 255)),
 "inquisitive": E(open=1.05, lo=1.05, ro=.9, tilt=-8, mouth=.2, mw=.65, lx=.3, lash=10, c=(120, 200, 255)),
 "daydream": E(open=.45, w=1.1, mouth=.25, mw=.6, ly=.6, blush=.2, c=(200, 180, 255)),
 "reconciled": E(open=.8, mouth=.6, mw=.85, blush=.25, c=(140, 215, 225)),
 "cozy": E("oval", "cat", open=.8, mouth=.4, mw=.7, blush=.7, c=(255, 160, 200)),
 "giggle": E("arc", mouth=.9, mw=1.1, mo=.5, mfill=.25, blush=.4, shake=.35, c=(255, 190, 220)),
 "pout": E(open=.7, mouth=-.45, mw=.6, mo=.3, mfill=.3, blush=.45, c=(255, 150, 190)),
 "laughcry": E("arc", mouth=1, mw=2.0, mo=1, mfill=.3, shake=.7, tear=.8, blush=.45, c=(255, 190, 120)),
 "dreamy": E(open=.5, w=1.08, mouth=.2, mw=.6, ly=.5, blush=.2, c=(190, 170, 255)),
 "sly": E(open=.6, tilt=6, mouth=.6, mw=1.0, lash_ang=-6, c=(185, 120, 255)),
 "yum": E("oval", "cat", mouth=.35, mw=.65, blush=.55, c=(255, 175, 205)),
 "oops": E(open=1.05, mouth=-.15, mw=.65, sweat=.85, tilt=-4, c=(140, 160, 255)),
 "tired": E(open=.35, w=1.05, mouth=-.05, mw=.55, lash_ang=-16, ly=.3, c=(110, 130, 190)),
 "party": E(open=1.05, w=1.05, mouth=.95, mw=1.15, mo=.4, mfill=.3, blush=.35, lash=10, c=(255, 200, 120)),
}

# Ситуація → емоція мордашки. Користувач може доповнювати: «коли X — емоція Y».
SITUATION_EMOTIONS = {"idle": "bored", "user_typing": "listening", "working": "thinking", "greeting": "happy"}
ALIASES = {"smile": "happy", "mad": "angry", "heart": "love", "think": "thinking", "sleep": "sleeping", "tired": "sleepy", "crying": "cry",
           "sorry": "sad", "blush": "shy", "surprise": "surprised", "afraid": "scared", "fear": "scared", "cool": "smug",
           "calm": "tender", "wow": "surprised", "lol": "laugh", "cute": "bliss", "glad": "happy", "upset": "sad",
           "nervous": "worried", "hug": "tender", "ouch": "cringe", "awkward": "cringe", "stars": "sparkle", "yay": "joy",
           "cozy": "tender", "giggle": "laugh", "playful": "mischievous", "inquisitive": "curious",
           "reconciled": "tender", "hurt": "sad", "pout": "annoyed"}
EMO = {"😊": "happy", "😄": "joy", "😂": "laugh", "🥰": "bliss", "😍": "love", "❤": "love", "😢": "sad", "😭": "cry",
       "😡": "angry", "😮": "surprised", "😱": "scared", "🤔": "thinking", "😴": "sleepy", "😉": "wink", "😏": "smug",
       "😳": "embarrassed", "🥺": "sad", "✨": "sparkle", "😅": "cringe", "😎": "smug"}

def local_emotion(text):
    """Невелика офлайн-реакція мордашки, коли мовну модель не під'єднано."""
    for icon, emotion in EMO.items():
        if icon in text: return emotion
    s = text.casefold()
    groups = (
        ("sad", ("сумно", "сумую", "погано", "сумний", "грустно", "грущу", "sad", "cry", "плачу")),
        ("angry", ("злюсь", "бісить", "ненавиджу", "роздратований", "злюсь", "angry", "hate")),
        ("scared", ("страшно", "боюся", "боюсь", "лякає", "страшно", "afraid", "scared")),
        ("love", ("кохаю", "люблю", "обіймаю", "love you", "hug")),
        ("happy", ("чудово", "чудова", "чудово", "супер", "класно", "класна", "дякую", "радий", "рада", "щаслив", "прекрасно", "great", "thanks", "happy")),
    )
    for emotion, words in groups:
        if any(word in s for word in words): return emotion
    if "?" in s or any(word in s for word in ("чому", "як це", "що таке", "why", "how")): return "curious"
    return "neutral"

ALIASES.update({"content": "happy", "cheerful": "happy", "hopeful": "curious", "amazed": "surprised", "touched": "bliss",
                "flirty": "wink", "grateful": "happy", "nervous": "worried", "yearning": "sad", "sassy": "smug",
                "teasing": "wink", "sheepish": "shy"})      # для запасної Qt-мордашки без WebEngine
def resolve(n):
    n = n.strip().lower()
    if n in PRESETS: return n
    if n in ALIASES: return ALIASES[n]
    m = difflib.get_close_matches(n, list(PRESETS), 1, .7)
    return m[0] if m else None

# ── як у мобільній Лурі: репліки під час погладжування та розпізнавання настрою користувача
PET_LINES = {
    "uk": ["ой, дякую", "ой… дякую", "мурр", "ще погладь, будь ласка", "ще трошки, будь ласка", "мені приємно", "ти такий теплий", "ой, лоскотно"],
    "en": ["oh, thank you", "mrr", "pet me more, please", "just a bit more, please", "that feels nice", "you're so warm", "oh, that tickles"],
    "ru": ["ой спасибки", "ой… спасибо", "мурр", "ещё погладь, пожалуйста", "ещё чуть-чуть, пожалуйста", "мне приятно", "ты такой тёплый", "ой, щекотно"],
}
TOUCH_LINES = {
    "tickle": {"uk": ["хі-хі, лоскотно!", "ай, годі, лоскотно!", "ха-ха, припини, я зараз засмію!"],
               "en": ["hehe, that tickles!", "ahh stop, it tickles!", "haha, I can't stop laughing!"],
               "ru": ["хи-хи, щекотно!", "ай, хватит, щекотно!", "ха-ха, перестань, я сейчас рассмеюсь!"]},
    "eye": {"uk": ["ай! в око не тицяй", "ой, моє око!", "обережно, це ж око!"],
            "en": ["ow! not in the eye", "ouch, my eye!", "careful, that's my eye!"],
            "ru": ["ай! в глаз не тычь", "ой, мой глаз!", "осторожно, это же глаз!"]},
    "overpoke": {"uk": ["все, досить мене тикати!", "та годі вже! 😠", "я серйозно, не тикай більше!"],
                 "en": ["okay, stop poking me!", "enough already! 😠", "I'm serious, stop poking!"],
                 "ru": ["всё, хватит меня тыкать!", "да хватит уже! 😠", "я серьёзно, не тыкай больше!"]},
    "dizzy": {"uk": ["ой… голова кружляє", "ой-ой, ну не так швидко…", "світ крутиться… 😵"],
              "en": ["oof… I'm dizzy", "whoa, not so fast…", "the world is spinning… 😵"],
              "ru": ["ой… голова кружится", "ой-ой, не так быстро…", "мир крутится… 😵"]},
}
NEW_CHAT_GREETING = {"uk": "Привіт. Я Лура. Як ти?", "en": "Hi. I'm Lura. How are you?", "ru": "Привет. Я Лура. Как ты?"}

def detect_user_emotion(text):
    """Емоція користувача з його ж повідомлення (як у мобільній версії): грубість → злість/образа тощо."""
    s = text.casefold()
    to_her = re.search(r"\b(ти|тебе|тво[яїй]|тобі|тобой)\b", s)
    if re.search(r"бля|ху[йяеї]|пізд|єб|ёб|еб[аиу]|сук[аи]|мудак|долбо|шлюх", s):
        return "angry" if to_her else "irritated"
    if re.search(r"ненави|вбий|заткни|ідіот|идиот|дура|туп|бісить|бесит|достав|мерза|тварюка|тварь", s):
        return "hurt" if re.search(r"ненави|вбий", s) else "angry"
    if re.search(r"сумн|груст|погано|плохо|втоми|втомив|устал|важко|тяжело|самотн|одинок|плач|депрес", s): return "sad"
    if re.search(r"люблю|кохаю|мила|милаш|умниц|розумниц|обожню|обожаю|красив|гарна|найкраща", s): return "shy"      # комплімент → смущається
    if re.search(r"дякую|спасибо|дякуй|дяка|thank", s): return "happy"                                          # подяка → просто радіє
    if re.search(r"клас|класс|супер|чудово|молодець|відмінно|отлично|здорово", s): return "joy"
    if re.search(r"жарт|шут|сміш|смеш|лол|хаха|ахах", s): return "playful"
    if text.strip().endswith("?"): return "curious"
    return None

def pet_line():
    """Репліка під час погладжування — мовою з налаштувань (як і весь бесідовий текст Лури)."""
    return random.choice(PET_LINES.get(LANG, PET_LINES["uk"]))

def parse_spec(s):
    weights, custom = {}, {}
    for tok in re.split(r"[,\s;]+", s.strip()):
        if not tok: continue
        if "=" in tok:
            k, v = tok.split("=", 1)
            try: custom[k.strip().lower()] = float(v)
            except ValueError: pass
        else:
            n, _, w = tok.partition(":"); n = resolve(n)
            if n:
                try: weights[n] = float(w) if w else 1.0
                except ValueError: weights[n] = 1.0
    return weights, custom

class Face:
    def __init__(self):
        # Базовий вираз — усмішка (як у 😊); нейтральний лишається для стану «думаю/друкую».
        base = {k: PRESETS["happy"].get(k, BASE[k]) for k in BASE}
        self.cur, self.tgt = dict(base), dict(base)
        self.style, self.ms, self.extra = "oval", "line", ""
        self.gx = self.gy = 0.0; self.pop = 0.0; self.pop_tgt = 0.0; self.bounce = 0.0; self.talk = 0.0; self.talking = False
        self.bl = {-1: -1.0, 1: -1.0}; self.next_blink = time.time() + 2; self.hold_until = 0.0; self.base_spec = "happy"; self.typing = False; self.listening = False

    def set(self, spec, hold=9.0):
        w, custom = parse_spec(spec)
        if not w and not custom: return
        w = {k: v for k, v in w.items() if v > 0}
        tot = sum(w.values())
        if tot < 1: w["neutral"] = w.get("neutral", 0) + (1 - tot); tot = 1
        w = {k: v / tot for k, v in w.items()}
        tgt = {k: 0.0 for k in BASE}
        for n, wt in w.items():
            for k in BASE: tgt[k] += wt * PRESETS[n].get(k, BASE[k])
        # «генерація»: кожна емоція щоразу трохи різниться розміром і виразом, без нахилу мордашки
        for k in ("open", "w", "lash", "mw"): tgt[k] *= random.uniform(.96, 1.04)
        tgt["lo"] *= random.uniform(.94, 1.06); tgt["ro"] *= random.uniform(.94, 1.06)
        tgt["tilt"] += random.uniform(-1.5, 1.5); tgt["lash_ang"] += random.uniform(-2, 2); tgt["mouth"] += random.uniform(-.05, .05)
        ww = sum(w[n] for n in w if PRESETS[n]["_wink"])
        if ww >= .3:
            k = random.choice(("lo", "ro")); tgt[k] = lerp(tgt[k], .26, min(1, ww * 1.2))
        for k, v in custom.items():
            if k in BASE: tgt[k] = v
        top = max((n for n in w if PRESETS[n]["_style"] != "oval"), key=lambda n: w[n], default=None)
        self.style = PRESETS[top]["_style"] if top and w[top] >= .4 else "oval"
        tm = max((n for n in w if PRESETS[n]["_ms"] != "line"), key=lambda n: w[n], default=None)
        self.ms = PRESETS[tm]["_ms"] if tm and w[tm] >= .4 else "line"
        self.extra = next((PRESETS[n]["_extra"] for n in w if PRESETS[n]["_extra"] and w[n] >= .35), "")
        self.tgt = tgt; self.pop_tgt = 1.0      # «подскок» наростає плавно — мордашка не підскакує ривком
        self.hold_until = time.time() + hold if hold > 0 else 0

    def blink(self, sd):
        p = self.bl[sd]; return 1 - .96 * math.sin(math.pi * p) if p >= 0 else 1.0
    def blink_eye(self, sd): self.bl[sd] = 0.0      # кліпнути лише одним оком

    def step(self, now, dt_, cg):
        """Крок анімації мордашки. Повертає True, якщо вигляд справді змінився —
        тоді вікно перемальовувати не потрібно (економія процесора)."""
        changed = False
        k = 1 - math.exp(-dt_ * 10)
        for key in self.cur:
            d = (self.tgt[key] - self.cur[key]) * k
            if abs(d) > 1e-4: changed = True
            self.cur[key] += d
        d = (self.pop_tgt - self.pop) * (1 - math.exp(-dt_ * 26))
        if abs(d) > 1e-4: changed = True
        self.pop += d; self.pop_tgt *= math.exp(-dt_ * 5)
        if abs(self.bounce) > 1e-4: changed = True
        self.bounce *= math.exp(-dt_ * 3.5)
        d = ((1.0 if self.talking else 0.0) - self.talk) * (1 - math.exp(-dt_ * 12))
        if abs(d) > 1e-4: changed = True
        self.talk += d
        if self.hold_until and now > self.hold_until: self.set(self.base_spec, hold=0)
        for sd in (-1, 1):
            if self.bl[sd] >= 0:
                self.bl[sd] += dt_ / .17
                if self.bl[sd] >= 1: self.bl[sd] = -1.0
                changed = True
        if not self.typing and not self.listening and self.bl[-1] < 0 and self.bl[1] < 0 and now > self.next_blink and self.style != "line":
            self.bl[-1] = self.bl[1] = 0.0; self.next_blink = now + (.18 if random.random() < .15 else random.uniform(2.2, 5.5))
            changed = True
        lx, ly = self.cur["lx"], self.cur["ly"]
        bw = clamp(math.hypot(lx, ly) * 1.4, 0, 1)
        tx, ty = cg[0] * (1 - bw) + lx * bw, cg[1] * (1 - bw) + ly * bw
        kk = 1 - math.exp(-dt_ * 12)
        d = (tx - self.gx) * kk
        if abs(d) > 1e-4: changed = True
        self.gx += d
        d = (ty - self.gy) * kk
        if abs(d) > 1e-4: changed = True
        self.gy += d
        return changed

def heart_path(h):
    path = QPainterPath(); path.moveTo(0, h * .9)
    path.cubicTo(-h * 1.6, -h * .1, -h * .7, -h * 1.2, 0, -h * .35)
    path.cubicTo(h * .7, -h * 1.2, h * 1.6, -h * .1, 0, h * .9); return path

def draw_eye(p, sd, ex, ey, st, f, now, pen, lpen, line):
    style = f.style
    op = st["open"] * (st["lo"] if sd < 0 else st["ro"]); pop = 1 + f.pop * .1
    rx = 21 * st["w"] * pop
    ry = max(2.2, 29 * clamp(op, .05, 1.6) * pop * (f.blink(sd) if style == "oval" else 1))
    p.save(); p.translate(ex, ey)
    p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
    rxl, ryl = rx, ry
    if style == "oval": p.drawEllipse(QPointF(0, 0), rx, ry)          # без зіниць — як в оригіналі
    elif style == "arc":
        rxa, ha = rx * 1.7, rx * 1.2; path = QPainterPath(); rect = QRectF(-rxa, -ha + 7, 2 * rxa, 2 * ha)
        path.arcMoveTo(rect, 0); path.arcTo(rect, 0, 180); p.drawPath(path); rxl, ryl = rxa * .9, ha * .85
    elif style == "line":
        rxa, ha = rx * 1.2, rx * .5; path = QPainterPath(); rect = QRectF(-rxa, -ha, 2 * rxa, 2 * ha)
        path.arcMoveTo(rect, 195); path.arcTo(rect, 195, 150); p.drawPath(path); rxl, ryl = rxa, 8
    elif style == "chevron":
        h = ry * .62; w_ = rx * 1.05; path = QPainterPath()
        path.moveTo(sd * w_, -h); path.lineTo(-sd * w_, 0); path.lineTo(sd * w_, h); p.drawPath(path); rxl, ryl = w_, h * .9
    elif style == "heart":
        h = rx * 1.45 * (1 + .1 * math.sin(now * 8)); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(255, 105, 150))
        p.drawPath(heart_path(h)); rxl, ryl = rx * 1.3, 14
    elif style == "star":
        R = rx * 1.9 * (1 + .05 * math.sin(now * 3)); path = QPainterPath()
        for i in range(8):
            a = math.pi * i / 4 - math.pi / 2; rad = R if i % 2 == 0 else R * .28
            (path.moveTo if i == 0 else path.lineTo)(rad * math.cos(a), rad * math.sin(a))
        path.closeSubpath(); p.drawPath(path); rxl, ryl = R * .8, R * .55
    else:  # spiral
        path = QPainterPath()
        for i in range(70):
            a = i * .33 + now * 6 * -sd; r = rx * 1.4 * i / 70
            (path.moveTo if i == 0 else path.lineTo)(r * math.cos(a), r * math.sin(a))
        p.drawPath(path); rxl, ryl = rx * 1.3, 14
    p.setPen(lpen)   # вії: три паралельні штрихи віялом, з відступом від ока (як в оригіналі)
    for idx, (u, d, L) in enumerate(((50, 46, .92), (26, 22, 1.12), (3, 2, .95))):
        ur, dr = math.radians(u), math.radians(d)
        sx = sd * (rxl * math.cos(ur) + 5.5 * math.cos(dr)); sy = -(ryl * math.sin(ur) + 5.5 * math.sin(dr))
        ln = rx * 1.15 * L * st["lash"]; ex_, ey_ = sx + sd * ln * math.cos(dr), sy - ln * math.sin(dr)
        p.drawLine(QPointF(sx, sy), QPointF(ex_, ey_))
        if idx == 0 and sd > 0:   # фірмова краплинка на кінці верхньої війки
            vx, vy = sd * math.cos(dr), -math.sin(dr)
            p.save(); p.translate(ex_ + vx * 5, ey_ + vy * 5); p.rotate(math.degrees(math.atan2(vy, vx)))
            p.setPen(QPen(line, 2.2)); p.drawEllipse(QPointF(0, 0), 4.6, 2.7); p.restore()
    p.restore()

def draw_face(p, c, s, f, now):
    st = f.cur; line = QColor(*TH["line"])
    p.save(); p.translate(c); p.scale(s * (1 + .06 * f.bounce * math.sin(now * 18)), s * (1 - .05 * f.bounce * math.sin(now * 18)))
    p.translate(f.gx * 8, f.gy * 5 + st["sy"] * 20 + math.sin(now * 1.6) * 1.1)
    gap, shk = 46 * st["gap"], st["shake"]
    if st["blush"] > .03:   # рум'янець: м'яка пляма + штрихи «////»
        b = clamp(st["blush"], 0, 1); hc = QColor(*TH["hatch"])
        for sd in (-1, 1):
            cx, cy = sd * gap * .98, 28
            p.save(); p.translate(cx, cy); p.scale(1, .46)
            g = QRadialGradient(QPointF(0, 0), 25); c1 = QColor(hc); c1.setAlpha(int(120 * b)); c0 = QColor(hc); c0.setAlpha(0)
            g.setColorAt(0, c1); g.setColorAt(1, c0); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(g)); p.drawEllipse(QPointF(0, 0), 25, 25); p.restore()
            hc2 = QColor(hc); hc2.setAlpha(int(255 * clamp(b * 1.3, 0, 1))); hp = QPen(hc2, 2.2); hp.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(hp)
            for i in range(4): x = cx - 9 + i * 6; p.drawLine(QPointF(x, cy + 4), QPointF(x + 4, cy - 4))
    pen = QPen(line, 5.6); pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    lpen = QPen(line, 4.8); lpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    for sd in (-1, 1):
        draw_eye(p, sd, sd * gap + shk * 1.8 * math.sin(now * 47 + sd), -6 + shk * 1.5 * math.sin(now * 53 + sd * 2), st, f, now, pen, lpen, line)
    if st["tear"] > .05:
        p.setPen(Qt.PenStyle.NoPen)
        for sd in (-1, 1):
            ph = (now * .9 + (.4 if sd > 0 else 0)) % 1
            p.setBrush(QColor(120, 190, 255, int((1 - ph) * clamp(st["tear"], 0, 1) * 230))); p.drawEllipse(QPointF(sd * (gap - 4), 24 + ph * 34), 3.2, 4.8)
    if st["sweat"] > .05:
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(150, 200, 255, int(clamp(st["sweat"], 0, 1) * 220)))
        p.drawEllipse(QPointF(gap + 34, -34 + math.sin(now * 3) * 2), 3, 4.8)
    p.save(); p.translate(f.gx * 3 + st["mx"], f.gy * 2); p.rotate(st["mskew"])   # рот (зсув і нахил — як у рушії)
    my, mw, cv = 32 + st["my"] * 30, 9 * st["mw"] * (1 + f.talk * .15), st["mouth"]
    ms = "line" if f.talk > .3 else f.ms
    mo = clamp(st["mo"] + f.talk * (.28 + .25 * math.sin(now * 17) + .1 * math.sin(now * 29)), 0, 1.2)
    if ms == "dot":
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(line); p.drawEllipse(QPointF(0, my), 4.8, 4.8)
    elif ms == "blob":
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(line)
        for dx, dy, r in ((-4.5, 1, 3.6), (0, -.6, 4.4), (4.5, 1, 3.6)): p.drawEllipse(QPointF(dx, my + dy), r, r * .85)
    elif ms == "cat":
        path = QPainterPath(); path.moveTo(-mw * .95, my - 1); path.quadTo(-mw * .5, my + 9, 0, my - 1); path.quadTo(mw * .5, my + 9, mw * .95, my - 1)
        p.setPen(QPen(line, 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path)
    else:
        path = QPainterPath(); path.moveTo(-mw, my)
        if mo > .12:
            path.quadTo(0, my + cv * 6, mw, my); path.quadTo(0, my + 3 + cv * 3 + mo * 26, -mw, my); path.closeSubpath()
            mf = st["mfill"]; mc = TH["mfill"]; fc_ = QColor(int(lerp(mc[0], line.red(), mf)), int(lerp(mc[1], line.green(), mf)), int(lerp(mc[2], line.blue(), mf)), int(lerp(190, 255, mf)))
            p.setPen(QPen(line, 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)); p.setBrush(fc_)
        else:
            path.quadTo(0, my + cv * 10, mw, my); p.setPen(QPen(line, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
    p.restore()
    p.setPen(QColor(line.red(), line.green(), line.blue(), 190)); p.setBrush(Qt.BrushStyle.NoBrush)
    if f.extra == "z":
        for i in range(3):
            ph = (now * .5 + i / 3) % 1; fnt = ufont(10, 700); fnt.setPixelSize(int(11 + 9 * ph))
            p.setFont(fnt); p.setOpacity(math.sin(math.pi * ph)); p.drawText(QPointF(gap + 26 + ph * 16, -26 - ph * 30), "z")
        p.setOpacity(1)
    elif f.extra == "q":
        p.setFont(ufont(24, 700)); p.drawText(QPointF(gap + 28, -38 + math.sin(now * 3) * 3), "?")
    p.restore()

# ═══════════════════════════ ІНСТРУМЕНТИ МАЛЮВАННЯ: іконки, перемикачі ═══════════════════════════
def _poly(pts):
    path = QPainterPath(); path.moveTo(QPointF(*pts[0]))
    for x, y in pts[1:]: path.lineTo(QPointF(x, y))
    path.closeSubpath(); return path

def draw_icon(p, name, rc, col):
    p.save(); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = min(rc.width(), rc.height()); p.translate(rc.center())
    pen = QPen(col, s * .11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin); p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
    def fill(): p.setPen(Qt.PenStyle.NoPen); p.setBrush(col)
    if name == "gear":
        R, r, hole = s * .5, s * .37, s * .17; path = QPainterPath(); first = True
        for k in range(8):
            a0 = k * math.pi / 4
            for da, rad in ((-.21, r), (-.14, R), (.14, R), (.21, r)):
                pt = QPointF(rad * math.cos(a0 + da), rad * math.sin(a0 + da))
                if first: path.moveTo(pt); first = False
                else: path.lineTo(pt)
        path.closeSubpath(); path.addEllipse(QPointF(0, 0), hole, hole); path.setFillRule(Qt.FillRule.OddEvenFill); fill(); p.drawPath(path)
    elif name == "eye":   # миле «око Лури»: овал, вії, іскорка
        pen.setWidthF(s * .1); p.setPen(pen); p.drawEllipse(QPointF(s * .05, s * .03), s * .21, s * .29)
        for a, ln in ((-62, .2), (-38, .22), (-14, .19)):
            ar = math.radians(a); x0, y0 = -s * .27 * math.cos(ar) - s * .04, s * .03 + s * .02 + s * .3 * math.sin(ar)
            p.drawLine(QPointF(x0, y0), QPointF(x0 - s * ln * math.cos(ar), y0 + s * ln * math.sin(ar)))
        fill(); st_ = QPainterPath(); cx, cy, R, r = s * .05, s * .02, s * .13, s * .035
        for i in range(8):
            a = math.pi * i / 4 - math.pi / 2; rad = R if i % 2 == 0 else r
            (st_.moveTo if i == 0 else st_.lineTo)(cx + rad * math.cos(a), cy + rad * math.sin(a))
        st_.closeSubpath(); p.drawPath(st_)
    elif name == "clip":      # скріпка
        p.rotate(40); p.scale(.82, .82); path = QPainterPath()
        path.moveTo(s * .12, -s * .14); path.lineTo(s * .12, s * .20); path.arcTo(QRectF(-s * .12, s * .08, s * .24, s * .24), 0, -180)
        path.lineTo(-s * .12, -s * .26); path.arcTo(QRectF(-s * .12, -s * .44, s * .36, s * .36), 180, -180)
        path.lineTo(s * .24, s * .26); path.arcTo(QRectF(-s * .24, s * .02, s * .48, s * .48), 0, -180); path.lineTo(-s * .24, -s * .10); p.drawPath(path)
    elif name == "file":      # аркуш із загнутим кутом
        path = QPainterPath(); path.moveTo(-s * .30, -s * .44); path.lineTo(s * .08, -s * .44); path.lineTo(s * .30, -s * .22)
        path.lineTo(s * .30, s * .44); path.lineTo(-s * .30, s * .44); path.closeSubpath(); p.drawPath(path)
        p.drawLine(QPointF(s * .08, -s * .44), QPointF(s * .08, -s * .22)); p.drawLine(QPointF(s * .08, -s * .22), QPointF(s * .30, -s * .22))
    elif name == "mic":      # мікрофон: капсула, підставка-дуга, ніжка, основа
        path = QPainterPath(); path.addRoundedRect(QRectF(-s * .11, -s * .38, s * .22, s * .40), s * .11, s * .11)
        p.drawPath(path)
        box = QRectF(-s * .22, -s * .20, s * .44, s * .44)          # нижня половина еліпса — «підставка»
        arc = QPainterPath(); arc.arcMoveTo(box, 180 * 16); arc.arcTo(box, 180 * 16, 180 * 16)
        p.drawPath(arc)
        p.drawLine(QPointF(0, s * .24), QPointF(0, s * .38))
        p.drawLine(QPointF(-s * .13, s * .38), QPointF(s * .13, s * .38))
    elif name == "back": p.drawLine(QPointF(s * .12, -s * .3), QPointF(-s * .18, 0)); p.drawLine(QPointF(-s * .18, 0), QPointF(s * .12, s * .3))
    elif name == "send":
        path = QPainterPath(); path.moveTo(-s * .46, -s * .38); path.lineTo(s * .5, 0); path.lineTo(-s * .46, s * .38); path.lineTo(-s * .24, 0); path.closeSubpath(); fill(); p.drawPath(path)
    elif name == "stop":
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(col); p.drawRoundedRect(QRectF(-s * .34, -s * .34, s * .68, s * .68), s * .17, s * .17)
    elif name == "close": p.drawLine(QPointF(-s * .27, -s * .27), QPointF(s * .27, s * .27)); p.drawLine(QPointF(-s * .27, s * .27), QPointF(s * .27, -s * .27))
    elif name == "play":
        fill(); q = s * .26; p.drawPath(_poly([(-q * .7, -q * 1.15), (q * 1.15, 0), (-q * .7, q * 1.15)]))
    elif name == "pause":
        fill(); q = s * .26; p.drawRoundedRect(QRectF(-q * 1.0, -q * 1.1, q * .78, q * 2.2), 1.5, 1.5); p.drawRoundedRect(QRectF(q * .22, -q * 1.1, q * .78, q * 2.2), 1.5, 1.5)
    elif name in ("prev", "next"):
        fill(); q = s * .24; d = -1 if name == "prev" else 1
        p.drawPath(_poly([(-d * q * .9 + d * q * 1.5, -q * 1.1), (-d * q * .9 - d * q * .1, 0), (-d * q * .9 + d * q * 1.5, q * 1.1)]))
        p.drawRect(QRectF(d * q * 1.1 - q * .22, -q * 1.1, q * .44, q * 2.2))
    elif name == "maxi":
        r_ = s * .34; p.drawRoundedRect(QRectF(-r_, -r_, 2 * r_, 2 * r_), s * .08, s * .08)
    elif name == "restore":
        r_ = s * .27; p.drawRoundedRect(QRectF(-r_ - s * .06, -r_ + s * .06, 2 * r_, 2 * r_), s * .07, s * .07)
        p.drawPolyline([QPointF(-r_ + s * .0, -r_ + s * .06 - s * .0), QPointF(-r_ + s * .0 + s * .12, -r_ - s * .06), QPointF(r_ + s * .06, -r_ - s * .06), QPointF(r_ + s * .06, r_ - s * .06 - s * .12), QPointF(r_ - s * .06, r_ - s * .06 - s * .12)])
    elif name == "min": p.drawLine(QPointF(-s * .3, s * .08), QPointF(s * .3, s * .08))
    elif name == "more":
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(col)
        for x in (-s*.28, 0, s*.28): p.drawEllipse(QPointF(x,0),s*.075,s*.075)
    elif name == "menu":      # три риски
        for k in (-.22, 0, .22): p.drawLine(QPointF(-s * .3, k * s), QPointF(s * .3, k * s))
    elif name == "sun":
        p.drawEllipse(QPointF(0, 0), s * .2, s * .2)
        for k in range(8):
            a = k * math.pi / 4; p.drawLine(QPointF(math.cos(a) * s * .32, math.sin(a) * s * .32), QPointF(math.cos(a) * s * .47, math.sin(a) * s * .47))
    elif name == "copy":     # два аркуші: задній виглядає з-під переднього
        front = QRectF(-s * .10, -s * .08, s * .42, s * .48); back = QRectF(-s * .32, -s * .40, s * .42, s * .48)
        keep = QPainterPath(); keep.addRect(QRectF(-s, -s, 2 * s, 2 * s)); hole = QPainterPath(); hole.addRoundedRect(front.adjusted(-s * .07, -s * .07, s * .07, s * .07), s * .09, s * .09)
        p.save(); p.setClipPath(keep.subtracted(hole)); p.drawRoundedRect(back, s * .08, s * .08); p.restore(); p.drawRoundedRect(front, s * .08, s * .08)
    elif name == "check": p.drawPolyline([QPointF(-s * .28, s * .02), QPointF(-s * .08, s * .24), QPointF(s * .3, -s * .22)])
    elif name == "down":
        p.drawPolyline([QPointF(-s * .26, -s * .12), QPointF(0, s * .14), QPointF(s * .26, -s * .12)]); p.drawLine(QPointF(-s * .22, s * .32), QPointF(s * .22, s * .32))
    elif name == "web":      # павутина: промені + кільця з прогинами між ними
        pen.setWidthF(max(1.0, s * .07)); p.setPen(pen); R = s * .47; n = 7; angs = [-math.pi / 2 + k * 2 * math.pi / n for k in range(n)]
        for a in angs: p.drawLine(QPointF(0, 0), QPointF(R * math.cos(a), R * math.sin(a)))
        for rr in (.30, .60, .92):
            path = QPainterPath()
            for k in range(n + 1):
                a = angs[k % n]; pt = QPointF(R * rr * math.cos(a), R * rr * math.sin(a))
                if k == 0: path.moveTo(pt)
                else:
                    am = angs[k - 1] + math.pi / n; path.quadTo(QPointF(R * rr * .80 * math.cos(am), R * rr * .80 * math.sin(am)), pt)
            p.drawPath(path)
    elif name == "moon":
        a = QPainterPath(); a.addEllipse(QPointF(0, 0), s * .4, s * .4); b = QPainterPath(); b.addEllipse(QPointF(s * .2, -s * .12), s * .35, s * .35)
        fill(); p.drawPath(a.subtracted(b))
    p.restore()

class IconButton(QPushButton):
    def __init__(self, icon, parent=None, checkable=False):
        super().__init__(parent); self.icon_name = icon; self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.setFlat(True); self.accent = False
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        on = self.isChecked() or self.accent
        glow = float(getattr(self, "glow", 0) or 0)
        bg = QColor(TH["acc"]) if on else QColor(*(TH["btnh"] if self.underMouse() else TH["btn"]))
        if getattr(self, "danger", False) and self.underMouse(): bg = QColor(229, 72, 77)
        if glow > 0:              # мікрофон слухає: кнопка світиться
            bg = QColor(TH["acc"]); bg.setAlphaF(max(.45, min(1.0, .55 + glow * .45)))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(bg); p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        col = QColor("#ffffff") if (on or (getattr(self, "danger", False) and self.underMouse())) else QColor(*TH["icon"]); ih = r.height() * (.6 if self.icon_name == "eye" else .52)
        draw_icon(p, self.icon_name, QRectF(r.center().x() - ih / 2, r.center().y() - ih / 2, ih, ih), col)

class Switch(QWidget):
    toggled = pyqtSignal(bool)
    def __init__(self, on=False):
        super().__init__(); self.on = on; self.k = 1.0 if on else 0.0; self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.t = QTimer(self); self.t.timeout.connect(self._step)
    def set_on(self, v): self.on = bool(v); self.t.start(16)
    def mousePressEvent(self, e): self.on = not self.on; self.t.start(16); self.toggled.emit(self.on)
    def _step(self):
        tg = 1.0 if self.on else 0.0; self.k += (tg - self.k) * .35
        if abs(tg - self.k) < .01: self.k = tg; self.t.stop()
        self.update()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        off, on = QColor(*TH["btnh"]), QColor(TH["acc"])
        c = QColor(int(lerp(off.red(), on.red(), self.k)), int(lerp(off.green(), on.green(), self.k)), int(lerp(off.blue(), on.blue(), self.k)), int(lerp(off.alpha(), 255, self.k)))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(c); p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setBrush(QColor("#ffffff")); p.drawEllipse(QPointF(lerp(r.left() + 12, r.right() - 12, self.k), r.center().y()), 9, 9)

class ThresholdSlider(QWidget):
    """Повзунок порогу голосу: 0 = авто; смужка під ним показує поточний рівень мікрофона, тож видно, де ставити поріг."""
    changed = pyqtSignal(float)
    MAXV = 0.10
    def __init__(self, v=0.0):
        super().__init__(); self.v = float(v or 0.0); self.level = 0.0; self._drag = False
        self.setFixedHeight(40); self.setMinimumWidth(120); self.setCursor(Qt.CursorShape.PointingHandCursor); self.setMouseTracking(True)
    def value(self): return self.v
    def setValue(self, v): self.v = max(0.0, min(self.MAXV, float(v or 0.0))); self.update()
    def set_level(self, lvl):
        lvl = max(0.0, min(self.MAXV, float(lvl or 0.0)))
        if abs(lvl - self.level) > 0.0005: self.level = lvl; self.update()
    def _x(self, v): return 10 + (self.width() - 20) * (v / self.MAXV)
    def _from_x(self, x): return max(0.0, min(self.MAXV, (x - 10) / max(1, self.width() - 20) * self.MAXV))
    def mousePressEvent(self, e): self._drag = True; self._set(e.position().x())
    def mouseMoveEvent(self, e):
        if self._drag: self._set(e.position().x())
    def mouseReleaseEvent(self, e): self._drag = False; self.changed.emit(self.v)
    def _set(self, x):
        v = round(self._from_x(x), 3); self.v = 0.0 if v < 0.002 else v; self.update()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); acc = QColor(TH["acc"]); w = self.width()
        # рівень мікрофона
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(*TH["btn"])); p.drawRoundedRect(QRectF(10, 28, w - 20, 6), 3, 3)
        if self.level > 0:
            lv = QColor(60, 200, 120) if self.level >= self.v else QColor(150, 150, 150); p.setBrush(lv); p.drawRoundedRect(QRectF(10, 28, max(3, self._x(self.level) - 10), 6), 3, 3)
        # доріжка + заповнення
        p.setBrush(QColor(*TH["btnh"])); p.drawRoundedRect(QRectF(10, 11, w - 20, 6), 3, 3)
        if self.v > 0: p.setBrush(acc); p.drawRoundedRect(QRectF(10, 11, self._x(self.v) - 10, 6), 3, 3)
        hx = self._x(self.v); p.setBrush(QColor("#ffffff")); p.setPen(QPen(acc, 2)); p.drawEllipse(QPointF(hx, 14), 8, 8)

class Segmented(QWidget):
    """Ковзний перемикач-сегмент (замість хмаринки/комп'ютера)."""
    changed = pyqtSignal(int)
    def __init__(self, items, idx=0, h=30):
        super().__init__(); self.items, self.idx, self.k = items, idx, float(idx); self.setFixedHeight(h)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.t = QTimer(self); self.t.timeout.connect(self._step)
    def set_index(self, i, emit=False):
        if i == self.idx: return
        self.idx = i; self.t.start(16)
        if emit: self.changed.emit(i)
    def _step(self):
        self.k += (self.idx - self.k) * .3
        if abs(self.idx - self.k) < .01: self.k = float(self.idx); self.t.stop()
        self.update()
    def mousePressEvent(self, e):
        i = int(clamp(e.position().x() // (self.width() / len(self.items)), 0, len(self.items) - 1))
        if i != self.idx: self.set_index(i, True)
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(*TH["btn"])); p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        sw = r.width() / len(self.items); hl = QRectF(r.x() + self.k * sw + 2.5, r.y() + 2.5, sw - 5, r.height() - 5)
        p.setBrush(QColor(TH["acc"])); p.drawRoundedRect(hl, hl.height() / 2, hl.height() / 2)
        base = 10 if len(self.items) > 2 else 12
        for i, t in enumerate(self.items):
            sz = base                                    # довгий підпис — зменшуємо шрифт, а не обрізаємо
            while sz > 7 and QFontMetrics(ufont(sz, 700)).horizontalAdvance(t) > sw - 12: sz -= 1
            p.setFont(ufont(sz, 700))
            if QFontMetrics(ufont(sz, 700)).horizontalAdvance(t) > sw - 8:
                t = QFontMetrics(ufont(sz, 700)).elidedText(t, Qt.TextElideMode.ElideRight, int(sw - 8))
            sel = 1 - clamp(abs(self.k - i), 0, 1); c = QColor(*TH["icon"]); w = QColor("#ffffff")
            p.setPen(QColor(int(lerp(c.red(), 255, sel)), int(lerp(c.green(), 255, sel)), int(lerp(c.blue(), 255, sel)), int(lerp(170, 255, sel))))
            p.drawText(QRectF(r.x() + i * sw, r.y(), sw, r.height()), Qt.AlignmentFlag.AlignCenter, t)

class EdgeGrip(QWidget):
    """Невидима смужка по краю вікна: тягнеш — вікно міняє розмір (системний resize, зі «снапом»)."""
    CUR = {Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor, Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
           Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor, Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor}
    def __init__(self, win, edges):
        super().__init__(win); self.win = win; self.edges = edges
        c = self.CUR.get(edges)
        if c is None:
            diag = (edges == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge)) or (edges == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge))
            c = Qt.CursorShape.SizeFDiagCursor if diag else Qt.CursorShape.SizeBDiagCursor
        self.setCursor(c)
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.win.windowHandle() is not None:
            self.win.windowHandle().startSystemResize(self.edges)

class Scrim(QWidget):
    """Затемнення основного екрана, коли поверх нього виїжджає плеєр чи календар."""
    def __init__(self, win):
        super().__init__(win); self.win = win; self._a = 0.0; self.hide()
    def getA(self): return self._a
    def setA(self, v): self._a = float(v); self.update()
    a = pyqtProperty(float, getA, setA)
    def paintEvent(self, _):
        if self._a > .002: QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, int(165 * self._a)))
    def mousePressEvent(self, e): self.win.close_overlays()

def _ignored_hfw():
    """Політика «не розтягувати вікно по ширині», але з урахуванням переносу рядків (інакше підписи обрізаються)."""
    sp = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred); sp.setHeightForWidth(True); return sp

def plugin_qss():
    """Стиль для вікон і форм плагінів — в кольорах поточної теми."""
    a = TH["acc"]
    return f"""QWidget{{background:{rgba(TH['bg0'])};color:{TH['fg']}}}
QLineEdit,QTextEdit,QPlainTextEdit,QComboBox,QSpinBox,QDoubleSpinBox,QListWidget{{background:{rgba(TH['btn'])};color:{TH['fg']};border:1px solid {a};border-radius:8px;padding:6px 10px;selection-background-color:{a};selection-color:#fff}}
QPushButton{{background:{rgba(TH['btn'])};color:{TH['fg']};border:1px solid {a};border-radius:10px;padding:7px 14px}}
QPushButton:hover{{background:{a};color:#fff}}
QLabel{{background:transparent}}
QScrollBar:vertical{{background:transparent;width:10px;margin:4px 1px}}QScrollBar::handle:vertical{{background:{rgba((*QColor(a).getRgb()[:3], 120))};border-radius:4px;margin:0 2px;min-height:30px}}
QScrollBar::add-line,QScrollBar::sub-line{{height:0;width:0}}"""

class PluginWindow(QWidget):
    """Окреме вікно панелі плагіна."""
    def __init__(self, title, factory, parent=None):
        super().__init__(parent, Qt.WindowType.Window); self.setWindowTitle(title); self.setStyleSheet(plugin_qss()); self.resize(560, 640)
        l = QVBoxLayout(self); l.setContentsMargins(10, 10, 10, 10); l.addWidget(factory(self))

class PluginsPage(QWidget):
    """Друга сторінка налаштувань: плагіни (картки з вимикачем, дозволами, налаштуваннями й діями)."""
    def __init__(self, app):
        super().__init__(); self.app = app; self._wins = {}; self._open_cfg = set()
        self.setSizePolicy(_ignored_hfw())       # широкий вміст не розтягує вікно
        self.v = QVBoxLayout(self); self.v.setContentsMargins(0, 0, 0, 0); self.v.setSpacing(12)
        top = QFrame(); top.setObjectName("card"); tl = QVBoxLayout(top); tl.setContentsMargins(14, 12, 14, 14); tl.setSpacing(8)
        t = QLabel(T("Плагіни")); t.setObjectName("ctitle"); tl.addWidget(t)
        info = QLabel(T("Плагін — це папка з manifest.json і main.py, що розширює Луру: нові інструменти для ШІ, команди, вікна, ноди, клавіші. Як створити — файл SKILLS.md.")); info.setWordWrap(True); info.setObjectName("clab"); tl.addWidget(info)
        g = QGridLayout(); g.setSpacing(6)
        for i, (txt, fn) in enumerate(((T("Оновити"), self.reload), (T("Встановити з ZIP"), self.install), (T("Створити шаблон"), self.template), (T("Відкрити папку"), self.open_dir))):
            b = QPushButton(txt); b.setObjectName("browse"); b.setMinimumHeight(32); b.setCursor(Qt.CursorShape.PointingHandCursor); b.clicked.connect(fn); g.addWidget(b, i // 2, i % 2)
        tl.addLayout(g); self.v.addWidget(top)
        self.box = QVBoxLayout(); self.box.setSpacing(12); self.v.addLayout(self.box)
        self.empty = QLabel(T("Плагінів ще немає. Натисни «Створити шаблон» або встанови готовий ZIP.")); self.empty.setWordWrap(True); self.empty.setObjectName("clab"); self.v.addWidget(self.empty)
        self.refresh()
    def host(self): return self.app.plugins
    def reload(self):
        if self.host(): self.host().reload(); self.refresh()
    def install(self):
        fn, _ = QFileDialog.getOpenFileName(self, T("Встановити з ZIP"), "", "ZIP (*.zip)")
        if not fn or not self.host(): return
        try: self.host().install_zip(Path(fn)); self.host().discover(); self.refresh(); self.app.flash_status(T("Плагін встановлено — увімкни його перемикачем"), 4000)
        except Exception as ex: QMessageBox.warning(self, "Lura", str(ex))
    def template(self):
        name, ok = QInputDialog.getText(self, T("Створити шаблон"), T("Назва плагіна:"))
        if not ok or not name.strip() or not self.host(): return
        try: f = self.host().create_template(name.strip()); self.host().discover(); self.refresh(); QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))
        except Exception as ex: QMessageBox.warning(self, "Lura", str(ex))
    def open_dir(self): SKILLS_DIR.mkdir(parents=True, exist_ok=True); QDesktopServices.openUrl(QUrl.fromLocalFile(str(SKILLS_DIR)))
    def refresh(self):
        h = self.host()
        while self.box.count():
            it = self.box.takeAt(0); w_ = it.widget()
            if w_ is not None: w_.hide(); w_.setParent(None); w_.deleteLater()        # інакше старі картки лишаються «привидами» поверх нових
        infos = h.discover() if h else []
        self.empty.setVisible(not infos)
        for info in infos: self.box.addWidget(self.card(info))
        QTimer.singleShot(0, lambda: self.parent() and hasattr(self.window(), "settings") and None)
        sp = getattr(self.app, "settings", None)
        if sp is not None: QTimer.singleShot(0, sp.fit_content)
    def card(self, info):
        h = self.host(); f = QFrame(); f.setObjectName("card"); v = QVBoxLayout(f); v.setContentsMargins(14, 12, 14, 14); v.setSpacing(8)
        head = QHBoxLayout(); head.setSpacing(10)
        av = QLabel((info.title(LANG) or "?")[:1].upper()); av.setFixedSize(38, 38); av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setStyleSheet(f"background:{TH['acc']};color:#fff;border-radius:19px;font-weight:800;font-size:17px")
        tt = QLabel(f"<b>{PL.localized(info.name, LANG) or info.id}</b><br><span style='color:#9aa0aa;font-size:11px'>v{info.version}{(' · ' + info.author) if info.author else ''}</span>"); tt.setTextFormat(Qt.TextFormat.RichText); tt.setWordWrap(True)
        sw = Switch(bool(info.enabled)); sw.toggled.connect(lambda on, i=info: (h.set_enabled(i, on), QTimer.singleShot(0, self.refresh)))
        head.addWidget(av); head.addWidget(tt, 1); head.addWidget(sw); v.addLayout(head)
        d = QLabel(PL.localized(info.description, LANG)); d.setWordWrap(True); d.setObjectName("clab"); v.addWidget(d)
        if info.tools or info.command or info.author_mode == "manual":
            mr = QHBoxLayout(); mr.setSpacing(8); ml = QLabel(T("Режим інструментів")); ml.setObjectName("clab"); mr.addWidget(ml, 1)
            seg = Segmented([T("Автоматично"), T("За командою")], 1 if info.mode == "manual" else 0, 28); seg.setFixedWidth(230)
            seg.changed.connect(lambda i, inf=info: (h.set_mode(inf, "manual" if i == 1 else "auto"), QTimer.singleShot(0, self.refresh))); mr.addWidget(seg); v.addLayout(mr)
            cmd = h.effective_command(info)
            hint = (T("Автоматично: Лура сама користується інструментами, коли це потрібно.") if info.mode == "auto" else T("За командою: інструменти вмикаються лише після виклику в чаті."))
            if cmd: hint += "  " + T("Команда виклику:") + f" /{cmd}"
            if info.author_mode != info.mode: hint += "  (" + T("автор радить") + ": " + (T("автоматично") if info.author_mode == "auto" else T("за командою")) + ")"
            hl = QLabel(hint); hl.setWordWrap(True); hl.setObjectName("clab"); v.addWidget(hl)
        chips = " ".join(f"<span style='background:rgba(127,127,127,.25)'>&nbsp;{p}&nbsp;</span>" for p in info.permissions)
        if chips: c = QLabel(chips); c.setTextFormat(Qt.TextFormat.RichText); c.setWordWrap(True); c.setToolTip("\n".join(f"{p}: {PL.localized(PL.PERM_TEXT[p], LANG)}" for p in info.permissions)); v.addWidget(c)
        if info.loaded: st = f"<span style='color:#3cc878'>● {T('працює')}</span>"
        elif info.error: st = f"<span style='color:#e5484d'>● {info.error[:240]}</span>"
        elif not info.enabled: st = f"<span style='color:#9aa0aa'>● {T('вимкнено')}</span>"
        else: st = f"<span style='color:#e0a030'>● {T('потрібне підтвердження')}</span>"
        sl = QLabel(st); sl.setTextFormat(Qt.TextFormat.RichText); sl.setWordWrap(True); v.addWidget(sl)
        if not info.loaded and info.enabled and not info.error:
            ab = QPushButton(T("Підтвердити і запустити")); ab.setObjectName("browse"); ab.setMinimumHeight(34)
            ab.clicked.connect(lambda _=False, i=info: (h.load(i, ask=True), self.refresh())); v.addWidget(ab)
        if info.loaded:
            row = QGridLayout(); row.setSpacing(6); n = 0
            for slot, title, factory in info.panels:
                b = QPushButton(T("Відкрити") + ": " + PL.localized(title, LANG)); b.setObjectName("browse"); b.clicked.connect(lambda _=False, i=info, t=title, fa=factory, sl=slot: self.open_panel(i, t, fa, sl)); row.addWidget(b, n // 2, n % 2); n += 1
            for title, cb in info.actions:
                b = QPushButton(PL.localized(title, LANG)); b.setObjectName("browse"); b.clicked.connect(lambda _=False, i=info, c=cb: h._safe(i, c)); row.addWidget(b, n // 2, n % 2); n += 1
            if info.settings is not None:
                b = QPushButton(T("Налаштування")); b.setObjectName("browse"); b.setCheckable(True); b.setChecked(info.id in self._open_cfg); row.addWidget(b, n // 2, n % 2); n += 1
                form = self.settings_form(info); form.setVisible(b.isChecked())
                b.toggled.connect(lambda on, i=info, fm=form: ((self._open_cfg.add(i.id) if on else self._open_cfg.discard(i.id)), fm.setVisible(on), self.app.settings.fit_content()))
                v.addLayout(row); v.addWidget(form)
            else: v.addLayout(row)
            if info.logs:
                lb = QPushButton(T("Журнал")); lb.setObjectName("browse"); lb.clicked.connect(lambda _=False, i=info: QMessageBox.information(self, i.id, "\n".join(i.logs[-40:]))); v.addWidget(lb)
        return f
    def open_panel(self, info, title, factory, slot="window"):
        if slot in ("left", "right") and self.app.open_plugin_dock(info, slot, title, factory):
            sp = getattr(self.app, "settings", None); self.app.close_settings() if getattr(self.app, "settings_open", False) else None; return
        key = (info.id, PL.localized(title, LANG)); w = self._wins.get(key)
        if w is None or not w.isVisible():
            try: w = PluginWindow(PL.localized(title, LANG), factory); self._wins[key] = w
            except Exception as ex: info.error = f"{type(ex).__name__}: {ex}"; self.refresh(); return
        w.show(); w.raise_(); w.activateWindow()
    def settings_form(self, info):
        """Форма налаштувань: за схемою або власним віджетом плагіна."""
        sch = info.settings
        if callable(sch):
            try: return sch(self)
            except Exception as ex: return QLabel(f"{type(ex).__name__}: {ex}")
        w = QWidget(); w.setSizePolicy(_ignored_hfw()); l = QVBoxLayout(w); l.setContentsMargins(0, 4, 0, 0); l.setSpacing(8); cfg = info.api.config
        for it in sch:
            key, typ = it.get("key", ""), it.get("type", "text"); lab = PL.localized(it.get("label", key), LANG)
            cur = cfg.get(key, it.get("default"))
            if typ == "info": q = QLabel(lab); q.setWordWrap(True); q.setObjectName("clab"); l.addWidget(q); continue
            if typ == "button":
                b = QPushButton(lab); b.setObjectName("browse"); b.clicked.connect(lambda _=False, i=info, c=it.get("action"): c and self.host()._safe(i, c)); l.addWidget(b); continue
            q = QLabel(lab); q.setWordWrap(True); q.setObjectName("clab")
            if typ == "bool":
                sw = Switch(bool(cur)); sw.toggled.connect(lambda v_, k=key: cfg.set(k, v_)); r = QWidget(); rl = QHBoxLayout(r); rl.setContentsMargins(0, 0, 0, 0); rl.addWidget(q, 1); rl.addWidget(sw); l.addWidget(r); continue
            l.addWidget(q)
            if typ == "choice":
                dd = Dropdown(); ch = it.get("choices") or []
                for c_ in ch: dd.addItem(PL.localized(c_[1], LANG) if isinstance(c_, (list, tuple)) else str(c_), c_[0] if isinstance(c_, (list, tuple)) else c_)
                k_ = dd.findData(cur); dd.setCurrentIndex(k_ if k_ >= 0 else 0); dd.currentIndexChanged.connect(lambda _x, k=key, d_=dd: cfg.set(k, d_.currentData())); l.addWidget(dd)
            else:
                e = QLineEdit("" if cur is None else str(cur)); e.setPlaceholderText(PL.localized(it.get("hint", ""), LANG))
                if typ == "password": e.setEchoMode(QLineEdit.EchoMode.Password)
                def save(k=key, e=e, t=typ):
                    v_ = e.text().strip()
                    if t == "number":
                        try: v_ = float(v_.replace(",", ".")) if v_ else 0
                        except ValueError: return
                    cfg.set(k, v_)
                e.editingFinished.connect(save)
                if typ == "path":
                    r = QWidget(); rl = QHBoxLayout(r); rl.setContentsMargins(0, 0, 0, 0); b = QPushButton("…"); b.setObjectName("browse"); b.setFixedSize(36, 32)
                    b.clicked.connect(lambda _=False, e=e, s_=save: (lambda fn: (fn and e.setText(fn), s_()))(QFileDialog.getOpenFileName(self, "", e.text())[0])); rl.addWidget(e, 1); rl.addWidget(b); l.addWidget(r)
                else: l.addWidget(e)
        return w

class SectionPills(QWidget):
    """Вибір розділу налаштувань: таблетки, що переносяться на кілька рядків. API як у Dropdown."""
    currentIndexChanged = pyqtSignal(int)
    H, GAP, PAD = 32, 7, 13
    def __init__(self):
        super().__init__(); self._items = []; self._i = 0; self._hover = -1; self._rects = []
        self.setMouseTracking(True); self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    def addItem(self, text, data=None): self._items.append((text, data)); self._relayout()
    def clear(self): self._items = []; self._i = 0; self._relayout()
    def findData(self, d):
        for i, (_t, v) in enumerate(self._items):
            if v == d: return i
        return -1
    def itemData(self, i): return self._items[i][1] if 0 <= i < len(self._items) else None
    def currentIndex(self): return self._i
    def setCurrentIndex(self, i):
        if 0 <= i < len(self._items) and i != self._i:
            self._i = i; self.update(); self.currentIndexChanged.emit(i)
    def _font(self): return ufont(10, 600)
    def _layout(self, width):
        fm = QFontMetrics(self._font()); rects = []; x = y = 0
        for t, _d in self._items:
            w = min(fm.horizontalAdvance(t) + 2 * self.PAD, max(60, width))
            if x and x + w > width: x = 0; y += self.H + self.GAP
            rects.append(QRectF(x, y, w, self.H)); x += w + self.GAP
        return rects, (y + self.H if rects else 0)
    def _relayout(self):
        self._rects, h = self._layout(max(self.width(), 120)); self.setFixedHeight(max(h, self.H)); self.update()
    def resizeEvent(self, e): super().resizeEvent(e); self._relayout()
    def sizeHint(self): return QSize(200, self.H)
    def minimumSizeHint(self): return QSize(80, self.H)
    def _at(self, pos):
        for i, r in enumerate(self._rects):
            if r.contains(QPointF(pos)): return i
        return -1
    def mouseMoveEvent(self, e):
        i = self._at(e.position())
        if i != self._hover: self._hover = i; self.update()
    def leaveEvent(self, e): self._hover = -1; self.update()
    def mousePressEvent(self, e):
        i = self._at(e.position())
        if i >= 0: self.setCurrentIndex(i)
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setFont(self._font())
        fm = QFontMetrics(self._font()); acc = QColor(TH["acc"])
        for i, (t, _d) in enumerate(self._items):
            if i >= len(self._rects): break
            r = self._rects[i].adjusted(.5, .5, -.5, -.5); sel = i == self._i
            if sel:
                g = QLinearGradient(r.topLeft(), r.bottomRight()); g.setColorAt(0, acc.lighter(112)); g.setColorAt(1, acc)
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(g)
            else:
                bg = QColor(*TH["btn"]); 
                if i == self._hover: bg = QColor(acc.red(), acc.green(), acc.blue(), 70)
                p.setBrush(bg); p.setPen(QPen(QColor(acc.red(), acc.green(), acc.blue(), 90 if i == self._hover else 45), 1))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            p.setPen(QColor("#ffffff") if sel else QColor(*TH["icon"]))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, fm.elidedText(t, Qt.TextElideMode.ElideRight, int(r.width() - 10)))

# ═══════════════════════════ ЕМОДЗІ як у Telegram (картинки) ═══════════════════════════
EM_RE = re.compile("(?:[\U0001F1E6-\U0001F1FF]{2}|[#*0-9]\uFE0F?\u20E3|[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B05-\u2B07\u2B1B\u2B1C\u2B50\u2B55"
                   "\u2934\u2935\u2194-\u2199\u21A9\u21AA\u231A\u231B\u2328\u23CF\u23E9-\u23F3\u23F8-\u23FA\u24C2\u25AA\u25AB\u25B6\u25C0\u25FB-\u25FE"
                   "\u2139\u203C\u2049\u3030\u303D\u3297\u3299][\uFE0F\U0001F3FB-\U0001F3FF]?"
                   "(?:\u200D[\U0001F300-\U0001FAFF\u2600-\u27BF\u2640\u2642\u2764][\uFE0F\U0001F3FB-\U0001F3FF]?)*)")
ONLY_EMO = re.compile("^(?:" + EM_RE.pattern + r"\s*){1,3}$")
EMOJI_SETS = {   # apple — як у Telegram Desktop; кеш у ~/.lura/emoji/<набір>/
 "apple": ["https://raw.githubusercontent.com/iamcal/emoji-data/master/img-apple-64/{code}.png",
           "https://cdn.jsdelivr.net/npm/emoji-datasource-apple@15.1.2/img/apple/64/{code}.png"],
 "twemoji": ["https://raw.githubusercontent.com/jdecked/twemoji/main/assets/72x72/{code}.png",
             "https://cdn.jsdelivr.net/gh/jdecked/twemoji@latest/assets/72x72/{code}.png"]}
EMOJI_SET = "apple"; EMO_FAIL, EMO_PEND = set(), set()
class EmoSig(QObject): ready = pyqtSignal()
EMO_SIG = None
def emoji_key(seq): return "-".join(c for c in (f"{ord(ch):x}" for ch in seq) if c != "fe0f")
def emoji_path(key): return EMO_DIR / EMOJI_SET / f"{key}.png"
def fetch_emoji(seq):
    key = emoji_key(seq)
    try:
        raw = "-".join(f"{ord(ch):x}" for ch in seq)
        cands = list(dict.fromkeys([key, raw, key + "-fe0f"]))
        if EMOJI_SET == "twemoji": cands = [raw if "200d" in raw else key]
        (EMO_DIR / EMOJI_SET).mkdir(parents=True, exist_ok=True); ok = False
        for url in EMOJI_SETS[EMOJI_SET]:
            for cd in cands:
                try:
                    r = requests.get(url.format(code=cd), timeout=8, headers=UA)
                    if r.status_code == 200 and r.content[:4] == b"\x89PNG": emoji_path(key).write_bytes(r.content); ok = True; break
                except Exception: break
            if ok: break
        if not ok: EMO_FAIL.add(key)
    finally:
        EMO_PEND.discard(key)
        if EMO_SIG is not None: EMO_SIG.ready.emit()
class Chevron(QWidget):
    """«Гачечок» комбобокса — маленька стрілка вниз у кольорі емоції."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(T("Показати список"))
    def mousePressEvent(self, e):
        combo = self.parent()
        if isinstance(combo, QComboBox): combo.showPopup()   # натискання на гачечок відкриває список
        e.accept()
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = TH.get("acc") or "#ff86bd"
        c = col if isinstance(col, QColor) else QColor(str(col))
        pen = QPen(c); pen.setWidthF(1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        p.drawLine(QPointF(cx - 4.2, cy - 2.1), QPointF(cx, cy + 2.4))
        p.drawLine(QPointF(cx, cy + 2.4), QPointF(cx + 4.2, cy - 2.1))
        p.end()

class _NoCompleter:
    def setCompletionMode(self, *a): pass

class Dropdown(QWidget):
    """Випадаючий список без системного popup-вікна: список — звичайний дочірній віджет вікна Лури.
    Системний QComboBox-popup закривався одразу після відкриття (відпускання миші лягало поза списком)."""
    currentIndexChanged = pyqtSignal(int)
    H = 38
    def __init__(self, editable=False, parent=None):
        super().__init__(parent)
        self._items, self._idx, self._open, self._edit, self._list, self._hover = [], -1, False, None, None, False
        self.setFixedHeight(self.H); self.setCursor(Qt.CursorShape.PointingHandCursor); self.setMouseTracking(True)
        from PyQt6.QtWidgets import QSizePolicy
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if editable: self.setEditable(True)
    def minimumSizeHint(self): return QSize(100, self.H)      # список може стискатися у вузькому вікні, текст усередині скорочується
    def sizeHint(self):
        """Розмір за замовчуванням: без нього список у рядку налаштувань стискається до нуля,
        і рядки «Мова» та «Сервіс API» лишаються порожніми."""
        w = 200
        for t, _d in self._items:
            w = max(w, self.fontMetrics().horizontalAdvance(t) + 60)
        return QSize(min(w, 420), self.H)
    # --- сумісність із QComboBox
    def setEditable(self, on):
        if on and self._edit is None:
            self._edit = QLineEdit(self); self._edit.setFrame(False)
            self._edit.setStyleSheet("QLineEdit{background:transparent;border:none;padding:0 4px}")
            self._edit.textEdited.connect(self._typed); self._edit.setCursor(Qt.CursorShape.IBeamCursor); self._place(); self._edit.show()
    def lineEdit(self): return self._edit
    def completer(self): return _NoCompleter()
    def setCompleter(self, c): pass
    def setInsertPolicy(self, p): pass
    def addItem(self, text, data=None): self._items.append((str(text), data)); self.update()
    def addItems(self, texts):
        for x in texts: self._items.append((str(x), None))
        self.update()
    def clear(self):
        self._items, self._idx = [], -1
        if self._edit is not None: self._edit.clear()
        self.update()
    def count(self): return len(self._items)
    def itemText(self, i): return self._items[i][0] if 0 <= i < len(self._items) else ""
    def itemData(self, i): return self._items[i][1] if 0 <= i < len(self._items) else None
    def currentIndex(self): return self._idx
    def currentText(self):
        if self._edit is not None: return self._edit.text()
        return self.itemText(self._idx)
    def currentData(self): return self.itemData(self._idx)
    def findData(self, d): return next((i for i, (_t, x) in enumerate(self._items) if x == d), -1)
    def findText(self, s): return next((i for i, (x, _d) in enumerate(self._items) if x == s), -1)
    def setCurrentIndex(self, i):
        if not (0 <= i < len(self._items)): return
        old, self._idx = self._idx, i
        if self._edit is not None:
            # у полі показуємо «чисте» значення (id моделі), а не підпис із позначкою 👁
            txt, data = self._items[i]
            self._edit.setText(str(data) if (data is not None and str(data) != "") else txt)
        self.update()
        if old != i: self.currentIndexChanged.emit(i)
    def currentValue(self):
        """Справжнє значення вибраного пункту (для моделі — її id, без позначок 👁).
        Якщо користувач надрукував своє — повертається надруковане."""
        if self._edit is not None:
            txt = self._edit.text().strip()
            if 0 <= self._idx < len(self._items):
                disp, data = self._items[self._idx]
                if txt and (txt == disp or (data is not None and txt == str(data))):
                    return str(data) if data is not None else txt
            return txt
        d = self.currentData()
        return str(d) if d is not None else self.currentText()
    def setCurrentText(self, text):
        if self._edit is not None: self._edit.setText(str(text)); self._idx = self.findText(str(text)); self.update()
        else:
            i = self.findText(str(text))
            if i >= 0: self.setCurrentIndex(i)
    # --- вигляд
    def _place(self):
        if self._edit is not None: self._edit.setGeometry(10, 4, max(20, self.width() - 44), self.height() - 8)
    def resizeEvent(self, e): super().resizeEvent(e); self._place()
    def enterEvent(self, e): self._hover = True; self.update()
    def leaveEvent(self, e): self._hover = False; self.update()
    def wheelEvent(self, e): e.ignore()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        acc = QColor(TH["acc"]); line = QColor(TH["fg"]); line.setAlpha(60)
        inp = QColor(*TH["inp"]) if isinstance(TH["inp"], (tuple, list)) else QColor(str(TH["inp"]))
        p.setBrush(inp); p.setPen(QPen(acc if (self._open or self._hover) else line, 1.3)); p.drawRoundedRect(r, 11, 11)
        if self._edit is None:
            p.setPen(QColor(TH["fg"])); p.setFont(self.font())
            p.drawText(QRectF(12, 0, self.width() - 44, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(self.currentText(), Qt.TextElideMode.ElideRight, max(10, self.width() - 48)))
        cx, cy, k = self.width() - 18.0, self.height() / 2.0, (-1 if self._open else 1)
        pen = QPen(acc, 1.9); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
        p.drawLine(QPointF(cx - 4.4, cy - 2.2 * k), QPointF(cx, cy + 2.4 * k)); p.drawLine(QPointF(cx, cy + 2.4 * k), QPointF(cx + 4.4, cy - 2.2 * k))
    # --- список
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if self._open: self._hide_list()
            else: self._show_list()
        e.accept()
    def _typed(self, text):
        if self._items: self._show_list(text)
    def _show_list(self, flt=""):
        from PyQt6.QtWidgets import QListWidget, QListWidgetItem, QFrame, QAbstractItemView
        win = self.window()
        if self._list is None:
            lw = QListWidget(win); lw.setFrameShape(QFrame.Shape.NoFrame); lw.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            lw.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); lw.itemClicked.connect(self._picked); self._list = lw
        lw = self._list; dlg = TH.get("dlg", "#2a1f2e"); dlg = dlg if isinstance(dlg, str) else QColor(*dlg).name()
        lw.setStyleSheet(f"QListWidget{{background:{dlg};color:{TH['fg']};border:1px solid {TH['acc']};border-radius:13px;padding:5px;outline:none}}"
                         f"QListWidget::item{{padding:6px 10px;border-radius:9px}} QListWidget::item:hover{{background:rgba(255,255,255,26)}}"
                         f"QListWidget::item:selected{{background:{TH['acc']};color:white}}"
                         "QScrollBar:vertical{width:10px;background:transparent;margin:6px 1px} QScrollBar::handle:vertical{background:rgba(255,255,255,70);border-radius:3px;min-height:32px;margin:0 3px} QScrollBar::handle:vertical:hover{background:rgba(255,255,255,140)}"
                         "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}")
        lw.setFont(self.font()); lw.clear(); f = flt.strip().lower(); n = 0
        for i, (txt, _d) in enumerate(self._items):
            if f and f not in txt.lower(): continue
            it = QListWidgetItem(txt); it.setData(Qt.ItemDataRole.UserRole, i); it.setSizeHint(QSize(0, 34)); lw.addItem(it); n += 1
            if i == self._idx and not f: lw.setCurrentItem(it)
            if n >= 300: break
        if n == 0: self._hide_list(); return
        w = max(self.width(), 220); h = min(280, n * 34 + 12)
        pos = self.mapTo(win, QPoint(0, self.height() + 4))
        if pos.y() + h > win.height() - 6 and self.mapTo(win, QPoint(0, 0)).y() - h - 4 > 6: pos = self.mapTo(win, QPoint(0, -h - 4))
        pos.setX(int(clamp(pos.x(), 6, max(6, win.width() - w - 6))))
        lw.setGeometry(pos.x(), pos.y(), w, h); lw.raise_(); lw.show()
        if not self._open: QApplication.instance().installEventFilter(self)
        self._open = True; self.update()
    def _hide_list(self):
        if self._list is not None: self._list.hide()
        if self._open: QApplication.instance().removeEventFilter(self)
        self._open = False; self.update()
    def _picked(self, item):
        i = item.data(Qt.ItemDataRole.UserRole); self._hide_list()
        old = self._idx; self.setCurrentIndex(i)
        if old == i and self._edit is not None: self._edit.setText(self._items[i][0])
    def hideEvent(self, e): self._hide_list(); super().hideEvent(e)
    def eventFilter(self, obj, ev):
        if self._open and self._list is not None:
            ty = ev.type()
            if ty in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
                gp = ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") else None
                if gp is not None and not self._list.rect().contains(self._list.mapFromGlobal(gp)) and not (ty == QEvent.Type.MouseButtonPress and self.rect().contains(self.mapFromGlobal(gp))):
                    self._hide_list()
            elif ty == QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Escape: self._hide_list(); return True
        return False

class ComboBox(QComboBox):
    """Комбобокс із видимим «гачечком».

    Колесо миші НЕ перемикає значення (у програмах так прийнято) — прокручується
    панель налаштувань. Стрілка малюється нашою і не зникає у темній темі.
    """
    WIDTH = 24
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._chevron = Chevron(self)
    def setEditable(self, on):
        super().setEditable(on)
        QTimer.singleShot(0, self._place_chevron)
    def resizeEvent(self, e):
        super().resizeEvent(e); self._place_chevron()
    def showEvent(self, e):
        super().showEvent(e); self._place_chevron()
    def _place_chevron(self):
        w = self.WIDTH
        self._chevron.setGeometry(max(0, self.width() - w - 2), 0, w, self.height())
        self._chevron.raise_()
        self._chevron.update()
        le = self.lineEdit()
        if le is not None: le.setTextMargins(0, 0, w + 2, 0)
    def wheelEvent(self, e):
        e.ignore()          # колесо не міняє модель чи мову
    def showPopup(self):
        super().showPopup(); self._place_chevron()

def _fit_prefix(fm, word, width):
    """Найдовший префікс слова, що вміщається у ширину (бінарний пошук)."""
    lo, hi, best = 1, len(word), 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if fm.horizontalAdvance(word[:mid]) <= width: best = mid; lo = mid + 1
        else: hi = mid - 1
    return best

def _balance_markers(lines):
    """Якщо рядок обрвалося всередині **жирного** або `коду` — переносимо маркер далі."""
    out = []
    for line in lines:
        if out:
            prev = out[-1]
            if prev.count("**") % 2 == 1 and line.startswith("**"):
                out[-1] = prev[:-2].rstrip(); line = "**" + line
            elif prev.count("`") % 2 == 1 and line.startswith("`"):
                out[-1] = prev[:-1].rstrip(); line = "`" + line
        out.append(line)
    return out

def wrap_plain_text(text, fm, width, emoji_px=20):
    """Переносить текст під ширину бульбашки — щоб повідомлення ніколи не обрізались."""
    width = max(60, int(width)); lines = []
    for para in str(text).replace("\r\n", "\n").split("\n"):
        line = ""; line_w = 0.0
        for word in para.split(" "):
            if not word:
                line += " "; line_w += fm.horizontalAdvance(" "); continue
            is_emoji = bool(EM_RE and EM_RE.fullmatch(word))
            w = float(emoji_px) if is_emoji else fm.horizontalAdvance(word + " ")
            while not is_emoji and w > width and len(word) > 1:
                cut = _fit_prefix(fm, word, width)
                if cut >= len(word): break
                lines.append((line + word[:cut]).rstrip()); line = ""; line_w = 0.0
                word = word[cut:]
                w = fm.horizontalAdvance(word + " ")
            if line and line_w + w > width:
                lines.append(line.rstrip()); line = ""; line_w = 0.0
            line += word + " "; line_w += w
        lines.append(line.rstrip())
    return "\n".join(_balance_markers(lines))

@lru_cache(maxsize=1024)
def to_html_cached(text, size=20):
    """Те саме, що to_html, але з кешем: переноси однакового тексту не рахуються заново."""
    return to_html(text, size)


def to_html(text, size=20):
    miss = False; t = htmlmod.escape(text).replace("\r\n", "\n")
    t = re.sub(r"```(.*?)```", lambda m: "<pre>" + m[1].strip("\n") + "</pre>", t, flags=re.S)
    t = re.sub(r"`([^`\r\n]+)`", r"<code>\1</code>", t)
    t = re.sub(r"(?m)^#{1,3}\s*(.+)$", r"<b>\1</b>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\*\w])\*(?!\s)([^*\r\n]+?)(?<!\s)\*(?![\*\w])", r"<i>\1</i>", t)
    t = re.sub(r"(https?://[^\s<]+)", r'<a href="\1" style="color:#7ea2ff">\1</a>', t)
    # переноси всередині блоків коду не чіпаємо — там перенос і так є
    pres = []
    def stash(m):
        pres.append(m.group(0)); return "\x00PRE%d\x00" % (len(pres) - 1)
    t = re.sub(r"<pre>.*?</pre>", stash, t, flags=re.S)
    t = re.sub(r"(?m)^\s*[-•]\s+", "• ", t)
    t = t.replace("\n", "<br>")
    for i, block in enumerate(pres): t = t.replace("\x00PRE%d\x00" % i, block)
    def rep(m):
        nonlocal miss
        key = emoji_key(m[0]); path = emoji_path(key)
        if path.exists(): return f'<img src="{path.as_uri()}" width="{size}" height="{size}" style="vertical-align:middle">'
        if key not in EMO_FAIL:
            miss = True
            if key not in EMO_PEND: EMO_PEND.add(key); threading.Thread(target=fetch_emoji, args=(m[0],), daemon=True).start()
        return m[0]
    return EM_RE.sub(rep, t), miss
def prefetch_emoji(text):
    for m in set(EM_RE.findall(text)):
        if not emoji_path(emoji_key(m)).exists() and emoji_key(m) not in EMO_FAIL: EMO_PEND.add(emoji_key(m)); fetch_emoji(m)

def make_ping(path):
    sr = 44100; total = int(sr * .8); buf = [0.0] * total
    for fr, t0, amp in ((1046.5, 0, .5), (1568.0, .11, .45)):
        for i in range(int(sr * .6)):
            t = i / sr; env = math.exp(-t * 7) * min(1, t * 200); j = i + int(t0 * sr)
            if j < total: buf[j] += amp * env * (math.sin(2 * math.pi * fr * t) + .25 * math.sin(4 * math.pi * fr * t))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(clamp(x, -1, 1) * 30000)) for x in buf))

# ═══════════════ ТЕРМІНАЛ: Лура виконує команди, але нічого не видаляє ═══════════════
# Команди, що видаляють файли/теки, відхиляються ЗАВЖДИ — навіть якщо користувач
# дозволив їх у налаштуваннях («Команди, які можна без питань»).
BLOCK_FRAGMENTS = ("shutil.rmtree", "os.remove", "os.unlink", "os.rmdir", ".unlink(", ".rmdir(",
                   "rmtree(", "remove-item", "removeitem", "git clean", "reg delete", "takeown",
                   "wipefs", "mkfs", "diskpart", "rmdir /s", "rd /s", "del /")
BLOCK_WORDS = ("del", "erase", "rd", "rmdir", "rm", "shred", "unlink", "format", "truncate", "dd")
# Прочитання й довідки — такі команди Лура виконує без питання.
SAFE_CMDS = ["dir", "dir *", "ls", "ls *", "pwd", "cd *", "echo *", "type *", "cat *", "head *", "tail *",
             "ipconfig*", "systeminfo*", "ping *", "whoami", "hostname", "ver", "where *", "tasklist*",
             "netstat*", "date", "time", "git status*", "git log*", "git diff*", "git branch*", "git show*",
             "python --version", "node --version", "npm --version", "nvidia-smi", "ffmpeg -version"]


def destructive_command(cmd):
    """True — команда видаляє файли/теки. Такі Лура не виконує ніколи."""
    s = str(cmd or "").lower()
    if not s.strip(): return False
    for frag in BLOCK_FRAGMENTS:
        if frag in s: return True
    for w in BLOCK_WORDS:
        if re.search(r"(?<![a-z0-9_.\-])" + re.escape(w) + r"(?![a-z0-9_.\-])", s): return True
    return False


# ═══════════════════════════ ІНСТРУМЕНТИ (tool calling) ═══════════════════════════
def fn(name, desc, props=None, req=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": list(req)}}}
S = lambda d: {"type": "string", "description": d}
N = lambda d: {"type": "number", "description": d}
B = lambda d: {"type": "boolean", "description": d}
TOOLS = [
 fn("open_app", "Відкрити програму/гру/файл/папку. Спершу шукається в пам'яті (програми, які ти вже відкривала), потім відомі (chrome, notepad, calc, explorer, discord, steam...), потім у папці ярликів, потім exe по всьому комп'ютеру. Якщо нічого не знайшла — попроси в користувача ярлик (він кине його у вікно).", {"name": S("назва програми, гри або шлях")}, ["name"]),
 fn("list_shortcuts", "Показати список ярликів (ігри/програми) з папки ярликів і тих програм, які ти вже відкривала."),
  fn("open_urls", "Відкрити один або кілька сайтів у браузері ноутбука. Можна вказувати назву (youtube, github, google) або повне посилання; відкриті сайти запам'ятовуються.", {"urls": {"type": "array", "items": {"type": "string"}, "description": "список URL"}}, ["urls"]),

 fn("calculator", "ТОЧНИЙ КАЛЬКУЛЯТОР. ЗАВЖДИ викликай його для будь-яких обчислень: арифметика, великі числа, дроби, відсотки (15% від 2400), степені, корені, логарифми, тригонометрія, факторіали, комбінаторика (comb, perm), НСД/НСК (gcd, lcm), прості числа й розклад (isprime, factor), числа Фібоначчі, статистика (mean, median, stdev). Кілька виразів — через «;», змінні: x = 5; x**2. Для алгебри (потрібен sympy): solve(x**2-5*x+6, x), solve([x+y-3, x-y-1],[x,y]), diff(sin(x)*x, x), integrate(x**2,(x,0,3)), limit(sin(x)/x,x,0), det(Matrix([[1,2],[3,4]])). Не рахуй в умі — результат інструмента точний.", {"expression": S("вираз або кілька виразів"), "digits": N("знаків після коми для наближення, типово 30")}, ["expression"]),
 fn("search_web", "Знайти інформацію в інтернеті (повертає заголовки, посилання, уривки).", {"query": S("запит")}, ["query"]),
  fn("fetch_page", "Завантажити сторінку за URL і повернути її текст (для читання/переказу).", {"url": S("URL"), "max_chars": N("ліміт символів, типово 8000")}, ["url"]),
  fn("collect_report_sources", "Зібрати матеріали для звіту з кількох веб-джерел: пошук, читання сторінок, короткі уривки та URL. Не вигадуй дані — повертай джерела.", {"topic": S("тема звіту"), "queries": {"type": "array", "items": {"type": "string"}, "description": "додаткові пошукові запити"}, "max_sources": N("кількість джерел, 1-10")}, ["topic"]),
  fn("download_web_images", "Знайти та завантажити дозволені зображення з Wikimedia Commons для презентації або звіту. Повертає локальні шляхи та джерела.", {"query": S("опис зображень англійською"), "limit": N("кількість, 1-5")}, ["query"]),

  fn("run_terminal", "Виконати команду в терміналі (cmd або powershell) і повернути вивід. Команди зі списку дозволених користувачем виконуються без питань. Видаляти файли й папки заборонено — такі команди відхиляються.", {"command": S("команда"), "shell": S("cmd або powershell"), "timeout": N("секунд, до 120"), "cwd": S("робоча папка")}, ["command"]),
  fn("code_project", "Створити, прочитати, редагувати й перевірити кодовий проєкт через code_agent.py: агент сам визначає файли, пише код, перевіряє синтаксис і виправляє помилки. Для створення — prompt і project_name; для правки наявного коду — той самий project_name та опис правки. Результат починається з SUCCESS або ERROR.", {"prompt": S("завдання для програмування або виправлення"), "project_name": S("назва проєкту")}, ["prompt"]),
  fn("document_agent", "Створити складний документ, презентацію, таблицю або PDF через document_agent.py: агент сам добирає формат, збирає реальні джерела, додає зображення й наповнює розділи. Також редагує наявний файл: у prompt «відредагуй <шлях>: <що змінити>». Результат починається з SUCCESS або ERROR.", {"prompt": S("завдання документа, презентації, таблиці або редагування")}, ["prompt"]),

 fn("read_file", "Прочитати файл (txt, md, код, json, csv, pdf, docx, pptx, xlsx).", {"path": S("шлях"), "max_chars": N("ліміт, типово 15000")}, ["path"]),
 fn("write_file", "Записати/дописати текстовий файл.", {"path": S("шлях"), "content": S("текст"), "append": B("дописати замість заміни")}, ["path", "content"]),
  fn("create_document", "Створити документ у воркспейсі Лури (.docx / .md / .txt). Розширення зберігається яке ти дав — зверні увагу: для інших розширень (.py, .csv, .json, .pdf тощо) краще create_file. Якщо користувач вибрав шаблон, передай його точний шлях у template_path. Не пиши весь текст у відповідь — він уже в файлі.",
     {"filename": S("ім'я, напр. звіт.docx або нотатки.md"), "title": S("заголовок"), "template_path": S("шлях до вибраного DOCX-шаблону, необов'язково"),
      "content": S("текст документа: абзаци; рядки з # — заголовки; з - або * — пункти. Можна markdown.")}, ["content"]),
  fn("create_file", "Створити файл у воркспейсі Лури з БУДЬ-ЯКИМ розширенням: .txt, .md, .csv, .json, .html, .css, .js, .py, .sql, .xml, .pdf, .log — будь-яке, яке попросили. Для .docx/.xlsx/.pptx створюється справжній Office-файл, для .pdf — PDF. Напиши в content увесь вміст файлу; у відповідь дублювати його не треба.",
     {"filename": S("ім'я файлу з розширенням, напр. notes.md, script.py або data.csv"), "title": S("заголовок, необов'язково"),
      "content": S("повний вміст файлу")}, ["filename", "content"]),

  fn("create_presentation", "Створити презентацію PowerPoint (.pptx). Якщо вибрано шаблон — передай template_path. Для складної презентації спочатку можеш викликати document_agent. Успіх — лише коли результат починається з SUCCESS і містить реальний шлях; на ERROR чесно скажи, що не вийшло.",
     {"filename": S("ім'я, напр. демо.pptx"), "title": S("назва презентації"), "template_path": S("шлях до вибраного PPTX-шаблону, необов'язково"),
      "slides": {"type": "array", "description": "довільні слайди", "items": {"type": "object", "properties": {
          "title": S("заголовок слайда"), "points": {"type": "array", "items": {"type": "string"}, "description": "пункти або текст"}, "notes": S("нотатки доповідача"), "layout": S("будь-який макет: columns, quote, section, dark або власний"), "design": {"type": "object", "description": "кольори слайда"}, "columns": {"type": "array", "description": "довільна кількість колонок"}, "table": {"type": "object", "description": "таблиця з headers і rows"}, "chart": {"type": "object", "description": "графік з categories і values"}}}},
      "slides_text": S("запасний формат: слайди через рядок --- ; перший рядок слайда — заголовок, далі пункти"), "theme": S("власна палітра, фон і стиль")}, ["title"]),
  fn("edit_document", "Обов'язково використовуй для редагування прикріпленого DOCX-файлу. У source передай точний шлях з [attached_document_path: ...], а в instruction — що змінити. Результат створюється як новий DOCX; оригінал не змінюється. SUCCESS лише якщо файл справді змінив текстові блоки.", {"source": S("точний шлях [attached_document_path: ...] або шлях до DOCX"), "instruction": S("інструкція редагування"), "filename": S("ім'я вихідного файлу, необов'язково"), "replacements": {"type": "object", "additionalProperties": {"type": "string"}}}, ["source", "instruction"]),
  fn("edit_spreadsheet", "Обов'язково використовуй для редагування прикріпленого XLSX: зміна тексту клітинок, переклад або переписування. Створюється нова таблиця, оригінал зберігається.", {"source": S("шлях до файлу XLSX"), "instruction": S("що змінити"), "filename": S("ім'я результату, необов'язково"), "replacements": {"type": "object", "additionalProperties": {"type": "string"}}}, ["source", "instruction"]),
  fn("edit_text_file", "Редагувати прикріплені текстові файли, код і конфігурації; для великих кодових проєктів використовуй code_project. Повертає новий файл.", {"source": S("шлях до прикріпленого або робочого файлу"), "instruction": S("що змінити"), "filename": S("ім'я вихідного файла, необов'язково"), "replacements": {"type": "object", "additionalProperties": {"type": "string"}}}, ["source", "instruction"]),
  fn("edit_presentation", "ОБОВ’ЯЗКОВО викликай цей інструмент для редагування прикріпленого .pptx. Передай точний шлях із маркера [attached_presentation_path: ...] в source, інструкцію — в instruction. Створи новий файл, оригінал не змінюй. Підтверджуй успіх лише якщо повернувся SUCCESS і вміст слайдів реально змінено.",
     {"source": S("точний шлях із [attached_presentation_path: ...] або шлях до .pptx у воркспейсі"), "instruction": S("що саме змінити; наприклад: переклади українською та зроби сучасний стиль"), "filename": S("ім'я нового файлу, необов'язково"),
      "replacements": {"type": "object", "description": "точні заміни тексту: старий текст -> новий текст", "additionalProperties": {"type": "string"}},
      "slides": {"type": "array", "description": "оновлені слайди; якщо передано, текст слайдів буде замінено", "items": {"type": "object", "properties": {"title": S("заголовок"), "points": {"type": "array", "items": {"type": "string"}}, "notes": S("нотатки")}}}}, ["source", "instruction"]),

 fn("create_spreadsheet", "Створити таблицю Excel (.xlsx) у воркспейсі Лури.",
    {"filename": S("ім'я, напр. дані.xlsx"), "sheet": S("назва аркуша"),
     "headers": {"type": "array", "items": {"type": "string"}, "description": "заголовки колонок"},
     "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}, "description": "рядки даних"},
     "csv": S("запасний формат: CSV-текст (перший рядок — заголовки)")}),
  fn("list_workspace", "Показати файли у воркспейсі Лури (зроблені документи, презентації, таблиці)."),
  fn("list_templates", "Показати доступні шаблони у папці Lura/templates. Використовуй перед створенням, якщо користувач просить вибрати шаблон.", {"format": S("необов'язково: pptx, docx, xlsx, pdf або other")}),

 fn("list_dir", "Показати вміст папки.", {"path": S("шлях, типово домашня папка")}),
 fn("find_files", "Знайти файли за маскою імені (наприклад *.pdf або *звіт*).", {"pattern": S("маска"), "root": S("де шукати")}, ["pattern"]),
 fn("clipboard_get", "Прочитати текст з буфера обміну."),
 fn("clipboard_set", "Записати текст у буфер обміну.", {"text": S("текст")}, ["text"]),
 fn("look_at_screen", "Зробити скріншот екрана і подивитись на нього."),
 fn("browser_start", "Запустити або підключитися до Chrome, щоб керувати браузером. Викликай один раз перед browser, якщо браузер ще не відкритий."),
 fn("browser", "Керувати браузером Chrome: читати сторінки, клікати за текстом або CSS-селектором, вводити текст, натискати клавіші, гортати, шукати на сторінці, виконувати JavaScript, робити знімок сторінки, працювати з вкладками. action: open | read | click | type | press | scroll | find | eval | screenshot | tabs | switch_tab | new_tab | close_tab | back | forward | reload | console.",
     {"action": S("що зробити"), "url": S("адреса (для open/new_tab)"), "text": S("текст для type або для click за текстом"),
      "selector": S("CSS-селектор для click/type"), "key": S("клавіша або комбінація для press"),
      "x": N("координата X для кліку"), "y": N("координата Y для кліку"), "amount": N("на скільки прокрутити"),
      "tab": N("номер вкладки для switch_tab"), "js": S("JavaScript для eval"), "max_chars": N("скільки символів читати")}, ["action"]),
 fn("wait", "Почекати кілька секунд (напр. поки програма запуститься).", {"seconds": N("1-10")}, ["seconds"]),
 fn("active_window", "Заголовок активного вікна."),
 fn("system_info", "Час, ОС, CPU/RAM/батарея і (опційно) запущені програми.", {"processes": B("показати топ процесів")}),
 fn("close_top_window", "Закрити верхнє вікно на екрані (те, що зараз поверх усіх; власне вікно Лури не враховується). Використовуй, коли просять «закрий програму/вікно» без уточнення."),
 fn("close_app", "Закрити програму за назвою процесу (напр. chrome).", {"process_name": S("ім'я процесу")}, ["process_name"]),
 fn("mouse_click", "Клік мишею по координатах зі скріншота (після look_at_screen).", {"x": N("x"), "y": N("y"), "button": S("left/right"), "double": B("подвійний")}, ["x", "y"]),
 fn("type_text", "Надрукувати текст у активному полі (будь-якою мовою).", {"text": S("текст")}, ["text"]),
 fn("press_keys", "Натиснути клавішу/комбінацію, напр. enter, ctrl+c, alt+tab, win+d.", {"keys": S("комбінація через +")}, ["keys"]),
 fn("scroll", "Прокрутити (додатне — вгору, від'ємне — вниз).", {"amount": N("кількість")}, ["amount"]),
 fn("remember", "Запам'ятати важливий ФАКТ про користувача (ім'я, вподобання, проєкти, люди...). Додай category, якщо ясно, до якого розділу павутини це належить.", {"key": S("коротка назва"), "value": S("факт"), "category": S("розділ: likes (що любить), favs (що подобається), dislikes (що не любить), interests (хобі), people (люди), work (робота/навчання), goals (цілі), habits (звички), other")}, ["key", "value"]),
 fn("forget", "Забути факт.", {"key": S("назва")}, ["key"]),
 fn("recall", "Показати все, що запам'ятала (факти й побажання щодо спілкування)."),
 fn("search_chat_history", "Шукати релевантні давні повідомлення у чатах Лури, коли відповідь залежить від раніше обговореного. Викликай тільки за потреби; повертає кілька коротких уривків і пов’язані відповіді, не завантажуючи всю історію.", {"query": S("що саме потрібно знайти в попередніх розмовах"), "limit": N("кількість фрагментів, 1-6")}, ["query"]),
 fn("save_preference", "Зберегти побажання користувача щодо МАНЕРИ СПІЛКУВАННЯ/поведінки (напр. «відповідай коротко», «звертайся на ти», «жартуй менше», «не пиши першою»). Викликай одразу, коли користувач про це просить.", {"text": S("побажання одним реченням")}, ["text"]),
 fn("remove_preference", "Видалити збережене побажання за id.", {"id": N("id")}, ["id"]),
 fn("set_behavior", "Змінити поведінку програми: чи писати першою, як часто (хвилини), чи грати звук повідомлень. Нагадування від цього НЕ залежать.", {"proactive": B("писати першою"), "proactive_min": N("мін. інтервал, хв"), "proactive_max": N("макс. інтервал, хв"), "sound": B("звук повідомлень")}),
 fn("set_reminder", "Поставити нагадування (через N хвилин або на конкретний час).", {"text": S("про що"), "in_minutes": N("через скільки хвилин"), "at": S("'YYYY-MM-DD HH:MM' або 'HH:MM'"), "repeat_minutes": N("повторювати кожні N хв (необов'язково)")}, ["text"]),
 fn("list_reminders", "Список нагадувань."),
 fn("cancel_reminder", "Скасувати нагадування.", {"id": N("id")}, ["id"]),
 fn("music_playlists", "Показати всі плейлисти користувача (назви й кількість треків; ▶ — активний).", {}),
 fn("music_playlist_create", "Створити новий порожній плейлист із заданою назвою (лише за проханням користувача).", {"name": S("назва плейлиста")}, ["name"]),
 fn("music_list", "Показати треки в плейлисті Лури. Можна вказати конкретний плейлист за назвою; без нього — активний.", {"query": S("необов'язковий пошук"), "playlist": S("назва плейлиста, необов'язково")}),
 fn("music_add", "Додати локальні аудіофайли до музичного плейлиста. Передавай точні повні шляхи до файлів, які користувач назвав або прикріпив; кілька шляхів розділяй новими рядками. Якщо користувач прикріпив фото як обкладинку, передай його повний шлях у cover_path. Не шукай і не додавай музику без прохання користувача.", {"paths": S("один або кілька повних шляхів до аудіофайлів"), "cover_path": S("повний шлях до прикріпленого фото обкладинки, якщо є"), "playlist": S("у який плейлист додати (за назвою; якщо його немає — створиться); без цього — в активний")}, ["paths"]),
 fn("music_play", "Відтворити музику зі збережених плейлистів Лури. Якщо користувач називає плейлист («увімкни з плейлиста Спокій») — передай його в playlist; query — частина назви треку (порожньо — перший трек плейлиста).", {"query": S("частина назви треку або порожньо"), "playlist": S("назва плейлиста, необов'язково")}, ["query"]),
 fn("music_pause", "Призупинити музику у вбудованому плеєрі Лури."),
 fn("music_next", "Перейти до наступного треку у плейлисті Лури."),
]
TOOL_LABELS = {
     "uk": {"open_app": "відкриваю програму", "open_urls": "відкриваю сайти", "search_web": "шукаю в інтернеті", "fetch_page": "читаю сторінку", "collect_report_sources": "збираю джерела для звіту", "download_web_images": "завантажую зображення",

           "run_terminal": "працюю з терміналом", "look_at_screen": "дивлюсь на екран", "read_file": "читаю файл", "write_file": "пишу файл",
            "browser": "керую браузером", "browser_start": "відкриваю Chrome",
            "create_document": "пишу документ", "create_file": "створюю файл", "create_presentation": "збираю презентацію", "create_spreadsheet": "роблю таблицю", "edit_document": "редагую документ", "edit_spreadsheet": "редагую таблицю", "edit_presentation": "редагую презентацію", "edit_text_file": "редагую файл",

            "list_workspace": "дивлюсь воркспейс", "list_templates": "дивлюсь шаблони",

           "remember": "запам'ятовую", "save_preference": "запам'ятовую побажання", "set_reminder": "ставлю нагадування",
           "close_top_window": "закриваю вікно", "mouse_click": "клікаю", "type_text": "друкую", "press_keys": "натискаю клавіші", "music_list": "переглядаю плейлист", "music_playlists": "дивлюсь плейлисти", "music_playlist_create": "створюю плейлист", "music_add": "додаю музику до плейлиста", "music_play": "вмикаю музику", "music_pause": "призупиняю музику", "music_next": "перемикаю трек", "search_chat_history": "шукаю в історії чату"},
     "ru": {"open_app": "открываю программу", "open_urls": "открываю сайты", "search_web": "ищу в интернете", "fetch_page": "читаю страницу", "collect_report_sources": "собираю источники для отчёта", "download_web_images": "загружаю изображения",

           "run_terminal": "работаю с терминалом", "look_at_screen": "смотрю на экран", "read_file": "читаю файл", "write_file": "пишу файл",
            "browser": "управляю браузером", "browser_start": "открываю Chrome",
            "create_document": "пишу документ", "create_file": "создаю файл", "create_presentation": "собираю презентацию", "create_spreadsheet": "делаю таблицу", "edit_document": "редактирую документ", "edit_spreadsheet": "редактирую таблицу", "edit_presentation": "редактирую презентацию", "edit_text_file": "редактирую файл",

            "list_workspace": "смотрю воркспейс", "list_templates": "смотрю шаблоны",

           "remember": "запоминаю", "save_preference": "запоминаю пожелание", "set_reminder": "ставлю напоминание",
           "close_top_window": "закрываю окно", "mouse_click": "кликаю", "type_text": "печатаю", "press_keys": "нажимаю клавиши", "music_list": "смотрю плейлист", "music_add": "добавляю музыку в плейлист", "music_play": "включаю музыку", "music_pause": "приостанавливаю музыку", "music_next": "переключаю трек", "search_chat_history": "ищу в истории чата"},
     "en": {"open_app": "opening the app", "open_urls": "opening sites", "search_web": "searching the web", "fetch_page": "reading the page", "collect_report_sources": "collecting report sources", "download_web_images": "downloading images",

           "run_terminal": "working in the terminal", "look_at_screen": "looking at the screen", "read_file": "reading the file", "write_file": "writing the file",
            "browser": "controlling the browser", "browser_start": "opening Chrome",
            "create_document": "writing a document", "create_file": "creating a file", "create_presentation": "building a presentation", "create_spreadsheet": "making a spreadsheet", "edit_document": "editing a document", "edit_spreadsheet": "editing a spreadsheet", "edit_presentation": "editing a presentation", "edit_text_file": "editing a file",

            "list_workspace": "checking the workspace", "list_templates": "checking templates",

           "remember": "memorizing", "save_preference": "saving the preference", "set_reminder": "setting a reminder",
           "close_top_window": "closing the window", "mouse_click": "clicking", "type_text": "typing", "press_keys": "pressing keys", "music_list": "checking the playlist", "music_add": "adding music to the playlist", "music_play": "playing music", "music_pause": "pausing music", "music_next": "skipping a track", "search_chat_history": "searching chat history"},
}
VISION_ONLY_TOOLS = {"look_at_screen"}       # інструменти, що мають сенс лише для моделі з баченням
GEN_TOOLS = {"generate_image", "image_generate", "create_image"}
STATE_LABELS = {"uk": {"generate_image": "малюю картинку 🎨", "image_generate": "малюю картинку 🎨", "create_image": "малюю картинку 🎨"},
                "ru": {"generate_image": "рисую картинку 🎨", "image_generate": "рисую картинку 🎨", "create_image": "рисую картинку 🎨"},
                "en": {"generate_image": "painting a picture 🎨", "image_generate": "painting a picture 🎨", "create_image": "painting a picture 🎨"}}
def tool_label(name):
    st = STATE_LABELS.get(LANG, STATE_LABELS["uk"]).get(name)
    return st if st else TOOL_LABELS.get(LANG, TOOL_LABELS["uk"]).get(name, name)
# якщо модель після дій нічого не написала — Лура каже коротко сама; мова — як у користувача
FEEDBACK_LINES = {
    "uk": {"*": ["Готово 😉", "Зробила!", "Ось так ✨"],
           "open_urls": ["Відкрила 😉", "Тримай, відкрила", "Дивись, відкрила"],
           "open_app": ["Запустила! 🚀", "Ось, запустила", "Відкриваю 😉"],
           "search_web": ["Ось що знайшла 🔍", "Знайла!", "Пошукала — тримай"],
           "run_terminal": ["Зробила в терміналі", "Готово, ось результат"],
           "look_at_screen": ["Бачу екран 👀", "Дивлюсь..."],
           "read_file": ["Прочитала 📖", "Ось, що там"],
           "write_file": ["Зберегла 📝", "Записала!"],
            "create_document": ["Документ готовий 📝", "Ось документ!"], "list_templates": ["Ось доступні шаблони", "Показую шаблони"],

           "create_presentation": ["Презентація готова ✨", "Слайди на місці!"],
           "create_spreadsheet": ["Таблиця готова 📊", "Ось табличка!"],
           "set_reminder": ["Нагадаю ⏰", "Нагадування на місці!"],
           "remember": ["Запам'ятала 💗", "Записала собі"],
           "fetch_page": ["Ось, прочитала", "Прочитала сторінку 📖"]},
    "ru": {"*": ["Готово 😉", "Сделала!", "Вот так ✨"],
           "open_urls": ["Открыла 😉", "Держи, открыла", "Смотри, открыла"],
           "open_app": ["Запустила! 🚀", "Вот, запустила", "Открываю 😉"],
           "search_web": ["Вот что нашла 🔍", "Нашла!", "Поискала — держи"],
           "run_terminal": ["Сделала в терминале", "Готово, вот результат"],
           "look_at_screen": ["Вижу экран 👀", "Смотрю..."],
           "read_file": ["Прочитала 📖", "Вот, что там"],
           "write_file": ["Сохранила 📝", "Записала!"],
           "create_document": ["Документ готов 📝", "Вот документ!"],
           "create_presentation": ["Презентация готова ✨", "Слайды на месте!"],
           "create_spreadsheet": ["Таблица готова 📊", "Вот табличка!"],
           "set_reminder": ["Напомню ⏰", "Напоминание на месте!"],
           "remember": ["Запомнила 💗", "Записала себе"],
           "fetch_page": ["Вот, прочитала", "Прочитала страницу 📖"]},
    "en": {"*": ["Done 😉", "Did it!", "Like so ✨"],
           "open_urls": ["Opened 😉", "There you go", "See, opened"],
           "open_app": ["Launched! 🚀", "There, launched", "Opening 😉"],
           "search_web": ["Here's what I found 🔍", "Found it!", "Searched — here"],
           "run_terminal": ["Done in the terminal", "Here's the result"],
           "look_at_screen": ["I see the screen 👀", "Looking..."],
           "read_file": ["Read it 📖", "Here's what's inside"],
           "write_file": ["Saved 📝", "Wrote it down!"],
           "create_document": ["Document's ready 📝", "Here's the document!"],
           "create_presentation": ["Presentation's ready ✨", "Slides are in!"],
           "create_spreadsheet": ["Spreadsheet's ready 📊", "Here's the table!"],
           "set_reminder": ["I'll remind you ⏰", "Reminder set!"],
           "remember": ["Remembered 💗", "Noted"],
           "fetch_page": ["Here, read it", "Read the page 📖"]},
}

KNOWN = {"chrome": "chrome", "google chrome": "chrome", "хром": "chrome", "firefox": "firefox", "edge": "msedge", "браузер": "chrome",
         "notepad": "notepad", "блокнот": "notepad", "calculator": "calc", "calc": "calc", "калькулятор": "calc",
         "explorer": "explorer", "провідник": "explorer", "проводник": "explorer", "cmd": "cmd", "powershell": "powershell",
         "terminal": "wt", "термінал": "wt", "paint": "mspaint", "settings": "ms-settings:", "налаштування": "ms-settings:",
         "task manager": "taskmgr", "диспетчер завдань": "taskmgr", "vscode": "code", "vs code": "code", "word": "winword",
         "excel": "excel", "powerpoint": "powerpnt", "spotify": "spotify", "discord": "discord", "telegram": "telegram",
         "steam": "steam", "obs": "obs64", "snipping tool": "snippingtool"}

# Сайти, які Лура відкриває навіть за назвою («відкрий ютуб»).
KNOWN_SITES = {"youtube": "https://www.youtube.com", "ютуб": "https://www.youtube.com",
               "google": "https://www.google.com", "гугл": "https://www.google.com",
               "gmail": "https://mail.google.com", "github": "https://github.com",
               "facebook": "https://www.facebook.com", "фейсбук": "https://www.facebook.com",
               "instagram": "https://www.instagram.com", "інстаграм": "https://www.instagram.com",
               "twitter": "https://twitter.com", "твітер": "https://twitter.com",
               "tiktok": "https://www.tiktok.com", "reddit": "https://www.reddit.com",
               "wikipedia": "https://www.wikipedia.org", "вікипедія": "https://uk.wikipedia.org",
               "chatgpt": "https://chatgpt.com", "twitch": "https://www.twitch.tv",
               "spotify": "https://open.spotify.com", "discord": "https://discord.com/app",
               "netflix": "https://www.netflix.com", "linkedin": "https://www.linkedin.com",
               "amazon": "https://www.amazon.com", "maps": "https://maps.google.com",
               "карти": "https://maps.google.com", "пошук": "https://www.google.com",
               "search": "https://www.google.com", "хаб": "https://habr.com"}


def site_url(q):
    """Назва сайту → URL: відомі сайти, домен або вже готове посилання."""
    s = str(q or "").strip()
    if not s: return ""
    if re.match(r"^https?://", s, re.I): return s
    key = norm(s)
    if key in KNOWN_SITES: return KNOWN_SITES[key]
    if len(key) >= 3:
        for k, v in KNOWN_SITES.items():
            if key in k or k in key: return v
    if re.match(r"^[\w-]+(\.[\w-]+)+(/.*)?$", s): return "https://" + s
    return ""


def shortcut_target(path):
    """Справжня програма за ярликом: .lnk (Windows), .url (сайт), .desktop (Exec=)."""
    p = Path(path); ext = p.suffix.lower()
    try:
        if ext in (".url", ".desktop"):
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                low = line.strip().lower()
                if ext == ".url" and low.startswith("url="): return line.split("=", 1)[1].strip()
                if ext == ".desktop" and low.startswith("exec="): return line.split("=", 1)[1].strip().split(" ")[0]
            return ""
        data = p.read_bytes()
    except Exception: return ""
    if len(data) > 2_000_000: return ""
    txt = data.decode("utf-16-le", "ignore"); best = ""
    for m in re.finditer(r"[A-Za-z]:\\[^\x00\r\n\"]{3,250}?\.(?:exe|bat|cmd|com)", txt, re.I):
        s = m.group(0).strip()
        if len(s) > len(best): best = s
    return best
SC_EXT = {".lnk", ".url", ".exe", ".bat", ".cmd", ".desktop", ".sh"}
BAD_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow", "NotifyIconOverflowWindow"}

def launch(t):
    if IS_WIN: os.startfile(t); return
    if IS_MAC:
        r = subprocess.run(["open", t] if os.path.exists(t) else ["open", "-a", t], capture_output=True)
        if r.returncode: raise FileNotFoundError(t)
        return
    alt = {"chrome": ["google-chrome", "chromium", "chrome"], "calc": ["gnome-calculator", "kcalc"], "notepad": ["gedit", "kate", "mousepad"], "explorer": ["xdg-open"]}
    for c in alt.get(t, [t]):
        w = shutil.which(c) or (c if os.path.exists(c) else None)
        if w:
            if w.endswith(".desktop") or not os.access(w, os.X_OK): subprocess.Popen(["xdg-open", w])
            else: subprocess.Popen([w], start_new_session=True)
            return
    raise FileNotFoundError(t)

def list_sc(d):
    base, out = Path(d), []
    if not base.exists(): return out
    for root, dirs, files in os.walk(base):
        if len(Path(root).relative_to(base).parts) > 2: dirs[:] = []; continue
        out += [Path(root) / f for f in files if Path(f).suffix.lower() in SC_EXT]
    return out
def norm(s): return re.sub(r"[^\w]+", " ", s.lower()).strip()
# Теки, де програми не живуть — нехай сканування не застрягає на смітті.
NOISY_DIRS = {"$recycle.bin", "system volume information", "node_modules", ".git", "__pycache__",
              "appdata\\local\\temp", "appdata\\local\\microsoft\\windows\\inetcache",
              "windows\\winsxs", "windows\\servicing", "windows\\assembly"}
def drive_roots():
    r"""Корені всіх дисків (C:\, D:\ …)."""
    roots = []
    if IS_WIN:
        for L in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            p = L + ":\\"
            if os.path.isdir(p): roots.append(p)
    else:
        roots = ["/"]
    return roots
def program_roots():
    """Там, де зазвичай живуть програми: Program Files, LocalAppData\\Programs, Games на всіх дисках."""
    out = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA", "ProgramData"):
        v = os.environ.get(env) or ""
        if v and v not in out: out.append(v)
    home = str(Path.home())
    for extra in (str(Path(home) / "AppData/Local/Programs"), str(Path(home) / "AppData/Local/Microsoft/WindowsApps")):
        if extra not in out: out.append(extra)
    for dr in drive_roots():
        for name in ("Program Files", "Program Files (x86)", "Games", "Games (Steam)", "Програми", "Игры"):
            p = str(Path(dr) / name)
            if os.path.isdir(p) and p not in out: out.append(p)
    return [p for p in out if os.path.isdir(p)]
def scan_for_exe(query, roots, deadline_s, skip_dirs=(), max_hits=8):
    """Шукає .exe/.bat/.cmd, схожі на запит, у заданих теках (до дедлайну в секундах)."""
    q, hits, t0 = norm(query), [], time.time()
    if not q or not roots: return hits
    for root in roots:
        if time.time() - t0 > deadline_s: break
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() - t0 > deadline_s: break
            dirnames[:] = [d for d in dirnames if d.lower() not in skip_dirs]
            for fn in filenames:
                if not fn.lower().endswith((".exe", ".bat", ".cmd")): continue
                n = norm(Path(fn).stem)
                if not n: continue
                if n == q or (q in n or n in q) or difflib.SequenceMatcher(None, q, n).ratio() >= .74:
                    hits.append(os.path.join(dirpath, fn))
                    if len(hits) >= max_hits: return hits
    return hits
def best_hit(hits):
    """З кількох знайдених — найкраща (програми з Program Files важливіші за системні)."""
    if not hits: return ""
    def rank(p):
        s = p.lower()
        where = 0 if "program files" in s else (1 if ("\\games" in s or "/games" in s) else 2)
        return (where, 0 if s.endswith(".exe") else 1, len(p))
    return sorted(hits, key=rank)[0]
def find_program_exe(name, deadline_s=25):
    """Шукає виконуваний файл програми по всьому ПК: реєстр → PATH → типові теки → скан дисків."""
    q = norm(Path(str(name).strip()).stem)
    if not q: return ""
    if IS_WIN:                                   # 1) реєстр Windows — найточніше для встановлених програм
        try:
            import winreg
            for hk, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
                            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"),
                            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")):
                for nm in (str(name).strip(), str(name).strip() + ".exe"):
                    try:
                        with winreg.OpenKey(hk, sub + "\\" + nm) as k:
                            p = str(winreg.QueryValueEx(k, "")[0]).strip('"')
                            if p and Path(p).exists(): return p
                    except Exception: pass
        except Exception: pass
    for cand in (str(name).strip(), str(name).strip() + ".exe"):   # 2) PATH
        w = shutil.which(cand)
        if w: return w
    hits = scan_for_exe(q, program_roots(), deadline_s * .4, NOISY_DIRS)     # 3) типові теки
    if hits: return best_hit(hits)
    skip = set(NOISY_DIRS) | {"windows", "program files", "program files (x86)", "appdata"}   # 4) решта ПК
    hits = scan_for_exe(q, drive_roots(), deadline_s - deadline_s * .4, skip)
    return best_hit(hits)
def find_sc(d, q):
    q, best = norm(q), (0, None)
    for pth in list_sc(d):
        n = norm(pth.stem)
        sc = 1.0 if n == q else .9 if q and (q in n or n in q) else difflib.SequenceMatcher(None, q, n).ratio()
        if sc > best[0]: best = (sc, pth)
    return best[1] if best[0] >= .55 else None

def decode(b):
    enc = "cp866"
    if IS_WIN:
        try:
            import ctypes; enc = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
        except Exception: pass
    for e in ("utf-8", enc):
        try: return b.decode(e)
        except Exception: pass
    return b.decode("utf-8", "replace")

def html_to_text(h):
    h = re.sub(r"(?is)<(script|style|noscript|svg|head).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\r\n", h)
    h = htmlmod.unescape(re.sub(r"<[^>]+>", " ", h))
    return re.sub(r"[ \t]+", " ", re.sub(r"\r\n\s*\r\n+", "\r\n\r\n", h)).strip()

def workspace_path(name, default_ext):
    """Безпечне ім'я всередині ~/.lura/workspace (без виходу за папку), завжди унікальне."""
    raw = str(name or "file").strip() or "file"
    raw = raw.replace("\\", "/").split("/")[-1]
    raw = re.sub(r'[<>:"|?*]', "_", raw).strip(" .") or "file"
    p = Path(raw)
    ext = (p.suffix or default_ext).lower()
    if len(ext) > 12 or not ext.startswith("."):
        ext = default_ext          # розширення зберігаємо будь-яке — обрізаємо лише абсурдні
    stem = p.stem or "file"
    WORKSPACE.mkdir(exist_ok=True)
    candidate = WORKSPACE / f"{stem}{ext}"
    if candidate.exists():
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        candidate = WORKSPACE / f"{stem}_{stamp}{ext}"
    return candidate

def _as_list(v):
    if v is None: return []
    if isinstance(v, list): return v
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("["):
            try:
                j = json.loads(s)
                return j if isinstance(j, list) else [j]
            except Exception: pass
        return [x.strip() for x in re.split(r"[\n;]+", s) if x.strip()]
    return [v]

def _cell(v):
    if v is None: return ""
    if isinstance(v, (list, dict)): return json.dumps(v, ensure_ascii=False)
    return str(v)

def presentation_request(text):
    value = str(text or "").lower()
    return bool(re.search(r"(?:створи|зроби|генеруй|создай|сделай|generate|create|make).{0,80}(?:презентац|презентаци|presentation|slides|слайд)", value, re.S))

def presentation_fallback(title_text):
    raw = str(title_text or "").strip()
    count_match = re.search(r"(\d{1,2})\s*(?:слайд|slide)", raw, re.I)
    count = max(5, min(12, int(count_match.group(1)))) if count_match else 6
    title = re.sub(r"^(?:створи|зроби|генеруй|создай|сделай|generate|create|make)\s+(?:презентац\w*|presentation|slides?)\s*(?:про|о|about|on)?\s*", "", raw, flags=re.I).strip(" .:-")
    title = re.sub(r"\s+на\s+\d+\s*(?:слайд\w*|slide\w*)\b", "", title, flags=re.I)
    title = re.sub(r"\s+(?:with|на)\s+\d+\s*(?:slides?|слайд\w*)\b", "", title, flags=re.I).strip() or "Презентація"
    topics = ["Контекст і головна проблема", "Ключові ідеї", "Приклад та практичне застосування", "Рекомендації", "Висновок"]
    slides = [{"title": title, "points": ["Головна тема презентації"]}]
    for topic in topics[:max(1, count - 1)]: slides.append({"title": topic, "points": [f"Основна теза: {title}", "Коротке пояснення та практичний висновок"]})
    return title, slides

def parse_slides(slides=None, slides_text="", title=""):
    out = []
    for sl in _as_list(slides):
        if isinstance(sl, str):
            lines = [x.strip() for x in sl.replace("\r\n", "\n").split("\n") if x.strip()]
            if not lines: continue
            out.append({"title": lines[0], "points": [re.sub(r"^[-•*]\s*", "", x) for x in lines[1:]]})
        elif isinstance(sl, dict):
            pts = sl.get("points") or sl.get("bullets") or sl.get("body") or sl.get("content") or []
            if isinstance(pts, str): pts = [x.strip() for x in pts.replace("\r\n", "\n").split("\n") if x.strip()]
            item = dict(sl)
            item["title"] = str(sl.get("title") or sl.get("heading") or "").strip()
            item["points"] = [_cell(x).lstrip("-•* ").strip() for x in _as_list(pts) if _cell(x).strip()]
            item.pop("content", None)
            item.pop("bullets", None)
            item.pop("body", None)
            out.append(item)
    text = (slides_text or "").replace("\r\n", "\n").strip()
    if text:
        chunks = re.split(r"\n\s*---\s*\n", text)
        for ch in chunks:
            lines = [x.strip() for x in ch.split("\n") if x.strip()]
            if not lines: continue
            out.append({"title": re.sub(r"^#+\s*", "", lines[0]),
                        "points": [re.sub(r"^[-•*]\s*", "", x) for x in lines[1:]]})
    if not out and title: out = [{"title": title, "points": []}]
    return out[:24]

def write_pdf(path, title, content):
    """PDF без залежностей (якщо є reportlab — беремо його, інакше мінімальний власний PDF)."""
    body = str(content or "").replace("\r\n", "\n")
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        c = canvas.Canvas(str(path), pagesize=A4)
        width, height = A4
        y = height - 50
        if title:
            c.setFont("Helvetica-Bold", 15); c.drawString(50, y, str(title)[:110]); y -= 26
        c.setFont("Helvetica", 10.5)
        for raw in body.split("\n"):
            line = str(raw)
            while line:
                chunk, line = line[:95], line[95:]
                c.drawString(50, y, chunk); y -= 15
                if y < 50:
                    c.showPage(); c.setFont("Helvetica", 10.5); y = height - 50
        c.save()
        return
    except Exception:
        pass
    # мінімальний валідний PDF — лише текст, без залежностей
    lines = ([str(title)] if title else []) + body.split("\n")
    wrapped = []
    for l in lines:
        while len(l) > 95:
            wrapped.append(l[:95]); l = l[95:]
        wrapped.append(l)
    def esc(s): return str(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    parts = ["BT", "/F1 11 Tf", "14 TL", "50 790 Td"]
    for l in wrapped: parts.append(f"({esc(l)}) Tj T*")
    parts.append("ET")
    stream = "\n".join(parts).encode("latin-1", "replace")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n"); offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offs: out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def write_any_file(path, title, content):
    """Створює файл будь-якого формату: Office, PDF — або звичайний текст з будь-яким розширенням."""
    ext = path.suffix.lower()
    if ext == ".docx":
        write_document(path, title, content); return
    if ext == ".xlsx":
        write_spreadsheet(path, title or path.stem, [], [], str(content or "")); return
    if ext == ".pptx":
        points = [l.strip() for l in str(content or "").replace("\r\n", "\n").split("\n") if l.strip()][:14]
        write_presentation(path, title or path.stem, [{"title": title or path.stem, "points": points}]); return
    if ext == ".pdf":
        write_pdf(path, title, content); return
    body = str(content or "").replace("\r\n", "\n")
    if ext == ".md" and title and not body.lstrip().startswith("#"):
        body = f"# {title}\n\n" + body
    path.write_text(body, encoding="utf-8")


def write_document(path, title, content):
    ext = path.suffix.lower()
    body = (content or "").replace("\r\n", "\n").strip()
    if ext in (".md", ".txt"):
        head = f"# {title}\n\n" if title and not body.startswith("#") else ""
        path.write_text(head + body, encoding="utf-8")
        return
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    doc = Document()
    if title:
        h = doc.add_heading(title, 0)
        for run in h.runs: run.font.color.rgb = RGBColor(0x2A, 0x3A, 0x6E)
    for raw in body.split("\n"):
        line = raw.strip()
        if not line: continue
        if line.startswith("### "): doc.add_heading(line[4:], 2)
        elif line.startswith("## "): doc.add_heading(line[3:], 1)
        elif line.startswith("# "): doc.add_heading(line[2:], 0 if not title else 1)
        elif re.match(r"^[-*•]\s+", line): doc.add_paragraph(re.sub(r"^[-*•]\s+", "", line), style="List Bullet")
        elif re.match(r"^\d+[.)]\s+", line): doc.add_paragraph(re.sub(r"^\d+[.)]\s+", "", line), style="List Number")
        else:
            p = doc.add_paragraph(line); p.paragraph_format.space_after = Pt(8)
            if title and line == title and not any(x.text == title for x in doc.paragraphs[1:]):
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if not body and not title: doc.add_paragraph("")
    doc.save(str(path))

def write_presentation(path, title, slides):
    """Створює презентацію без одного фіксованого шаблону: макет обирається за даними слайда."""
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    palettes = [("172033", "D76898", "F7F4FA"), ("103B3B", "F28F3B", "F4FBF8"), ("2B1F3A", "B98CFF", "FAF7FF"), ("202020", "D4AF37", "FBF8EE")]
    dark, accent_hex, light = palettes[(len(slides) + len(title)) % len(palettes)]
    def rgb(v): return RGBColor.from_string(v.lstrip("#").upper())
    def paint(shape, value): shape.fill.solid(); shape.fill.fore_color.rgb = rgb(value); shape.line.fill.background()
    def text(slide, value, x, y, w, h, size, color, bold=False, align=PP_ALIGN.LEFT):
        tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame; tf.clear(); tf.word_wrap = True
        p = tf.paragraphs[0]; p.text = str(value or ""); p.font.size = Pt(size); p.font.color.rgb = rgb(color); p.font.bold = bold; p.alignment = align
        return tf
    def bg(slide, value): paint(slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(0), Emu(0), prs.slide_width, prs.slide_height), value)
    cover = prs.slides.add_slide(prs.slide_layouts[6]); bg(cover, dark); text(cover, title or "Презентація", .8, 2.05, 11.8, 1.5, 40, "FFFFFF", True); text(cover, "Lura", .85, 3.55, 11, .5, 18, accent_hex)
    for index, sl in enumerate(slides or []):
        st, pts = sl.get("title") or "", sl.get("points") or []
        if st == title and not pts and len(slides) > 1: continue
        s = prs.slides.add_slide(prs.slide_layouts[6]); kind = str(sl.get("layout", "auto")).lower(); is_dark = kind in ("section", "quote", "dark") or index % 5 == 3
        bg(s, dark if is_dark else light); fg = "FFFFFF" if is_dark else dark
        if kind in ("section", "divider") or (not pts and st):
            text(s, st, .9, 2.5, 11.5, 1.1, 34, fg, True, PP_ALIGN.CENTER); text(s, "Lura", .9, 3.75, 11.5, .4, 14, accent_hex, False, PP_ALIGN.CENTER)
        elif kind == "quote":
            text(s, "\u201c" + (pts[0] if pts else st) + "\u201d", 1.0, 1.75, 11.3, 2.7, 30, fg, True, PP_ALIGN.CENTER); text(s, pts[1] if len(pts) > 1 else "", 1.5, 5.1, 10.3, .5, 15, accent_hex, False, PP_ALIGN.CENTER)
        elif kind == "columns" or len(pts) in (2, 3):
            text(s, st, .7, .35, 12, .7, 28, fg, True); cols = max(1, min(3, len(pts))); width = 11.6 / cols
            for i, pt in enumerate(pts[:cols]):
                x = .85 + i * width; card = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(1.55), Inches(width - .25), Inches(4.6)); paint(card, dark if is_dark else "FFFFFF"); text(s, pt, x + .22, 1.85, width - .7, 3.9, 19, "FFFFFF" if is_dark else dark)
        else:
            text(s, st, .7, .35, 12, .7, 28, fg, True); text(s, "\n".join("•  " + str(p) for p in pts[:14]), .85, 1.45, 11.5, 5.3, 19, fg)
        if sl.get("notes"): 
            try: s.notes_slide.notes_text_frame.text = str(sl["notes"])
            except Exception: pass
    prs.save(str(path))

def write_spreadsheet(path, sheet, headers, rows, csv_text=""):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    wb = Workbook(); ws = wb.active; ws.title = (sheet or "Sheet1")[:31] or "Sheet1"
    hdrs, data = list(headers or []), [list(r) for r in (rows or [])]
    if csv_text and not hdrs and not data:
        import csv, io
        parsed = list(csv.reader(io.StringIO(csv_text.replace("\r\n", "\n"))))
        if parsed:
            hdrs, data = parsed[0], parsed[1:]
    if not hdrs and data: hdrs = [f"C{i+1}" for i in range(max(len(r) for r in data))]
    if not hdrs: hdrs = ["A"]
    fill = PatternFill("solid", fgColor="1B2448"); hf = Font(bold=True, color="FFFFFF")
    thin = Border(bottom=Side(style="thin", color="D7D0DC"))
    for i, h in enumerate(hdrs, 1):
        cell = ws.cell(1, i, _cell(h)); cell.font = hf; cell.fill = fill; cell.alignment = Alignment(horizontal="center")
    for r, row in enumerate(data[:400], 2):
        for c, val in enumerate(row[: len(hdrs) or 20], 1):
            cell = ws.cell(r, c, _cell(val)); cell.border = thin
    for col in ws.columns:
        letter = col[0].column_letter
        width = min(36, max(10, max(len(_cell(c.value)) for c in col) + 2))
        ws.column_dimensions[letter].width = width
    wb.save(str(path))

def file_preview_lines(path, n=3, max_chars=200):
    """Короткий уривок для картки в чаті — не весь файл."""
    p = Path(path); ext = p.suffix.lower()
    try:
        if ext in (".md", ".txt"):
            lines = [x.strip() for x in p.read_text("utf-8", errors="replace").splitlines() if x.strip()]
            return "\n".join(lines[:n])[:max_chars]
        if ext == ".docx":
            import docx
            lines = [x.text.strip() for x in docx.Document(str(p)).paragraphs if x.text.strip()]
            return "\n".join(lines[:n])[:max_chars]
        if ext == ".pptx":
            from pptx import Presentation
            bits = []
            for sl in Presentation(str(p)).slides[:2]:
                texts = []
                for sh in sl.shapes:
                    if getattr(sh, "has_text_frame", False):
                        t = " ".join(pr.text.strip() for pr in sh.text_frame.paragraphs if pr.text.strip())
                        if t: texts.append(t)
                if texts: bits.append(" · ".join(texts[:2]))
            return "\n".join(bits[:n])[:max_chars]
        if ext == ".xlsx":
            from openpyxl import load_workbook
            ws = load_workbook(str(p), read_only=True, data_only=True).active
            rows = []
            for i, row in enumerate(ws.iter_rows(max_row=3, values_only=True)):
                rows.append(" | ".join(_cell(c) for c in row if c is not None)[:80])
                if i >= 2: break
            return "\n".join(rows)[:max_chars]
        if ext == ".pdf":
            from pypdf import PdfReader
            t = " ".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages[:1])
            return re.sub(r"\s+", " ", t).strip()[:max_chars]
        data = p.read_bytes()[:4096]
        if b"\0" in data: return ""
        lines = [x.strip() for x in data.decode("utf-8", "replace").splitlines() if x.strip()]
        return "\n".join(lines[:n])[:max_chars]
    except Exception:
        return ""

def read_office_text(p, max_chars=15000):
    ext = Path(p).suffix.lower()
    if ext == ".pptx":
        from pptx import Presentation
        bits = []
        for i, sl in enumerate(Presentation(str(p)).slides, 1):
            texts = []
            for sh in sl.shapes:
                if getattr(sh, "has_text_frame", False):
                    t = "\n".join(pr.text.strip() for pr in sh.text_frame.paragraphs if pr.text.strip())
                    if t: texts.append(t)
            bits.append(f"— слайд {i} —\n" + "\n".join(texts))
        return "\n\n".join(bits)[:max_chars]
    if ext == ".xlsx":
        from openpyxl import load_workbook
        ws = load_workbook(str(p), read_only=True, data_only=True).active
        lines = []
        for i, row in enumerate(ws.iter_rows(values_only=True), 1):
            lines.append("\t".join(_cell(c) for c in row))
            if i >= 80: break
        return "\n".join(lines)[:max_chars]
    return None

def top_window_excluding(skip):
    """Windows: перше видиме вікно в Z-порядку, крім наших власних."""
    import ctypes
    from ctypes import wintypes
    u, dwm, found = ctypes.windll.user32, ctypes.windll.dwmapi, []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _l):
        if not h or int(h) in skip or not u.IsWindowVisible(h) or u.IsIconic(h): return True
        n = u.GetWindowTextLengthW(h)
        if n == 0 or (u.GetWindowLongW(h, -20) & 0x80): return True
        cls = ctypes.create_unicode_buffer(256); u.GetClassNameW(h, cls, 256)
        if cls.value in BAD_CLASSES: return True
        cl = wintypes.DWORD(0); dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cl), 4)
        if cl.value: return True
        buf = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, buf, n + 1); found.append((int(h), buf.value)); return False
    u.EnumWindows(cb, 0)
    return found[0] if found else None

def ask_dialog(text):
    m = QMessageBox(); m.setWindowTitle(T("Лура питає")); m.setText(text); m.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    a = m.addButton(T("Дозволити"), QMessageBox.ButtonRole.AcceptRole)
    al = m.addButton(T("Завжди (до перезапуску)"), QMessageBox.ButtonRole.AcceptRole)
    m.addButton(T("Ні"), QMessageBox.ButtonRole.RejectRole); m.exec(); b = m.clickedButton()
    return "always" if b is al else "yes" if b is a else "no"

class Bridge(QObject):
    """Виконує функції в GUI-потоці на прохання потоку-агента."""
    req = pyqtSignal(object)
    posted = pyqtSignal(object)
    def __init__(self): super().__init__(); self.req.connect(self._run); self.posted.connect(self._post_run)
    def _post_run(self, fn):
        try: fn()
        except Exception as ex: log_api_error("ui_post", str(ex), "")
    def post(self, fn):
        """Виконати fn у GUI-потоці й не чекати. Безпечно викликати з будь-якого потоку
        (QTimer.singleShot із потоку Python мовчки не спрацьовує — там немає циклу подій Qt)."""
        self.posted.emit(fn)
    def _run(self, job):
        try: job["res"] = job["fn"]()
        except Exception as ex: job["res"] = f"ERROR: {ex}"
        job["ev"].set()
    def call(self, f, timeout=120):
        job = {"fn": f, "ev": threading.Event(), "res": None}
        self.req.emit(job); job["ev"].wait(timeout); return job["res"]

class Tools:
    def __init__(self, app):
        self.app = app; self.trusted = set(); self.images = []; self.image_notes = []; self.image_mimes = []; self.last_shot = None; self.made_files = []
        self.code_agent = None; self.document_agent = None; self._browser = None
        self._init_agents()
    def _browser_ctl(self):
        """Контролер Chrome (одна копія на сесію)."""
        if self._browser is None:
            mod = _load_v3_module("browser_control")
            if mod is None: raise RuntimeError("не знайшов модуль browser_control (lura_v3/browser_control.py)")
            c = self.app.cfg if self.app else {}
            self._browser = mod.BrowserController(port=int(c.get("browser_port") or 9222),
                                                  chrome_path=str(c.get("browser_chrome_path") or ""),
                                                  profile_dir=str(c.get("browser_profile_dir") or ""),
                                                  attach_only=bool(c.get("browser_attach")))
        return self._browser
    def t_browser_start(self):
        """Запустити або підключитися до Chrome, щоб керувати браузером."""
        ctl = self._browser_ctl(); ok, msg = ctl.ensure()
        return ("OK: " if ok else "ERROR: ") + msg
    def t_browser(self, action, url="", text="", selector="", key="", x=None, y=None, amount=None,
                  tab=None, js="", max_chars=None):
        """Керування браузером Chrome — один інструмент із багатьма діями."""
        act = str(action or "").strip().lower().replace("-", "_")
        ctl = self._browser_ctl()
        try:
            if act == "open":
                if not url: return "ERROR: вкажи адресу (url)."
                return ctl.navigate(url)
            if act == "read":
                return ctl.read_page(int(max_chars) if max_chars else 6000)
            if act == "click":
                return ctl.click(selector=str(selector or ""), text=str(text or ""), x=x, y=y)
            if act == "type":
                if not text and not selector: return "ERROR: вкажи text або selector."
                return ctl.type_text(str(text or ""), str(selector or ""))
            if act == "press":
                if not key: return "ERROR: вкажи key (напр. enter, ctrl+a, tab)."
                return ctl.press(str(key))
            if act == "scroll":
                return ctl.scroll(int(amount) if amount is not None else 400)
            if act == "find":
                if not text: return "ERROR: вкажи text для пошуку."
                return ctl.find_text(str(text))
            if act == "eval":
                if not js: return "ERROR: вкажи js."
                return ctl.evaluate(str(js))
            if act == "screenshot":
                raw, page_url = ctl.screenshot()
                self.images.append(base64.b64encode(raw).decode("ascii"))
                self.image_mimes.append("image/png")
                self.image_notes.append(T("Ось знімок сторінки в браузері: ") + str(page_url))
                return f"Знімок сторінки готовий ({len(raw)//1024} КБ): {page_url}"
            if act == "tabs":
                return ctl.list_tabs()
            if act == "switch_tab":
                if tab is None: return "ERROR: вкажи tab (номер вкладки)."
                return ctl.switch_tab(tab)
            if act == "new_tab":
                return ctl.new_tab(str(url or ""))
            if act == "close_tab":
                return ctl.close_tab()
            if act == "back":
                return ctl.back()
            if act == "forward":
                return ctl.forward()
            if act == "reload":
                return ctl.reload()
            if act == "console":
                return ctl.console()
            return ("ERROR: невідома дія «%s». Дії: open, read, click, type, press, scroll, find, eval, "
                    "screenshot, tabs, switch_tab, new_tab, close_tab, back, forward, reload, console.") % act
        except Exception as ex:
            return "ERROR: " + str(ex)[:300]
    def _init_agents(self):
        """Підключає файлових агентів до того самого провайдера, що й чат."""
        self.code_agent = None; self.document_agent = None
        if not self.app: return
        cfg = getattr(self.app, "cfg", {})
        url, key, model, kind = self._agent_endpoint(cfg)
        language = cfg.get("language", "uk")
        try:
            # Скільки тексту віддавати моделі за раз: локальна модель має малий контекст (llama_ctx токенів),
            # хмарна — великий. Раніше все йшло одним запитом, і на локальній моделі редагування ламалось.
            local = cfg.get("provider") == "local"
            ctx = int(cfg.get("llama_ctx") or 8192)
            chunk = max(1500, int(ctx * 0.55)) if local else 12000
            extra = {}
            try:
                S = CLOUD_SERVICES.get(api_provider(cfg)) if not local else None
                extra = dict((S or {}).get("extra") or {})        # службові заголовки сервісу (як у чаті)
            except Exception: pass
            if CodeAgent:
                self.code_agent = CodeAgent(url, key, model, language=language, kind=kind,
                                            projects_folder=str(WORKSPACE / "projects"))
                try: self.code_agent.client.extra_headers.update(extra)
                except Exception: pass
            if DocumentAgent:
                try: self.document_agent = DocumentAgent(url, key, model, language=language, kind=kind,
                                                         work_folder=str(WORKSPACE / "agent"),
                                                         output_dir=str(WORKSPACE), chunk_chars=chunk)
                except TypeError:                          # старий document_agent.py без chunk_chars
                    self.document_agent = DocumentAgent(url, key, model, language=language, kind=kind,
                                                        work_folder=str(WORKSPACE / "agent"), output_dir=str(WORKSPACE))
                try: self.document_agent.client.extra_headers.update(extra)
                except Exception: pass
        except Exception as ex:
            log_api_error("tool", str(ex), "agents")
    def _sync_agents(self):
        """Перед кожним викликом агента беремо актуальні адресу/ключ/модель (LM Studio визначає модель уже після старту)."""
        try:
            url, key, model, kind = self._agent_endpoint(getattr(self.app, "cfg", {}))
            for agent in (self.code_agent, self.document_agent):
                if agent is not None:
                    agent.client.url, agent.client.key, agent.client.model = url, key, model
                    agent.client.kind = kind
            if self.document_agent is not None: self.document_agent.rich = getattr(self.app, "cfg", {}).get("provider") != "local"
            if self.document_agent is not None and getattr(self.app, "cfg", {}).get("provider") == "local":
                self.document_agent.chunk_chars = max(1500, int(int(self.app.cfg.get("llama_ctx") or 8192) * .55))
        except Exception: pass
    def _agent_endpoint(self, cfg):
        """Адреса/ключ/модель для агентів — ті самі, що й у чаті (місцеві або хмарні)."""
        try:
            svc = api_provider(cfg)
            S = CLOUD_SERVICES.get(svc)
            if S and cfg.get("provider") == "cloud":
                base = svc_base(cfg, svc) or S.get("base", "")
                if S["kind"] == "google":
                    try: gkey = load_google_keys(cfg)[0]          # поле налаштувань або GEMINI_API_KEY / GOOGLE_API_KEY — як у чаті
                    except Exception: gkey = svc_key(cfg, svc)
                    return "https://generativelanguage.googleapis.com/v1beta", gkey, svc_model(cfg, svc), "google"
                if S["kind"] == "anthropic":
                    return base, svc_key(cfg, svc), svc_model(cfg, svc), "anthropic"
                return openai_root(base), svc_key(cfg, svc), svc_model(cfg, svc), "openai"
            if cfg.get("local_backend") == "lmstudio":
                # та сама модель, що й у чаті: реально завантажена в LM Studio (а не «бита» назва з налаштувань)
                return cfg.get("lmstudio_url") or "http://127.0.0.1:1234/v1", "lm-studio", str(cfg.get("_lms_resolved_model") or "").strip() or "local", "openai"
            port = int(cfg.get("llama_port") or 8080)
            return f"http://127.0.0.1:{port}/v1", "lm-studio", cfg.get("local_model") or "local", "openai"
        except Exception:
            return "http://127.0.0.1:1234/v1", "lm-studio", "local-model", "openai"
    def _agent_text(self, result):
        """Короткий опис для моделі: повний JSON роздуває контекст і ламає малі моделі."""
        if isinstance(result, dict):
            self._remember_agent_files(result)
            status = str(result.get("status") or "").upper()
            brief = self._agent_brief(result)
            if status == "SUCCESS": return "SUCCESS: " + brief
            if status == "ERROR": return "ERROR: " + brief
            return brief
        return str(result)
    def _agent_brief(self, result):
        """Одне-два речення: що створено і де. Без повного JSON."""
        err = str(result.get("error") or "").strip()
        if err: return err[:400]
        bits = []
        for key, label in (("slides", "слайдів"), ("sections", "розділів"), ("sheets", "аркушів"),
                           ("files", "файлів"), ("words", "слів")):
            value = result.get(key)
            if isinstance(value, int) and value: bits.append(f"{value} {label}")
            elif isinstance(value, list) and value: bits.append(f"{len(value)} {label}")
        title = str(result.get("title") or result.get("project") or "").strip()
        path = str(result.get("path") or result.get("archive") or result.get("folder") or "").strip()
        summary = str(result.get("summary") or "").strip()
        line = ""
        if title: line += f"«{title}» "
        if bits: line += "(" + ", ".join(bits) + ") "
        if path: line += f"→ {path}"
        if summary and len(summary) < 240: line += f". {summary}"
        return (line or "Готово").strip()[:600]
    def _remember_agent_files(self, result):
        """Файли, створені агентом, стають доступними для прикріплення в чаті."""
        paths = []
        for key in ("path", "archive"):
            value = result.get(key)
            if value: paths.append(str(value))
        for item in (result.get("files") or []):
            if isinstance(item, dict) and item.get("path"):
                candidate = str(item["path"])
                if Path(candidate).is_file(): paths.append(candidate)
        for candidate in paths:
            try: self._remember_file(candidate)
            except Exception: pass
    def _remember_file(self, path):
        p = Path(path).expanduser()
        if not p.is_absolute(): p = (WORKSPACE / p).resolve()
        if not p.is_file() or p.stat().st_size <= 0:
            return ""
        s = str(p.resolve())
        if s not in self.made_files: self.made_files.append(s)
        return s
    def t_calculator(self, expression, digits=30):
        """Точні обчислення (lura_v3/calculator.py): великі числа, дроби, функції, sympy для алгебри."""
        from lura_v3.calculator import safe_calculate
        return safe_calculate(str(expression), int(digits or 30))
    def run(self, name, args):
        if name in PLUGIN_TOOLS: return PLUGIN_TOOLS[name](args or {})          # інструмент із плагіна
        f = getattr(self, "t_" + name, None)
        if not f: return localized_error("tool", f"unknown tool: {name}")
        try: return str(f(**args))
        except TypeError as ex:
            message = log_api_error("tool", str(ex), name); return "ERROR: " + message
        except requests.Timeout as ex:
            message = log_api_error("timeout", str(ex), name); return "ERROR: " + message
        except requests.RequestException as ex:
            message = log_api_error("connection", str(ex), name); return "ERROR: " + message
        except Exception as ex:
            message = log_api_error("tool", str(ex), name); return "ERROR: " + message
    def confirm(self, kind, text):
        if not self.app.cfg["confirm_dangerous"] or kind in self.trusted: return True
        r = self.app.bridge.call(lambda: ask_dialog(text), 300)
        if r == "always": self.trusted.add(kind)
        return r in ("yes", "always")
    def cmd_allowed(self, cmd):
        c = cmd.strip().lower()
        if re.search(r"[;&|<>`\r\n]|\$\(", c): return False       # ланцюжки команд завжди питають
        for pat in list(self.app.cfg.get("allowed_cmds", [])) + SAFE_CMDS:
            p = pat.strip().lower()
            if not p: continue
            if ("*" in p or "?" in p) and fnmatch.fnmatch(c, p): return True
            if c == p or c.startswith(p + " "): return True
        return False

    def _remember_app(self, name, path):
        """Пам'ятаємо програму, яку вже відкривали, — щоб відкрити знову без уточнень."""
        p = str(path or "")
        if not p or not re.match(r"^[A-Za-z]:[\\/]|^/|^[\\\\]", p): return ""
        key = str(name or "").strip()
        if not key or re.search(r"[\\/]", key): key = Path(p).stem   # передали шлях — ключ = ім'я файлу
        d = self.app.mem.setdefault("apps", {})
        d[key] = p
        jsave(MEM_P, self.app.mem, backup=True)
        return p
    def _remember_site(self, url):
        """Пам'ятаємо сайт, який відкривали (домен → останнє посилання)."""
        try: host = (urlparse(url).netloc or "").lower()
        except Exception: host = ""
        host = re.sub(r"^www\.", "", host.split(":")[0])
        if not host: return ""
        d = self.app.mem.setdefault("sites", {})
        d[host] = url
        jsave(MEM_P, self.app.mem, backup=True)
    def _known_app(self, name):
        """Знайти в пам'яті програму, яку вже відкривали (за назвою)."""
        d = self.app.mem.get("apps", {}) or {}
        if not d: return ""
        q, best = norm(name), (0, "")
        for k, v in d.items():
            n = norm(k)
            sc = 1.0 if n == q else .9 if q and (q in n or n in q) else difflib.SequenceMatcher(None, q, n).ratio()
            if sc > best[0]: best = (sc, v)
        return best[1] if best[0] >= .6 else ""
    def t_open_app(self, name):
        key, err = name.strip().lower(), ""
        hit = self._known_app(name)                       # 1) те, що вже відкривали
        if hit:
            try: launch(hit); return f"Запустила {name} ({hit})"
            except Exception as ex: err = str(ex)
        if key in KNOWN:                                  # 2) відомі програми
            try: launch(KNOWN[key]); return f"Запустила {name}"
            except Exception as ex: err = str(ex)
        p = Path(os.path.expandvars(os.path.expanduser(name)))
        if p.exists():                                    # 3) прямий шлях
            launch(str(p)); self._remember_app(name, str(p)); return f"Відкрила {p}"
        hit = find_sc(self.app.cfg["shortcuts_dir"], name)   # 4) ярлики з папки
        if hit:
            launch(str(hit)); tgt = shortcut_target(hit)
            if tgt and not tgt.lower().startswith("http"):
                self._remember_app(name, tgt); self._remember_app(hit.stem, tgt)
            else:
                self._remember_app(name, str(hit)); self._remember_app(hit.stem, str(hit))
            return f"Запустила ярлик «{hit.stem}»"
        try: launch(name); return f"Запустила {name}"
        except Exception: pass
        found = find_program_exe(name)            # 5) шукаємо exe по всьому ПК
        if found:
            try:
                launch(found); self._remember_app(name, found); self._remember_app(Path(found).stem, found)
                return f"Запустила {name} — знайшла {found}"
            except Exception as ex: err = str(ex)
        names = [x.stem for x in list_sc(self.app.cfg["shortcuts_dir"])][:40]
        known = list(self.app.mem.get("apps", {}) or {})
        setattr(self.app, "pending_app", name)    # 6) не знайшла — просимо ярлик
        return f"Не знайшла «{name}» на цьому комп'ютері. Кинь ярлик у вікно — відкрию." + (f" Ярлики: {', '.join(names[:20])}" if names else "")
    def t_list_shortcuts(self):
        n = sorted({x.stem for x in list_sc(self.app.cfg["shortcuts_dir"])})
        known = self.app.mem.get("apps", {}) or {}
        extra = ", ".join(list(known)[:40])
        return f"Папка: {self.app.cfg['shortcuts_dir']}\r\n" + (", ".join(n[:300]) or "порожньо") + ("\r\nВже відкривала: " + extra if extra else "")
    def t_open_urls(self, urls):
        safe = []
        for raw in urls:
            u = site_url(raw)
            if not u: continue
            safe.append(u); webbrowser.open_new_tab(u); self._remember_site(u); time.sleep(.35)
        if not safe: return "ERROR: не знайшла такий сайт. Відомі: " + ", ".join(list(KNOWN_SITES)[:18])
        return f"SUCCESS: відкрила {len(safe)} сайтів у браузері ноутбука: {', '.join(safe[:5])}"
    def t_search_web(self, query, num=6):
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=UA, timeout=20)
        items = re.findall(r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
        out = []; cl = lambda x: htmlmod.unescape(re.sub(r"<.*?>", "", x)).strip()
        for href, title, snip in items[:int(num)]:
            href = htmlmod.unescape(href); q = parse_qs(urlparse(href).query)
            out.append(f"- {cl(title)}\r\n  {q['uddg'][0] if 'uddg' in q else href}\r\n  {cl(snip)}")
        return "\r\n".join(out) or "Нічого не знайшла."
    def t_fetch_page(self, url, max_chars=8000):
        r = requests.get(url, headers=UA, timeout=25); r.raise_for_status(); r.encoding = r.apparent_encoding or r.encoding
        return html_to_text(r.text)[:int(max_chars)]
    def t_collect_report_sources(self, topic, queries=None, max_sources=6):
        """Повертає фактичні джерела для звіту: URL, заголовок, уривок і текст сторінки."""
        terms = [str(topic)] + [str(x) for x in (queries or [])]
        found, seen = [], set()
        for term in terms[:5]:
            try:
                raw = self.t_search_web(term, num=max(3, int(max_sources)))
            except Exception as ex:
                found.append({"error": str(ex), "query": term}); continue
            urls = re.findall(r"(?m)^\\s*(https?://[^\\s]+)", raw)
            for url in urls:
                if url in seen: continue
                seen.add(url)
                try:
                    text = self.t_fetch_page(url, 6000)
                    found.append({"url": url, "query": term, "text": text[:6000]})
                except Exception as ex:
                    found.append({"url": url, "query": term, "error": str(ex)})
                if len(found) >= int(max_sources): break
            if len(found) >= int(max_sources): break
        return json.dumps({"topic": topic, "sources": found}, ensure_ascii=False, indent=2)[:30000]
    def t_download_web_images(self, query, limit=3):
        """Завантажує тільки зображення з дозволеними ліцензіями Wikimedia Commons."""
        target = WORKSPACE / "web_images"; target.mkdir(parents=True, exist_ok=True)
        images = []
        for index, item in enumerate(self._commons_images(str(query), min(5, int(limit)))):
            try:
                path = target / f"image_{int(time.time())}_{index}.jpg"
                path.write_bytes(item["bytes"]); self._remember_file(path)
                images.append({"path": str(path), "source": item.get("source", ""), "license": item.get("license", ""), "artist": item.get("artist", "")})
            except Exception as ex: images.append({"error": str(ex)})
        return json.dumps({"query": query, "images": images}, ensure_ascii=False, indent=2)
    def _commons_images(self, query, limit=3):
        api = "https://commons.wikimedia.org/w/api.php"
        params = {"action":"query", "format":"json", "generator":"search", "gsrsearch":query, "gsrnamespace":6, "gsrlimit":limit, "prop":"imageinfo", "iiprop":"url|extmetadata", "iiurlwidth":1400}
        response = requests.get(api, params=params, headers=UA, timeout=25); response.raise_for_status()
        result = []
        for page in response.json().get("query", {}).get("pages", {}).values():
            info = (page.get("imageinfo") or [{}])[0]; meta = info.get("extmetadata", {})
            license_name = self._clean_meta(meta.get("LicenseShortName", {}).get("value", ""))
            low = license_name.lower()
            if not ("cc0" in low or "cc by" in low or "public domain" in low) or "nc" in low: continue
            url = info.get("thumburl") or info.get("url")
            if not url: continue
            data = requests.get(url, headers=UA, timeout=30); data.raise_for_status()
            if not data.headers.get("Content-Type", "").lower().startswith("image/") or len(data.content) > 15_000_000: continue
            result.append({"bytes": data.content, "source": info.get("descriptionurl", ""), "license": license_name, "artist": self._clean_meta(meta.get("Artist", {}).get("value", ""))})
        return result
    @staticmethod
    def _clean_meta(value):
        return htmlmod.unescape(re.sub(r"<[^>]+>", "", str(value))).strip()
    def t_code_project(self, prompt, project_name="AI_Project"):
        if not self.code_agent: return "ERROR: code_agent.py недоступний або не ініціалізований"
        self._sync_agents()
        try:
            result = self.code_agent.create(prompt, project_name=project_name, export=True)
            return self._agent_text(result)
        except Exception as ex:
            return "ERROR: " + log_api_error("tool", str(ex), "code_agent")
    def t_document_agent(self, prompt):
        if not self.document_agent: return "ERROR: document_agent.py недоступний або не ініціалізований"
        self._sync_agents()
        try:
            result = self.document_agent.create(prompt)
            return self._agent_text(result)
        except Exception as ex:
            return "ERROR: " + log_api_error("tool", str(ex), "document_agent")
    def t_run_terminal(self, command, shell="cmd", timeout=30, cwd=None):
        if destructive_command(command):
            return "ERROR: " + T("видаляти файли й папки Лура не може — команду відхилено")
        if not self.cmd_allowed(command) and not self.confirm("terminal", f"Виконати в терміналі:\r\n\r\n{command}"): return "Користувач відмовив."
        args = ["powershell", "-NoProfile", "-Command", command] if (IS_WIN and shell == "powershell") else command
        try:
            r = subprocess.run(args, shell=isinstance(args, str), capture_output=True, timeout=min(int(timeout), 120),
                               cwd=cwd or str(Path.home()), creationflags=0x08000000 if IS_WIN else 0)
        except subprocess.TimeoutExpired: return "Таймаут."
        return f"exit={r.returncode}\r\n" + (decode(r.stdout) + decode(r.stderr))[-6000:]
    def t_read_file(self, path, max_chars=15000):
        p = Path(os.path.expandvars(os.path.expanduser(path))); ext = p.suffix.lower()
        if ext == ".pdf":
            from pypdf import PdfReader
            txt = "\r\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        elif ext == ".docx":
            import docx; txt = "\r\n".join(x.text for x in docx.Document(str(p)).paragraphs)
        elif ext in (".pptx", ".xlsx"):
            txt = read_office_text(p, int(max_chars)) or ""
        else: txt = p.read_text("utf-8", errors="replace")
        return txt[:int(max_chars)]
    def t_write_file(self, path, content, append=False):
        p = Path(os.path.expandvars(os.path.expanduser(path)))
        try: inside = p.resolve().is_relative_to(WORKSPACE.resolve())
        except Exception: inside = False
        if not inside and not self.confirm("write", f"Записати файл:\r\n{p}\r\n({len(content)} символів)"): return "Користувач відмовив."
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a" if append else "w", encoding="utf-8") as fh: fh.write(content)
        if inside: self._remember_file(p)
        return f"Збережено {p}"
    def t_create_document(self, content, filename="", title="", template_path=""):
        p = workspace_path(filename or (title or "document"), ".docx")
        if template_path and p.suffix.lower() == ".docx":
            template = Path(template_path)
            if template.suffix.lower() != ".docx" or not template.exists(): return f"ERROR: DOCX-шаблон не знайдено: {template}"
            try:
                import docx; from shutil import copy2
                copy2(str(template), str(p)); doc = docx.Document(str(p)); mapping = {"{{TITLE}}": title or p.stem, "{{DOCUMENT_TITLE}}": title or p.stem, "{{BODY_TEXT}}": content or "", "{{AUTHOR}}": ""}
                for paragraph in doc.paragraphs:
                    for old, new in mapping.items():
                        if old in paragraph.text: paragraph.text = paragraph.text.replace(old, new)
                for table in doc.tables:
                    for row in table.rows:
                        for cell in row.cells:
                            for paragraph in cell.paragraphs:
                                for old, new in mapping.items():
                                    if old in paragraph.text: paragraph.text = paragraph.text.replace(old, new)
                doc.save(str(p))
            except Exception as ex: return f"ERROR: не вдалося заповнити DOCX-шаблон: {ex}"
        else:
            write_any_file(p, title or p.stem, content)
        if not p.is_file() or p.stat().st_size < 20: return f"ERROR: документ не створено: {p}"
        saved = self._remember_file(p)
        if not saved: return f"ERROR: документ недоступний після збереження: {p}"
        return f"SUCCESS: документ збережено у воркспейсі: {saved}"
    def _validate_office_file(self, path, ext):
        p = Path(path)
        if not p.is_file() or p.stat().st_size < 1024: return False
        try:
            with zipfile.ZipFile(str(p)) as z:
                names = set(z.namelist())
                required = "ppt/presentation.xml" if ext == ".pptx" else "word/document.xml"
                return required in names and z.testzip() is None
        except Exception: return False
    def t_create_file(self, filename, content, title=""):
        """Створює файл з будь-яким розширенням: .txt, .md, .csv, .json, .html, .css, .js, .py, .sql, .pdf, .xml — будь-яке."""
        p = workspace_path(filename or (title or "file"), ".txt")
        write_any_file(p, title or p.stem, content)
        if not p.is_file() or p.stat().st_size < 1: return f"ERROR: файл не створено: {p}"
        saved = self._remember_file(p)
        if not saved: return f"ERROR: файл недоступний після збереження: {p}"
        return f"SUCCESS: файл збережено у воркспейсі: {saved}"
    def t_create_presentation(self, title, filename="", slides=None, slides_text="", theme="", design=None, author="", notes="", template_path=""):
        p = workspace_path(filename or title or "presentation", ".pptx")
        if p.suffix.lower() != ".pptx": p = p.with_suffix(".pptx")
        sl = parse_slides(slides, slides_text, title)
        if not sl:
            return "ERROR: модель не передала жодного слайда. Повтори запит із темою та кількістю слайдів."
        if template_path:
            template = Path(template_path)
            if template.suffix.lower() != ".pptx" or not template.exists(): return f"ERROR: PPTX-шаблон не знайдено: {template}"
        # Додаткові поля зберігаємо на рівні даних, щоб модель могла керувати всією композицією.
        payload = {"title": title or p.stem, "subtitle": "", "theme": theme if isinstance(theme, dict) else (design or {}), "author": author, "notes": notes, "slides": sl}
        if template_path:
            values = {"TITLE": payload["title"], "SUBTITLE": payload["subtitle"], "BODY_TEXT": "\n".join(str(x) for item in sl for x in item.get("points", []))}
            try:
                from pptx import Presentation as PptxPresentation
                from shutil import copy2
                copy2(str(template), str(p)); prs = PptxPresentation(str(p)); changed = 0
                for slide in prs.slides:
                    for shape in slide.shapes:
                        if getattr(shape, "has_text_frame", False):
                            old = shape.text; new = old.replace("{{TITLE}}", values["TITLE"]).replace("{{SUBTITLE}}", values["SUBTITLE"]).replace("{{BODY_TEXT}}", values["BODY_TEXT"])
                            if new != old: shape.text = new; changed += 1
                prs.save(str(p))
            except Exception as ex: return f"ERROR: не вдалося заповнити PPTX-шаблон: {ex}"
        elif isinstance(theme, dict) or design or author or notes:
            write_presentation(p, payload["title"], payload["slides"])
        else:
            write_presentation(p, title or p.stem, sl)
        if not self._validate_office_file(p, ".pptx"):
            return f"ERROR: файл презентації не створено або PPTX пошкоджений: {p}"
        saved = self._remember_file(p)
        if not saved or not self._validate_office_file(p, ".pptx"): return f"ERROR: файл презентації недоступний або пошкоджений після збереження: {p}"
        return f"SUCCESS: презентація ({len(sl)} слайдів) збережена у воркспейсі: {saved}"
    def _edit_text_with_model(self, source, instruction, filetype):
        """Use the selected API provider to rewrite each editable text block."""
        prompt = ("Return only valid JSON mapping exact old text to replacement text. "
                  "Rewrite every non-empty text block according to the instruction. Preserve keys exactly. "
                  "If translation or editing is requested, ensure every applicable block is actually changed.\n"
                  f"Target language: {LANG}. File type: {filetype}. Instruction: {instruction}\n"
                  f"Text blocks: {json.dumps(source, ensure_ascii=False)}")
        answer = llm_chat(self.app.cfg, [{"role": "system", "content": "You are a precise file editor. Output only a JSON object."}, {"role": "user", "content": prompt}])
        raw = answer.get("content", "") if isinstance(answer, dict) else str(answer)
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end < start: raise ValueError("Модель не повернула JSON відповідностей")
        result = json.loads(raw[start:end + 1])
        if not isinstance(result, dict): raise ValueError("Відповідності мають бути JSON-об'єктом")
        return {str(k): str(v) for k, v in result.items() if str(k) and str(k) != str(v)}

    def _edit_with_agent(self, source, instruction, filename=""):
        """Редагування через document_agent: блокове, точне, оригінал не чіпається."""
        agent = getattr(self, "document_agent", None)
        if not agent: return ""
        self._sync_agents()
        try: result = agent.edit(str(source), str(instruction), str(filename or ""))
        except Exception as ex: return "ERROR: " + log_api_error("tool", str(ex), "edit")
        if isinstance(result, dict) and str(result.get("status", "")).upper() == "SUCCESS":
            path = str(result.get("path") or "")
            saved = self._remember_file(path) if path else ""
            changed = result.get("blocks_changed")
            tail = f" ({changed} блоків)" if changed else ""
            return f"SUCCESS: файл відредаговано{tail}: {saved or path}"
        err = result.get("error") if isinstance(result, dict) else result
        return "ERROR: " + str(err or "редагування не вдалося")

    def _source_file(self, source, expected_ext=None):
        value = str(source or "").strip()
        tagged = re.search(r"(?:attached_file_path|attached_presentation_path|attached_document_path)\s*:\s*(.+)", value, re.I)
        if tagged: value = tagged.group(1).strip().strip("[]").strip('"')
        if expected_ext is None: expected_ext = Path(value).suffix.lower()
        p = Path(os.path.expandvars(os.path.expanduser(value.strip('"'))))
        if not p.is_absolute():
            choices = [WORKSPACE / p.name, TEMPLATES / p.name]
            p = next((x for x in choices if x.exists()), p.resolve())
        if p.suffix.lower() != expected_ext or not p.is_file(): raise FileNotFoundError(f"Не знайдено файл {expected_ext}: {p}")
        return p

    def t_edit_presentation(self, source, instruction, filename="", replacements=None, slides=None):
        try:
            src = self._source_file(source, ".pptx")
        except Exception as ex:
            return f"ERROR: {ex}"
        if not replacements:
            done = self._edit_with_agent(str(src), instruction, filename)
            if done: return done
        out = workspace_path(filename or f"{src.stem}_edited", ".pptx")
        if out.resolve() == src.resolve(): out = workspace_path(f"{src.stem}_edited", ".pptx")
        from pptx import Presentation
        prs = Presentation(str(src))
        replacements = dict(replacements or {})
        # Якщо користувач не передав точні заміни, модель формує їх для перекладу/переписування.
        if not replacements:
            current = []
            for index, slide in enumerate(prs.slides, 1):
                texts = []
                for shape in slide.shapes:
                    if getattr(shape, "has_text_frame", False) and shape.text.strip():
                        texts.append(shape.text)
                current.append({"slide": index, "texts": texts})
            try:
                replacements = self._edit_text_with_model(current, instruction, "PPTX")
            except Exception as ex:
                return f"ERROR: не вдалося підготувати редагування: {ex}"
        changed = 0
        for slide in prs.slides:
            for shape in slide.shapes:
                if not getattr(shape, "has_text_frame", False): continue
                old_text = shape.text
                new_text = old_text
                for old, new in replacements.items():
                    if str(old) in new_text: new_text = new_text.replace(str(old), str(new))
                if slides is not None and slide.index < len(slides) and shape == next((s for s in slide.shapes if getattr(s, "has_text_frame", False)), None):
                    item = slides[slide.index] if isinstance(slides[slide.index], dict) else {}
                    if item.get("title"): new_text = str(item["title"])
                    elif item.get("points"): new_text = "\n".join(str(x) for x in item["points"])
                if new_text != old_text:
                    shape.text = new_text
                    changed += 1
        if changed == 0:
            return "ERROR: жодного текстового блоку не змінено. Перевір інструкцію або повтори редагування."
        prs.save(str(out))
        if not out.exists() or out.stat().st_size < 1024:
            return f"ERROR: відредагований файл не створено або він порожній: {out}"
        saved = self._remember_file(out)
        if not saved or not self._validate_office_file(out, ".pptx"): return f"ERROR: відредагований файл недоступний або пошкоджений: {out}"
        return f"SUCCESS: презентацію відредаговано ({changed} текстових блоків): {saved}"
    def t_edit_document(self, source, instruction, filename="", replacements=None):
        try: src = self._source_file(source, ".docx")
        except Exception as ex: return f"ERROR: {ex}"
        if not replacements:
            done = self._edit_with_agent(str(src), instruction, filename)
            if done: return done
        out = workspace_path(filename or f"{src.stem}_edited.docx", ".docx")
        if out.resolve() == src.resolve(): out = workspace_path(f"{src.stem}_edited.docx", ".docx")
        try:
            import docx
            from shutil import copy2
            copy2(str(src), str(out)); doc = docx.Document(str(out))
            pairs = dict(replacements or {})
            if not pairs:
                blocks = [p.text for p in doc.paragraphs if p.text.strip()]
                blocks.extend(cell.text for table in doc.tables for row in table.rows for cell in row.cells if cell.text.strip())
                pairs = self._edit_text_with_model(blocks, instruction, "DOCX")

            changed = 0
            for p in doc.paragraphs:
                old = p.text; new = old
                for a, b in pairs.items(): new = new.replace(a, b)
                if new != old: p.text = new; changed += 1
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        old = cell.text; new = old
                        for a, b in pairs.items(): new = new.replace(a, b)
                        if new != old: cell.text = new; changed += 1
            if not changed: return "ERROR: редагування не змінило жодного текстового блоку DOCX."
            doc.save(str(out))
            if not out.is_file() or out.stat().st_size < 1000: return f"ERROR: DOCX результат не створився: {out}"
            saved = self._remember_file(out)
            return f"SUCCESS: DOCX відредаговано ({changed} блоків): {saved}" if saved else f"ERROR: DOCX недоступний: {out}"
        except Exception as ex: return f"ERROR: не вдалося відредагувати DOCX: {ex}"

    def t_edit_text_file(self, source, instruction, filename="", replacements=None):
        try: src = self._source_file(source)
        except Exception as ex: return f"ERROR: {ex}"
        if src.suffix.lower() in {".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".pdf"}:
            return "ERROR: це формат Office/PDF — використай відповідний інструмент: edit_document, edit_spreadsheet або edit_presentation."
        if not replacements:
            done = self._edit_with_agent(str(src), instruction, filename)
            if done: return done
        try:
            old = src.read_text(encoding="utf-8", errors="replace")
            pairs = dict(replacements or {})
            if not pairs: pairs = self._edit_text_with_model({"content": old[:20000]}, instruction, src.suffix)
            new = old
            for a, b in pairs.items(): new = new.replace(a, b)
            if new == old: return "ERROR: текст не змінився; не створюю фальшиву копію."
            out = workspace_path(filename or f"{src.stem}_edited{src.suffix}", src.suffix)
            out.write_text(new, encoding="utf-8")
            saved = self._remember_file(out)
            return f"SUCCESS: файл відредаговано: {saved}" if saved else f"ERROR: результат недоступний: {out}"
        except Exception as ex: return f"ERROR: редагування не вдалося: {ex}"

    def t_edit_spreadsheet(self, source, instruction, filename="", replacements=None):
        try: src = self._source_file(source, ".xlsx")
        except Exception as ex: return f"ERROR: {ex}"
        if not replacements:
            done = self._edit_with_agent(str(src), instruction, filename)
            if done: return done
        out = workspace_path(filename or f"{src.stem}_edited.xlsx", ".xlsx")
        if out.resolve() == src.resolve(): out = workspace_path(f"{src.stem}_edited.xlsx", ".xlsx")
        try:
            from openpyxl import load_workbook
            from shutil import copy2
            copy2(str(src), str(out)); wb = load_workbook(str(out)); changed = 0
            pairs = dict(replacements or {})
            if not pairs:
                blocks = [str(cell.value) for ws in wb.worksheets for row in ws.iter_rows() for cell in row if cell.value is not None]
                pairs = self._edit_text_with_model(blocks, instruction, "XLSX")
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str):
                            old = cell.value; new = old
                            for a, b in pairs.items(): new = new.replace(a, b)
                            if new != old: cell.value = new; changed += 1
            if not changed: return "ERROR: редагування не змінило жодної клітинки XLSX."
            wb.save(str(out))
            if not out.is_file() or out.stat().st_size < 1024: return f"ERROR: XLSX результат не створено: {out}"
            saved = self._remember_file(out)
            if not saved: return f"ERROR: результат таблиці недоступний: {out}"
            return f"SUCCESS: таблицю відредаговано ({changed} клітинок): {saved}" if saved else f"ERROR: таблиця недоступна: {out}"

        except Exception as ex: return f"ERROR: не вдалося відредагувати XLSX: {ex}"

    def t_create_spreadsheet(self, filename="", sheet="Sheet1", headers=None, rows=None, csv=""):
        p = workspace_path(filename or sheet or "table", ".xlsx")
        if p.suffix.lower() != ".xlsx": p = p.with_suffix(".xlsx")
        write_spreadsheet(p, sheet, _as_list(headers), [_as_list(r) for r in _as_list(rows)], csv)
        self._remember_file(p)
        return f"Таблиця збережена у воркспейсі: {p}"
    def t_list_templates(self, format=""):
        dirs = [TEMPLATE_DIRS.get(str(format).lower(), TEMPLATE_DIRS["other"])] if format else list(TEMPLATE_DIRS.values())
        files = []
        for folder in dirs:
            if folder.exists(): files.extend(sorted((x for x in folder.iterdir() if x.is_file()), key=lambda x: x.stat().st_mtime, reverse=True))
        if not files: return f"Шаблонів ще немає. Додавай їх у {TEMPLATES} або перетягни файл у вікно Lura."
        return "Доступні шаблони:\n" + "\n".join(f"- {x.stem} [{x.suffix.lower()}] — {x}" for x in files[:100])
    def t_list_workspace(self):
        """Показати дерево робочого простору Лури: папки й файли (щоб бачити, що вже створено)."""
        if not WORKSPACE.exists(): return f"Воркспейс порожній ({WORKSPACE})"
        rows = []
        try: items = sorted(WORKSPACE.rglob("*"), key=lambda p: (len(p.parts), str(p).lower()))
        except Exception: items = []
        for p in items:
            if len(rows) >= 120: rows.append("…"); break
            try:
                rel = p.relative_to(WORKSPACE)
                size = "" if p.is_dir() else fmt_size(p.stat().st_size)
            except Exception: continue
            rows.append(f"{'[D] ' if p.is_dir() else '    '}{rel}{('  ' + size) if size else ''}")
        if not rows: return f"Воркспейс порожній ({WORKSPACE})"
        return f"Воркспейс {WORKSPACE}:\r\n" + "\r\n".join(rows)
    def t_list_dir(self, path=None):
        p = Path(os.path.expandvars(os.path.expanduser(path or "~")))
        return "\r\n".join(f"{'[D] ' if x.is_dir() else ''}{x.name}" for x in sorted(p.iterdir())[:200])
    def t_find_files(self, pattern, root=None):
        root, t0, out = os.path.expanduser(root or "~"), time.time(), []
        for r, ds, fs in os.walk(root):
            ds[:] = [d for d in ds if not d.startswith(".") and d.lower() not in ("node_modules", "windows", "appdata")]
            out += [os.path.join(r, f) for f in fs if fnmatch.fnmatch(f.lower(), pattern.lower())]
            if len(out) >= 30 or time.time() - t0 > 8: break
        return "\r\n".join(out) or "Не знайшла."
    def t_clipboard_get(self): return self.app.bridge.call(lambda: QGuiApplication.clipboard().text()) or "(порожньо)"
    def t_clipboard_set(self, text): self.app.bridge.call(lambda: QGuiApplication.clipboard().setText(text)); return "Скопійовано."
    def t_look_at_screen(self):
        if not self.app.cfg["vision"]: return "Бачення екрана вимкнене в налаштуваннях."
        if not self.app.cfg.get("screen_by_model", True) and not getattr(self.app, "_screen_user_asked", False):
            return "Користувач вимкнув самостійний перегляд екрана: не дивись на екран, поки він сам про це не попросить."
        if not self.app.can_see_images():
            return "Поточна модель не бачить зображень — подивитися на екран неможливо. Скажи про це користувачу ввічливо, одним реченням."
        r = self.app.bridge.call(self.app.grab_screen)
        if not isinstance(r, tuple): return f"Не вдалось: {r}"
        self.images.append(r[0]); self.image_mimes.append("image/jpeg"); self.image_notes.append(T("Ось скріншот екрана:")); self.last_shot = r[1]
        return f"Скріншот {r[1][0]}x{r[1][1]} зроблено — дивись зображення нижче. Координати для кліків бери з нього."
    def t_wait(self, seconds): time.sleep(clamp(float(seconds), .5, 10)); return "ok"
    def t_active_window(self):
        if not IS_WIN: return "Підтримується лише на Windows."
        import ctypes
        u = ctypes.windll.user32; h = u.GetForegroundWindow(); b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(h, b, 300)
        return b.value or "(без заголовка)"
    def t_system_info(self, processes=False):
        s = f"{dt.datetime.now():%A %Y-%m-%d %H:%M}; {platform.platform()}"
        try:
            import psutil
            s += f"; CPU {psutil.cpu_percent(.3)}%; RAM {psutil.virtual_memory().percent}%"
            b = psutil.sensors_battery()
            if b: s += f"; батарея {b.percent:.0f}%{' (заряджається)' if b.power_plugged else ''}"
            if processes:
                ps = sorted(psutil.process_iter(["name", "memory_percent"]), key=lambda x: x.info["memory_percent"] or 0, reverse=True)[:15]
                s += "\r\nПроцеси: " + ", ".join(x.info["name"] for x in ps)
        except ImportError: s += " (psutil не встановлено)"
        return s
    def t_close_top_window(self):
        if IS_WIN:
            skip = self.app.bridge.call(self.app.own_hwnds)
            hit = top_window_excluding(skip if isinstance(skip, set) else set())
            if not hit: return "Не знайшла вікна для закриття."
            if not self.confirm("close", f"Закрити вікно: {hit[1]}?"): return "Користувач відмовив."
            import ctypes; ctypes.windll.user32.PostMessageW(hit[0], 0x0010, 0, 0)    # WM_CLOSE — ввічливо
            return f"Закрила вікно «{hit[1]}»."
        xd = shutil.which("xdotool")
        if xd and self.confirm("close", "Закрити активне вікно?"): subprocess.run([xd, "getactivewindow", "windowclose"]); return "Закрила активне вікно."
        return "Закриття верхнього вікна підтримується на Windows (на Linux потрібен xdotool)."
    def t_close_app(self, process_name):
        if not self.confirm("close", f"Закрити програму: {process_name}?"): return "Користувач відмовив."
        n = process_name if process_name.lower().endswith(".exe") or not IS_WIN else process_name + ".exe"
        r = subprocess.run(["taskkill", "/IM", n, "/F"] if IS_WIN else ["pkill", "-f", process_name], capture_output=True)
        return "Закрила." if r.returncode == 0 else "Не вдалось (може, її не запущено)."
    def _gui(self):
        try: import pyautogui; pyautogui.FAILSAFE = False; return pyautogui
        except ImportError: raise RuntimeError("Потрібно: pip install pyautogui")
    def t_mouse_click(self, x, y, button="left", double=False):
        pg = self._gui()
        if not self.confirm("input", f"Клікнути мишею ({int(x)}, {int(y)})?"): return "Користувач відмовив."
        sw, sh = pg.size()
        if self.last_shot: x, y = x * sw / self.last_shot[0], y * sh / self.last_shot[1]
        pg.click(x, y, clicks=2 if double else 1, button=button); return "Клікнула."
    def t_type_text(self, text):
        pg = self._gui()
        if not self.confirm("input", f"Надрукувати текст:\r\n{text[:200]}"): return "Користувач відмовив."
        self.app.bridge.call(lambda: QGuiApplication.clipboard().setText(text)); time.sleep(.1)
        pg.hotkey("command" if IS_MAC else "ctrl", "v"); return "Надрукувала."
    def t_press_keys(self, keys):
        pg = self._gui()
        if not self.confirm("input", f"Натиснути: {keys}"): return "Користувач відмовив."
        pg.hotkey(*[k.strip() for k in keys.split("+")]); return "Натиснула."
    def t_scroll(self, amount):
        pg = self._gui()
        if not self.confirm("input", "Прокрутити сторінку?"): return "Користувач відмовив."
        pg.scroll(int(amount)); return "ok"
    def t_remember(self, key, value, category=None):
        cat = str(category or "").strip().lower()
        if cat in WEB_CAT_NAME: web_add_note(self.app.mem, cat, f"{key}: {value}")
        else: self.app.mem["facts"][key] = value
        jsave(MEM_P, self.app.mem, backup=True); return f"Запам'ятала: {key} = {value}"
    def t_forget(self, key):
        self.app.mem["facts"].pop(key, None); k = str(key).lower()
        self.app.mem["notes"] = [n for n in self.app.mem.get("notes", []) if k not in str(n.get("text", "")).lower()]
        jsave(MEM_P, self.app.mem, backup=True); return "Забула."
    def t_save_preference(self, text):
        pr = self.app.mem["prefs"]
        if not any(x["text"].lower() == text.lower() for x in pr): pr.append({"id": max([x["id"] for x in pr] + [0]) + 1, "text": text})
        jsave(MEM_P, self.app.mem, backup=True); return f"Запам'ятала побажання: {text}"
    def t_remove_preference(self, id):
        self.app.mem["prefs"][:] = [x for x in self.app.mem["prefs"] if x["id"] != int(id)]; jsave(MEM_P, self.app.mem, backup=True); return "Прибрала."
    def t_set_behavior(self, proactive=None, proactive_min=None, proactive_max=None, sound=None):
        c = self.app.cfg
        if proactive is not None: c["proactive"] = bool(proactive)
        if proactive_min: c["proactive_min"] = max(1, int(proactive_min))
        if proactive_max: c["proactive_max"] = max(c["proactive_min"] + 1, int(proactive_max))
        if sound is not None: c["sound"] = bool(sound)
        jsave(CFG_P, c); self.app.next_pro = time.time() + random.uniform(c["proactive_min"], c["proactive_max"]) * 60
        return f"Готово: писати першою={'так' if c['proactive'] else 'ні'} ({c['proactive_min']}–{c['proactive_max']} хв), звук={'так' if c['sound'] else 'ні'}. Нагадування працюють завжди."
    def t_recall(self):
        a = "\r\n".join(f"{k}: {v}" for k, v in self.app.mem["facts"].items()) or "фактів поки нема"
        b = "\r\n".join(f"#{x['id']} {x['text']}" for x in self.app.mem["prefs"]) or "побажань поки нема"
        return f"Факти:\r\n{a}\r\nПобажання:\r\n{b}"
    def t_search_chat_history(self, query, limit=4):
        return self.app.bridge.call(lambda: self.app.search_chat_history(query, limit), 20)
    def t_set_reminder(self, text, in_minutes=None, at=None, repeat_minutes=0):
        now = dt.datetime.now()
        if in_minutes is not None: due = now + dt.timedelta(minutes=float(in_minutes))
        elif at:
            s = at.strip().replace("T", " ")
            try: due = dt.datetime.fromisoformat(s)
            except ValueError:
                m = re.match(r"^(\d{1,2})[:.](\d{2})$", s)
                if not m: return "Невідомий формат часу: 'YYYY-MM-DD HH:MM' або 'HH:MM'"
                due = now.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
                if due <= now: due += dt.timedelta(days=1)
        else: return "Вкажи in_minutes або at."
        with self.app.lock:
            rid = max([r["id"] for r in self.app.rem] + [0]) + 1
            self.app.rem.append({"id": rid, "text": text, "due": due.timestamp(), "repeat": float(repeat_minutes or 0)}); jsave(REM_P, self.app.rem)
        return f"Нагадування #{rid} на {due:%Y-%m-%d %H:%M}"
    def t_list_reminders(self):
        return "\r\n".join(f"#{r['id']} {dt.datetime.fromtimestamp(r['due']):%Y-%m-%d %H:%M} — {r['text']}" for r in self.app.rem) or "Немає."
    def t_cancel_reminder(self, id):
        with self.app.lock: self.app.rem[:] = [r for r in self.app.rem if r["id"] != int(id)]; jsave(REM_P, self.app.rem)
        return "Скасовано."
    def _music_page(self):
        page = self.app.bridge.call(lambda: getattr(self.app, "music_page", None), 10)
        if page is None: raise RuntimeError("Lura music drawer is unavailable")
        return page
    def t_music_playlists(self):
        page = self._music_page()
        return self.app.bridge.call(lambda: page.describe_playlists(), 10)
    def t_music_playlist_create(self, name):
        page = self._music_page()
        return self.app.bridge.call(lambda: f"Плейлист «{page.create_playlist(name)['name']}» створено.\n" + page.describe_playlists(), 10)
    def t_music_list(self, query="", playlist=""):
        page = self._music_page()
        def go():
            pl = page.find_playlist(playlist) if str(playlist or "").strip() else page._active()
            if pl is None: return f"Плейлиста «{playlist}» немає.\n" + page.describe_playlists()
            q = str(query or "").casefold()
            return f"[{pl['name']}]\n" + ("\n".join(row.get("title", Path(row["path"]).stem) for row in pl["tracks"] if not q or q in row.get("title", "").casefold()) or "Плейлист порожній.")
        return self.app.bridge.call(go, 10)
    def t_music_add(self, paths, cover_path="", playlist=""):
        page = self._music_page()
        return self.app.bridge.call(lambda: page.add_paths(paths, cover_path, playlist), 20)
    def t_music_play(self, query="", playlist=""):
        page = self._music_page()
        return self.app.bridge.call(lambda: page.play_matching(query, playlist), 10)
    def t_music_pause(self):
        page = self._music_page()
        self.app.bridge.call(lambda: page.pause(), 10)
        return "Музику призупинено."
    def t_music_next(self):
        page = self._music_page()
        return self.app.bridge.call(lambda: page.next(), 10) or "Перейшла до наступного треку."

# ═══════════════════════════ LLM: стрімінг + промти ═══════════════════════════
_GOOGLE_KEY_LOCK = threading.Lock()
_GOOGLE_KEY_INDEX = 0

def load_google_keys(cfg):
    """Use legacy config, environment, or the v3 system credential vault; never a project key file."""
    keys = [str(cfg.get("google_api_key") or svc_key(cfg, "google") or "").strip()]
    env_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if env_key and env_key.strip(): keys.insert(0, env_key.strip())
    try:
        from lura_v3.google_gemini import get_key as _v3_google_key
        vault_key = _v3_google_key()
        if vault_key: keys.insert(0, vault_key)
    except Exception: pass
    keys = list(dict.fromkeys(k for k in keys if k))
    if not keys: raise RuntimeError(T("Введи ключ Google API у налаштуваннях (шестерня) — і все запрацює."))
    return keys

def next_google_key(keys):
    global _GOOGLE_KEY_INDEX
    with _GOOGLE_KEY_LOCK:
        idx = _GOOGLE_KEY_INDEX % len(keys)
        _GOOGLE_KEY_INDEX = (idx + 1) % len(keys)
    return keys[idx]

def google_schema(schema):
    """Convert the OpenAI-style function schema to Gemini REST schema."""
    if isinstance(schema, list): return [google_schema(x) for x in schema]
    if not isinstance(schema, dict): return schema
    out = {}
    properties = schema.get("properties")
    for key, value in schema.items():
        if key == "type": out[key] = str(value).upper()
        elif key == "properties":
            # словник «ім'я → схема властивості»: конвертуємо КОЖНУ властивість окремо
            out[key] = {name: google_schema(sub) for name, sub in value.items()} if isinstance(value, dict) else {}
        elif key == "items": out[key] = google_schema(value)
        elif key == "required":
            # Gemini rejects required names absent from the sibling properties map.
            valid = set(properties) if isinstance(properties, dict) else set()
            names = [name for name in value if name in valid] if isinstance(value, (list, tuple)) else []
            if names: out[key] = names
        elif key in ("description", "enum", "format", "nullable"): out[key] = value
    return out

def google_request_data(messages, tools):
    system = ""
    contents = []
    tool_names = {}
    for msg in messages:
        role = msg.get("role", "user")
        if role == "system":
            system += ("\n" if system else "") + str(msg.get("content", ""))
            continue
        parts = []
        content = msg.get("content", "")
        if isinstance(content, str):
            if content: parts.append({"text": content})
        elif isinstance(content, list):
            for item in content:
                if not isinstance(item, dict): continue
                if item.get("type") == "text": parts.append({"text": str(item.get("text", ""))})
                elif item.get("type") == "image_url":
                    uri = (item.get("image_url") or {}).get("url", "")
                    m = re.match(r"data:([^;,]+);base64,(.+)", uri, re.S)
                    if m: parts.append({"inline_data": {"mime_type": m.group(1), "data": m.group(2)}})
        if role == "assistant":
            for call in msg.get("tool_calls") or []:
                fn = call.get("function") or {}; name = fn.get("name", "")
                try: args = json.loads(fn.get("arguments") or "{}")
                except Exception: args = {}
                if name:
                    parts.append({"functionCall": {"name": name, "args": args}})
                    tool_names[call.get("id", "")] = name
            gemini_role = "model"
        elif role == "tool":
            name = tool_names.get(msg.get("tool_call_id", ""), "tool")
            parts = [{"functionResponse": {"name": name, "response": {"result": str(content)}}}]
            gemini_role = "user"
        else: gemini_role = "user"
        if parts:
            if contents and contents[-1]["role"] == gemini_role: contents[-1]["parts"].extend(parts)
            else: contents.append({"role": gemini_role, "parts": parts})
    body = {"contents": contents, "generationConfig": {"temperature": .8}}
    if system: body["systemInstruction"] = {"parts": [{"text": system}]}
    declarations = []
    for item in tools or []:
        fn = item.get("function") or {}
        if not fn.get("name"): continue
        decl = {"name": fn["name"]}
        if fn.get("description"): decl["description"] = fn["description"]
        if fn.get("parameters"): decl["parameters"] = google_schema(fn["parameters"])
        declarations.append(decl)
    if declarations: body["tools"] = [{"functionDeclarations": declarations}]
    return body

def google_generate(cfg, messages, tools=None, on_delta=None, stream=True):
    keys = load_google_keys(cfg)
    model = svc_model(cfg, "google").removeprefix("models/")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:" + ("streamGenerateContent?alt=sse" if stream else "generateContent")
    body = google_request_data(messages, tools)
    response = None; last_error = ""
    for _ in range(len(keys)):
        key = next_google_key(keys)
        try:
            r = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                             json=body, timeout=(15, 240), stream=stream)
        except requests.RequestException as ex:
            last_error = str(ex); continue
        if r.status_code == 200:
            response = r; break
        try: detail = r.json().get("error", {}).get("message", r.text[:300])
        except Exception: detail = r.text[:300]
        last_error = f"{r.status_code}: {detail}"; status = r.status_code; r.close()
        if status not in (401, 403, 429): raise RuntimeError(last_error)
    if response is None: raise RuntimeError(T("Google Gemini: запит відхилено всіма ключами. ") + last_error)
    content, calls = "", {}
    try:
        if stream:
            events = (line.decode("utf-8", "ignore")[5:].strip() for line in response.iter_lines() if line and line.startswith(b"data:"))
            chunks = (json.loads(data) for data in events if data and data != "[DONE]")
        else: chunks = iter([response.json()])
        for chunk in chunks:
            if chunk.get("error"): raise RuntimeError(str(chunk["error"])[:300])
            for candidate in chunk.get("candidates") or []:
                parts = ((candidate.get("content") or {}).get("parts") or [])
                for part_index, part in enumerate(parts):
                    if part.get("text"):
                        content += part["text"]
                        if on_delta: on_delta(content)
                    fc = part.get("functionCall") or {}
                    if fc.get("name"):
                        calls[part_index] = {"id": f"google-{part_index}", "type": "function",
                            "function": {"name": fc["name"], "arguments": json.dumps(fc.get("args") or {}, ensure_ascii=False)}}
    finally: response.close()
    return {"content": content, "tool_calls": [calls[i] for i in sorted(calls)]}

def api_provider(cfg):
    """Return the selected cloud API backend, or the local backend."""
    return cfg.get("cloud_provider", "openrouter") if cfg.get("provider") == "cloud" else cfg.get("provider", "cloud")

def anthropic_request_data(messages, tools):
    """Конвертація OpenAI-стилю в Messages API Anthropic (roles чергуються, tool_use/tool_result блоками)."""
    system, out = "", []
    for msg in messages:
        role, content = msg.get("role"), msg.get("content", "")
        if role == "system":
            system += ("\n" if system else "") + str(content); continue
        if role == "tool":      # результат інструмента — блоком у role "user"
            out.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": msg.get("tool_call_id", ""),
                                                     "content": str(content)}]})
        elif role == "assistant":
            blocks = []
            if isinstance(content, str) and content: blocks.append({"type": "text", "text": content})
            for call in msg.get("tool_calls") or []:
                fn = call.get("function") or {}
                try: args = json.loads(fn.get("arguments") or "{}")
                except Exception: args = {}
                if fn.get("name"):
                    blocks.append({"type": "tool_use", "id": call.get("id") or fn["name"], "name": fn["name"], "input": args})
            out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]})
        else:                   # user
            if isinstance(content, str):
                out.append({"role": "user", "content": [{"type": "text", "text": content or " "}]})
            else:
                blocks = []
                for item in content if isinstance(content, list) else []:
                    if not isinstance(item, dict): continue
                    if item.get("type") == "text": blocks.append({"type": "text", "text": str(item.get("text", ""))})
                    elif item.get("type") == "image_url":
                        m = re.match(r"data:([^;,]+);base64,(.+)", (item.get("image_url") or {}).get("url", ""), re.S)
                        if m: blocks.append({"type": "image", "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)}})
                out.append({"role": "user", "content": blocks or [{"type": "text", "text": " "}]})
    merged = []      # Anthropic вимагає чергування ролей — зливаємо сусідні однакові
    for m in out:
        if merged and merged[-1]["role"] == m["role"]: merged[-1]["content"] = merged[-1]["content"] + m["content"]
        else: merged.append(m)
    body = {"max_tokens": 8192 if AGENT_MODE else 2048, "temperature": .8, "messages": merged}
    if system: body["system"] = system
    if tools:
        body["tools"] = [{"name": (f.get("function") or {}).get("name"),
                          "description": (f.get("function") or {}).get("description", ""),
                          "input_schema": (f.get("function") or {}).get("parameters") or {"type": "object", "properties": {}}}
                         for f in tools if (f.get("function") or {}).get("name")]
    return body

def anthropic_generate(cfg, messages, tools=None, on_delta=None, stream=True):
    """Anthropic Messages API: стрімінг SSE (text_delta / input_json_delta) і tool_use блоки."""
    svc = api_provider(cfg); key = svc_key(cfg, svc)
    if not key: raise RuntimeError(T("Немає ключа {title} — відкрий налаштування (шестерня) і встав його.").replace("{title}", CLOUD_SERVICES[svc]['title']))
    body = anthropic_request_data(messages, tools); body["model"] = svc_model(cfg, svc)
    url = svc_base(cfg, svc).rstrip("/") + "/v1/messages"
    hdr = {"x-api-key": key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
    if not stream:
        r = requests.post(url, headers=hdr, json=body, timeout=240)
        if r.status_code != 200: raise RuntimeError(f"{r.status_code}: {r.text[:300]}")
        j = r.json()
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        calls = [{"id": b.get("id", ""), "type": "function",
                  "function": {"name": b.get("name", ""), "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)}}
                 for b in j.get("content", []) if b.get("type") == "tool_use"]
        return {"content": text, "tool_calls": calls}
    r = requests.post(url, headers=hdr, json={**body, "stream": True}, timeout=(15, 240), stream=True)
    if r.status_code != 200: raise RuntimeError(f"{r.status_code}: {r.text[:300]}")
    content, calls = "", {}
    try:
        for raw in r.iter_lines():
            if not raw: continue
            line = raw.decode("utf-8", "ignore")
            if not line.startswith("data:"): continue
            try: j = json.loads(line[5:].strip())
            except Exception: continue
            if j.get("type") == "error": raise RuntimeError(str(j.get("error"))[:300])
            if j.get("type") == "content_block_start":
                b = j.get("content_block") or {}
                if b.get("type") == "tool_use":
                    calls[j.get("index", 0)] = {"id": b.get("id", ""), "type": "function",
                                                "function": {"name": b.get("name", ""), "arguments": ""}}
            elif j.get("type") == "content_block_delta":
                d = j.get("delta") or {}
                if d.get("type") == "text_delta" and d.get("text"):
                    content += d["text"]
                    if on_delta: on_delta(content)
                elif d.get("type") == "input_json_delta":
                    ci = calls.get(j.get("index", 0))
                    if ci is not None: ci["function"]["arguments"] += d.get("partial_json", "")
    finally: r.close()
    return {"content": content, "tool_calls": [calls[i] for i in sorted(calls)]}

def fetch_models(cfg, svc):
    """Список id моделей обраного сервісу (для вибору й пошуку в налаштуваннях). Викликається у фоні."""
    S = CLOUD_SERVICES[svc]; key = svc_key(cfg, svc)
    if svc == "google":
        if not key:
            try: key = load_google_keys(cfg)[0]
            except Exception: key = ""
        if not key: raise RuntimeError(T("Введи ключ Google API — тоді підвантажу список моделей."))
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key}, timeout=20)
        if r.status_code != 200: raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        ids = [m.get("name", "").split("/")[-1] for m in r.json().get("models", [])
               if "generateContent" in (m.get("supportedGenerationMethods") or ["generateContent"])]
        return sorted(ids)
    if not key and not S.get("key_optional"): raise RuntimeError(T("Введи API-ключ — тоді підвантажу список моделей."))
    if S["kind"] == "anthropic":
        r = requests.get(svc_base(cfg, svc).rstrip("/") + "/v1/models", timeout=20,
                         headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        if r.status_code != 200: raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        return sorted(m.get("id", "") for m in r.json().get("data", []) if m.get("id"))
    r = requests.get(openai_root(svc_base(cfg, svc)) + "/models", timeout=20, headers=({"Authorization": "Bearer " + key} if key else {}))
    if r.status_code != 200: raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
    return sorted(m.get("id", "") for m in r.json().get("data", []) if m.get("id"))

class ModelFetcher(QThread):
    """Тягне список моделей у фоні, щоб налаштування не зависали."""
    done = pyqtSignal(str, list, str)
    def __init__(self, cfg, svc):
        super().__init__(); self.cfg, self.svc = cfg, svc
    def run(self):
        try: self.done.emit(self.svc, fetch_models(self.cfg, self.svc), "")
        except Exception as e: self.done.emit(self.svc, [], str(e))

def endpoint(cfg, vision=False):
    svc = api_provider(cfg); S = CLOUD_SERVICES.get(svc)
    if S and S["kind"] != "google" and cfg.get("provider") == "cloud":
        key = svc_key(cfg, svc)
        if not key and not S.get("key_optional"): raise RuntimeError(T("Немає ключа {title} — відкрий налаштування (шестерня) і встав його.").replace("{title}", T(S['title'])))
        if S["kind"] == "anthropic":
            return svc_base(cfg, svc).rstrip("/") + "/v1/messages", svc_model(cfg, svc), {"x-api-key": key, "anthropic-version": "2023-06-01"}
        hdr = {"Authorization": "Bearer " + key} if key else {}
        hdr.update(S.get("extra") or {})
        if not svc_base(cfg, svc): raise RuntimeError(T("Вкажи адресу сервера (base URL) у налаштуваннях."))
        return openai_root(svc_base(cfg, svc)) + "/chat/completions", svc_model(cfg, svc), hdr
    if cfg["local_backend"] == "lmstudio":
        base = cfg["lmstudio_url"].rstrip("/")
        # основна модель — та, що реально завантажена в LM Studio (або псевдонім "local"),
        # якщо сервер ще не звірив список; «бита» назва з налаштувань відповіді не ламає
        resolved = str(cfg.get("_lms_resolved_model") or "").strip() or "local"
        model = ((cfg.get("lmstudio_vision_model") or "").strip() if vision else "") or resolved
        return base + "/chat/completions", model, {}
    port = int(cfg["llama_port"]) + (1 if vision and (cfg.get("llama_vision_model") or "").strip() else 0)
    return f"http://127.0.0.1:{port}/v1/chat/completions", cfg["local_model"] or "local", {}

VISION_PROMPT = ("Опиши це зображення максимально детально — інша модель не бачить картинки і працює лише з твоїм описом. "
                    "Перелік: який застосунок і що видно на екрані; усі видимі тексти, назви кнопок, полів, підписів; "
                    "вікна, вкладки, панелі, списки; стан сторінки (помилки, сповіщення, завантаження, порожні поля); "
                    "приблизні координати важливих елементів (x, y у пікселях екрана); курсор, виділення, відкриті меню. "
                    "Без вступних фраз — лише сам опис, щоб його можна було вставити в чат.")

def describe_image_via(cfg, svc, model, image_b64, prompt=VISION_PROMPT):
    """Попросити окрему модель описати зображення. Повертає текст опису або "".

    Використовується, коли текстова модель не бачить картинки: спершу описує модель зору,
    потім текстова модель працює вже з описом."""
    S = CLOUD_SERVICES.get(svc, {})
    msgs = [{"role": "system", "content": "Ти — оглядач екрана. Описуй те, що бачиш, максимально детально й без вступних фраз."},
            {"role": "user", "content": [{"type": "text", "text": prompt},
                                         {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]}]
    try:
        if svc == "google":
            keys = load_google_keys(cfg)
            key = next_google_key(keys)
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
            body = google_request_data(msgs, None); body["generationConfig"] = {"temperature": 0.2}
            r = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                              json=body, timeout=(15, 180))
            if r.status_code != 200: return ""
            j = r.json()
            parts = ((j.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts).strip()
        if S.get("kind") == "anthropic":
            key = svc_key(cfg, svc)
            url = svc_base(cfg, svc).rstrip("/") + "/v1/messages"
            body = anthropic_request_data(msgs, None)
            body.update({"model": model, "max_tokens": 1600, "temperature": 0.2})
            r = requests.post(url, headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                            "Content-Type": "application/json"}, json=body, timeout=(15, 180))
            if r.status_code != 200: return ""
            j = r.json()
            return "".join(b.get("text", "") for b in j.get("content") or [] if b.get("type") == "text").strip()
        key = svc_key(cfg, svc)
        url = openai_root(svc_base(cfg, svc)) + "/chat/completions"
        hdr = {"Content-Type": "application/json"}
        if key: hdr["Authorization"] = "Bearer " + key
        hdr.update(S.get("extra") or {})
        body = {"model": model, "messages": msgs, "max_tokens": 1600, "temperature": 0.2}
        r = requests.post(url, headers=hdr, json=body, timeout=(15, 180))
        if r.status_code != 200: return ""
        j = r.json()
        return str(((j.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    except Exception:
        return ""

def build_image_message(cfg, images, note="", mimes=None):
    """Готує повідомлення із зображеннями для моделі.

    Якщо обрана модель бачить картинку — вона йде в тому самому запиті (одне звернення).
    Якщо не бачить — картинку описує окрема модель зору, а текстова отримує готовий опис.
    """
    if not images: return [], ""
    svc = api_provider(cfg)
    cap = note or T("Ось скріншот екрана:")
    mimes = list(mimes or [])
    def _url(b, i):
        mime = mimes[i] if i < len(mimes) and mimes[i] else "image/jpeg"
        return f"data:{mime};base64," + b
    if cfg.get("provider") == "local":
        return [{"type": "text", "text": cap}] + [{"type": "image_url", "image_url": {"url": _url(b, i)}} for i, b in enumerate(images)], ""
    text_model = svc_model(cfg, svc)
    vision_model = svc_vision_model(cfg, svc)
    # окрема модель зору, відмінна від основної → спершу опис, потім основна модель працює з ним
    if vision_model and vision_model != text_model:
        desc = describe_image_via(cfg, svc, vision_model, images[0], VISION_PROMPT)
        if desc:
            return [{"type": "text", "text": cap + "\n\n" + T("Опис зображення (зроблено окремою моделлю зору «%s»):").replace("%s", vision_model) + "\n" + desc}], ""
        # опис не вдалося — картинку все одно віддаємо напряму, як раніше
    # картинка йде в тому самому запиті — одне звернення до моделі (як завжди було)
    msg = [{"type": "text", "text": cap}] + [{"type": "image_url", "image_url": {"url": _url(b, i)}} for i, b in enumerate(images)]
    warn = ""
    if not model_sees(text_model, svc):
        warn = T("Обрана модель не бачить зображення — обери модель з позначкою 👁 або окрему модель зору в налаштуваннях.")
    return msg, warn

def log_model_call(cfg, tag, messages, tools=None, extra=""):
    """Журнал викликів моделі (у файлі model_calls.log поруч із чатами): видно, скільки разів
    і на що витрачалися токени — щоб «Лура щось ще генерує» було видно, а не загадкою."""
    try:
        chars = sum(len(str(m.get("content") or "")) for m in messages)
        line = (f"{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | {tag} | msgs={len(messages)} | "
                f"~chars={chars} | tools={'yes' if tools else 'no'}{extra}\n")
        with open(HOME / "model_calls.log", "a", encoding="utf-8") as f: f.write(line)
    except Exception: pass


def llm_chat(cfg, messages, tools=None, vision=False):
    svc = api_provider(cfg)
    if svc == "google": return google_generate(cfg, messages, tools, stream=False)
    if CLOUD_SERVICES.get(svc, {}).get("kind") == "anthropic": return anthropic_generate(cfg, messages, tools, stream=False)
    url, model, hdr = endpoint(cfg, vision)
    body = {"model": model, "messages": messages, "temperature": .8}
    if tools: body["tools"], body["tool_choice"] = tools, "auto"
    r = requests.post(url, headers=hdr, json=body, timeout=240)
    if r.status_code != 200:
        detail = f"{r.status_code}: {r.text[:300]}"; log_api_error("auth" if r.status_code in (401, 403) else "api_request", detail, svc, url)
        if tools and cfg.get("provider") == "local" and r.status_code in (400, 404, 422): raise ToolsUnsupported(detail)
        raise RuntimeError(detail)
    return r.json()["choices"][0]["message"]

def llm_stream(cfg, messages, tools, on_delta, vision=False):
    """SSE-стрімінг: текст іде в UI одразу, tool_calls збираються по шматках."""
    svc = api_provider(cfg)
    if svc == "google": return google_generate(cfg, messages, tools, on_delta, stream=True)
    if CLOUD_SERVICES.get(svc, {}).get("kind") == "anthropic": return anthropic_generate(cfg, messages, tools, on_delta, stream=True)
    url, model, hdr = endpoint(cfg, vision)
    body = {"model": model, "messages": messages, "temperature": .8, "stream": True}
    if tools: body["tools"], body["tool_choice"] = tools, "auto"
    if cfg.get("provider") == "local":          # проти зациклення локальних моделей: штраф за повтори й стеля довжини
        body["frequency_penalty"] = .2; body["max_tokens"] = int(clamp(int(cfg.get("llama_ctx") or 8192) * .6, 1024, 8192))
    r = requests.post(url, headers=hdr, json=body, timeout=(15, 240), stream=True)
    if r.status_code != 200:
        detail = f"{r.status_code}: {r.text[:300]}"; r.close(); log_api_error("auth" if r.status_code in (401, 403) else "api_request", detail, svc, url)
        if tools and cfg.get("provider") == "local" and r.status_code in (400, 404, 422): raise ToolsUnsupported(detail)
        raise RuntimeError(detail)
    content, calls = "", {}; ev = getattr(_TL, "ev", None); checked = {}
    for raw in r.iter_lines():
        if ev is not None and ev.is_set(): r.close(); raise StopGen()
        if not raw: continue
        line = raw.decode("utf-8", "ignore")
        if not line.startswith("data:"): continue
        data = line[5:].strip()
        if data == "[DONE]": break
        try: j = json.loads(data)
        except Exception: continue
        if j.get("error"): raise RuntimeError(str(j["error"])[:300])
        ch = j.get("choices") or []
        if not ch: continue
        d = ch[0].get("delta") or {}
        if d.get("content"):
            content += d["content"]; on_delta(content)
            if len(content) > 700 and (detect_loop(content) or len(content) > 80000): r.close(); raise LoopStop("content", trim_loop(content))
        for tc in d.get("tool_calls") or []:
            c = calls.setdefault(tc.get("index", 0), {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            if tc.get("id"): c["id"] = tc["id"]
            fnc = tc.get("function") or {}
            if fnc.get("name"): c["function"]["name"] += fnc["name"]
            if fnc.get("arguments"):
                c["function"]["arguments"] += fnc["arguments"]; a = c["function"]["arguments"]
                if len(a) - checked.get(id(c), 0) >= 1200:
                    checked[id(c)] = len(a)
                    if detect_loop(a) or len(a) > 100000: r.close(); raise LoopStop("args", "")
    return {"content": content, "tool_calls": [calls[i] for i in sorted(calls)]}

# СИСТЕМНІ ПРОМТИ — у prompts.json поруч зі скриптом: повні варіанти uk/ru/en
# (значення однакове, різниця лише в мові). Мова відповідей моделі = мова з налаштувань:
# з файла береться саме той варіант промту, і модель жорстко його тримає.
# Файл перечитується перед кожною відповіддю — правки набирають чинності одразу.
PROMPTS_PATH = Path(__file__).with_name("prompts.json")
_PROMPTS_GOOD = {}
def get_prompts():
    """Промти з prompts.json; якщо файл відсутній/пошкоджений — останній вдалий зчиток або мінімальний запасний."""
    global _PROMPTS_GOOD
    try:
        data = json.loads(PROMPTS_PATH.read_text("utf-8"))
        if {"uk", "ru", "en"} <= set(data):
            _PROMPTS_GOOD = {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, dict)}
            return _PROMPTS_GOOD
    except Exception:
        pass
    return _PROMPTS_GOOD or PROMPTS_FALLBACK
def P(key=None, lang=None):
    """Варіант промтів для мови з налаштувань (або конкретної); key — окреме поле чи весь словник."""
    pr = get_prompts().get(lang or LANG) or get_prompts()["uk"]
    return pr if key is None else pr.get(key)

# мінімальний запасний варіант — лише якщо prompts.json загубився, щоб Лура працювала і без нього
PROMPTS_FALLBACK = {
    "uk": {"persona": "Ти — Лура, цифрова супутниця з характером. Відповідай коротко (1–2 речення), жваво, жартуй. "
                      "На початку відповіді став тег емоції [[happy]]. Попросили щось відкрити/зробити — ОДРАЗУ викликай "
                      "інструмент, короткий підсумок після. Документи й презентації — create_document / create_presentation у воркспейс. "
                      "(Файл prompts.json не знайдено — це спрощений промт.)",
           "profile": "Зараз: {now}; ОС: {os}. Ім'я: {user}.\n{facts}\n{prefs}\nНагадування:\n{rem}",
           "lang_rule": "МОВА ВІДПОВІДІ: Українська. ВСЮ відповідь — ТІЛЬКИ українською.",
           "greeting_styles": ["коротке й миле"],
           "note_greeting": "Користувач щойно запустив тебе. Привітайся коротко.", "note_reminder": "Нагадай: «{text}».",
           "note_proactive": "Можеш коротко написати користувачу першій; нічого нема — лише [[skip]].",
           "word_reminder": "Нагадування", "svc_mark": "[службове] ",
           "style_modifiers": {"header": "ХАРАКТЕР", "restrained": "стримано.", "bright": "яскраво.",
                               "lively": "живо.", "sarcasm_on": "сарказм можна.", "sarcasm_off": "без сарказму.",
                               "hurt_on": "можеш образитися.", "hurt_off": "не ображайся.", "name": "звертайся на ім'я {name}."},
           "misc": {"pro_active": "так", "pro_off": "НІ", "yes": "так", "no": "ні", "no_name": "(невідоме)",
                    "no_facts": "(-)", "no_prefs": "(-)", "no_cmds": "(-)", "no_rems": "(-)"}},
    "ru": {"persona": "Ты — Лура, цифровая спутница с характером. Отвечай коротко (1–2 предложения), живо, шути. "
                      "В начале ответа ставь тег эмоции [[happy]]. Попросили что-то открыть/сделать — СРАЗУ вызывай "
                      "инструмент, короткий итог после. (Файл prompts.json не найден — это упрощённый промпт.)",
           "profile": "Сейчас: {now}; ОС: {os}. Имя: {user}.\n{facts}\n{prefs}\nНапоминания:\n{rem}",
           "lang_rule": "ЯЗЫК ОТВЕТА: Русский. ВЕСЬ ответ — ТОЛЬКО по-русски.",
           "greeting_styles": ["короткое и милое"],
           "note_greeting": "Пользователь только что запустил тебя. Поздоровайся коротко.", "note_reminder": "Напомни: «{text}».",
           "note_proactive": "Можешь коротко написать пользователю первой; нечего — только [[skip]].",
           "word_reminder": "Напоминание", "svc_mark": "[служебное] ",
           "style_modifiers": {"header": "ХАРАКТЕР", "restrained": "сдержанно.", "bright": "ярко.",
                               "lively": "живо.", "sarcasm_on": "сарказм можно.", "sarcasm_off": "без сарказма.",
                               "hurt_on": "можешь обидеться.", "hurt_off": "не обижайся.", "name": "обращайся по имени {name}."},
           "misc": {"pro_active": "да", "pro_off": "НЕТ", "yes": "да", "no": "нет", "no_name": "(неизвестно)",
                    "no_facts": "(-)", "no_prefs": "(-)", "no_cmds": "(-)", "no_rems": "(-)"}},
    "en": {"persona": "You are Lura, a digital companion with character. Answer briefly (1–2 sentences), lively, joke. "
                      "Start replies with an emotion tag like [[happy]]. Asked to open/do something — CALL the tool "
                      "IMMEDIATELY, short summary after. (prompts.json not found — this is a simplified prompt.)",
           "profile": "Now: {now}; OS: {os}. Name: {user}.\n{facts}\n{prefs}\nReminders:\n{rem}",
           "lang_rule": "RESPONSE LANGUAGE: English. The WHOLE reply must be in English ONLY.",
           "greeting_styles": ["short and sweet"],
           "note_greeting": "The user has just launched you. Greet them briefly.", "note_reminder": "Remind: «{text}».",
           "note_proactive": "You may write a short message first; nothing to say — just [[skip]].",
           "word_reminder": "Reminder", "svc_mark": "[system] ",
           "style_modifiers": {"header": "CHARACTER", "restrained": "reserved.", "bright": "bright.",
                               "lively": "lively.", "sarcasm_on": "sarcasm ok.", "sarcasm_off": "no sarcasm.",
                               "hurt_on": "may take offense.", "hurt_off": "don't take offense.", "name": "use the name {name}."},
           "misc": {"pro_active": "yes", "pro_off": "NO", "yes": "yes", "no": "no", "no_name": "(unknown)",
                    "no_facts": "(-)", "no_prefs": "(-)", "no_cmds": "(-)", "no_rems": "(-)"}},
}

SYS_RE = re.compile(r"\[\s*(?:СИСТЕМА|СИСТЕМНЕ|система|system|службове|службов|служебн)[^\]]*\]\s*", re.I)
FILETAG_RE = re.compile(r"\[\s*файл\s*:[^\]]*\]\s*", re.I)
OUTFILE_RE = re.compile(r"\[\[файл:(.+?)\]\]")
TAG = re.compile(r"\[\[(.+?)\]\]", re.S)
def extract_outfiles(text):
    return [m.strip() for m in OUTFILE_RE.findall(text or "") if m.strip()]
def split_tags(text):
    text = SYS_RE.sub("", FILETAG_RE.sub("", OUTFILE_RE.sub("", re.sub(r"(?is)<think>.*?</think>", "", text)))); out, ev, last = "", [], 0
    for m in TAG.finditer(text):
        out += text[last:m.start()]; ev.append((len(out), m.group(1))); last = m.end()
    out += text[last:]; lead = len(out) - len(out.lstrip())
    return out.strip(), [(max(0, i - lead), s) for i, s in ev]
def partial_plain(raw):
    """Для стрімінгу: ховаємо недописані теги [[..., <think>... і службові позначки."""
    raw = re.sub(r"(?is)<think>.*?</think>", "", raw); i = raw.lower().rfind("<think>")
    if i != -1: raw = raw[:i]
    i = raw.rfind("[[")
    if i != -1 and "]]" not in raw[i:]: raw = raw[:i]
    if raw.endswith("["): raw = raw[:-1]
    if re.match(r"^\s*\[[^\]]{0,14}$", raw): raw = ""
    return split_tags(raw)

def msg_has_image(msgs):
    for m in msgs:
        c = m.get("content")
        if isinstance(c, list) and any(isinstance(i, dict) and i.get("type") == "image_url" for i in c): return True
    return False

def _msg_tokens(m):
    c = m.get("content", "")
    if isinstance(c, str): return len(c) // 4 + (260 if m.get("tool_calls") else 6)
    t = 6
    for it in c:
        if isinstance(it, dict):
            if it.get("type") == "image_url": t += 1600
            else: t += len(str(it.get("text", ""))) // 4
    return t

# Порядок пріоритету: коли контекст малий, першими йдуть інструменти для файлів і коду.
TOOL_ORDER = ["create_file", "create_document", "create_presentation", "create_spreadsheet",
              "read_file", "write_file", "edit_text_file",
              "list_workspace", "list_dir", "find_files",
              "edit_document", "edit_spreadsheet", "edit_presentation", "code_project", "document_agent",
              "list_templates", "search_web", "fetch_page", "run_terminal", "open_app",
              "open_urls", "look_at_screen", "browser", "browser_start", "type_text", "press_keys", "mouse_click", "scroll", "close_top_window",
              "system_info", "remember", "recall", "search_chat_history", "save_preference", "set_reminder", "list_reminders",
              "cancel_reminder", "music_playlists", "music_playlist_create", "music_list", "music_add", "music_play", "music_pause", "music_next", "active_window", "close_app", "clipboard_get", "clipboard_set", "wait",
              "list_shortcuts", "collect_report_sources", "download_web_images", "forget", "remove_preference",
              "set_behavior"]
def tools_tokens(tools):
    """Оцінка розміру схеми інструментів у токенах (JSON з українськими описами)."""
    try: return len(json.dumps(tools, ensure_ascii=False)) // 3
    except Exception: return 2600
class ToolsUnsupported(RuntimeError):
    """Сервер не прийняв схему інструментів — function-calling не підтримується."""


def _json_blobs(s):
    """Усі JSON-об'єкти у тексті (за дужками, з урахуванням рядків і екранування)."""
    out = []; depth = 0; start = -1; instr = False; esc = False
    for i, ch in enumerate(s):
        if instr:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == '"': instr = False
            continue
        if ch == '"': instr = True; continue
        if ch == "{":
            if depth == 0: start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0 and start >= 0:
                out.append((s[start:i + 1], start, i + 1)); start = -1
    return out


def parse_text_tool_calls(text, tools):
    """Деякі локальні моделі не вміють function-calling і пишуть виклик інструмента просто
    текстом. Розбираємо такий виклик — тож інструменти працюють і з ними.
    Повертає (список викликів, текст без сирого JSON)."""
    names = {t["function"]["name"] for t in (tools or []) if isinstance(t, dict) and t.get("function")}
    s = str(text or "")
    if not names or not s.strip(): return [], s
    blobs = [(b, 0, 0) for b in re.findall(r"<tool_call>(.*?)</tool_call>", s, re.S | re.I)]
    blobs += _json_blobs(s)
    calls = []; used = []; seen = set()
    for blob, bstart, bend in blobs:
        try: data = json.loads(blob)
        except Exception: continue
        if not isinstance(data, dict): continue
        name = ""; args = None
        f = data.get("function")
        if isinstance(f, dict):
            name = str(f.get("name") or ""); args = f.get("arguments", f.get("parameters"))
        if not name:
            name = str(data.get("name") or data.get("tool") or data.get("tool_name") or data.get("toolName") or "")
            args = data.get("arguments", data.get("parameters", data.get("args", data.get("input"))))
        if not name and bstart:                      # вигляд create_document({...})
            head = s[max(0, bstart - 80):bstart]
            mm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*$", head)
            if mm: name = mm.group(1)
        if not name or name not in names: continue
        if args is None: args = {}
        if isinstance(args, str):
            try: args = json.loads(args)
            except Exception: args = {}
        if not isinstance(args, dict): args = {}
        key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        if key in seen:                       # той самий виклик знайдено двічі — виконуємо один раз
            used.append((blob, bstart, bend)); continue
        seen.add(key)
        calls.append({"id": f"call_{name}_{len(calls)}", "type": "function",
                      "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}})
        used.append((blob, bstart, bend))
    for blob, bstart, bend in sorted(used, key=lambda x: -x[1]):
        s = (s[:bstart] + s[bend:]) if bstart else s.replace(blob, "")
    s = re.sub(r"<tool_call>|</tool_call>", "", s)
    return calls, s.strip()


def tools_brief(tools):
    """Короткий список інструментів текстом — для серверів без function-calling."""
    lines = []
    for t in (tools or []):
        f = (t or {}).get("function") or {}
        props = ((f.get("parameters") or {}).get("properties") or {})
        args = ", ".join(str(k) for k in props.keys())
        desc = str(f.get("description") or "").strip().split("\n")[0][:120]
        lines.append(f"- {f.get('name')}({args}) — {desc}")
    return "\n".join(lines)


FILE_REQUEST_RE = re.compile(r"(зроби|створи|сделай|создай|создать|напиши|згенеруй|сгенерируй|підготуй|подготовь|оформи|збережи|сохрани|create|make|write|save|generate|prepare|export|build)[^\n]{0,60}?(документ|файл|таблиц|презентац|document|file|spreadsheet|presentation|docx|xlsx|pptx|word|excel|powerpoint)", re.I)
FILE_CREATION_TOOLS = {"create_document", "create_file", "create_presentation", "create_spreadsheet", "write_file", "document_agent"}
FILE_EDIT_TOOLS = {"edit_document", "edit_presentation", "edit_spreadsheet", "edit_text_file"}
PROJECT_REQUEST_RE = re.compile(r"(зроби|створи|додай|зміни|виправ|реалізуй|напиши|перероби|перепиши|покращ|сделай|создай|добавь|измени|исправь|реализуй|перепиши|улучши|build|create|implement|write|change|modify|fix|update|add|refactor)[^\n]{0,100}(код|проєкт|проект|програм|застосунок|додаток|сайт|скрипт|баг|помил|code|project|software|application|app|website|script|bug|issue)", re.I)
FILE_CREATED_RE = re.compile(r"[^\s\"']+\.(?:docx|pptx|xlsx|md|txt|html|csv|json|py|js|css|sql|pdf)\b", re.I)
TOOLS_HEADER = ("\n\nДОСТУПНІ ІНСТРУМЕНТИ. Використовуй їх лише для прямої дії, про яку попросив користувач; "
                "на привітання, пояснення та звичайні запитання відповідай природним текстом. "
                "Не створюй файл, якщо користувач прямо не попросив створити чи зберегти файл. "
                "Коли інструмент справді потрібен, викликай один JSON-об'єкт "
                "у відповіді, наприклад {\"name\": \"create_document\", \"arguments\": {\"prompt\": \"...\"}}. "
                "Не пиши, що файл створено, якщо інструмент не повернув SUCCESS.\n"
                "ФАЙЛИ: create_file(імена файлу, вміст) — створити файл будь-якого розширення (.txt .md .csv .json .py .html ...); "
                "create_document(вміст) — документ .docx; create_presentation(слайди) — .pptx; create_spreadsheet(заголовки, рядки) — .xlsx; "
                "code_project(завдання, назва проєкту) — кодовий проєкт; document_agent(завдання) — документ/презентацію сам.\n"
                "РОБОЧИЙ ПРОСТІР: list_workspace() — що вже створено; list_dir(шлях) — вміст папки; "
                "find_files(маска, шлях) — знайти файли за іменем; read_file(шлях) — прочитати файл; "
                "write_file(шлях, вміст) — записати файл; edit_text_file(шлях, інструкція) — редагувати наявний файл.")


def fit_tools(cfg, system_text):
    """Для локальних моделей з малим контекстом надсилаємо лише найпотрібніші інструменти.

    Системний промт + повна схема інструментів у 8192 токенів не вміщаються — тоді модель
    обриває відповідь на півслові й губиться в циклі викликів. Тут звужуємо схему.
    """
    if cfg.get("provider") != "local": return TOOLS
    ctx = int(cfg.get("llama_ctx") or 8192)
    if ctx >= 16384: return TOOLS
    sys_tokens = len(str(system_text or "")) // 2.3 + len(TOOLS_HEADER) // 2.3
    budget = ctx - sys_tokens - 2200        # запас під історію та відповідь
    if budget < 900: budget = 900
    if tools_tokens(TOOLS) <= budget: return TOOLS
    by_name = {t["function"]["name"]: t for t in TOOLS}
    kept, used = [], 0
    for name in TOOL_ORDER:
        tool = by_name.get(name)
        if not tool: continue
        cost = tools_tokens([tool])
        if used + cost > budget and len(kept) >= 8: break
        kept.append(tool); used += cost
    return kept or TOOLS

def trim_msgs_for_context(cfg, msgs, tools):
    """Локальні сервери мають жорсткий ліміт контексту — обрізаємо найстарішу частину діалогу,
    щоб запит помістився (системний промт і останні репліки залишаються)."""
    if cfg.get("provider") != "local": return msgs
    ctx = int(cfg.get("llama_ctx") or 8192)      # контекст із налаштувань
    sys_msgs = [m for m in msgs if m.get("role") == "system"]
    # бюджет рахуємо від РЕАЛЬНОГО системного промту (там persona + TOOLS_HEADER + список інструментів),
    # а не від самої persona — інакше запит не вміщається в контекст локальної моделі
    sys_tokens = sum(int(len(str(m.get("content") or "")) // 2.3) for m in sys_msgs)
    budget = max(1200, ctx - sys_tokens - (tools_tokens(tools) if tools else 0) - 1100)
    rest = [m for m in msgs if m.get("role") != "system"]
    total = sum(_msg_tokens(m) for m in sys_msgs); i = 0
    while len(rest) - i > 2:
        if total + sum(_msg_tokens(m) for m in rest[i:]) <= budget: break
        total += _msg_tokens(rest[i]); i += 1
        while i < len(rest) and rest[i].get("role") != "user":   # не відрізаємо tool-виклики від їх результатів
            total += _msg_tokens(rest[i]); i += 1
    return sys_msgs + rest[i:] if i else msgs


# ═════ Переклад усіх помилок, які Лура показує користувачу (uk → en, ru). «{}» — підставлена частина ═════
ERR_TABLE = [
    ("code_agent.py недоступний або не ініціалізований", "code_agent.py is unavailable or not initialized", "code_agent.py недоступен или не инициализирован"),
    ("document_agent.py недоступний або не ініціалізований", "document_agent.py is unavailable or not initialized", "document_agent.py недоступен или не инициализирован"),
    ("документ не створено: {}", "the document was not created: {}", "документ не создан: {}"),
    ("документ недоступний після збереження: {}", "the document is unavailable after saving: {}", "документ недоступен после сохранения: {}"),
    ("файл не створено: {}", "the file was not created: {}", "файл не создан: {}"),
    ("файл недоступний після збереження: {}", "the file is unavailable after saving: {}", "файл недоступен после сохранения: {}"),
    ("модель не передала жодного слайда. Повтори запит із темою та кількістю слайдів.", "the model returned no slides. Repeat the request with a topic and the number of slides.", "модель не передала ни одного слайда. Повтори запрос с темой и количеством слайдов."),
    ("файл презентації не створено або PPTX пошкоджений: {}", "the presentation file was not created or the PPTX is corrupted: {}", "файл презентации не создан или PPTX повреждён: {}"),
    ("файл презентації недоступний або пошкоджений після збереження: {}", "the presentation file is unavailable or corrupted after saving: {}", "файл презентации недоступен или повреждён после сохранения: {}"),
    ("Не знайдено файл {}: {}", "File {} not found: {}", "Файл {} не найден: {}"),
    ("жодного текстового блоку не змінено. Перевір інструкцію або повтори редагування.", "no text block was changed. Check the instruction or retry the edit.", "ни один текстовый блок не изменён. Проверь инструкцию или повтори редактирование."),
    ("відредагований файл не створено або він порожній: {}", "the edited file was not created or it is empty: {}", "отредактированный файл не создан или он пуст: {}"),
    ("відредагований файл недоступний або пошкоджений: {}", "the edited file is unavailable or corrupted: {}", "отредактированный файл недоступен или повреждён: {}"),
    ("це формат Office/PDF — використай відповідний інструмент: edit_document, edit_spreadsheet або edit_presentation.", "this is an Office/PDF format — use the matching tool: edit_document, edit_spreadsheet or edit_presentation.", "это формат Office/PDF — используй подходящий инструмент: edit_document, edit_spreadsheet или edit_presentation."),
    ("Шаблонів ще немає. Додавай їх у {} або перетягни файл у вікно Lura.", "There are no templates yet. Add them to {} or drop a file into the Lura window.", "Шаблонов пока нет. Добавляй их в {} или перетащи файл в окно Lura."),
    ("Воркспейс порожній ({})", "The workspace is empty ({})", "Воркспейс пуст ({})"),
    ("Не вдалось: {}", "Failed: {}", "Не удалось: {}"),
    ("Таймаут.", "Timed out.", "Таймаут."),
    ("DOCX-шаблон не знайдено: {}", "DOCX template not found: {}", "DOCX-шаблон не найден: {}"),
    ("PPTX-шаблон не знайдено: {}", "PPTX template not found: {}", "PPTX-шаблон не найден: {}"),
    ("редагування не змінило жодного текстового блоку DOCX.", "the edit changed no DOCX text block.", "редактирование не изменило ни одного текстового блока DOCX."),
    ("DOCX результат не створився: {}", "the DOCX result was not created: {}", "результат DOCX не создан: {}"),
    ("не вдалося відредагувати DOCX: {}", "could not edit the DOCX: {}", "не удалось отредактировать DOCX: {}"),
    ("текст не змінився; не створюю фальшиву копію.", "the text did not change; I won't create a fake copy.", "текст не изменился; не создаю ложную копию."),
    ("редагування не вдалося: {}", "the edit failed: {}", "редактирование не удалось: {}"),
    ("редагування не змінило жодної клітинки XLSX.", "the edit changed no XLSX cell.", "редактирование не изменило ни одной ячейки XLSX."),
    ("XLSX результат не створено: {}", "the XLSX result was not created: {}", "результат XLSX не создан: {}"),
    ("результат таблиці недоступний: {}", "the spreadsheet result is unavailable: {}", "результат таблицы недоступен: {}"),
    ("не вдалося відредагувати XLSX: {}", "could not edit the XLSX: {}", "не удалось отредактировать XLSX: {}"),
    ("не вдалося заповнити DOCX-шаблон: {}", "could not fill the DOCX template: {}", "не удалось заполнить DOCX-шаблон: {}"),
    ("не вдалося заповнити PPTX-шаблон: {}", "could not fill the PPTX template: {}", "не удалось заполнить PPTX-шаблон: {}"),
    ("не вдалося підготувати редагування: {}", "could not prepare the edit: {}", "не удалось подготовить редактирование: {}"),
    ("У відповіді моделі не знайдено JSON", "No JSON found in the model's reply", "В ответе модели не найден JSON"),
    ("Модель повернула порожню відповідь", "The model returned an empty reply", "Модель вернула пустой ответ"),
    ("Не вдалося з'єднатися з {}: {}", "Could not connect to {}: {}", "Не удалось соединиться с {}: {}"),
    ("Не вдалося завантажити {}: {}", "Could not download {}: {}", "Не удалось загрузить {}: {}"),
    ("Не задано адресу моделі (url)", "The model address (url) is not set", "Не задан адрес модели (url)"),
    ("Зупинено користувачем", "Stopped by the user", "Остановлено пользователем"),
    ("Gemini повернула порожню відповідь: {}", "Gemini returned an empty reply: {}", "Gemini вернула пустой ответ: {}"),
    ("Anthropic повернула порожню відповідь: {}", "Anthropic returned an empty reply: {}", "Anthropic вернула пустой ответ: {}"),
    ("Порожній запит", "Empty request", "Пустой запрос"),
    ("Файл не знайдено: {}", "File not found: {}", "Файл не найден: {}"),
    ("Порожня інструкція редагування", "Empty editing instruction", "Пустая инструкция редактирования"),
    ("Документ порожній — редагувати нічого", "The document is empty — nothing to edit", "Документ пуст — редактировать нечего"),
    ("Жоден текстовий блок не змінено — модель не внесла правок", "No text block was changed — the model made no edits", "Ни один текстовый блок не изменён — модель не внесла правок"),
    ("Презентація порожня — редагувати нічого", "The presentation is empty — nothing to edit", "Презентация пуста — редактировать нечего"),
    ("Таблиця порожня — редагувати нічого", "The spreadsheet is empty — nothing to edit", "Таблица пуста — редактировать нечего"),
    ("Жодна клітинка не змінена — модель не внесла правок", "No cell was changed — the model made no edits", "Ни одна ячейка не изменена — модель не внесла правок"),
    ("Файл порожній — редагувати нічого", "The file is empty — nothing to edit", "Файл пуст — редактировать нечего"),
    ("Текст не змінився", "The text did not change", "Текст не изменился"),
    ("Формат {} не можна редагувати напряму. Збережи його як .docx/.xlsx/.pptx або попроси мене створити новий файл на його основі.", "The {} format can't be edited directly. Save it as .docx/.xlsx/.pptx or ask me to create a new file based on it.", "Формат {} нельзя редактировать напрямую. Сохрани его как .docx/.xlsx/.pptx или попроси меня создать новый файл на его основе."),
    ("Немає python-docx (pip install python-docx)", "python-docx is missing (pip install python-docx)", "Нет python-docx (pip install python-docx)"),
    ("Модель повернула порожній файл", "The model returned an empty file", "Модель вернула пустой файл"),
    ("Не вдалося застосувати правки до великого файлу", "Could not apply the edits to the large file", "Не удалось применить правки к большому файлу"),
    ("Модель повернула лише уривок файлу — зміни не застосовано, оригінал цілий", "The model returned only a fragment of the file — changes were not applied, the original is intact", "Модель вернула лишь фрагмент файла — изменения не применены, оригинал цел"),
    ("Після правок файл не проходить перевірку ({}) — оригінал цілий", "After the edits the file fails validation ({}) — the original is intact", "После правок файл не проходит проверку ({}) — оригинал цел"),
    ("Модель не змогла опрацювати файл: {}", "The model could not process the file: {}", "Модель не смогла обработать файл: {}"),
    ("Проєкт «{}» не знайдено у {} — редагувати немає чого.", "Project “{}” not found in {} — nothing to edit.", "Проект «{}» не найден в {} — редактировать нечего."),
    ("Проєкт «{}» не знайдено у {}. Створи його або вкажи правильну назву проєкту.", "Project “{}” not found in {}. Create it or give the correct project name.", "Проект «{}» не найден в {}. Создай его или укажи правильное название проекта."),
    ("Проєкт «{}» не знайдено у {}", "Project “{}” not found in {}", "Проект «{}» не найден в {}"),
    ("Проєкт «{}» не знайдено", "Project “{}” not found", "Проект «{}» не найден"),
    ("У проєкті «{}» немає файлів для редагування", "Project “{}” has no files to edit", "В проекте «{}» нет файлов для редактирования"),
    ("Модель не вказала жодного файлу проєкту для зміни.", "The model did not name any project file to change.", "Модель не указала ни одного файла проекта для изменения."),
    ("Жоден файл не змінено — перевір інструкцію редагування.", "No file was changed — check the editing instruction.", "Ни один файл не изменён — проверь инструкцию редактирования."),
    ("Файл {} не знайдено у директорії {}", "File {} not found in directory {}", "Файл {} не найден в директории {}"),
    ("{} — бінарний формат, його не можна редагувати як текст. Скористайся DocumentAgent.edit(source, instruction).", "{} is a binary format and can't be edited as text. Use DocumentAgent.edit(source, instruction).", "{} — бинарный формат, его нельзя редактировать как текст. Воспользуйся DocumentAgent.edit(source, instruction)."),
    ("{} завеликий ({} символів) для повного переписування. Використай DocumentAgent.edit(): він правками по частинах не губить решту файлу.", "{} is too large ({} characters) to rewrite fully. Use DocumentAgent.edit(): it edits in parts and keeps the rest of the file.", "{} слишком большой ({} символов) для полной перезаписи. Используй DocumentAgent.edit(): он правит по частям и не теряет остальное."),
    ("Модель повернула порожній файл — зміни не внесено", "The model returned an empty file — no changes made", "Модель вернула пустой файл — изменений не внесено"),
    ("Модель не внесла жодних змін — файл не змінено", "The model made no changes — the file is unchanged", "Модель не внесла никаких изменений — файл не изменён"),
    ("Помилка в ноді «{}»: {}", "Error in node “{}”: {}", "Ошибка в ноде «{}»: {}"),
    ("файл порожній", "the file is empty", "файл пуст"),
    ("помилка синтаксису: {}", "syntax error: {}", "синтаксическая ошибка: {}"),
    ("помилка перевірки: {}", "validation error: {}", "ошибка проверки: {}"),
    ("помилка YAML: {}", "YAML error: {}", "ошибка YAML: {}"),
    ("HTML: більше закриваючих, ніж відкриваючих тегів", "HTML: more closing tags than opening tags", "HTML: закрывающих тегов больше, чем открывающих"),
    ("CSS: кількість { та } не збігається", "CSS: the number of { and } does not match", "CSS: количество { и } не совпадает"),
]
HTTP_ERR = {
    "auth":    {"uk": "Ключ API не прийнято. Перевір ключ у налаштуваннях.", "en": "The API key was rejected. Check the key in Settings.", "ru": "Ключ API отклонён. Проверь ключ в настройках."},
    "pay":     {"uk": "Недостатньо коштів або ліміту на рахунку сервісу. Поповни баланс чи вибери іншу модель.", "en": "Not enough credit or quota on the service account. Top up or choose another model.", "ru": "Недостаточно средств или лимита на счёте сервиса. Пополни баланс или выбери другую модель."},
    "nf":      {"uk": "Сервіс не знайшов модель або адресу (404). Перевір назву моделі та адресу сервера в налаштуваннях.", "en": "The service could not find the model or address (404). Check the model name and server address in Settings.", "ru": "Сервис не нашёл модель или адрес (404). Проверь название модели и адрес сервера в настройках."},
    "timeout": {"uk": "Сервер відповідає занадто довго (таймаут). Спробуй ще раз або вибери швидшу модель.", "en": "The server is taking too long to answer (timeout). Try again or pick a faster model.", "ru": "Сервер отвечает слишком долго (таймаут). Попробуй ещё раз или выбери модель побыстрее."},
    "big":     {"uk": "Запит завеликий для моделі. Скороти повідомлення або вибери модель із більшим контекстом.", "en": "The request is too large for the model. Shorten the message or pick a model with a larger context.", "ru": "Запрос слишком большой для модели. Сократи сообщение или выбери модель с бо́льшим контекстом."},
    "rate":    {"uk": "Забагато запитів (429). Зачекай хвилинку й спробуй ще раз.", "en": "Too many requests (429). Wait a minute and try again.", "ru": "Слишком много запросов (429). Подожди минутку и попробуй снова."},
    "srv":     {"uk": "На боці сервісу сталася помилка. Спробуй пізніше.", "en": "The service had an error on its side. Try again later.", "ru": "На стороне сервиса произошла ошибка. Попробуй позже."},
    "net":     {"uk": "Немає з'єднання з сервером. Перевір інтернет, адресу сервера та чи запущена локальна модель.", "en": "Cannot reach the server. Check your internet, the server address and that the local model is running.", "ru": "Нет соединения с сервером. Проверь интернет, адрес сервера и запущена ли локальная модель."},
}
_ERR_RX = sorted(((re.compile("^" + re.escape(u).replace(re.escape("{}"), "(.+?)") + "$", re.S), u, e, r) for u, e, r in ERR_TABLE), key=lambda x: -len(x[1]))

def tr_err(msg):
    """Службова помилка → мовою інтерфейсу. Вкладені повідомлення («не вдалося …: Файл не знайдено …») перекладаються по частинах."""
    s = str(msg or "").strip()
    s = re.sub(r"^\s*(?:ERROR|ПОМИЛКА)\s*:\s*", "", s, flags=re.I).strip()
    if LANG == "uk": return s
    for rx, u, e, r in _ERR_RX:
        m = rx.match(s)
        if m:
            out = e if LANG == "en" else r
            for g in m.groups(): out = out.replace("{}", tr_err(g), 1)
            return out
    # хвіст після двокрапки може бути вкладеною помилкою: «{префікс}: {вкладене}»
    head, sep, tail = s.partition(": ")
    if sep and tail:
        tt = tr_err(tail)
        if tt != tail: return head + ": " + tt
    return s

def friendly_error(msg):
    """HTTP-коди й мережеві збої → зрозумілий текст; решта — через tr_err. Технічна деталь лишається в дужках."""
    s = str(msg or "").strip(); low = s.lower(); m = re.match(r"^\D{0,12}?(\d{3})\b", s); code = int(m.group(1)) if m else None
    kind = None
    if code in (401, 403): kind = "auth"
    elif code == 402: kind = "pay"
    elif code == 404: kind = "nf"
    elif code in (408, 504) or any(k in low for k in ("timed out", "timeout")): kind = "timeout"
    elif code == 413: kind = "big"
    elif code == 429: kind = "rate"
    elif code and 500 <= code < 600: kind = "srv"
    elif any(k in low for k in ("connection", "max retries", "failed to resolve", "name or service", "getaddrinfo", "nodename", "ssl", "refused")): kind = "net"
    if kind:
        detail = re.sub(r"\s+", " ", s)[:160]
        return HTTP_ERR[kind].get(LANG, HTTP_ERR[kind]["uk"]) + f" [{detail}]"
    return tr_err(s)

REFINE_PROMPT = ("Перечитай увесь файл і покращ його: виправ помилки й повтори, дозаповни розділи, що виглядають недописаними, "
                 "зроби стиль послідовним і живішим. НЕ скорочуй зміст, не видаляй факти, зберігай структуру та мову.")

_WS_CACHE = {"t": 0.0, "limit": 0, "v": ""}
def workspace_files_text(limit=25):
    if time.time() - _WS_CACHE["t"] < 15 and _WS_CACHE["limit"] == limit: return _WS_CACHE["v"]     # не скануємо диск на кожне повідомлення
    _WS_CACHE.update(t=time.time(), limit=limit, v=_workspace_scan(limit)); return _WS_CACHE["v"]
def _workspace_scan(limit):
    try:
        items = [p for p in Path(WORKSPACE).rglob("*") if p.is_file() and not any(x.startswith(".") for x in p.relative_to(WORKSPACE).parts)]
        items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return "\n".join(f"- {p.relative_to(WORKSPACE)} ({fmt_size(p.stat().st_size)}, {dt.datetime.fromtimestamp(p.stat().st_mtime):%d.%m %H:%M})" for p in items[:limit])
    except Exception: return ""

_TL = threading.local()
class StopGen(BaseException):
    """Користувач натиснув «Зупинити» (BaseException — щоб не ловилось загальними except Exception)."""
class LoopStop(BaseException):
    """Модель зациклилась і повторює той самий шматок."""
    def __init__(self, where="content", text=""): super().__init__(where); self.where = where; self.text = text
def detect_loop(text, seg=90, reps=4):
    tail_text = text[-4000:]
    if len(tail_text) < seg * reps: return False
    tail = tail_text[-seg:]
    if tail.strip() and tail_text.count(tail) >= reps: return True
    lines = [x.strip() for x in tail_text.split("\n") if len(x.strip()) >= 18]
    return len(lines) >= 6 and len(set(lines[-6:])) == 1
def trim_loop(text, seg=90):
    tail = text[-seg:]; first = text.find(tail)
    return text[: first + len(tail)] if first >= 0 else text

def humanize_tool_text(plain):
    """Службові відповіді інструментів («SUCCESS: … → шлях») не показуємо як текст Лури."""
    s = str(plain or "").strip()
    m = re.match(r"^(SUCCESS|ERROR)\s*:\s*(.*)$", s, re.S)
    if not m: return plain
    if m.group(1) == "SUCCESS":
        ti = re.search(r"[«\"]([^»\"]{2,80})[»\"]", s)
        return tool_done_text("*", ("«%s»" % ti.group(1)) if ti else "")
    return T("Не вийшло: ") + re.sub(r"\s+", " ", tr_err(m.group(2)))[:300]

# Файл показує картка в чаті — у повідомленні не пишемо ні «збережено у воркспейсі», ні шлях.
FILE_DONE = {"create_document", "create_file", "create_presentation", "create_spreadsheet",
             "edit_document", "edit_presentation", "edit_spreadsheet", "edit_text_file",
             "document_agent", "code_project", "write_file"}


def tool_done_text(tool_name, result, again=False):
    """Коротке повідомлення про готовий результат — без повного шляху (файл покаже картка)."""
    fl = FEEDBACK_LINES.get(LANG, FEEDBACK_LINES["uk"])
    key = {"document_agent": "create_document", "code_project": "create_document", "create_file": "create_document",
           "edit_document": "edit_document", "edit_presentation": "edit_presentation",
           "edit_spreadsheet": "edit_spreadsheet", "edit_text_file": "edit_text_file"}.get(tool_name, tool_name)
    head = random.choice(fl.get(key, fl["*"]))
    detail = ""
    if tool_name not in FILE_DONE:          # для файлів деталі не потрібні — їх покаже картка
        detail = re.sub(r"[A-Za-z]:[\\/][^\s]*", "", str(result))       # шлях Windows (разом із диском «C:»)
        detail = re.sub(r"[^\s:]*[/\\][^\s:]*", "", detail)              # решта шляхів
        detail = detail.replace("SUCCESS:", "").replace("ERROR:", "").strip(" .,:")
    if again: detail = (detail + " " + T("повторила той самий виклик — зупиняюсь.")).strip()
    return (head + " " + detail).strip() if detail else head

class Worker(QThread):
    status = pyqtSignal(str); delta = pyqtSignal(str); newround = pyqtSignal(); ok = pyqtSignal(str); err = pyqtSignal(str); halted = pyqtSignal()
    def __init__(self, app, history, content, user_request=None):
        super().__init__(); self.app, self.history, self.content = app, history, content; self.user_request = str(user_request or ""); self.stop_ev = threading.Event()
    def run(self):
        _TL.ev = self.stop_ev
        try: self._run_inner()
        except StopGen: self.halted.emit()
        except LoopStop as ex: self._on_loop(ex)
    def _on_loop(self, ex):
        """Модель зациклилась: показуємо те, що встигла, а для документів пробуємо покроковий агент."""
        text = (ex.text or "").strip()
        if ex.where == "content" and text:
            self.ok.emit(text + "\n\n" + T("(Модель зациклилась — я зупинила генерацію.)")); return
        fb = ""
        if re.search(r"документ|презентац|файл|реферат|доповід|таблиц|docx|pptx|xlsx|document|presentation|slides|report", str(self.content), re.I):
            try: fb = self._doc_agent_fallback(self.app.tools)
            except BaseException: fb = ""
        self.ok.emit(fb or "[[worried]] " + T("Модель зациклилась і я її зупинила. Спробуй уточнити запит або зменш обсяг."))
    def _done_text(self, tool_name, result, again=False):
        return tool_done_text(tool_name, result, again)
    def _refine_files(self, tools, files):
        """Лура сама перечитує створений файл і покращує його ще 1–2 рази (налаштування «Якість файлів»)."""
        passes = int(self.app.cfg.get("refine_passes", 1) or 1) - 1   # типово 1 = без додаткової генерації
        agent = getattr(tools, "document_agent", None)
        if passes < 1 or not agent: return
        for p in files:
            p = str(p)
            if Path(p).suffix.lower() not in (".docx", ".pptx", ".xlsx", ".md", ".txt", ".html", ".csv") or not Path(p).is_file(): continue
            for i in range(passes):
                self.status.emit(T("перевіряю й покращую файл…") + f" {i + 1}/{passes}")
                try: res = agent.edit(p, REFINE_PROMPT)
                except Exception: break
                if not isinstance(res, dict) or res.get("status") != "SUCCESS" or not res.get("path") or not Path(res["path"]).is_file(): break
                try: os.replace(res["path"], p)
                except Exception: break
    def _doc_agent_fallback(self, tools):
        """Хмарна модель часто не може вмістити документ у виклик інструмента —
        тоді документ створює document_agent (він генерує вміст сам, крок за кроком)."""
        if not FILE_REQUEST_RE.search(self.user_request): return ""
        agent = getattr(tools, "document_agent", None)
        if not agent: return ""
        try: result = agent.create(str(self.content or ""))
        except Exception: return ""
        try: text = tools._agent_text(result)
        except Exception: return ""
        return text if str(text).startswith("SUCCESS") else ""
    def _file_request_fallback(self, tools):
        """Локальна модель могла просто пообіцяти файл, не викликавши інструмент — тоді робимо його агентом."""
        text = self.user_request
        if not FILE_REQUEST_RE.search(text): return ""
        agent = getattr(tools, "document_agent", None)
        if not agent: return ""
        try: result = agent.create(text)
        except Exception: return ""
        try: out = tools._agent_text(result)
        except Exception: return ""
        return str(out) if str(out).startswith("SUCCESS") else ""
    def _run_inner(self):
        try:
            tools = self.app.tools
            # Deterministic attached-file editing: don't depend on the model choosing a tool call.
            marker = re.search(r"\[(attached_(?:presentation|document|file)_path):\s*([^\]]+)\]", str(self.content or ""), re.I)
            if marker:
                before = str(self.content)[:marker.start()].strip()
                if re.search(r"(?:редаг|відредаг|змін|переклад|переклади|перекласти|скорот|перероб|покращ|перепиш|исправ|измен|перевед|сократ|отредакт|улучш|rewrite|edit|revise|translate|change|update|improve|shorten)\w*", before, re.I):
                    source = marker.group(2).strip().strip('"')
                    ext = Path(source).suffix.lower()
                    instruction = before or "Відредагуй файл відповідно до запиту користувача."
                    if ext == ".pptx": result = tools.t_edit_presentation(source, instruction)
                    elif ext == ".docx": result = tools.t_edit_document(source, instruction)
                    elif ext == ".xlsx": result = tools.t_edit_spreadsheet(source, instruction)
                    else: result = tools.t_edit_text_file(source, instruction)
                    self.ok.emit(str(result)); return
            system_text = self.app.build_system()
            local = self.app.cfg.get("provider") == "local"
            if local:
                # коротка інструкція з іменами інструментів (довгий список — лише коли сервер не приймає схему)
                system_text = system_text + TOOLS_HEADER
            if not self.app.can_see_images():
                system_text += {"uk": "\n\nВАЖЛИВО: зараз у тебе немає моделі, що бачить зображення, тому інструмента look_at_screen немає — не пропонуй і не обіцяй дивитись на екран чи фото. Якщо просять — скажи одним реченням, що для цього потрібна модель із зором (налаштування → модель).",
                                "ru": "\n\nВАЖНО: сейчас у тебя нет модели, которая видит изображения, поэтому инструмента look_at_screen нет — не предлагай и не обещай смотреть на экран или фото. Если просят — скажи одним предложением, что нужна модель со зрением (настройки → модель).",
                                "en": "\n\nIMPORTANT: you currently have no vision-capable model, so there is no look_at_screen tool — do not offer or promise to look at the screen or photos. If asked, say in one sentence that a vision model is needed (Settings → Model)."}.get(LANG, "")
            call_tools = fit_tools(self.app.cfg, system_text)      # для маленького контексту — коротша схема
            if not self.app.can_see_images():                      # моделі, що не бачить, інструмент зору не даємо взагалі — щоб випадково не «дивилась»
                call_tools = [t for t in call_tools if t["function"]["name"] not in VISION_ONLY_TOOLS]
            # Схема 45 інструментів у локальну модель не вміщається (контекст їде на іншу розмову).
            # Тоді не штемплюємо її, а даємо інструменти текстом — виклик розбирається з тексту.
            api_tools = call_tools
            brief_added = False
            if local:
                ctx = int(self.app.cfg.get("llama_ctx") or 8192)
                need = int(len(system_text) // 2.3) + tools_tokens(call_tools)
                if need > ctx - 1600:
                    api_tools = None
                    system_text = system_text + "\n\n" + tools_brief(call_tools)
                    brief_added = True
            # у контекст моделі — лише останні 30 повідомлень (економія токенів);
            # сам чат зберігається повністю, тож у контексті не мусить бути всього.
            _ctx = [{k: v for k, v in m.items() if k in ("role", "content", "tool_calls", "tool_call_id", "name")} for m in list(self.history)[-24:]]   # прапорець agent — лише для малювання
            while _ctx and _ctx[0].get("role") != "user": _ctx.pop(0)   # перше повідомлення — від користувача
            msgs = [{"role": "system", "content": system_text}] + _ctx + [{"role": "user", "content": self.content}]
            cap = 4000 if self.app.cfg.get("provider") == "local" else 12000   # локальним моделям — коротші результати інструментів
            last_tool = None
            call_sig = None; errs = {}
            made_before = len(getattr(tools, "made_files", []) or [])
            for _ in range(10):
                msgs = trim_msgs_for_context(self.app.cfg, msgs, call_tools if api_tools is not None else None)
                self.newround.emit(); got = [False]
                def cb(raw): got[0] = True; self.delta.emit(raw)
                vision = msg_has_image(msgs)
                if vision and not self.app.server.ensure_vision():
                    raise RuntimeError(T("не вдалось запустити vision-модель — перевір шлях до неї у налаштуваннях"))
                try:
                    log_model_call(self.app.cfg, "stream", msgs, api_tools)
                    m = llm_stream(self.app.cfg, msgs, api_tools, cb, vision=vision)
                except ToolsUnsupported:
                    # сервер не вміє function-calling — повторюємо запит без схеми,
                    # а список інструментів із аргументами даємо текстом у системному промті (один раз!)
                    api_tools = None
                    msgs = list(msgs)
                    if not brief_added and msgs and msgs[0].get("role") == "system":
                        msgs[0] = {"role": "system", "content": msgs[0]["content"] + "\n\n" + tools_brief(call_tools)}
                        brief_added = True
                    log_model_call(self.app.cfg, "stream-no-tools", msgs, None)
                    m = llm_stream(self.app.cfg, msgs, None, cb, vision=vision)
                except Exception:
                    if got[0] or api_provider(self.app.cfg) == "google": raise
                    log_model_call(self.app.cfg, "chat-fallback", msgs, api_tools)
                    m = llm_chat(self.app.cfg, msgs, api_tools, vision=vision)  # запасний варіант без стрімінгу
                calls = m.get("tool_calls") or []
                content = m.get("content") or ""
                if not calls:
                    # локальна модель могла написати виклик інструмента просто текстом
                    calls, content = parse_text_tool_calls(content, call_tools)
                if not calls:
                    txt = content.strip()
                    if not txt and last_tool:      # модель мовчить після дій — коротко кажемо самі
                        fl = FEEDBACK_LINES.get(LANG, FEEDBACK_LINES["uk"])
                        txt = random.choice(fl.get(last_tool, fl["*"]))
                    # модель пообіцяла файл, але інструмент так і не викликала — робимо його агентом
                    if not last_tool and self.app.cfg.get("provider") == "local":
                        fb = self._file_request_fallback(tools)
                        if fb: self.ok.emit(fb); return
                    # Захисний fallback: якщо модель не викликала create_presentation, але користувач просив презентацію,
                    # створюємо мінімально повний файл самостійно і показуємо його лише після перевірки.
                    if presentation_request(self.user_request) and not last_tool:
                        fallback_title, fallback_slides = presentation_fallback(self.content)
                        result = tools.t_create_presentation(fallback_title, filename=fallback_title + ".pptx", slides=fallback_slides)
                        if result.startswith("SUCCESS:"):
                            txt = result
                            self.ok.emit(txt); return
                        txt = result
                    self.ok.emit(txt); return
                asst = {"role": "assistant", "content": content}
                if calls and api_tools is not None: asst["tool_calls"] = calls
                msgs.append(asst)
                last_result = ""
                for c in calls:
                    f = c["function"]
                    raw_args = f.get("arguments")
                    if isinstance(raw_args, dict): args = raw_args       # сервер повернув аргументи об'єктом
                    else:
                        try: args = json.loads(raw_args or "{}")
                        except Exception: args = {}
                    last_tool = f["name"]
                    self.status.emit(tool_label(last_tool) + "…")
                    file_intent = bool(FILE_REQUEST_RE.search(self.user_request)) and not DENY_FILES
                    edit_intent = bool(PROJECT_REQUEST_RE.search(self.user_request) or FILE_REQUEST_RE.search(self.user_request))
                    if ((last_tool in FILE_CREATION_TOOLS and not file_intent) or
                            (last_tool in FILE_EDIT_TOOLS and not edit_intent) or
                            (last_tool == "code_project" and not edit_intent)):
                        tool_result = "ERROR: A file was not explicitly requested by the user."
                    else:
                        gen = last_tool in GEN_TOOLS
                        if gen: self.app.bridge.post(lambda a=dict(args): self.app.gen_begin(a))
                        try: tool_result = tools.run(last_tool, args)
                        finally:
                            if gen: self.app.bridge.post(self.app.gen_cleanup)
                    # Локальні моделі іноді викликають інструмент із неповними аргументами,
                    # а хмарні — не вміють вмістити документ у виклик. Тоді документ робить агент.
                    if last_tool in ("create_document", "create_presentation", "create_spreadsheet", "document_agent") and str(tool_result).startswith("ERROR:"):
                        alt = self._doc_agent_fallback(tools)
                        if not alt and last_tool == "create_presentation" and presentation_request(self.user_request):
                            fallback_title, fallback_slides = presentation_fallback(self.content)
                            alt = str(tools.t_create_presentation(fallback_title, filename=fallback_title + ".pptx", slides=fallback_slides))
                        if alt: tool_result = alt
                    last_result = tool_result
                    if str(tool_result).startswith("ERROR"):          # той самий інструмент знову й знову падає — не крутимось по колу
                        errs[last_tool] = errs.get(last_tool, 0) + 1
                        if errs[last_tool] >= 3:
                            self.ok.emit("[[worried]] " + T("Не вийшло: ") + tr_err(str(tool_result))[:300]); return
                    if api_tools is None:      # сервер без function-calling — результат як звичайне повідомлення
                        msgs.append({"role": "user", "content": f"[tool_result {last_tool}] " + str(tool_result)[:cap]})
                    else:
                        msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": str(tool_result)[:cap]})
                    # Модель повторює той самий виклик — зупиняємо зацилювання.
                    sig = (last_tool, json.dumps(args, sort_keys=True, ensure_ascii=False)[:300])
                    if sig == call_sig:
                        self.ok.emit(self._done_text(last_tool, tool_result, again=True)); return
                    call_sig = sig
                # Файл готовий — віддаємо користувачу одразу, не чекаючи ще одного кола моделі.
                _files_now = len(getattr(tools, "made_files", []) or []) > made_before
                if not _files_now and str(last_result or "").startswith("SUCCESS") and FILE_CREATED_RE.search(str(last_result)):
                    _files_now = True      # інструмент сам повідомив про створений файл — теж зупиняємось
                if _files_now:
                    fresh = list(tools.made_files[made_before:]); made_before = len(tools.made_files)
                    self._refine_files(tools, fresh)
                    self.ok.emit(self._done_text(last_tool, last_result)); return
                if tools.images:
                    notes = list(getattr(tools, "image_notes", []) or [])
                    mimes = list(getattr(tools, "image_mimes", []) or [])
                    cont, warn = build_image_message(self.app.cfg, list(tools.images), notes[0] if notes else "", mimes)
                    if cont:
                        msgs.append({"role": "user", "content": cont})
                    if warn: self.status.emit(warn)
                    tools.images = []
                    try: tools.image_notes = []; tools.image_mimes = []
                    except Exception: pass
            self.ok.emit("[[confused]] " + T("Я трохи заплуталась — забагато кроків. Спробуємо ще раз?"))
        except Exception as ex:
            log_api_error("api_request", str(ex), api_provider(self.app.cfg))
            self.err.emit(localized_error("api_request", str(ex), api_provider(self.app.cfg)))

# ═══════════════════════ ЛОКАЛЬНИЙ СЕРВЕР (llama.cpp / LM Studio) ═══════════════════════
class LocalServer(QObject):
    """Сам запускає llama-server без вікна консолі; прогрес іде в рядок статусу внизу чату."""
    msg = pyqtSignal(str)
    def __init__(self, app): super().__init__(); self.app = app; self.proc = None; self.vproc = None; self.gen = 0; self.last = ""; self.spawn_lock = threading.Lock()
    def ensure(self):
        self.gen += 1; g = self.gen; c = self.app.cfg
        if c["provider"] != "local" or c["local_backend"] != "llamacpp": self.stop()
        if c["provider"] != "local" or c["local_backend"] == "templates": self.msg.emit(""); return
        threading.Thread(target=self._llama if c["local_backend"] == "llamacpp" else self._lms, args=(g,), daemon=True).start()
    def stop(self):
        for attr in ("proc", "vproc"):
            p = getattr(self, attr); setattr(self, attr, None)
            if p and p.poll() is None:
                def kill(p=p):
                    try: p.terminate(); p.wait(6)
                    except Exception:
                        try: p.kill()
                        except Exception: pass
                threading.Thread(target=kill, daemon=True).start()
    def stop_now(self):
        for attr in ("proc", "vproc"):
            p = getattr(self, attr); setattr(self, attr, None)
            if p and p.poll() is None:
                try: p.terminate(); p.wait(3)
                except Exception: pass
    def _flash(self, text, g, sec=4):
        self.msg.emit(text); time.sleep(sec)
        if g == self.gen: self.msg.emit("")
    def _reader(self, proc):
        for line in iter(proc.stdout.readline, b""):
            t = line.decode("utf-8", "ignore").strip()
            if t: self.last = t
    @staticmethod
    def _alive(base):
        try: return requests.get(base + "/health", timeout=1.5).status_code == 200
        except Exception: return False
    def _llama(self, g):
        c = self.app.cfg; port = int(c["llama_port"]); base = f"http://127.0.0.1:{port}"
        if self._alive(base): self._flash(T("llama.cpp уже працює"), g, 3); return
        if not c["llama_autostart"]: self._flash(T("llama.cpp не запущено (автозапуск вимкнено)"), g, 5); return
        proc = self._spawn_llama(c, port, c["llama_model_path"], "llama.cpp")
        if proc is not None: self._wait_llama(proc, base, "llama.cpp", g)
    def _spawn_llama(self, c, port, model_path, label):
        exe = c["llama_exe"].strip().strip('"') or shutil.which("llama-server") or ""
        if not exe or not (Path(exe).exists() or shutil.which(exe)): self._flash(T("вкажи llama-server у налаштуваннях"), self.gen, 6); return None
        model = (model_path or "").strip().strip('"')
        if not model or not Path(model).exists(): self._flash(T("вкажи файл моделі .gguf для «{label}» у налаштуваннях").replace("{label}", label), self.gen, 6); return None
        cmd = [exe, "-m", model, "--port", str(int(port)), "--jinja", "-c", str(int(c["llama_ctx"])), "-ngl", str(int(c["llama_ngl"]))]
        try: cmd += shlex.split(c["llama_args"], posix=not IS_WIN)
        except ValueError: pass
        kw = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        if IS_WIN: kw["creationflags"] = 0x08000000        # CREATE_NO_WINDOW — жодної консолі
        if Path(exe).exists(): kw["cwd"] = str(Path(exe).parent)
        self.msg.emit(T("запускаю {label}…").replace("{label}", label))
        with self.spawn_lock:
            main = int(port) == int(c["llama_port"])
            cur = self.proc if main else self.vproc
            if cur is not None and cur.poll() is None: return cur      # вже запущений — просто чекаємо
            try: proc = subprocess.Popen(cmd, **kw)
            except Exception as ex: self._flash(T("не вдалось запустити: {err}").replace("{err}", str(ex)), self.gen, 8); return None
            if main: self.proc = proc
            else: self.vproc = proc
            threading.Thread(target=self._reader, args=(proc,), daemon=True).start()
            return proc
    def _wait_llama(self, proc, base, label, g, timeout=900):
        t0 = time.time()
        while g == self.gen and time.time() - t0 < timeout:
            if proc.poll() is not None: self._flash(T("{label} зупинився: {err}").replace("{label}", label).replace("{err}", self.last[:70]), g, 10); return False
            if self._alive(base): self._flash(T("{label} готовий").replace("{label}", label), g, 3); return True
            self.msg.emit(T("{label}: завантажую модель… {n} с").replace("{label}", label).replace("{n}", str(int(time.time() - t0)))); time.sleep(1)
        return False
    def ensure_vision(self):
        """llama.cpp: якщо вказано окрему vision-модель, піднімає її сервер на порт+1.
        Викликається з потоку Worker, тому може блокуватись, поки модель вантажиться."""
        c = self.app.cfg
        if c.get("provider") != "local" or c.get("local_backend") != "llamacpp": return True
        path = (c.get("llama_vision_model") or "").strip().strip('"')
        if not path: return True                      # окремої vision-моделі нема — зображення йдуть основній
        port = int(c["llama_port"]) + 1; base = f"http://127.0.0.1:{port}"
        if self._alive(base): return True
        if not Path(path).exists():
            self.msg.emit(T("не знайшла файл vision-моделі — перевір шлях у налаштуваннях")); return False
        proc = self._spawn_llama(c, port, path, T("vision-модель"))
        if proc is None: return False
        return self._wait_llama(proc, base, T("vision-модель"), self.gen)
    @staticmethod
    def _lms_models(url):
        """Список id моделей LM Studio і ті, що реально завантажені.

        Старий сервер віддає лише завантажені моделі, новий — усі завантажені
        файли з окремим станом. Тому окремо звіряємося з тим, що завантажено.
        """
        try:
            r = requests.get(url + "/models", timeout=2)
            if r.status_code != 200: return None
            data = [m for m in (r.json().get("data") or []) if m.get("id")]
            ids = [str(m.get("id", "")) for m in data]
            has_state = any(("loaded_instances" in m) or ("state" in m) for m in data)
            if has_state:
                loaded = [str(m.get("id", "")) for m in data
                          if m.get("loaded_instances") or str(m.get("state", "")).lower() == "loaded"]
            else:
                loaded = list(ids)          # старий сервер — у списку лише завантажені
            return ids, loaded
        except Exception: return None
    def _lms(self, g):
        c = self.app.cfg; url = c["lmstudio_url"].rstrip("/")
        got = self._lms_models(url)
        if got is None:      # LM Studio — усе вручну: сервер і модель вмикає лише користувач
            self._flash(T("LM Studio не запущено — запусти сервер у LM Studio (вкладка Developer)"), g, 8); return
        self._lms_check_model(c, got[0], got[1], g)
    def _lms_check_model(self, c, got, loaded, g):
        """Лура нічого не запускає і не завантажує в LM Studio — лише перевіряє, чи на місці модель,
        і підказує. Шлях у налаштуваннях автоматично звіряється з id завантаженої моделі.

        Якщо вказану модель не завантажено — беремо ту, що завантажена (щоб чат працював),
        і кажемо про це внизу чату. «Бита» назва в конфігу Луру більше не ламає відповіді.
        """
        want = (c.get("local_model") or "").strip()
        def norm(s): return re.sub(r"[^a-z0-9]", "", str(s).casefold())
        w, ws = norm(want), norm(Path(want).stem) if want else ""
        pool = loaded or []
        hit = next((i for i in pool if i and (norm(i) == w or norm(i) == ws or (w and norm(i) in w) or (ws and ws in norm(i)))), None)
        if not hit and not want:
            hit = pool[0] if pool else None      # нічого не задано — беремо завантажену
        c["_lms_resolved_model"] = hit          # id запам'ятовуємо, лише коли модель справді завантажена
        if not want or hit: self._flash(T("LM Studio готовий"), g, 3); return
        c["_lms_resolved_model"] = pool[0] if pool else None   # вказана не завантажена — вживаємось завантаженою
        ids_hint = ", ".join((loaded or got or [])[:6]) or T("жодної")
        self._flash(T("LM Studio: модель «{name}» не завантажена — увімкни її у LM Studio. Завантажені: {ids}").replace("{name}", Path(want).name).replace("{ids}", ids_hint), g, 10)

# ═══════════════════════════════════ UI ═══════════════════════════════════
def qss():
    return f"""QDialog,QMessageBox{{background:{TH['dlg']};color:{TH['fg']}}}QLabel{{color:{TH['fg']}}}
QPushButton{{background:{TH['acc']};color:#fff;border:none;border-radius:8px;padding:6px 12px}}
QPushButton#chip{{background:{rgba(TH['btn'])};color:{TH['fg']};border:1px solid {TH['acc']};border-radius:13px;padding:5px 8px;font-weight:600}}
QPushButton#chip:hover{{background:{rgba(TH['btnh'])}}}
QPushButton#chip:checked{{background:{TH['acc']};color:#fff;border-color:{TH['acc']}}}

/* Повністю переприв'язуємо всі поля вводу, щоб прибрати рожевий слід */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {rgba(TH['btn'])};
    color: {TH['fg']};
    border: 1px solid {TH['acc']};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {TH['acc']};
    selection-color: #ffffff;
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {TH['acc']};
    outline: none;
}}
QComboBox::drop-down {{ border: none; width: 24px; background: transparent; }}
QComboBox::down-arrow {{ width: 0px; height: 0px; border: none; }}

QMenu{{background:{TH['dlg']};color:{TH['fg']};border:1px solid {TH['acc']}}}QMenu::item{{padding:5px 18px}}QMenu::item:selected{{background:{TH['acc']};color:#fff}}
QTabWidget::pane{{border:none;background:transparent}}
QTabBar::tab{{background:transparent;color:{rgba((*TH['line'],190))};padding:7px 5px;margin-right:2px;border-radius:12px;font-size:11px}}
QTabBar::tab:hover{{background:{rgba(TH['btn'])};color:{TH['fg']}}}
QTabBar::tab:selected{{background:{rgba(TH['btnh'])};color:{TH['fg']}}}
QScrollBar:vertical{{background:transparent;width:12px;margin:6px 1px}}
QScrollBar::handle:vertical{{background:{rgba((*QColor(TH['acc']).getRgb()[:3], 105))};min-height:44px;border-radius:4px;margin:0 3px}}
QScrollBar::handle:vertical:hover{{background:{rgba((*QColor(TH['acc']).getRgb()[:3], 200))};margin:0 2px}}
QScrollBar::handle:vertical:pressed{{background:{TH['acc']};margin:0 2px}}
QScrollBar:horizontal{{background:transparent;height:12px;margin:1px 6px}}
QScrollBar::handle:horizontal{{background:{rgba((*QColor(TH['acc']).getRgb()[:3], 105))};min-width:44px;border-radius:4px;margin:3px 0}}
QScrollBar::handle:horizontal:hover{{background:{rgba((*QColor(TH['acc']).getRgb()[:3], 200))}}}
QScrollBar::add-line,QScrollBar::sub-line{{height:0;width:0;border:none}}
QScrollBar::add-page,QScrollBar::sub-page{{background:transparent}}"""


class Fade(QWidget):
    """М'яке розмиття під шапкою: повідомлення плавно розчиняються під обличчям."""
    def __init__(self, win, parent):
        super().__init__(parent); self.win = win; self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def paintEvent(self, _):
        w, h = self.width(), self.height()
        if w < 2 or h < 2: return
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied); img.fill(0)
        off = self.mapTo(self.win, QPoint(0, 0))
        q = QPainter(img); q.setRenderHint(QPainter.RenderHint.Antialiasing); q.translate(-off.x(), -off.y()); self.win.paint_bg(q); q.resetTransform()
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        g = QLinearGradient(0, 0, 0, h); g.setColorAt(0, QColor(0, 0, 0, 255)); g.setColorAt(.5, QColor(0, 0, 0, 225)); g.setColorAt(1, QColor(0, 0, 0, 0))
        q.fillRect(img.rect(), QBrush(g)); q.end(); QPainter(self).drawImage(0, 0, img)

class MiniPlayer(QFrame):
    """Смужка керування музикою над чатом (між обличчям і повідомленнями): ⏮ ⏯ ⏭ і назва — без картинки."""
    def __init__(self, app):
        super().__init__(); self.app = app; self.setFixedHeight(42); self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(self); h.setContentsMargins(8, 5, 12, 5); h.setSpacing(4)
        self.b_prev = IconButton("prev"); self.b_play = IconButton("pause"); self.b_next = IconButton("next")
        self.b_play.accent = True
        for b, sz in ((self.b_prev, 30), (self.b_play, 32), (self.b_next, 30)): b.setFixedSize(sz, sz); h.addWidget(b)
        self.title = QLabel(); self.title.setMinimumWidth(40)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred); h.addSpacing(6); h.addWidget(self.title, 1)
        self._full = ""; self.hide(); self.restyle()
    def restyle(self):
        a = QColor(TH["acc"]); self.setStyleSheet(f"MiniPlayer{{background:{rgba(TH['btn'])};border:1px solid rgba({a.red()},{a.green()},{a.blue()},90);border-radius:21px}}")
        self.title.setStyleSheet(f"background:transparent;border:none;font-weight:600;font-size:13px;color:{TH['fg']}")
    def set_state(self, title, playing):
        self._full = title; self.b_play.icon_name = "pause" if playing else "play"; self.b_play.update(); self._elide()
    def _elide(self): self.title.setText(QFontMetrics(self.title.font()).elidedText(self._full, Qt.TextElideMode.ElideRight, max(40, self.title.width())))
    def resizeEvent(self, e): super().resizeEvent(e); self._elide()
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not any(b.geometry().contains(e.position().toPoint()) for b in (self.b_prev, self.b_play, self.b_next)): self.app.toggle_music_panel()

class ChatPage(QWidget):
    def paintEvent(self, _):
        # Keep the chat background in sync with the parent as its emotion glow changes.
        owner = getattr(self, "owner", None)
        if owner is None: return
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        off = self.mapTo(owner, QPoint(0, 0)); p.translate(-off.x(), -off.y())
        owner.paint_bg(p); p.end()
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "drop_hint"): self.drop_hint.setGeometry(self.rect())
        if hasattr(self, "fade"):
            mini = getattr(owner_ := getattr(self, "owner", None), "mini", None) if getattr(self, "owner", None) is not None else None
            off = (mini.geometry().bottom() + 1) if (mini is not None and mini.isVisible()) else 0          # затемнення — під міні-плеєром
            self.fade.setGeometry(0, off, self.width(), 50); self.fade.raise_()

class SkillRowDelegate(QStyledItemDelegate):
    """Картка рядка в меню «/»: кольорове коло з літерою, назва, короткий опис і бейдж /id."""
    ROW_H = 54
    def sizeHint(self, option, index): return QSize(option.rect.width(), self.ROW_H)
    def paint(self, p, option, index):
        p.save(); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        hot = bool(option.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver))
        acc = QColor(TH["acc"])
        if hot:
            bg = QColor(acc); bg.setAlpha(210 if (option.state & QStyle.StateFlag.State_Selected) else 120)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(bg); p.drawRoundedRect(r, 11, 11)
        sid = str(index.data(Qt.ItemDataRole.UserRole) or "")
        name = str(index.data(Qt.ItemDataRole.DisplayRole) or sid)
        desc = str(index.data(Qt.ItemDataRole.UserRole + 1) or "")
        icon = str(index.data(Qt.ItemDataRole.UserRole + 2) or "") or (name[:1].upper() or "?")
        fg = QColor("white") if hot else QColor(TH["fg"])
        fg2 = QColor(255, 255, 255, 200) if hot else QColor(TH["fg2"])
        # коло з літерою/емодзі
        d = 32; cx = r.left() + 10; cy = r.center().y() - d / 2
        circ = QColor(255, 255, 255, 60) if hot else QColor(acc.red(), acc.green(), acc.blue(), 70)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(circ); p.drawEllipse(QRectF(cx, cy, d, d))
        p.setPen(QColor("white") if hot else acc); p.setFont(ufont(15, 700))
        p.drawText(QRectF(cx, cy, d, d), int(Qt.AlignmentFlag.AlignCenter), icon[:2])
        # бейдж /id праворуч
        badge = "/" + sid; bf = ufont(11, 600); bfm = QFontMetrics(bf)
        bw = min(bfm.horizontalAdvance(badge) + 16, int(r.width() * .38)); bh = 22
        br = QRectF(r.right() - bw - 10, r.center().y() - bh / 2, bw, bh)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(255, 255, 255, 50) if hot else QColor(128, 128, 128, 45))
        p.drawRoundedRect(br, 11, 11)
        p.setPen(fg); p.setFont(bf)
        p.drawText(br, int(Qt.AlignmentFlag.AlignCenter), bfm.elidedText(badge, Qt.TextElideMode.ElideRight, int(bw - 10)))
        # назва + опис
        tx = cx + d + 11; tw = max(40, int(br.left() - tx - 8))
        nf = ufont(14, 650); nfm = QFontMetrics(nf); df = ufont(11, 450); dfm = QFontMetrics(df)
        if desc:
            p.setPen(fg); p.setFont(nf)
            p.drawText(QRectF(tx, r.top() + 7, tw, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       nfm.elidedText(name, Qt.TextElideMode.ElideRight, tw))
            p.setPen(fg2); p.setFont(df)
            p.drawText(QRectF(tx, r.top() + 27, tw, 18), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       dfm.elidedText(desc, Qt.TextElideMode.ElideRight, tw))
        else:
            p.setPen(fg); p.setFont(nf)
            p.drawText(QRectF(tx, r.top(), tw, r.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       nfm.elidedText(name, Qt.TextElideMode.ElideRight, tw))
        p.restore()


class Input(QPlainTextEdit):
    send = pyqtSignal()
    grew = pyqtSignal(int)          # нова висота поля — вікно росте разом із ним
    typed = pyqtSignal()            # користувач щось пише — мордашка слухає
    big_paste = pyqtSignal(str)     # вставили дуже великий текст — він піде файлом, а не засмітить поле
    BIG_CHARS, BIG_LINES = 2500, 35
    DEFAULT_HEIGHT = 44
    MAX_LINES = 9            # як у ChatGPT/Claude: росте до 9 рядків, далі прокручується всередині
    MAX_HEIGHT = 260
    HEIGHT_PADDING = 28      # padding 7+7 + рамка 1+1 + відступ документа 4+4 + запас; з 18 другий рядок підрізався
    def __init__(self, parent=None):
        super().__init__(parent)
        # Поле росте за кількістю рядків, але після відправлення стискається до стандартної висоти.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(self.DEFAULT_HEIGHT)
        self.textChanged.connect(self._resize_to_content)
        self.textChanged.connect(self.typed.emit)
        QTimer.singleShot(0, self._resize_to_content)
    def insertFromMimeData(self, source):
        if source.hasImage() and not source.hasUrls() and not source.hasText():
            try:
                img = source.imageData()
                if img is not None and not img.isNull():
                    ATT_DIR.mkdir(parents=True, exist_ok=True); p = ATT_DIR / f"clipboard_{time.strftime('%Y%m%d_%H%M%S')}.png"; img.save(str(p), "PNG")
                    w = self.window()
                    if hasattr(w, "add_attachments"): w.add_attachments([p]); return
            except Exception: pass
        if source.hasText():
            t = source.text()
            if len(t) > self.BIG_CHARS or t.count("\n") > self.BIG_LINES: self.big_paste.emit(t); return
        super().insertFromMimeData(source)
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._resize_to_content()
    def _resize_to_content(self):
        """Як у Telegram: поле росте разом із текстом, але лише до MAX_LINES рядків — далі прокручується всередині."""
        f = self.fontMetrics(); ls = max(14, f.lineSpacing() or 18)
        try:
            self.document().setTextWidth(max(60, self.viewport().width()))
            lines = max(1, int(round(self.document().documentLayout().documentSize().height())))
        except Exception:
            lines = max(1, self.toPlainText().count("\n") + 1)
        lines = max(lines, self.toPlainText().count("\n") + 1)
        max_h = self.HEIGHT_PADDING + self.MAX_LINES * ls
        height = int(clamp(self.HEIGHT_PADDING + lines * ls, self.DEFAULT_HEIGHT, max_h))
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if lines > self.MAX_LINES else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if height != self.height():
            self.setFixedHeight(height)
            self.grew.emit(height)
        if lines > self.MAX_LINES: self.ensureCursorVisible()
    def reset_height(self):
        self.setFixedHeight(self.DEFAULT_HEIGHT)
        self.grew.emit(self.DEFAULT_HEIGHT)
        self.verticalScrollBar().setValue(0)
    def keyPressEvent(self, e):
        popup = getattr(self, "skill_popup", None)
        if popup is not None and popup.isVisible() and popup.count():
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                callback = getattr(self, "skill_accept", None)
                if callback: callback()
                return
            if e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                row = popup.currentRow() + (-1 if e.key() == Qt.Key.Key_Up else 1)
                popup.setCurrentRow(max(0, min(popup.count() - 1, row))); return
            if e.key() == Qt.Key.Key_Escape:
                popup.hide(); return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.send.emit(); return
        super().keyPressEvent(e)

class Typing(QWidget):
    """Анімована бульбашка набору з трьома крапками."""
    def __init__(self):
        super().__init__(); self.setFixedSize(58, 34); self.started = time.monotonic()
        self.clock = QTimer(self); self.clock.timeout.connect(self.update); self.clock.start(50)
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*TH["bub"])); p.drawRoundedRect(QRectF(self.rect()), 17, 17)
        now = time.monotonic() - self.started
        for i in range(3):
            phase = now * 5 - i * .8
            alpha = .35 + .65 * (.5 + .5 * math.sin(phase))
            color = QColor(*TH["line"]); color.setAlphaF(alpha)
            p.setBrush(color); p.drawEllipse(QPointF(17 + i * 12, 17 - 2 * math.sin(phase)), 3.4, 3.4)
        p.end()

class Toast(QLabel):
    clicked = pyqtSignal()
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground); self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWordWrap(True); self.setMaximumWidth(280); self.setTextFormat(Qt.TextFormat.RichText); self.restyle()
        self.t = QTimer(self); self.t.setSingleShot(True); self.t.timeout.connect(self.hide)
    def restyle(self):
        self.setStyleSheet(f"background:{TH['dlg']};color:{TH['fg']};border:1px solid {TH['dlgb']};border-radius:14px;padding:10px 12px;")
        self.setFont(ufont(14))
    def pop(self, text, anchor):
        self.setText(to_html(text[:260])[0]); self.adjustSize()
        x = anchor.left() - self.width() - 8
        if x < 0: x = anchor.right() + 8
        self.move(x, max(0, anchor.top())); self.show(); self.t.start(8000)
    def mousePressEvent(self, e): self.hide(); self.clicked.emit()

# Розділи налаштувань: (назва, ключ) — показуються списком, обираєш один
SETTINGS_SECTIONS = [("Модель", "model"), ("Голос", "voice"), ("Характер", "persona"),
                      ("Поведінка", "behavior"), ("Вигляд", "look"), ("Браузер", "browser"),
                      ("Команди", "commands"), ("Гарячі клавіші", "hotkeys")]
SETTINGS_SECTION_KEYS = [k for _t, k in SETTINGS_SECTIONS]

def voice_models_dir(cfg):
    """Де лежать моделі Whisper: своя тека або стандартна папка Лури."""
    d = str((cfg or {}).get("voice_whisper_dir") or "").strip()
    return Path(d) if d else (HOME / "whisper")


class WhisperDownloader(QThread):
    """Качає модель Whisper у фоні — щоб вікно не замикало."""
    progress = pyqtSignal(int, int, str)
    done = pyqtSignal(str, str)      # шлях або помилка
    def __init__(self, manager, name):
        super().__init__(); self.manager = manager; self.name = name; self._cancel = False
    def cancel(self):
        self._cancel = True
    def run(self):
        try:
            p = self.manager.download(self.name, progress=lambda d, t, l: self.progress.emit(d, t, l),
                                      cancel=lambda: self._cancel)
            self.done.emit(str(p), "")
        except Exception as exc:
            self.done.emit("", str(exc))
SECTION_TITLES = {k: t for t, k in SETTINGS_SECTIONS}

class SettingsPage(QScrollArea):
    """Налаштування всередині вікна (плавно в'їжджають замість чату)."""
    def fit_widths(self):
        """У малому вікні текст налаштувань не обрізається: підписи переносяться на другий рядок, списки й поля стискаються."""
        try:
            for lab in self.inner.findChildren(QLabel):
                if lab.pixmap() is not None and not lab.pixmap().isNull(): continue
                if not lab.wordWrap(): lab.setWordWrap(True)
                sp = lab.sizePolicy(); sp.setHorizontalPolicy(QSizePolicy.Policy.Ignored if lab.text() and len(lab.text()) > 14 else sp.horizontalPolicy()); sp.setHeightForWidth(True); lab.setSizePolicy(sp)
                lab.setMinimumWidth(0)
            for b in self.inner.findChildren(QPushButton):
                if b.minimumWidth() == 0 and b.maximumWidth() > 5000 and b.text() and len(b.text()) > 18:
                    f = b.font(); fm = QFontMetrics(f)
                    if fm.horizontalAdvance(b.text()) + 28 > 150: b.setMinimumWidth(0); b.setSizePolicy(QSizePolicy.Policy.Ignored, b.sizePolicy().verticalPolicy())
        except Exception: pass
    def showEvent(self, e):
        super().showEvent(e); QTimer.singleShot(0, self.fit_widths); QTimer.singleShot(250, self.fit_widths)
    def __init__(self, app, parent):
        super().__init__(parent); self.app = app; self.edits = []; self.setMouseTracking(True)
        self.setWidgetResizable(True); self.setFrameShape(QFrame.Shape.NoFrame); self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # вертикальна прокрутка — коли вміст вкладки не вміщається у вікно (без неї текст просто обрізався)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False); self.inner = QWidget(); self.inner.setObjectName("inner"); self.setWidget(self.inner)
        self.v = QVBoxLayout(self.inner); self.v.setContentsMargins(10, 24, 10, 16); self.v.setSpacing(12)
        # розділи налаштувань: вкладок сім, а вікно вузьке — Qt стискав їх до «Г...», «Хар...».
        # Тепер розділ обирається списком: назва повна, нічого не обрізається
        self._sec = {}; self._sec_order = []; self._pick_lock = False
        self.stack = QWidget(); self.stack_l = QVBoxLayout(self.stack); self.stack_l.setContentsMargins(0, 0, 0, 0); self.stack_l.setSpacing(16)   # усі налаштування — на одній сторінці
        self.sec_bar = QWidget(); sb = QHBoxLayout(self.sec_bar); sb.setContentsMargins(0, 0, 0, 0); sb.setSpacing(6)
        self.sec_prev = QPushButton("‹"); self.sec_prev.setObjectName("browse"); self.sec_prev.setFixedSize(30, 32)
        self.sec_next = QPushButton("›"); self.sec_next.setObjectName("browse"); self.sec_next.setFixedSize(30, 32)
        for b in (self.sec_prev, self.sec_next):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sec_prev.clicked.connect(lambda: self.step_section(-1)); self.sec_next.clicked.connect(lambda: self.step_section(1))
        self.sec_pick = SectionPills(); self.sec_pick.currentIndexChanged.connect(self.on_section_pick)
        self.sec_prev.hide(); self.sec_next.hide()                 # стрілки більше не потрібні — видно всі розділи одразу
        sb.addWidget(self.sec_pick, 1)
        self.fade = Fade(app, self); self.build(); self.restyle()
        QTimer.singleShot(0, self.fit_content)
    def resizeEvent(self, e):
        super().resizeEvent(e); self.fade.setGeometry(0, 0, self.width(), 34); self.fade.raise_()
        QTimer.singleShot(0, self.fit_content)
    def fit_content(self):
        """Висота вмісту з урахуванням переносу рядків (одна довга сторінка без вкладок)."""
        try:
            self.v.invalidate()
            w = max(self.viewport().width(), 200)
            h = self.v.totalHeightForWidth(w) if self.v.hasHeightForWidth() else self.v.sizeHint().height()
            self.inner.setMinimumHeight(int(max(h, self.v.sizeHint().height())))
        except Exception:
            pass
    # ── будівельні цеглинки
    def section_box(self, key):
        """Контейнер розділу (картки одного розділу живуть у ньому) + пункт у списку."""
        if key not in self._sec:
            title = SECTION_TITLES.get(key, key)
            w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(12)
            self._sec[key] = (w, lay)
            self.stack_l.addWidget(w); self._sec_head = getattr(self, "_sec_head", {}); self._sec_head[key] = w   # назву дає сама картка
            self._sec_order.append(key)
        return self._sec[key][1]
    def show_section(self, key):
        """Усе на одній сторінці — просто прокручуємо до потрібного розділу."""
        head = getattr(self, "_sec_head", {}).get(key)
        if head is not None:
            QTimer.singleShot(0, lambda: self.ensureWidgetVisible(head, 0, 8))
    def on_section_pick(self, i): pass
    def step_section(self, d): pass
    def retranslate_tabs(self):
        """Назви розділів — за новою мовою програми."""
        pass                                                  # заголовки — у самих картках (retranslate їх оновлює)

    def card(self, title, section="model"):
        f = QFrame(); f.setObjectName("card"); l = QVBoxLayout(f); l.setContentsMargins(14, 12, 14, 14); l.setSpacing(9)
        t = QLabel(T(title)); t.raw_text = title; t.setObjectName("ctitle"); t.setWordWrap(True); l.addWidget(t)
        # картка не має розтягуватись на всю висоту розділу — інакше вміст розповзається
        pol = f.sizePolicy(); pol.setVerticalPolicy(QSizePolicy.Policy.Preferred); f.setSizePolicy(pol)   # Maximum обрізав висоту до sizeHint — підписи з переносом налізали
        self.section_box(section).addWidget(f); return l
    def label(self, text):
        l = QLabel(T(text)); l.raw_text = text; l.setObjectName("clab"); l.setWordWrap(True); return l
    def edit(self, key, ph="", pw=False, num=False, width=None):
        le = QLineEdit(str(self.app.cfg.get(key, ""))); le.raw_placeholder = ph; le.setPlaceholderText(T(ph)); le.setMouseTracking(True)
        if pw: le.setEchoMode(QLineEdit.EchoMode.Password)
        if width: le.setFixedWidth(width)
        le.editingFinished.connect(lambda: self.commit_one(key, le, num)); self.edits.append((key, le, num)); return le
    def commit_one(self, key, le, num):
        v = le.text().strip()
        if num:
            try: v = int(v)
            except ValueError: v = DEFAULT_CFG[key]; le.setText(str(v))
        if key == "lura_home" and not v:      # порожнє поле = стандартна папка ~/.lura
            v = str(Path.home() / ".lura"); le.setText(v)
        old = self.app.cfg.get(key)
        self.app.cfg[key] = v; jsave(CFG_P, self.app.cfg)
        if key == "lura_home":
            try:    # покажчик also у стандартній папці — щоб наступного разу програма знала, де шукати дані
                d = Path.home() / ".lura"; d.mkdir(parents=True, exist_ok=True)
                (d / "lura_home.txt").write_text(v, "utf-8")
                _dc = d / "config.json"
                if _dc.exists():
                    _c = jload(_dc, {}); _c["lura_home"] = v; jsave(_dc, _c)
            except Exception: pass
        if key == "local_model" and v and v != old and self.app.cfg.get("provider") == "local" and self.app.cfg.get("local_backend") == "lmstudio":
            self.app.server.ensure()      # назву моделі справді змінили — тоді пробуємо завантажити іншу
    def field(self, text, key, **kw):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(4); l.addWidget(self.label(text)); l.addWidget(self.edit(key, **kw)); return w
    def path_field(self, text, key, ph, folder=False, flt=""):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(4); l.addWidget(self.label(text))
        r = QHBoxLayout(); r.setSpacing(6); le = self.edit(key, ph); b = QPushButton("…"); b.setObjectName("browse"); b.setFixedSize(36, 32)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        def pick():
            d = QFileDialog.getExistingDirectory(self, T(text), le.text()) if folder else QFileDialog.getOpenFileName(self, T(text), le.text(), flt)[0]
            if d: le.setText(d); self.commit_one(key, le, False)
        b.clicked.connect(pick); r.addWidget(le, 1); r.addWidget(b); l.addLayout(r); return w
    def row(self, text, widget):
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.label(text), 1); l.addWidget(widget); return w
    def switch(self, text, key, cb=None):
        sw = Switch(bool(self.app.cfg.get(key, False)))
        if not hasattr(self, "_switches"): self._switches = {}
        self._switches[key] = sw
        def ch(v):
            self.app.cfg[key] = v; jsave(CFG_P, self.app.cfg)
            if cb: cb()
        sw.toggled.connect(ch); return self.row(text, sw)
    def sync_mode(self):
        i = 1 if self.app.cfg.get("chat_mode") == "agent" else 0
        if hasattr(self, "cmode") and self.cmode.idx != i: self.cmode.set_index(i)
    def build_hotkeys(self):
        if HK is None: return
        app = self.app
        l = self.card("Гарячі клавіші", "hotkeys")
        l.addWidget(self.label("Натисни «Додати», запиши комбінацію клавіш і вибери, що вона робить."))
        g = Switch(bool(app.cfg.get("hotkeys_global"))); g.toggled.connect(app.set_hotkeys_global)
        l.addWidget(self.row("Глобальні клавіші (працюють і коли Лура згорнута) — лише Windows", g))
        if not HK.GlobalHotkeys.supported:
            l.addWidget(self.label("Глобальні клавіші працюють лише у Windows — тут вони діють, коли вікно Лури активне"))
        self.hk_box = QWidget(); self.hk_lay = QVBoxLayout(self.hk_box); self.hk_lay.setContentsMargins(0, 0, 0, 0); self.hk_lay.setSpacing(8)
        l.addWidget(self.hk_box)
        add = QPushButton(T("+ Додати гарячу клавішу")); add.setObjectName("browse"); add.setMinimumHeight(34); add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(lambda: (app.hk_add(), self.rebuild_hotkeys())); l.addWidget(add)
        self.rebuild_hotkeys()
    def rebuild_hotkeys(self):
        while self.hk_lay.count():
            it = self.hk_lay.takeAt(0)
            if it.widget() is not None: it.widget().deleteLater()
        app = self.app
        for i, b in enumerate(app.hk_list()):
            row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            ed = HotkeyCapture(str(b.get("keys") or "")); ed.setMinimumWidth(72); ed.setMaximumWidth(150); ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            clr = IconButton("close"); clr.setFixedSize(26, 26); clr.setToolTip(T("Очистити клавішу")); clr.clicked.connect(lambda _=False, ed=ed: (ed.set_seq(""), ed.changed.emit("")))
            kw = QWidget(); kl = QHBoxLayout(kw); kl.setContentsMargins(0, 0, 0, 0); kl.setSpacing(3); kl.addWidget(ed); kl.addWidget(clr)
            dd = Dropdown(); dd.addItem(T("— що робити —"), "")
            for aid, uk, en, ru, typ in HK.ACTIONS: dd.addItem(T(uk), aid)
            for aid, title, _cb, pinfo in app.plugin_hotkey_actions(): dd.addItem(PL.localized(title, LANG) + " · " + pinfo.title(LANG), aid)
            k = dd.findData(b.get("action") or ""); dd.setCurrentIndex(k if k >= 0 else 0)
            rm = IconButton("close"); rm.setFixedSize(30, 30); rm.setToolTip(T("Видалити"))
            ed.changed.connect(lambda ks, i=i: app.hk_set(i, keys=ks))
            dd.currentIndexChanged.connect(lambda _x, i=i, dd=dd: app.hk_set(i, action=str(dd.currentData() or "")))
            rm.clicked.connect(lambda _=False, i=i: (app.hk_del(i), self.rebuild_hotkeys()))
            h.addWidget(kw); h.addWidget(dd, 1); h.addWidget(rm); self.hk_lay.addWidget(row)
        QTimer.singleShot(0, self.fit_content)
    # ── сторінка
    def build(self):
        c = self.app.cfg
        # ── обираєш, що саме налаштовувати (усе в одному вікні не вміщається)
        self._sec_order = []
        for title, key in SETTINGS_SECTIONS: self.section_box(key)   # усі розділи — у потрібному порядку
        self.build_hotkeys()
        self.page_seg = Segmented([T("Звичайні"), T("Плагіни")], 0, 32); self.page_seg.setFixedWidth(260)
        self.plug_page = PluginsPage(self.app); self.plug_page.hide()
        self.page_seg.changed.connect(lambda i: (self.stack.setVisible(i == 0), self.plug_page.setVisible(i == 1), (self.plug_page.refresh() if i == 1 else None), QTimer.singleShot(0, self.fit_content)))
        ph = QHBoxLayout(); ph.addWidget(self.page_seg); ph.addStretch(1); self.v.addLayout(ph)
        self.v.addWidget(self.stack); self.v.addWidget(self.plug_page)
        l = self.card("Модель", "model"); self.prov = Segmented([T("API-хмара"), T("Локальна")], 0 if c.get("provider", "cloud") == "cloud" else 1)
        self.prov.changed.connect(lambda i: self.app.set_provider("cloud" if i == 0 else "local")); l.addWidget(self.prov)
        self.g_cloud = QWidget(); gc = QVBoxLayout(self.g_cloud); gc.setContentsMargins(0, 0, 0, 0); gc.setSpacing(9)
        # вибір сервісу — випадаючий список (так само, як мова й модель)
        self.svc_btns = {}; self.svc_dd = Dropdown()
        self._fill_svc_items(c.get("cloud_provider", "openrouter"))
        self.svc_dd.currentIndexChanged.connect(lambda i: self.app.set_cloud_provider(self.svc_dd.itemData(i)) if i >= 0 else None)
        gc.addWidget(self.row("Сервіс API", self.svc_dd))
        # ключ обраного сервісу (пишемо в cfg.api_keys[svc])
        self.key_label = QLabel(); self.key_edit = QLineEdit(); self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.editingFinished.connect(self.commit_key)
        kw = QWidget(); kl = QVBoxLayout(kw); kl.setContentsMargins(0, 0, 0, 0); kl.setSpacing(4)
        kl.addWidget(self.key_label); kl.addWidget(self.key_edit); gc.addWidget(kw)
        # адреса сервісу — редагована для DarkerAPI/Користувацького
        self.base_label = QLabel(); self.base_edit = QLineEdit(); self.base_edit.editingFinished.connect(self.commit_base)
        bw = QWidget(); bl = QVBoxLayout(bw); bl.setContentsMargins(0, 0, 0, 0); bl.setSpacing(4)
        bl.addWidget(self.base_label); bl.addWidget(self.base_edit); gc.addWidget(bw); self.base_box = bw
        # файли ключів Google (ротація)
        # модель: комбобокс із пошуком + кнопка оновлення списку з API сервісу
        mr = QWidget(); ml = QVBoxLayout(mr); ml.setContentsMargins(0, 0, 0, 0); ml.setSpacing(4)
        self.model_label = QLabel(); ml.addWidget(self.model_label)
        r = QHBoxLayout(); r.setSpacing(6)
        self.model_combo = Dropdown(editable=True)
        self.model_combo.setMinimumWidth(160)   # мінімум лише для вузького вікна: поле й так розтягується на всю ширину
        comp = QCompleter([]); comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)      # пошук моделі — по будь-якій частині назви
        self.model_combo.setCompleter(comp)
        self.model_combo.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.model_combo.currentIndexChanged.connect(self.commit_model)
        self.model_combo.lineEdit().editingFinished.connect(self.commit_model)
        self.model_btn = QPushButton("⟳"); self.model_btn.setObjectName("browse"); self.model_btn.setFixedSize(36, 32)
        self.model_btn.setCursor(Qt.CursorShape.PointingHandCursor); self.model_btn.setToolTip(T("Оновити список моделей"))
        self.model_btn.clicked.connect(self.refresh_models)
        r.addWidget(self.model_combo, 1); r.addWidget(self.model_btn); ml.addLayout(r)
        self.model_hint = QLabel(""); self.model_hint.setObjectName("clab"); self.model_hint.setWordWrap(True)
        ml.addWidget(self.model_hint); gc.addWidget(mr)
        # ── модель зору — окремо від основної (бачить зображення)
        vr = QWidget(); vl = QVBoxLayout(vr); vl.setContentsMargins(0, 0, 0, 0); vl.setSpacing(4)
        self.vision_label = QLabel(); self.vision_label.raw_text = "Модель зору (бачить зображення)"
        vl.addWidget(self.vision_label)
        r2 = QHBoxLayout(); r2.setSpacing(6)
        self.vision_combo = Dropdown(editable=True)
        self.vision_combo.setMinimumWidth(160)
        self.vision_combo.currentIndexChanged.connect(self.commit_vision_model)
        self.vision_combo.lineEdit().editingFinished.connect(self.commit_vision_model)
        r2.addWidget(self.vision_combo, 1); vl.addLayout(r2)
        self.vision_hint = QLabel(""); self.vision_hint.setObjectName("clab"); self.vision_hint.setWordWrap(True)
        vl.addWidget(self.vision_hint); gc.addWidget(vr)
        self.fill_service_ui()
        l.addWidget(self.g_cloud)
        self.g_loc = QWidget(); g = QVBoxLayout(self.g_loc); g.setContentsMargins(0, 0, 0, 0); g.setSpacing(9)
        g.addWidget(self.label("Який локальний сервер")); self.backend = Segmented(["llama.cpp", "LM Studio", T("Шаблони")], {"llamacpp": 0, "lmstudio": 1, "templates": 2}.get(c["local_backend"], 0))
        self.backend.changed.connect(lambda i: self.app.set_backend(["llamacpp", "lmstudio", "templates"][i])); g.addWidget(self.backend)
        self.ctx_box = QWidget(); cl = QVBoxLayout(self.ctx_box); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(5)
        cl.addWidget(self.row("Контекст моделі (токенів)", self.edit("llama_ctx", num=True, width=110)))
        cl.addWidget(self.label("Скільки токенів контексту має локальна модель. За цим числом Лура обрізає історію та ділить документи на частини. Для LM Studio вкажи те саме число, що й у LM Studio."))
        g.addWidget(self.ctx_box)
        self.g_llama = QWidget(); gl = QVBoxLayout(self.g_llama); gl.setContentsMargins(0, 0, 0, 0); gl.setSpacing(9)
        gl.addWidget(self.path_field("Файл llama-server", "llama_exe", "C:\\llama.cpp\\llama-server.exe", flt=T("Програми (*.exe);;Усі файли (*)")))
        gl.addWidget(self.path_field("Модель (.gguf)", "llama_model_path", "C:\\models\\model.gguf", flt=T("GGUF (*.gguf);;Усі файли (*)")))
        gl.addWidget(self.path_field("Vision-модель (.gguf), не обов'язково", "llama_vision_model", "C:\\models\\vision.gguf", flt=T("GGUF (*.gguf);;Усі файли (*)")))
        gl.addWidget(self.label("Не обов'язково: окрема модель, що вміє бачити скріншоти. Порожньо — екран бачить основна модель."))
        gl.addWidget(self.row("Порт", self.edit("llama_port", num=True, width=90)))
        gl.addWidget(self.row("Шарів на GPU (-ngl)", self.edit("llama_ngl", num=True, width=90))); gl.addWidget(self.field("Додаткові аргументи", "llama_args", ph="--flash-attn -t 8"))
        gl.addWidget(self.switch("Запускати сервер автоматично", "llama_autostart"))
        gl.addWidget(self.label("Сервер стартує сам, коли обираєш «Локальна», без вікна консолі. Прогрес — внизу чату.")); g.addWidget(self.g_llama)
        self.g_lms = QWidget(); gm = QVBoxLayout(self.g_lms); gm.setContentsMargins(0, 0, 0, 0); gm.setSpacing(9)
        gm.addWidget(self.field("Адреса LM Studio", "lmstudio_url", ph="http://127.0.0.1:1234/v1"))
        gm.addWidget(self.field("Модель LM Studio (не обов'язково)", "local_model", ph="назва або шлях до моделі"))
        gm.addWidget(self.label("LM Studio — усе вручну: Лура не запускає ні сервер, ні модель. Увімкни їх у LM Studio сам; llama.cpp запускається автоматично."))
        gm.addWidget(self.label("Не обов'язково: модель зі списку LM Studio, яку має використовувати Лура. Порожньо — та, що завантажена."))
        gm.addWidget(self.field("Назва vision-моделі (не обов'язково)", "lmstudio_vision_model", ph="модель, що бачить зображення"))
        gm.addWidget(self.label("Не обов'язково: модель LM Studio, що розуміє зображення (для скріншотів). Порожньо — основна."))
        g.addWidget(self.g_lms)
        # «Шаблони»: Лура без ШІ — реакції збирає сам користувач із нодів
        self.g_tpl = QWidget(); gt = QVBoxLayout(self.g_tpl); gt.setContentsMargins(0, 0, 0, 0); gt.setSpacing(9)
        gt.addWidget(self.label("Шаблони — Лура без ШІ: ти сам збираєш її реакції з нодів (що сказати, яка емоція, що відкрити). Модель не потрібна."))
        self.tpl_add = QPushButton(T("Додати шаблон")); self.tpl_add.setObjectName("done"); self.tpl_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tpl_add.clicked.connect(lambda: self.app.open_nodes(None)); gt.addWidget(self.tpl_add)
        self.tpl_box = QWidget(); self.tpl_lay = QVBoxLayout(self.tpl_box); self.tpl_lay.setContentsMargins(0, 0, 0, 0); self.tpl_lay.setSpacing(6); gt.addWidget(self.tpl_box)
        g.addWidget(self.g_tpl)
        l.addWidget(self.g_loc)
        l = self.card("Браузер", "browser")
        l.addWidget(self.label("Лура керує браузером через Chrome DevTools Protocol: читає сторінки, клікає, вводить текст, шукає, виконує JavaScript і робить знімки сторінки. Якщо Chrome не запущено — Лура запустить його сама (з окремим профілем, твої робочи вкладки не постраждають)."))
        l.addWidget(self.field("Порт відладки Chrome", "browser_port", num=True, width=90))
        l.addWidget(self.path_field("Шлях до Chrome (необов'язково)", "browser_chrome_path", "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"))
        l.addWidget(self.path_field("Папка профілю Chrome для Лури", "browser_profile_dir", "C:\\Users\\…\\.lura\\chrome-profile", folder=True))
        l.addWidget(self.switch("Підключатися до вже запущеного Chrome", "browser_attach"))
        self.chrome_btn = QPushButton(T("Перевірити Chrome")); self.chrome_btn.setObjectName("done")
        self.chrome_btn.setCursor(Qt.CursorShape.PointingHandCursor); self.chrome_btn.clicked.connect(self.check_chrome)
        l.addWidget(self.chrome_btn)
        self.chrome_hint = QLabel(""); self.chrome_hint.setObjectName("clab"); self.chrome_hint.setWordWrap(True)
        l.addWidget(self.chrome_hint)
        l = self.card("Голос", "voice")
        l.addWidget(self.label("Говорити з Лурою голосом: натисни мікрофон у чаті — текст з'яявляється в полі живо, як у ChatGPT. Писати можна паралельно."))
        # ── озвучення відповідей (Fish Audio) — першим, щоб ключ було видно одразу
        self.tts_on = Switch(bool(c.get("tts_enabled")))
        self.tts_on.toggled.connect(lambda v: self.app.set_tts_enabled(v))
        l.addWidget(self.row(T("Чи озвучувати відповіді"), self.tts_on))
        l.addWidget(self.switch("Сміятися вголос", "tts_laugh"))
        self.tts_box = QWidget(); tb = QVBoxLayout(self.tts_box); tb.setContentsMargins(0, 0, 0, 0); tb.setSpacing(9)
        tb.addWidget(self.field("Ключ Fish Audio", "tts_key", pw=True, ph="sk-fish-…"))
        tb.addWidget(self.field("Модель Fish Audio", "tts_model", ph="s2.1-pro-free"))
        tb.addWidget(self.field("Адреса сервера", "tts_base", ph="https://api.fish.audio/v1/tts"))
        self.tts_fmt = Dropdown()
        for fk, ft in (("mp3", "MP3"), ("wav", "WAV"), ("opus", "Opus")): self.tts_fmt.addItem(ft, fk)
        self.tts_fmt.setCurrentIndex(max(0, self.tts_fmt.findData(str(c.get("tts_format") or "mp3"))))
        self.tts_fmt.currentIndexChanged.connect(self.commit_tts_format)
        tb.addWidget(self.row(T("Формат звуку"), self.tts_fmt))
        self.tts_test = QPushButton(T("Перевірити голос")); self.tts_test.setObjectName("done")
        self.tts_test.setCursor(Qt.CursorShape.PointingHandCursor); self.tts_test.clicked.connect(self.app.test_tts)
        tb.addWidget(self.tts_test)
        self.tts_hint = QLabel(""); self.tts_hint.setObjectName("clab"); self.tts_hint.setWordWrap(True)
        tb.addWidget(self.tts_hint); l.addWidget(self.tts_box)
        l.addWidget(self.label("Розпізнавання мовлення"))
        self.voice_engine = Segmented([T("Whisper локально"), T("API"), T("Вимкнено")],
                                      {"local": 0, "api": 1, "off": 2}.get(c.get("voice_engine", "local"), 0))
        self.voice_engine.changed.connect(lambda i: self.app.set_voice_engine(["local", "api", "off"][i]))
        l.addWidget(self.voice_engine)
        self.voice_now = QLabel(""); self.voice_now.setObjectName("clab"); self.voice_now.setWordWrap(True)
        l.addWidget(self.voice_now)
        # ── самоперевірка: мікрофон і рушій розпізнавання (щоб не гадати, де зломалось)
        chk = QWidget(); chl = QVBoxLayout(chk); chl.setContentsMargins(0, 0, 0, 0); chl.setSpacing(6)
        chl.addWidget(self.label(T("Перевірка")))
        chk_row = QWidget(); chk_h = QVBoxLayout(chk_row); chk_h.setContentsMargins(0, 0, 0, 0); chk_h.setSpacing(6)
        self.mic_test_btn = QPushButton(T("Перевірити мікрофон")); self.mic_test_btn.setObjectName("browse"); self.mic_test_btn.setMinimumHeight(32)
        self.mic_test_btn.setCursor(Qt.CursorShape.PointingHandCursor); self.mic_test_btn.clicked.connect(self.app.check_mic)
        self.stt_test_btn = QPushButton(T("Перевірити рушій")); self.stt_test_btn.setObjectName("browse"); self.stt_test_btn.setMinimumHeight(32)
        self.stt_test_btn.setCursor(Qt.CursorShape.PointingHandCursor); self.stt_test_btn.clicked.connect(self.app.check_stt)
        chk_h.addWidget(self.mic_test_btn, 1); chk_h.addWidget(self.stt_test_btn, 1); chl.addWidget(chk_row)
        self.check_hint = QLabel(""); self.check_hint.setObjectName("clab"); self.check_hint.setWordWrap(True)
        chl.addWidget(self.check_hint); l.addWidget(chk)
        # ── локальний Whisper
        self.voice_local = QWidget(); vl = QVBoxLayout(self.voice_local); vl.setContentsMargins(0, 0, 0, 0); vl.setSpacing(9)
        self.whisper_combo = Dropdown(editable=True)
        for name in ("tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"):
            self.whisper_combo.addItem(name, name)
        self.whisper_combo.setCurrentIndex(max(0, self.whisper_combo.findData(c.get("voice_whisper_model", "large-v3-turbo"))))
        self.whisper_combo.currentIndexChanged.connect(self.commit_whisper_model)
        self.whisper_combo.lineEdit().editingFinished.connect(self.commit_whisper_model)
        vl.addWidget(self.row("Модель Whisper", self.whisper_combo))
        dw = QWidget(); dl = QVBoxLayout(dw); dl.setContentsMargins(0, 0, 0, 0); dl.setSpacing(4)
        dl.addWidget(self.label("Папка з моделями")); dl.addWidget(self.edit("voice_whisper_dir", ph="")); vl.addWidget(dw)
        self.whisper_dev = Dropdown()
        for key, title in (("auto", T("Автоматично")), ("cuda", T("Відеокарта (CUDA)")), ("cpu", T("Процесор (CPU)"))):
            self.whisper_dev.addItem(title, key)
        self.whisper_dev.setCurrentIndex(max(0, self.whisper_dev.findData(c.get("voice_whisper_device", "auto"))))
        self.whisper_dev.currentIndexChanged.connect(self.commit_whisper_device)
        vl.addWidget(self.row(T("Пристрій"), self.whisper_dev))
        self.whisper_ct = Dropdown()
        for key, title in (("auto", T("Автоматично")), ("float16", "float16"), ("int8", "int8"), ("int8_float16", "int8_float16")):
            self.whisper_ct.addItem(title, key)
        self.whisper_ct.setCurrentIndex(max(0, self.whisper_ct.findData(c.get("voice_whisper_compute", "auto"))))
        self.whisper_ct.currentIndexChanged.connect(self.commit_whisper_compute)
        vl.addWidget(self.row(T("Тип обчислень"), self.whisper_ct))
        self.whisper_hint = QLabel(""); self.whisper_hint.setObjectName("clab"); self.whisper_hint.setWordWrap(True); vl.addWidget(self.whisper_hint)
        l.addWidget(self.voice_local)
        # ── мова: береться з налаштувань програми
        self.voice_lang_hint = QLabel(""); self.voice_lang_hint.setObjectName("clab"); self.voice_lang_hint.setWordWrap(True)
        l.addWidget(self.voice_lang_hint)
        # ── поріг голосу (окремим рядком — у вузькому вікні все в один рядок не вміщається)
        thr = QWidget(); thl = QVBoxLayout(thr); thl.setContentsMargins(0, 0, 0, 0); thl.setSpacing(6)
        thl.addWidget(self.label("Поріг голосу"))
        thr_row = QWidget(); thr_h = QHBoxLayout(thr_row); thr_h.setContentsMargins(0, 0, 0, 0); thr_h.setSpacing(6)
        self.thr_slider = ThresholdSlider(c.get("voice_threshold") or 0.0)
        self.thr_val = QLabel(); self.thr_val.setObjectName("clab"); self.thr_val.setMinimumWidth(48)
        def _show_thr(v=None):
            v = self.thr_slider.value() if v is None else v; self.thr_val.setText(T("Авто") if v <= 0 else f"{v:.3f}")
        self.thr_slider.changed.connect(lambda v: (self.app.cfg.__setitem__("voice_threshold", float(v)), jsave(CFG_P, self.app.cfg), _show_thr(v)))
        self.thr_slider.update = (lambda f=self.thr_slider.update: (f(), _show_thr()))
        _show_thr(); thr_h.addWidget(self.thr_slider, 1); thr_h.addWidget(self.thr_val)
        self.calib_btn = QPushButton(T("Калібрувати")); self.calib_btn.setObjectName("browse"); self.calib_btn.setMinimumHeight(32)
        self.calib_btn.setCursor(Qt.CursorShape.PointingHandCursor); self.calib_btn.clicked.connect(self.app.calibrate_voice)
        thl.addWidget(thr_row); thl.addWidget(self.calib_btn)
        self.thr_hint = QLabel(T("Авто — підбирати на тиші. Тягни вправо — вище поріг (менше чутливості до тиші й шуму). Зелена смужка — поточний рівень мікрофона."))
        self.thr_hint.setObjectName("clab"); self.thr_hint.setWordWrap(True); thl.addWidget(self.thr_hint)
        l.addWidget(thr)
        # ── API розпізнавання
        self.voice_api = QWidget(); va = QVBoxLayout(self.voice_api); va.setContentsMargins(0, 0, 0, 0); va.setSpacing(9)
        self.voice_svc = Dropdown()
        for key, title in (("openai", "OpenAI"), ("groq", "Groq"), ("google", "Google Gemini"), ("custom", "Свій сервер")):
            self.voice_svc.addItem(title, key)
        self.voice_svc.setCurrentIndex(max(0, self.voice_svc.findData(c.get("voice_api_service", "openai"))))
        self.voice_svc.currentIndexChanged.connect(self.commit_voice_api)
        va.addWidget(self.row("Сервіс розпізнавання", self.voice_svc))
        va.addWidget(self.field("Ключ API", "voice_api_key", pw=True, ph=""))
        va.addWidget(self.field("Модель розпізнавання", "voice_api_model", ph="whisper-1"))
        va.addWidget(self.field("Адреса сервера", "voice_api_base", ph="https://api.openai.com/v1"))
        self.voice_api_hint = QLabel(""); self.voice_api_hint.setObjectName("clab"); self.voice_api_hint.setWordWrap(True)
        va.addWidget(self.voice_api_hint); l.addWidget(self.voice_api)
        self.update_voice_ui()
        l = self.card("Характер", "persona")
        self.emo_kind = Segmented([T("Стримана"), T("Жива"), T("Ярка")], {"restrained": 0, "lively": 1, "bright": 2}.get(c.get("emotionality", "lively"), 1))
        self.emo_kind.changed.connect(lambda i: self.app.set_character(["restrained", "lively", "bright"][i])); l.addWidget(self.emo_kind)
        l.addWidget(self.switch("Сарказм: легкі підколи", "sarcasm"))
        l.addWidget(self.switch("Може обиджатися на грубість", "hurt"))
        l.addWidget(self.field("Як тебе звати", "user_name"))
        l.addWidget(self.label("Свій промт для Лури"))
        self.prompt_edit = QPlainTextEdit(); self.prompt_edit.setPlainText(str(c.get("custom_prompt") or "")); self.prompt_edit.setMinimumHeight(120); self.prompt_edit.setMaximumHeight(260)
        self.prompt_edit.setPlaceholderText(T("Напиши, як Лура має себе поводити: характер, стиль, правила, що знати про тебе…"))
        self._prompt_t = QTimer(self); self._prompt_t.setSingleShot(True); self._prompt_t.setInterval(500)
        self._prompt_t.timeout.connect(lambda: (self.app.cfg.__setitem__("custom_prompt", self.prompt_edit.toPlainText().strip()), jsave(CFG_P, self.app.cfg)))
        self.prompt_edit.textChanged.connect(self._prompt_t.start); l.addWidget(self.prompt_edit)
        l.addWidget(self.label("Цей текст додається до системного промту в кожному запиті — Лура виконуватиме ці інструкції."))
        l = self.card("Поведінка", "behavior")
        self.cmode = Segmented([T("Спілкування"), T("Агент")], 1 if c.get("chat_mode") == "agent" else 0); self.cmode.setFixedWidth(200)
        self.cmode.changed.connect(lambda i: self.app.set_chat_mode("agent" if i == 1 else "chat"))
        l.addWidget(self.row("Режим чату", self.cmode))
        l.addWidget(self.label("Агент: розгорнуті відповіді з блоками коду та кнопкою «Копіювати». Раніше написане лишається як є."))
        l.addWidget(self.label("Якість файлів: «Швидко» — без додаткової генерації (економія токенів). «Якісно» і «Максимум» — Лура ще 1–2 рази переписує файл цілком, це витрачає токени."))
        self.q_kind = Segmented([T("Швидко"), T("Якісно"), T("Максимум")], int(clamp(c.get("refine_passes", 1), 1, 3)) - 1)
        self.q_kind.changed.connect(lambda i: (self.app.cfg.__setitem__("refine_passes", i + 1), jsave(CFG_P, self.app.cfg))); l.addWidget(self.q_kind)
        l.addWidget(self.switch("Бачити екран (потрібна vision-модель)", "vision")); l.addWidget(self.switch("Питати дозволу на небезпечні дії", "confirm_dangerous"))
        l.addWidget(self.switch("Може писати першою", "proactive", self.app.reset_pro)); l.addWidget(self.switch("Звук повідомлень (коли згорнута)", "sound"))
        l.addWidget(self.switch("Лура може дивитися на екран, коли я прошу (словами, без кнопки)", "screen_on_command"))
        l.addWidget(self.switch("Лура сама вирішує, коли подивитися на екран (якщо це потрібно для завдання)", "screen_by_model"))
        l.addWidget(self.switch("Цяточка про нове повідомлення (коли згорнута)", "orb_dot", lambda: self.app.update()))
        l.addWidget(self.switch("Показувати індикатор мікрофона в кружечку", "orb_mic", lambda: self.app.update()))
        l.addWidget(self.switch("Міні-плеєр над чатом, коли грає музика", "show_mini_player", lambda: self.app.update_mini_player()))
        r = QHBoxLayout(); r.addWidget(self.label("Пише першою раз на, хв:"), 1); r.addWidget(self.edit("proactive_min", num=True, width=60)); r.addWidget(self.label("–")); r.addWidget(self.edit("proactive_max", num=True, width=60)); l.addLayout(r)
        l.addWidget(self.path_field("Папка Лури (чати, файли, пам'ять)", "lura_home", str(HOME), folder=True))
        l.addWidget(self.label("Зміниться після перезапуску Лури. Чати, робочі файли, пам'ять і налаштування зберігатимуться там."))
        self.open_home_btn = QPushButton(T("Відкрити папку Лури")); self.open_home_btn.setObjectName("done")
        self.open_home_btn.setCursor(Qt.CursorShape.PointingHandCursor); self.open_home_btn.clicked.connect(self.app.open_lura_folder)
        l.addWidget(self.open_home_btn)
        l.addWidget(self.path_field("Папка з ярликами (ігри, програми)", "shortcuts_dir", "C:\\Users\\…\\games", folder=True))
        l = self.card("Команди, які можна без питань", "commands"); l.addWidget(self.label("Одна команда на рядок. * — будь-що. Команди з ; & | > завжди питають."))
        self.cmds = QPlainTextEdit("\r\n".join(c.get("allowed_cmds", []))); self.cmds.setPlaceholderText("ipconfig\r\ngit status\r\ndir *\r\nping *"); self.cmds.setFixedHeight(110); self.cmds.setMouseTracking(True); l.addWidget(self.cmds)
        l = self.card("Вигляд", "look"); self.lang = Dropdown(); self.lang.addItem("English", "en"); self.lang.addItem("Українська", "uk"); self.lang.addItem("Русский", "ru")
        self.lang.setCurrentIndex(max(0, self.lang.findData(c.get("language", "en")))); self.lang.currentIndexChanged.connect(lambda i: self.app.set_language(self.lang.itemData(i)) if i >= 0 else None)
        l.addWidget(self.row("Мова", self.lang))
        self.wmode = Segmented([T("Плаваюче"), T("Вікно")], 1 if c.get("window_mode") == "window" else 0); self.wmode.setFixedWidth(160)
        self.wmode.changed.connect(lambda i: QTimer.singleShot(60, lambda: self.app.set_window_mode("window" if i == 1 else "float")))
        self.theme = Segmented([T("Темна"), T("Світла")], 0 if c["theme"] == "dark" else 1); self.theme.setFixedWidth(140); self.theme.changed.connect(lambda i: self.app.set_theme_name("dark" if i == 0 else "light"))
        l.addWidget(self.row("Тема", self.theme)); l.addWidget(self.row("Режим вікна", self.wmode)); self.emo = Segmented(["Apple", "Twemoji"], 0 if c["emoji_set"] == "apple" else 1); self.emo.setFixedWidth(140); self.emo.changed.connect(lambda i: self.app.set_emoji_set("apple" if i == 0 else "twemoji"))
        l.addWidget(self.row("Емодзі", self.emo))
        l = self.card("Вигляд", "look"); l.addWidget(self.field("Шрифт (з папки поруч зі скриптом, після перезапуску)", "font", ph="Nunito"))
        fs_row = QWidget(); fl = QHBoxLayout(fs_row); fl.setContentsMargins(0, 0, 0, 0); fl.setSpacing(8); fl.addWidget(self.label("Розмір шрифту"), 1)
        self.fs_slider = QSlider(Qt.Orientation.Horizontal); self.fs_slider.setRange(80, 180); self.fs_slider.setSingleStep(5); self.fs_slider.setPageStep(10)
        self.fs_slider.setValue(int(clamp(round(float(self.app.cfg.get("font_scale", 1.1)) * 100), 80, 180))); self.fs_slider.setFixedWidth(110)
        self.fs_val = QLabel(f"{self.fs_slider.value()}%"); self.fs_val.setObjectName("clab"); self.fs_val.setMinimumWidth(40)
        self._fs_timer = QTimer(self); self._fs_timer.setSingleShot(True); self._fs_timer.timeout.connect(lambda: self.app.set_font_scale(self.fs_slider.value() / 100))
        self.fs_slider.valueChanged.connect(lambda v: (self.fs_val.setText(f"{v}%"), self._fs_timer.start(160)))
        fl.addWidget(self.fs_slider); fl.addWidget(self.fs_val); l.addWidget(fs_row)
        orb_row = QWidget(); ol = QHBoxLayout(orb_row); ol.setContentsMargins(0, 0, 0, 0); ol.setSpacing(8)
        ol.addWidget(self.label("Розмір кружечка"), 1)
        self.orb_slider = QSlider(Qt.Orientation.Horizontal); self.orb_slider.setRange(60, 160); self.orb_slider.setValue(int(clamp(self.app.cfg.get("orb_size", 84), 60, 160))); self.orb_slider.setFixedWidth(110)
        self.orb_val = QLabel(f"{self.orb_slider.value()} px"); self.orb_val.setObjectName("clab")
        self.orb_slider.valueChanged.connect(self._orb_changed)
        ol.addWidget(self.orb_slider); ol.addWidget(self.orb_val); l.addWidget(orb_row)
        self.orb_preview = OrbPreview(self.app); self.orb_preview.setFixedHeight(150); l.addWidget(self.orb_preview)
        for _w, _lay in self._sec.values(): _lay.addStretch(1)   # порожнє місце — у низ розділу
        QTimer.singleShot(0, lambda: self.verticalScrollBar().setValue(0))
        self.done = QPushButton(T("Готово")); self.done.setObjectName("done"); self.done.setCursor(Qt.CursorShape.PointingHandCursor); self.done.clicked.connect(self.app.close_settings); self.v.addWidget(self.done); self.v.addStretch(1)
        self.update_groups()
    def _fill_svc_items(self, svc):
        self.svc_dd.blockSignals(True); self.svc_dd.clear()
        for sid, S in CLOUD_SERVICES.items(): self.svc_dd.addItem(T(S.get("short", S["title"])), sid)
        self.svc_dd.setCurrentIndex(max(0, self.svc_dd.findData(svc))); self.svc_dd.blockSignals(False)
    def fill_service_ui(self):
        """Підганяє блок сервісу під обраний: чіп, підписи, ключ, база, список моделей із кешу."""
        c = self.app.cfg; svc = c.get("cloud_provider", "openrouter"); S = CLOUD_SERVICES[svc]
        if self.svc_dd.currentData() != svc:
            self.svc_dd.blockSignals(True)
            self.svc_dd.setCurrentIndex(max(0, self.svc_dd.findData(svc)))
            self.svc_dd.blockSignals(False)
        self.key_label.setText(T("API-ключ") + (" (" + T("необов'язково") + ")" if S.get("key_optional") else "") + " · " + T(S["title"]))
        self.key_edit.setPlaceholderText(T(S["key_ph"])); self.key_edit.setText(svc_key(c, svc))
        self.base_box.setVisible(bool(S.get("base_edit")))
        if S.get("base_edit"):
            self.base_label.setText(T("Адреса сервера (base URL)") if svc == "custom" else T("Адреса сервісу (base URL)"))
            self.base_edit.setPlaceholderText("https://my-site.com/v1" if svc == "custom" else "https://…/v1"); self.base_edit.setText(str((c.get("api_bases") or {}).get(svc) or S.get("base", "")))
        self.model_label.setText(T("Модель"))
        self.model_combo.blockSignals(True); self.model_combo.clear()
        cached = (c.get("api_models_cache") or {}).get(svc) or []
        items = cached if cached else ([svc_model(c, svc)] if svc_model(c, svc) else [])
        for m in items: self.model_combo.addItem(vision_mark(m, svc), m)     # 👁 біля моделей, що бачать
        self.model_combo.setCurrentText(svc_model(c, svc))
        self.model_combo.blockSignals(False)
        self.model_hint.setText(T("моделей у списку: {n}").replace("{n}", str(len(cached))) if cached else
                                T("Натисни ⟳ — підвантажу моделі з сервісу (потрібен ключ)"))
        # ── модель зору — окремий список (тi самі моделі, але обрана інша)
        self.vision_label.setText(T("Модель зору (бачить зображення)"))
        self.fill_vision_models(svc, cached)
        self.vision_hint.setText(T("Окремо від основної. Модель зору описує картинку найдетальніше, а основна модель працює вже з описом.")
                                 + "\n" + T("👁 — модель бачить зображення сама. Якщо обрати ту саму модель і для зору, запит іде за один раз: модель просто дивиться."))
        # моделі оновлюються самостійно: є ключ і порожній кеш — тягнемо список без нагадування
    def fill_vision_models(self, svc, ids=None):
        """Список моделей зору — ті самі моделі, але з позначкою 👁 біля тих, що бачать."""
        if not hasattr(self, "vision_combo"): return
        c = self.app.cfg; cur_v = svc_vision_model(c, svc)
        if ids is None: ids = (c.get("api_models_cache") or {}).get(svc) or []
        self.vision_combo.blockSignals(True); self.vision_combo.clear()
        self.vision_combo.addItem(T("Як основна модель"), "")
        vitems = list(ids) if ids else ([cur_v] if cur_v else [])
        if cur_v and cur_v not in vitems: vitems.insert(0, cur_v)
        for m in vitems:
            if m: self.vision_combo.addItem(vision_mark(m, svc), m)
        vi = self.vision_combo.findData(cur_v)
        if vi >= 0: self.vision_combo.setCurrentIndex(vi)
        else: self.vision_combo.setCurrentText(cur_v)
        self.vision_combo.blockSignals(False)
    def commit_key(self):
        svc = self.app.cfg.get("cloud_provider", "openrouter")
        self.app.cfg.setdefault("api_keys", {})[svc] = self.key_edit.text().strip(); jsave(CFG_P, self.app.cfg)
        if svc == "google": self.app.cfg["google_api_key"] = self.key_edit.text().strip()      # сумісність зі старим полем
        if svc == "openrouter": self.app.cfg["openrouter_key"] = self.key_edit.text().strip()
        self.app.refresh_provider_ui()
    def commit_base(self):
        svc = self.app.cfg.get("cloud_provider", "openrouter")
        self.app.cfg.setdefault("api_bases", {})[svc] = self.base_edit.text().strip(); jsave(CFG_P, self.app.cfg)
    def commit_model(self, *a):
        svc = self.app.cfg.get("cloud_provider", "openrouter")
        txt = self.model_combo.currentValue().strip()      # чистий id, без позначки 👁
        if txt: self.app.cfg.setdefault("api_models", {})[svc] = txt; jsave(CFG_P, self.app.cfg)
        if svc == "google": self.app.cfg["google_model"] = txt
        if svc == "openrouter": self.app.cfg["openrouter_model"] = txt
    def commit_vision_model(self, *a):
        """Окрема модель зору для цього сервісу. Порожньо — зору немає, тоді основна модель
        має бачити сама (позначка 👁 у списку)."""
        svc = self.app.cfg.get("cloud_provider", "openrouter")
        txt = self.vision_combo.currentValue().strip()
        self.app.cfg.setdefault("api_vision_model", {})[svc] = txt; jsave(CFG_P, self.app.cfg)
    def refresh_models(self):
        """Тягне список моделей сервісу у фоні й наповнює комбобокс (пошук — просто почни друкувати)."""
        svc = self.app.cfg.get("cloud_provider", "openrouter")
        self.key_edit.setText(self.key_edit.text().strip())   # спершу зберігаємо ключ, що ввірхений руками
        self.commit_key()
        self.model_hint.setText(T("Завантажую список моделей…")); self.model_btn.setEnabled(False)
        self._auto_at = time.time()
        self._fetcher = ModelFetcher(self.app.cfg, svc)
        self._fetcher.done.connect(self.on_models_fetched); self._fetcher.start()
    def on_models_fetched(self, svc, ids, err):
        self.model_btn.setEnabled(True)
        if err:
            self.model_hint.setText(T("Не вдалося отримати список") + ": " + err[:160]); return
        cur = svc_model(self.app.cfg, svc)
        self.model_combo.blockSignals(True); self.model_combo.clear()
        for m in ids: self.model_combo.addItem(vision_mark(m, svc), m)      # 👁 біля моделей, що бачать
        if cur: self.model_combo.setCurrentText(cur)
        self.model_combo.blockSignals(False)
        self.app.cfg.setdefault("api_models_cache", {})[svc] = ids[:400]; jsave(CFG_P, self.app.cfg)
        self.model_hint.setText(T("моделей у списку: {n}").replace("{n}", str(len(ids))))
        self.fill_vision_models(svc, ids)      # список моделей зору — із тими самими позначками 👁
    def fill_templates(self):
        """Список шаблонів у налаштуваннях: увімкнути / редагувати / видалити."""
        from PyQt6.QtWidgets import QCheckBox
        while self.tpl_lay.count():
            w = self.tpl_lay.takeAt(0).widget()
            if w is not None: w.deleteLater()
        runner = getattr(self.app, "templates", None)
        if runner is None: return
        for tpl in runner.templates:
            row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            cb = QCheckBox(str(tpl.get("name") or "—")); cb.setChecked(bool(tpl.get("enabled", True)))
            cb.toggled.connect(lambda v, tp=tpl: (tp.__setitem__("enabled", bool(v)), runner.save()))
            ed = QPushButton(T("Редагувати")); ed.setCursor(Qt.CursorShape.PointingHandCursor); ed.clicked.connect(lambda _=False, tid=tpl["id"]: self.app.open_nodes(tid))
            de = QPushButton("✕"); de.setFixedWidth(34); de.setCursor(Qt.CursorShape.PointingHandCursor); de.clicked.connect(lambda _=False, tid=tpl["id"]: self.app.delete_template(tid))
            h.addWidget(cb, 1); h.addWidget(ed); h.addWidget(de); self.tpl_lay.addWidget(row)
    def update_groups(self):
        c = self.app.cfg; provider = c.get("provider", "cloud"); cloud = provider == "cloud"; loc = provider == "local"
        self.g_cloud.setVisible(cloud)
        self.g_loc.setVisible(loc); be = c["local_backend"]
        self.g_llama.setVisible(be == "llamacpp"); self.g_lms.setVisible(be == "lmstudio"); self.g_tpl.setVisible(be == "templates"); self.ctx_box.setVisible(be != "templates")
        if be == "templates": self.fill_templates()
    def sync(self):
        c = self.app.cfg
        self.prov.set_index(0 if c.get("provider", "cloud") == "cloud" else 1)
        self.backend.set_index({"llamacpp": 0, "lmstudio": 1, "templates": 2}.get(c["local_backend"], 0))
        if hasattr(self, "q_kind"): self.q_kind.set_index(int(clamp(c.get("refine_passes", 1), 1, 3)) - 1)
        self.fill_service_ui()
        self.wmode.set_index(1 if c.get("window_mode") == "window" else 0); self.theme.set_index(0 if c["theme"] == "dark" else 1); self.lang.setCurrentIndex(max(0, self.lang.findData(c.get("language", "en")))); self.update_groups()
        if hasattr(self, "update_voice_ui"): self.update_voice_ui()
        if hasattr(self, "emo_kind"): self.emo_kind.set_index({"restrained": 0, "lively": 1, "bright": 2}.get(c.get("emotionality", "lively"), 1))
        if hasattr(self, "retranslate_tabs"): self.retranslate_tabs()   # назви вкладок — за новою мовою
        if hasattr(self, "orb_slider"): self.orb_slider.setValue(int(clamp(c.get("orb_size", 84), 60, 160)))
    # ── голос: розпізнавання мовлення
    def commit_whisper_model(self, *a):
        name = self.whisper_combo.currentValue().strip()
        if not name: return
        self.app.cfg["voice_whisper_model"] = name; jsave(CFG_P, self.app.cfg)
        self.update_voice_ui()
    def commit_whisper_device(self, *a):
        self.app.cfg["voice_whisper_device"] = self.whisper_dev.currentData() or "auto"; jsave(CFG_P, self.app.cfg)
        self.update_voice_ui()
    def commit_whisper_compute(self, *a):
        self.app.cfg["voice_whisper_compute"] = self.whisper_ct.currentData() or "auto"; jsave(CFG_P, self.app.cfg)
        self.update_voice_ui()
    def commit_voice_threshold(self):
        self.app.cfg["voice_threshold"] = float(self.thr_slider.value()); jsave(CFG_P, self.app.cfg)
    def commit_tts_format(self, *a):
        d = self.tts_fmt.currentData()
        if d: self.app.cfg["tts_format"] = str(d); jsave(CFG_P, self.app.cfg)
    def commit_voice_api(self, *a):
        self.app.cfg["voice_api_service"] = self.voice_svc.currentData() or "openai"; jsave(CFG_P, self.app.cfg)
        self.update_voice_ui()
    def update_voice_ui(self):
        """Стан картки голосу: що зараз увімкнено, сервіс API, ключ і мова."""
        c = self.app.cfg
        eng = str(c.get("voice_engine") or "local")
        if hasattr(self, "voice_local"): self.voice_local.setVisible(eng == "local")
        if hasattr(self, "voice_api"): self.voice_api.setVisible(eng == "api")
        lang = str(c.get("language") or "en")
        if lang not in ("uk", "ru", "en"): lang = "en"
        if hasattr(self, "voice_lang_hint"):
            self.voice_lang_hint.setText(T("Мова розпізнавання — з налаштувань програми") + ": " + LANG_LABELS.get(lang, "English"))
        try:
            svc = str(c.get("voice_api_service") or "openai")
            key = str(c.get("voice_api_key") or "").strip() or (svc_key(c, svc) if svc in CLOUD_SERVICES else "")
            if hasattr(self, "voice_api_hint"):
                self.voice_api_hint.setText(("API: " + svc + (" · ключ є" if key else " · без ключа")
                                             + (" · " + str(c.get("voice_api_model") or ""))))
        except Exception:
            pass
        if hasattr(self, "voice_now"):
            try: self.voice_now.setText(T("Зараз використовується") + ": " + self.app.voice_engine_name())
            except Exception:
                pass
            try:                                    # одразу видно, чому рушій не працює
                prob = self.app.voice_engine_ready()
                if prob: self.voice_now.setText(self.voice_now.text() + " · " + prob)
            except Exception:
                pass
        if hasattr(self, "tts_on"):
            try: self.tts_on.set_on(bool(c.get("tts_enabled")))
            except Exception: pass
        if hasattr(self, "tts_box"):
            self.tts_box.setVisible(True)      # ключ має бути видно завжди — інакше його ніде не ввести
            try:
                key = str(c.get("tts_key") or "").strip()
                on = bool(c.get("tts_enabled"))
                st = T("Озвучення увімкнено") if on else T("Озвучення вимкнено")
                self.tts_hint.setText(st + " · " + (T("ключ є") if key else T("введи ключ Fish Audio"))
                                      + " · " + str(c.get("tts_model") or "")
                                      + " · " + str(c.get("tts_format") or "mp3"))
            except Exception:
                pass
        if hasattr(self, "whisper_hint"):
            try:
                import faster_whisper  # noqa: F401
                self.whisper_hint.setText(T("Модель завантажиться сама під час першого розпізнавання"))
            except Exception:
                self.whisper_hint.setText("faster-whisper не встановлено — pip install faster-whisper")
    def check_chrome(self):
        """Перевіряє, чи Chrome доступний для керування."""
        try:
            from lura_v3.browser_control import BrowserController
            ctl = BrowserController(port=int(self.app.cfg.get("browser_port") or 9222),
                                    chrome_path=str(self.app.cfg.get("browser_chrome_path") or ""),
                                    profile_dir=str(self.app.cfg.get("browser_profile_dir") or ""),
                                    attach_only=bool(self.app.cfg.get("browser_attach")))
            if ctl.is_running():
                self.chrome_hint.setText(T("Chrome запущено") + f" (порт {ctl.port})"); return
            ok, msg = ctl.ensure()
            self.chrome_hint.setText(msg)
        except Exception as ex:
            self.chrome_hint.setText(T("Chrome не відповідає") + f": {ex}")
    def _orb_changed(self, v):
        self.orb_val.setText(f"{v} px"); self.app.set_orb_size(v); self.orb_preview.update()
    def retranslate(self):
        for w in self.findChildren(QLabel):
            if hasattr(w, "raw_text"): w.setText(T(w.raw_text))
        for w in self.findChildren(QLineEdit):
            if hasattr(w, "raw_placeholder"): w.setPlaceholderText(T(w.raw_placeholder))
        self.prov.items = [T("API-хмара"), T("Локальна")]; self.theme.items = [T("Темна"), T("Світла")]
        self.prov.update(); self.theme.update(); self.fill_service_ui(); self.update()
        # елементи, додані пізніше: перемикач локального сервера, якість файлів, емоційність, «Шаблони», редактор нодів
        self.backend.items = ["llama.cpp", "LM Studio", T("Шаблони")]; self.backend.update()
        self.q_kind.items = [T("Швидко"), T("Якісно"), T("Максимум")]; self.q_kind.update()
        self.emo_kind.items = [T("Стримана"), T("Жива"), T("Ярка")]; self.emo_kind.update()
        self.tpl_add.setText(T("Додати шаблон")); self.fill_templates()
        self.open_home_btn.setText(T("Відкрити папку Лури"))
        self.model_btn.setToolTip(T("Оновити список моделей"))
        if hasattr(self, "chrome_btn"): self.chrome_btn.setText(T("Перевірити Chrome"))
        npg = getattr(self.app, "nodes_page", None)
        if npg is not None and LN is not None: LN.set_lang(LANG); npg.retranslate()
        self.done.setText(T("Готово"))
    def commit(self):
        for key, le, num in self.edits: self.commit_one(key, le, num)
        self.app.cfg["allowed_cmds"] = [x.strip() for x in self.cmds.toPlainText().splitlines() if x.strip()]; jsave(CFG_P, self.app.cfg)

    def restyle(self):
        acc, inpb = TH["acc"], rgba(TH["inpb"])
        self.setStyleSheet(f"""QScrollArea{{background:transparent;border:none}}#inner{{background:transparent}}
        #card{{background:{rgba(TH['bub'])};border:1px solid {inpb};border-radius:16px}}
        #ctitle{{color:{acc}}}#clab{{color:{TH['fg2']}}}QLabel{{background:transparent;color:{TH['fg']}}}
        QLineEdit,QPlainTextEdit,QComboBox,QSpinBox{{background:{rgba(TH['inp'])};color:{TH['fg']};border:1px solid {inpb};border-radius:11px;padding:6px 10px;selection-background-color:{acc}}}
        QComboBox QAbstractItemView{{background:{TH['dlg']};color:{TH['fg']};selection-background-color:{acc};border:1px solid {acc}}}
        QComboBox::drop-down{{border:none;width:24px;background:transparent}}
        QComboBox::down-arrow{{width:0px;height:0px;border:none}}
        QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus,QSpinBox:focus{{border:1px solid {acc};outline:none}}
        QSlider::groove:horizontal{{height:5px;background:{inpb};border-radius:2px}}QSlider::handle:horizontal{{width:14px;margin:-5px 0;border-radius:7px;background:{acc}}}
        QPushButton#chip{{background:{rgba(TH['btn'])};color:{TH['fg']};border:1px solid {acc};border-radius:13px;padding:5px 8px;font-weight:600}}
        QPushButton#chip:hover{{background:{rgba(TH['btnh'])}}}
        QPushButton#chip:checked{{background:{acc};color:#fff;border-color:{acc}}}
        QPushButton#browse{{background:{rgba(TH['btn'])};color:{TH['fg']};border:1px solid {inpb};border-radius:11px}}QPushButton#browse:hover{{background:{rgba(TH['btnh'])}}}
        QPushButton#done{{background:{acc};color:#fff;border:none;border-radius:17px;padding:10px}}""")
        for w in self.findChildren(QLabel):
            w.setFont(ufont(15, 700) if w.objectName() == "ctitle" else ufont(13, 500))
            if w.objectName() == "ctitle": w.setStyleSheet(f"color:{acc};background:transparent")
            elif w.objectName() == "clab": w.setStyleSheet(f"color:{TH['fg2']};background:transparent")
        for w in self.findChildren((QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QPushButton)): w.setFont(
            ufont(13, 500))
        for w in self.findChildren((Segmented, Switch, IconButton, OrbPreview)): w.update()
        for w in self.findChildren(ComboBox): w._place_chevron(); w.update()
        self.update()

FONT_EXT = (".ttf", ".otf")
def font_files(mime):
    """Локальні файли шрифтів із перетягування."""
    if not mime.hasUrls(): return []
    return [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in FONT_EXT]

class DropHint(QWidget):
    """Підказка поверх усього вікна, поки над ним тримають файл шрифту."""
    def __init__(self, parent):
        super().__init__(parent); self.text = "Відпусти файл шрифту тут"; self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents); self.hide()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        p.setPen(QPen(QColor(TH["acc"]), 2.2, Qt.PenStyle.DashLine)); p.setBrush(QColor(0, 0, 0, 120)); p.drawRoundedRect(r, 22, 22)
        p.setPen(QColor("#ffffff")); p.setFont(ufont(15, 700)); p.drawText(r.adjusted(14, 0, -14, 0), int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), T(self.text))

class ThemeSnapshot(QWidget):
    """Короткий кроссфейд старого вигляду поверх уже застосованої теми."""
    def __init__(self, parent):
        super().__init__(parent); self.pixmap = QPixmap()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.effect = QGraphicsOpacityEffect(self); self.setGraphicsEffect(self.effect)
        self.animation = QPropertyAnimation(self.effect, b"opacity", self); self.animation.setDuration(260)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic); self.animation.finished.connect(self.hide)
    def fade_from(self, pixmap):
        self.animation.stop(); self.pixmap = pixmap; self.setGeometry(self.parentWidget().rect())
        self.effect.setOpacity(1.0); self.show(); self.raise_(); self.update()
        self.animation.setStartValue(1.0); self.animation.setEndValue(0.0); self.animation.start()
    def paintEvent(self, _):
        if not self.pixmap.isNull(): QPainter(self).drawPixmap(self.rect(), self.pixmap)

class OrbPreview(QWidget):
    """Живий перегляд кружечка: тягнеш слайдер — бачиш, яким він буде."""
    def __init__(self, app):
        super().__init__(app); self.app = app; self.face = Face(); self.setMinimumHeight(150)
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = clamp(self.app.ow, 60, 160) * (self.height() - 14) / 160
        c = QPointF(self.width() / 2, self.height() / 2)
        path = QPainterPath(); path.addEllipse(c, d / 2, d / 2)
        lg = QLinearGradient(0, c.y() - d / 2, 0, c.y() + d / 2)
        lg.setColorAt(0, QColor(*TH["bg0"])); lg.setColorAt(1, QColor(*TH["bg1"]))
        p.save(); p.setClipPath(path); p.fillPath(path, QBrush(lg))
        gc = self.app.glow_color(); g = QRadialGradient(c, d / 2); c1 = QColor(gc); c1.setAlpha(int(TH["glow"])); c0 = QColor(gc); c0.setAlpha(0)
        g.setColorAt(0, c1); g.setColorAt(1, c0); p.fillRect(self.rect(), QBrush(g)); p.restore()
        bc = QColor(*TH["border"]); bc.setAlpha(140); p.setPen(QPen(bc, 1.4)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(c, d / 2, d / 2)
        draw_face(p, c, d / 195, self.face, time.time())
        p.end()

class MemoryWeb(QDialog):
    """Павутина пам'яті (як у мобільній Лурі): Лура в центрі, факти й побажання — вузли навколо.
    Клік по вузлу показує повний текст; клік по хрестику закриває."""
    def __init__(self, app):
        super().__init__(app, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.app = app; self.setModal(False); self.setFixedSize(380, 330)
        self.sel_text = ""; self.nodes = []; self.close_r = QRectF(self.width() - 34, 8, 26, 26)
        self.setWindowFlag(Qt.WindowType.Tool)
    def mousePressEvent(self, e):
        pos = QPointF(e.position())
        if self.close_r.contains(pos): self.close(); return
        for r, txt in self.nodes:
            if r.contains(pos): self.sel_text = txt; self.update(); return
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(TH["dlgb"]), 1.4)); p.setBrush(QColor(TH["dlg"])); p.drawRoundedRect(r, 18, 18)
        p.setFont(ufont(14, 700)); p.setPen(QColor(TH["fg"]))
        facts = self.app.mem.get("facts", {}); prefs = self.app.mem.get("prefs", [])
        title = T("Пам'ять — павутина")
        p.drawText(QPointF(18, 28), title + " · " + str(len(facts) + len(prefs)))
        draw_icon(p, "close", QRectF(self.close_r).adjusted(6, 6, -6, -6), QColor(*TH["icon"]))
        cx, cy, R1, R2 = self.width() / 2, 158, 74, 116
        cats = []
        if facts: cats.append((T("Факти"), [f"{k}: {v}" for k, v in list(facts.items())[:14]]))
        if prefs: cats.append((T("Побажання"), [x.get("text", "") for x in prefs[:14]]))
        self.nodes = []; line_c = QColor(*TH["border"]); line_c.setAlpha(70)
        node_c = QColor(TH["acc"])
        for i, (label, items) in enumerate(cats):
            a = math.pi * 2 / max(1, len(cats)) * i - math.pi / 2
            x1, y1 = cx + math.cos(a) * R1, cy + math.sin(a) * R1
            p.setPen(QPen(line_c, 1.2)); p.drawLine(QPointF(cx, cy), QPointF(x1, y1))
            p.setBrush(node_c); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(QPointF(x1, y1), 4.6, 4.6)
            p.setPen(QColor(TH["fg2"])); p.setFont(ufont(10, 600))
            p.drawText(QPointF(x1 - 34, y1 - 9), QFontMetrics(ufont(10, 600)).elidedText(label, Qt.TextElideMode.ElideRight, 68))
            for j, txt in enumerate(items):
                aa = a + (j - (len(items) - 1) / 2) * .30
                x2, y2 = cx + math.cos(aa) * R2, cy + math.sin(aa) * R2
                p.setPen(QPen(line_c, 1)); p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
                p.setBrush(node_c); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(QPointF(x2, y2), 3.6, 3.6)
                self.nodes.append((QRectF(x2 - 9, y2 - 9, 18, 18), txt))
        p.setBrush(node_c); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(QPointF(cx, cy), 8, 8)
        p.setPen(QColor(TH["fg"])); p.setFont(ufont(10, 700)); p.drawText(QPointF(cx - 14, cy + 22), T("Лура"))
        p.setPen(QColor(TH["fg2"])); p.setFont(ufont(11))
        info = self.sel_text or T("клікни по вузлику, щоб прочитати спогад")
        p.drawText(QRectF(18, self.height() - 58, self.width() - 36, 48), int(Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap),
                   QFontMetrics(ufont(11)).elidedText(info, Qt.TextElideMode.ElideRight, 2600))
        p.end()


WEB_CATS = [("likes", "Що я люблю"), ("favs", "Що мені подобається"), ("dislikes", "Що не люблю"), ("interests", "Інтереси та хобі"),
            ("people", "Люди навколо мене"), ("work", "Робота та навчання"), ("goals", "Цілі та мрії"), ("habits", "Звички та розпорядок"), ("other", "Інше")]
WEB_CAT_NAME = dict(WEB_CATS)

def web_entries(mem):
    """Усе, що Лура знає про користувача, одним списком: [{src, ref, cat, text}]. facts/prefs — старі сховища, notes — з категоріями."""
    out = []
    for n in mem.get("notes", []) or []:
        if isinstance(n, dict): out.append({"src": "note", "ref": n.get("id"), "cat": T(WEB_CAT_NAME.get(n.get("cat"), "Інше")), "text": str(n.get("text", ""))})
    for k, v in (mem.get("facts", {}) or {}).items(): out.append({"src": "fact", "ref": k, "cat": T("Факти"), "text": f"{k}: {v}"})
    for x in mem.get("prefs", []) or []:
        if isinstance(x, dict): out.append({"src": "pref", "ref": x.get("id"), "cat": T("Побажання"), "text": str(x.get("text", ""))})
    return out

def web_delete(mem, e):
    if e["src"] == "note": mem["notes"] = [n for n in mem.get("notes", []) if n.get("id") != e["ref"]]
    elif e["src"] == "fact": mem.get("facts", {}).pop(e["ref"], None)
    elif e["src"] == "pref": mem["prefs"] = [x for x in mem.get("prefs", []) if x.get("id") != e["ref"]]

def web_add_note(mem, cat, text):
    notes = mem.setdefault("notes", []); text = str(text).strip()
    if not text or any(n.get("text", "").lower() == text.lower() and n.get("cat") == cat for n in notes): return False
    notes.append({"id": max([int(n.get("id", 0) or 0) for n in notes] + [0]) + 1, "cat": cat if cat in WEB_CAT_NAME else "other", "text": text, "ts": int(time.time())}); return True

def web_markdown(mem):
    groups = {}
    for e in web_entries(mem): groups.setdefault(e["cat"], []).append(e["text"])
    lines = ["# " + T("Що Лура знає про мене"), ""]
    for cat, items in groups.items(): lines += ["## " + cat, ""] + [f"- {t}" for t in items] + [""]
    return "\n".join(lines).rstrip() + "\n"

WEB_COLORS = {"likes": "#ff7aa8", "favs": "#ffb35c", "dislikes": "#7f8cff", "interests": "#4fd6c2", "people": "#c68cff", "work": "#6db3ff", "goals": "#ffd75e", "habits": "#8ee38f", "other": "#b4b4c8", "fact": "#ff93bb", "pref": "#8fd0ff"}

def web_entry_color(e):
    """Колір вузла залежить від розділу, а всередині розділу трохи «гуляє» за текстом факту — кожен факт має свій відтінок."""
    key = e.get("ckey") or {"fact": "fact", "pref": "pref"}.get(e.get("src"), "other"); c = QColor(WEB_COLORS.get(key, "#b4b4c8"))
    h = int(hashlib.md5(str(e.get("text", "")).encode("utf-8")).hexdigest()[:4], 16); sh = (h % 41) - 20
    hh, ss, vv, _ = c.getHsv(); c.setHsv((hh + sh) % 360, ss, vv); return c

class WebBoard(QWidget):
    """Павутина як у редакторі нод, лише мала: Лура — один кружечок у центрі, від нього звисають нитки з фактами.
    Перетягування порожнього місця — рух поля, колесо — наближення, перетягування вузла — переставити, клік — вибрати."""
    picked = pyqtSignal(int)
    def __init__(self, owner):
        super().__init__(); self.o = owner; self.setMinimumHeight(220); self.setMouseTracking(True); self.zoom = 1.0; self.pan = QPointF(0, 8); self.sel = -1
        self.pos = {}; self.hits = []; self._drag = None; self._moved = 0; self.t0 = time.monotonic(); self.hover = -1
        self.clock = QTimer(self); self.clock.setInterval(33); self.clock.timeout.connect(self.update)
    def showEvent(self, e): self.clock.start(); super().showEvent(e)
    def hideEvent(self, e): self.clock.stop(); super().hideEvent(e)
    def key(self, i): e = self.o.entries[i]; return f"{e['src']}:{e['ref']}"
    def layout_nodes(self):
        ents = self.o.entries; groups = {}
        for i, e in enumerate(ents): groups.setdefault(e["cat"], []).append(i)
        n = max(1, len(groups)); ci = 0
        for cat, idxs in groups.items():
            base = -90 + 360 * ci / n; sector = 360 / n; sp = min(30, sector / (len(idxs) + 1)); ci += 1
            for j, i in enumerate(idxs):
                k = self.key(i)
                if k in self.pos: continue
                ang = math.radians(base + (j - (len(idxs) - 1) / 2) * sp); r = 118 + 38 * (j % 3) + (14 * (len(idxs) // 6))
                self.pos[k] = QPointF(math.cos(ang) * r, math.sin(ang) * r * .9 + 18)
        live = {self.key(i) for i in range(len(ents))}
        for k in list(self.pos):
            if k not in live: del self.pos[k]
    def to_screen(self, p): return QPointF(self.width() / 2 + self.pan.x() + p.x() * self.zoom, self.height() / 2 + self.pan.y() + p.y() * self.zoom)
    def to_world(self, p): return QPointF((p.x() - self.width() / 2 - self.pan.x()) / self.zoom, (p.y() - self.height() / 2 - self.pan.y()) / self.zoom)
    def node_at(self, pt):
        for r, i in reversed(self.hits):
            if r.contains(pt): return i
        return -1
    def wheelEvent(self, e):
        f = 1.0015 ** e.angleDelta().y(); nz = max(.4, min(2.6, self.zoom * f)); c = QPointF(e.position()); w = self.to_world(c)
        self.zoom = nz; s2 = self.to_screen(w); self.pan += c - s2; e.accept(); self.update()
    def mousePressEvent(self, e):
        if e.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton): return
        pt = QPointF(e.position()); i = self.node_at(pt); self._moved = 0
        self._drag = ("node", i, pt, QPointF(self.pos.get(self.key(i), QPointF()))) if i >= 0 else ("pan", -1, pt, QPointF(self.pan))
        if i >= 0: self.sel = i; self.picked.emit(i); self.update()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
    def mouseMoveEvent(self, e):
        pt = QPointF(e.position())
        if self._drag is None:
            h = self.node_at(pt)
            if h != self.hover: self.hover = h; self.setCursor(Qt.CursorShape.PointingHandCursor if h >= 0 else Qt.CursorShape.OpenHandCursor); self.update()
            return
        kind, i, p0, orig = self._drag; d = pt - p0; self._moved = max(self._moved, abs(d.x()) + abs(d.y()))
        if kind == "pan": self.pan = orig + d
        else: self.pos[self.key(i)] = orig + d / self.zoom
        self.update()
    def mouseReleaseEvent(self, e):
        if self._drag is not None and self._drag[0] == "pan" and self._moved < 4 and self.sel != -1: self.sel = -1; self.picked.emit(-1)
        self._drag = None; self.setCursor(Qt.CursorShape.OpenHandCursor)
    def mouseDoubleClickEvent(self, e): self.zoom = 1.0; self.pan = QPointF(0, 8); self.update()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.layout_nodes(); ents = self.o.entries; tt = time.monotonic() - self.t0
        # м'яка «сітка» як у нодах
        step = 26 * self.zoom; ox, oy = (self.width() / 2 + self.pan.x()) % step, (self.height() / 2 + self.pan.y()) % step; dot = qcol(TH["fg2"], 34); p.setPen(Qt.PenStyle.NoPen); p.setBrush(dot)
        x = ox
        while x < self.width():
            y = oy
            while y < self.height(): p.drawEllipse(QPointF(x, y), 1.0, 1.0); y += step
            x += step
        c0 = self.to_screen(QPointF(0, 0)); self.hits = []; acc = qcol(TH["acc"])
        for i, e in enumerate(ents):
            w = self.pos.get(self.key(i));
            if w is None: continue
            sway = math.sin(tt * .9 + i * 1.7) * 2.2; pn = self.to_screen(QPointF(w.x() + sway, w.y() + abs(sway) * .4)); col = web_entry_color(e); on = i == self.sel; hv = i == self.hover
            dist = math.hypot(pn.x() - c0.x(), pn.y() - c0.y()); sag = (.2 + .03 * math.sin(tt * .8 + i)) * dist
            path = QPainterPath(c0); path.cubicTo(QPointF(c0.x() + (pn.x() - c0.x()) * .33, c0.y() + (pn.y() - c0.y()) * .33 + sag * .75), QPointF(c0.x() + (pn.x() - c0.x()) * .7, c0.y() + (pn.y() - c0.y()) * .7 + sag), pn)
            th = QColor(col); th.setAlpha(230 if (on or hv) else 150); p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(th, (2.0 if on else 1.3) * max(.7, self.zoom)))
            p.drawPath(path)
            r = (6.5 if on else 5.2) * max(.75, self.zoom)
            if on or hv:
                gl = QRadialGradient(pn, r * 3); g1 = QColor(col); g1.setAlpha(110); g2 = QColor(col); g2.setAlpha(0); gl.setColorAt(0, g1); gl.setColorAt(1, g2); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(gl)); p.drawEllipse(pn, r * 3, r * 3)
            p.setPen(QPen(QColor(255, 255, 255, 230), 1.6) if on else Qt.PenStyle.NoPen); p.setBrush(col); p.drawEllipse(pn, r, r)
            self.hits.append((QRectF(pn.x() - r - 6, pn.y() - r - 6, 2 * r + 12, 2 * r + 12), i))
            if self.zoom >= .8 or on or hv:
                f = ufont(9, 600); p.setFont(f); fm = QFontMetrics(f); t = e["text"].split(": ", 1)[-1] if e["src"] == "fact" else e["text"]
                t = fm.elidedText(t, Qt.TextElideMode.ElideRight, int(96 * max(.9, self.zoom))); p.setPen(qcol(TH["fg"], 235 if (on or hv) else 170))
                p.drawText(QPointF(pn.x() - fm.horizontalAdvance(t) / 2, pn.y() + r + 13), t)
        # Лура — єдиний великий кружечок у центрі
        R = 15 * max(.8, self.zoom); gl = QRadialGradient(c0, R * 2.6); g1 = QColor(acc); g1.setAlpha(120); g2 = QColor(acc); g2.setAlpha(0); gl.setColorAt(0, g1); gl.setColorAt(1, g2)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(gl)); p.drawEllipse(c0, R * 2.6, R * 2.6); p.setBrush(acc); p.drawEllipse(c0, R, R)
        p.setBrush(QColor(255, 255, 255, 240)); ex = R * .32; p.drawEllipse(QPointF(c0.x() - ex, c0.y() - R * .12), R * .13, R * .13); p.drawEllipse(QPointF(c0.x() + ex, c0.y() - R * .12), R * .13, R * .13)
        p.setPen(QPen(QColor(255, 255, 255, 230), max(1.1, R * .09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)); sm = QPainterPath(QPointF(c0.x() - R * .26, c0.y() + R * .28)); sm.quadTo(QPointF(c0.x(), c0.y() + R * .5), QPointF(c0.x() + R * .26, c0.y() + R * .28)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(sm)
        if not ents:
            p.setPen(qcol(TH["fg2"])); p.setFont(ufont(10, 600)); p.drawText(QRectF(10, c0.y() + R + 12, self.width() - 20, 40), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, T("Павутина порожня — додай перший факт про себе"))
        p.end()

class WebPanel(QWidget):
    """Павутина пам'яті всередині панелі «Меню» (замість календаря й чатів): поле з нитками, додати факт за категорією,
    видалити один запис чи все, вивантажити в JSON / Markdown."""
    def __init__(self, app):
        super().__init__(app.menu_panel); self.app = app; self.entries = []; self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        v = QVBoxLayout(self); v.setContentsMargins(12, 2, 12, 12); v.setSpacing(7)
        acts = QHBoxLayout(); acts.setSpacing(5)
        self.b_json = QPushButton("⭳ JSON"); self.b_md = QPushButton("⭳ Markdown"); self.b_all = QPushButton(T("Видалити все"))
        self.b_json.setToolTip(T("Вивантажити") + " JSON"); self.b_md.setToolTip(T("Вивантажити") + " Markdown")
        for b in (self.b_json, self.b_md, self.b_all): b.setObjectName("browse"); b.setCursor(Qt.CursorShape.PointingHandCursor); b.setMinimumHeight(28); b.setFont(ufont(10, 700)); acts.addWidget(b, 1)
        v.addLayout(acts)
        self.board = WebBoard(self); v.addWidget(self.board, 1)
        self.info = QLabel(); self.info.setWordWrap(True); self.info.setFont(ufont(11, 600)); self.info.setMinimumHeight(34); self.info.setStyleSheet(f"color:{TH['fg']};background:transparent"); v.addWidget(self.info)
        self.b_del = QPushButton(T("Видалити вибране")); self.b_del.setObjectName("browse"); self.b_del.setMinimumHeight(30); self.b_del.setCursor(Qt.CursorShape.PointingHandCursor); v.addWidget(self.b_del)
        addr = QHBoxLayout(); addr.setSpacing(5); self.cat = Dropdown()
        for k, name in WEB_CATS: self.cat.addItem(T(name), k)
        self.cat.setFixedWidth(128); addr.addWidget(self.cat)
        self.edit = QLineEdit(); self.edit.setPlaceholderText(T("Додати факт про мене…")); self.edit.setMinimumHeight(30); addr.addWidget(self.edit, 1)
        self.b_add = QPushButton("+"); self.b_add.setObjectName("browse"); self.b_add.setFixedSize(32, 30); self.b_add.setCursor(Qt.CursorShape.PointingHandCursor); addr.addWidget(self.b_add); v.addLayout(addr)
        self.b_json.clicked.connect(lambda: self.export("json")); self.b_md.clicked.connect(lambda: self.export("md")); self.b_all.clicked.connect(self.delete_all)
        self.b_del.clicked.connect(self.delete_sel); self.b_add.clicked.connect(self.add_fact); self.edit.returnPressed.connect(self.add_fact)
        self.board.picked.connect(self._picked); self.refresh()
    def save(self): jsave(MEM_P, self.app.mem, backup=True)
    def _picked(self, i):
        e = self.entries[i] if 0 <= i < len(self.entries) else None
        self.info.setText(f"<b>{e['cat']}</b> · {htmlmod.escape(e['text'])}" if e else T("Тягни поле, коліщатко — наближення, клік по кружечку — вибрати")); self.b_del.setEnabled(e is not None)
    def refresh(self):
        self.entries = web_entries(self.app.mem)
        for e in self.entries: e["ckey"] = next((k for k, n in WEB_CATS if T(n) == e["cat"]), None)
        self.board.sel = -1; self.board.update(); self._picked(-1); self.b_all.setEnabled(bool(self.entries))
    def add_fact(self):
        t = self.edit.text().strip()
        if t and web_add_note(self.app.mem, self.cat.currentData(), t): self.save(); self.edit.clear(); self.refresh()
    def delete_sel(self):
        r = self.board.sel
        if 0 <= r < len(self.entries): web_delete(self.app.mem, self.entries[r]); self.save(); self.refresh()
    def delete_all(self):
        if not self.entries or ask_dialog(T("Видалити всі знання про мене?")) not in ("yes", "always"): return
        self.app.mem["facts"] = {}; self.app.mem["prefs"] = []; self.app.mem["notes"] = []; self.save(); self.refresh(); self.app.flash_status(T("Усі знання видалено"), 2500)
    def export(self, kind):
        ext = "json" if kind == "json" else "md"
        fn, _ = QFileDialog.getSaveFileName(self, T("Вивантажити"), str(HOME / f"lura_memory.{ext}"), "JSON (*.json)" if kind == "json" else "Markdown (*.md)")
        if not fn: return
        try:
            if kind == "json":
                data = {"exported": dt.datetime.now().isoformat(timespec="seconds"), "facts": self.app.mem.get("facts", {}), "prefs": self.app.mem.get("prefs", []), "notes": self.app.mem.get("notes", [])}
                Path(fn).write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
            else: Path(fn).write_text(web_markdown(self.app.mem), "utf-8")
            self.app.flash_status(T("Збережено") + ": " + Path(fn).name, 3000)
        except Exception as ex: QMessageBox.warning(self, "Lura", str(ex))

MONTHS = {"uk": ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"],
          "ru": ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]}
WEEKDAYS = {"uk": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"],
            "ru": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
            "en": ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]}

class MenuPanel(QWidget):
    """Колонка меню всередині вікна Лури: календар із нагадуваннями (клік по дню — список, × — прибрати)
    і керування чатами (новий / відкрити / видалити). Вікно розширюється — панель «виповзає» зліва."""
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        today = dt.date.today()
        self.year, self.month, self.sel = today.year, today.month, today
        self.hits = []      # [(QRectF, kind, val)]
        self.page = "main"; self.web = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAutoFillBackground(False)
    def set_page(self, page):
        """Той самий висувний блок: календар і чати ↔ павутина пам'яті (міняється вміст, а не відкривається нове вікно)."""
        self.page = page
        if page == "web":
            if self.web is None: self.web = WebPanel(self.app)
            self.web.refresh(); self.web.setGeometry(0, 44, self.width(), max(60, self.height() - 44)); self.web.show(); self.web.raise_()
        elif self.web is not None: self.web.hide()
        self.update()
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.web is not None and self.page == "web": self.web.setGeometry(0, 44, self.width(), max(60, self.height() - 44))

    def day_rems(self, d):
        with self.app.lock:
            return sorted([r for r in self.app.rem if dt.datetime.fromtimestamp(r["due"]).date() == d], key=lambda r: r["due"])
    def month_marked(self):
        days = set()
        with self.app.lock:
            for r in self.app.rem:
                dd = dt.datetime.fromtimestamp(r["due"]).date()
                if dd.year == self.year and dd.month == self.month: days.add(dd.day)
        return days
    def shift_month(self, k):
        m, y = self.month + k, self.year
        if m < 1: m, y = 12, y - 1
        if m > 12: m, y = 1, y + 1
        self.year, self.month = y, m; self.update()

    def mousePressEvent(self, e):
        p = QPointF(e.position())
        for rect, kind, val in self.hits:
            if not rect.contains(p): continue
            if kind == "close": self.app.close_menu_panel(); return   # ховаємо разом із звуженням вікна, не самі
            if kind == "web": self.set_page("main" if self.page == "web" else "web"); return
            if kind == "prev": self.shift_month(-1); return
            if kind == "next": self.shift_month(1); return
            if kind == "day": self.sel = val; self.update(); return
            if kind == "delrem":
                with self.app.lock:
                    self.app.rem[:] = [r for r in self.app.rem if r["id"] != val]; jsave(REM_P, self.app.rem)
                self.update(); return
            if kind == "newchat": self.app.new_chat(); self.update(); return
            if kind == "chat": self.app.load_chat(val); self.update(); return
            if kind == "delchat": self.app.remove_chat(val); self.update(); return

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Висувна панель календаря має суцільну поверхню без рамки.
        fill = QColor(0, 0, 0) if TH["name"] == "dark" else QColor(*TH["bg0"])
        fill.setAlpha(255)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(fill)
        p.drawPath(corner_path(0, 0, self.width(), self.height(), 24, 0, 0, 24))
        self.hits = []
        # × у кружечку, хіт-бокс 30×30 — влучати легше
        close_r = QRectF(self.width() - 38, 6, 30, 30); self.hits.append((close_r, "close", None))
        web_r = QRectF(self.width() - 76, 6, 30, 30); self.hits.append((web_r, "web", None)); onweb = self.page == "web"
        p.setFont(ufont(14, 700)); p.setPen(QColor(TH["acc"])); p.drawText(QPointF(18, 28), T("Павутина") if onweb else T("Меню"))
        p.setPen(QPen(QColor(TH["acc"]), 1.2)); p.setBrush(QColor(TH["acc"]) if onweb else Qt.BrushStyle.NoBrush); p.drawEllipse(web_r)
        draw_icon(p, "web", web_r.adjusted(6, 6, -6, -6), QColor("#ffffff") if onweb else QColor(TH["acc"]))
        p.setPen(QPen(QColor(TH["acc"]), 1.2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(close_r)
        draw_icon(p, "close", close_r.adjusted(9, 9, -9, -9), QColor(TH["acc"]))
        if onweb: p.end(); return                      # на сторінці павутини далі малює WebPanel
        # ── календар
        y0 = 44
        prev_r, next_r = QRectF(14, y0, 30, 26), QRectF(self.width() - 44, y0, 30, 26)
        self.hits.append((prev_r, "prev", None)); self.hits.append((next_r, "next", None))
        p.setFont(ufont(13, 700)); p.setPen(QColor(TH["acc"]))
        p.drawText(prev_r, Qt.AlignmentFlag.AlignCenter, "‹"); p.drawText(next_r, Qt.AlignmentFlag.AlignCenter, "›")
        p.drawText(QPointF(self.width() / 2 - 56, y0 + 18), f"{MONTHS.get(LANG, MONTHS['uk'])[self.month - 1]} {self.year}")
        colw = (self.width() - 28) / 7
        p.setFont(ufont(9, 600)); p.setPen(QColor(TH["fg2"]))
        for i, wd in enumerate(WEEKDAYS.get(LANG, WEEKDAYS["uk"])): p.drawText(QPointF(14 + i * colw + colw / 2 - 9, y0 + 36), wd)
        first = dt.date(self.year, self.month, 1).weekday()
        ndays = (dt.date(self.year + (self.month == 12), self.month % 12 + 1, 1) - dt.timedelta(days=1)).day
        marked, today, gy = self.month_marked(), dt.date.today(), y0 + 44
        for i in range(42):
            day = i - first + 1
            if day < 1 or day > ndays: continue
            cell = QRectF(14 + (i % 7) * colw, gy + (i // 7) * 24, colw, 24)
            d = dt.date(self.year, self.month, day)
            sel, tod = d == self.sel, d == today
            if sel:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(TH["acc"])); p.drawRoundedRect(cell.adjusted(2, 2, -2, -2), 8, 8)
            p.setFont(ufont(11, 700 if (sel or tod) else 500))
            p.setPen(QColor("#ffffff") if sel else QColor(TH["acc"] if tod else TH["fg2"]))
            p.drawText(cell, Qt.AlignmentFlag.AlignCenter, str(day))
            if day in marked and not sel:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(TH["acc"])); p.drawEllipse(QPointF(cell.center().x(), cell.bottom() - 3), 2, 2)
            self.hits.append((cell, "day", d))
        # ── нагадування вибраного дня
        ry = gy + 6 * 24 + 12
        p.setFont(ufont(12, 700)); p.setPen(QColor(TH["acc"]))
        p.drawText(QPointF(18, ry), T("Нагадування") + " · " + self.sel.strftime("%d.%m"))
        ry += 6
        rems = self.day_rems(self.sel)
        if not rems:
            p.setFont(ufont(11, 500)); p.setPen(QColor(TH["fg2"])); p.drawText(QPointF(18, ry + 16), T("— немає —"))
        for i, rem in enumerate(rems[:5]):
            rowy = ry + i * 22
            p.setFont(ufont(11, 500)); p.setPen(QColor(TH["fg"]))
            p.drawText(QPointF(18, rowy + 16), dt.datetime.fromtimestamp(rem["due"]).strftime("%H:%M") + "  " + rem["text"][:32])
            xr = QRectF(self.width() - 38, rowy - 2, 26, 26); self.hits.append((xr, "delrem", rem["id"]))   # × 26×26 у кружечку
            p.setPen(QPen(QColor(TH["fg2"]), 1.1)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(xr.adjusted(0, 1, 0, -1))
            draw_icon(p, "close", xr.adjusted(8, 8, -8, -8), QColor(*TH["icon"]))
        # ── чати
        cy = ry + 122
        p.setFont(ufont(12, 700)); p.setPen(QColor(TH["acc"])); p.drawText(QPointF(18, cy), T("Чати"))
        newr = QRectF(self.width() - 120, cy - 16, 102, 22); self.hits.append((newr, "newchat", None))
        p.setPen(QPen(QColor(TH["acc"]), 1.2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRoundedRect(newr, 11, 11)
        p.setFont(ufont(10, 700)); p.drawText(newr, Qt.AlignmentFlag.AlignCenter, "+ " + T("Новий чат"))
        rows = max(3, int((self.height() - cy - 14) / 24))
        for i, s in enumerate(list(reversed(self.app.sessions))[:rows]):   # найновіші чати — зверху
            rowy = cy + 12 + i * 24
            active = s["id"] == self.app._chat_id()
            p.setFont(ufont(11, 700 if active else 500)); p.setPen(QColor(TH["fg"] if active else TH["fg2"]))
            p.drawText(QPointF(18, rowy + 16), ("• " if active else "") + (s.get("title") or T("Новий чат"))[:40])
            xr = QRectF(self.width() - 38, rowy - 1, 26, 26); self.hits.append((xr, "delchat", s["id"]))   # × 26×26 у кружечку
            p.setPen(QPen(QColor(TH["fg2"]), 1.1)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(xr.adjusted(0, 1, 0, -1))
            draw_icon(p, "close", xr.adjusted(8, 8, -8, -8), QColor(*TH["icon"]))
            self.hits.append((QRectF(14, rowy, self.width() - 80, 22), "chat", s["id"]))
        p.end()

def fmt_size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB": return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
def dropped_files(mime):
    if not mime.hasUrls(): return []
    out = []
    for u in mime.urls():
        if u.isLocalFile() and Path(u.toLocalFile()).is_file(): out.append(Path(u.toLocalFile()))
    return out

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
def read_file_content(p, max_chars=15000):
    """Текстовий вміст файлу майже будь-якого типу: txt/код/csv/лог — як є, PDF і DOCX — розпаковано.
    Бінарники (exe, zip, медіа) → None — їх лишаємо карткою-тегом."""
    ext = p.suffix.lower()
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)[:max_chars]
        if ext == ".docx":
            import docx
            return "\n".join(x.text for x in docx.Document(str(p)).paragraphs)[:max_chars]
        if ext == ".pptx":
            from pptx import Presentation
            prs = Presentation(str(p)); parts = []
            for i, slide in enumerate(prs.slides, 1):
                texts = [sh.text.strip() for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.text.strip()]
                parts.append(f"Slide {i}: " + " | ".join(texts))
            return "\n".join(parts)[:max_chars]
        if ext == ".xlsx":
            return read_office_text(p, max_chars) or ""
        data = p.read_bytes()
        if b"\0" in data[:4096]: return None
        return data.decode("utf-8", errors="replace")[:max_chars]
    except Exception:
        return None

def read_image_data_url(p, max_w=1600):
    """Картинку будь-якого формату → data:image/jpeg (у зір моделі)."""
    try:
        img = QImage(str(p))
        if img.isNull(): return None
        if img.width() > max_w: img = img.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); img.save(buf, "JPEG", 85)
        return "data:image/jpeg;base64," + base64.b64encode(bytes(buf.data())).decode()
    except Exception:
        return None


def qcol(v, a=None):
    """Колір із теми: рядок, кортеж RGB(A) або QColor → QColor (за потреби зі своєю прозорістю a 0..255)."""
    c = QColor(*v) if isinstance(v, (tuple, list)) else QColor(v)
    if a is not None: c.setAlpha(int(a))
    return c

class CopyBtn(QWidget):
    """Майже непомітна кнопка «копіювати» під повідомленням: лише значок — без кола й без тексту."""
    def __init__(self, getter, parent=None):
        super().__init__(parent); self.getter = getter; self.copied = False; self.setFixedSize(26, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.setToolTip(T("Копіювати")); self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
    def copy_now(self):
        try: QApplication.clipboard().setText(str(self.getter() or ""))
        except Exception: return
        self.copied = True; self.update(); QTimer.singleShot(1200, self._reset)
    def _reset(self):
        self.copied = False; self.update()
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton: self.copy_now()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.copied: col = qcol(TH["acc"], 235)
        else: col = qcol(TH["fg"], 200 if self.underMouse() else 62)
        draw_icon(p, "check" if self.copied else "copy", QRectF(5, 2, 16, 16), col); p.end()

class DownBtn(QWidget):
    """Кругла кнопка «вниз» над чатом: з'являється, коли прогорнули вгору."""
    clicked = pyqtSignal()
    def __init__(self, parent):
        super().__init__(parent); self.setFixedSize(36, 36); self.k = 0.0; self.want = False; self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True); self.setToolTip(T("Вниз")); self.hide()
        self.t = QTimer(self); self.t.setInterval(16); self.t.timeout.connect(self._step)
    def set_want(self, on):
        on = bool(on)
        if on == self.want and (self.isVisible() == on or not on): return
        self.want = on
        if on: self.show(); self.raise_()
        self.t.start()
    def _step(self):
        tgt = 1.0 if self.want else 0.0; self.k += (tgt - self.k) * .28
        if abs(tgt - self.k) < .02:
            self.k = tgt; self.t.stop()
            if not self.want: self.hide()
        self.update()
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton: self.clicked.emit()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setOpacity(self.k)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        sh = QColor(0, 0, 0, 70); p.setPen(Qt.PenStyle.NoPen); p.setBrush(sh); p.drawEllipse(r.translated(0, 1.5))
        bg = qcol(TH["acc"], 245 if self.underMouse() else 225); p.setBrush(bg); p.drawEllipse(r)
        draw_icon(p, "down", QRectF(r.center().x() - 9, r.center().y() - 9, 18, 18), QColor("#ffffff")); p.end()

class _ChatFilter(QObject):
    """Фільтр подій чату: розмір → позиція кнопки «вниз»; коліщатко вгору → більше не «липнемо» до низу;
    колесо над будь-яким віджетом у чаті (бульбашка, картка, фото) гортає чат, навіть поки Лура пише."""
    def __init__(self, owner): super().__init__(owner); self.o = owner; self._fwd = False
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.Resize and obj is self.o.scroll.viewport(): self.o._place_down_btn()
        elif t == QEvent.Type.Wheel:
            try:
                o = self.o; vp = o.scroll.viewport()
                if obj is not vp and not self._fwd and isinstance(obj, QWidget) and o.msgs.isAncestorOf(obj) and abs(ev.angleDelta().y()) >= abs(ev.angleDelta().x()):
                    self._fwd = True
                    try: QApplication.sendEvent(vp, QWheelEvent(QPointF(vp.rect().center()), QPointF(vp.mapToGlobal(vp.rect().center())), ev.pixelDelta(), ev.angleDelta(), ev.buttons(), ev.modifiers(), ev.phase(), ev.inverted()))
                    finally: self._fwd = False
                    return True
                if obj is vp and ev.angleDelta().y() > 0: o._stick = False; o._update_down_btn()
            except Exception: pass
        return False

class ChoiceCard(QFrame):
    """Питання з кнопками просто в чаті (як inline-кнопки Telegram-бота). Після вибору лишається видно, що обрано."""
    picked = pyqtSignal(int)
    def __init__(self, text, options, picked=-1, parent=None):
        super().__init__(parent); self.options = [str(o) for o in options]; self.sel = int(picked); self.btns = []
        self.setObjectName("choicecard"); lay = QVBoxLayout(self); lay.setContentsMargins(12, 10, 12, 12); lay.setSpacing(8)
        self.lab = QLabel(); self.lab.setWordWrap(True); self.lab.setTextFormat(Qt.TextFormat.RichText); self.lab.setText(to_html_cached(str(text), 20)[0]); lay.addWidget(self.lab)
        self.row = QVBoxLayout(); self.row.setSpacing(6)
        for i, o in enumerate(self.options):
            b = QPushButton(o); b.setCursor(Qt.CursorShape.PointingHandCursor); b.setMinimumHeight(34); b.clicked.connect(lambda _=False, i=i: self.choose(i)); self.row.addWidget(b); self.btns.append(b)
        lay.addLayout(self.row); sp = self.sizePolicy(); sp.setHeightForWidth(True); self.setSizePolicy(sp); self.setMaximumWidth(330); self.restyle()
    def choose(self, i):
        if self.sel >= 0: return
        self.sel = i; self.restyle(); self.picked.emit(i)
    def restyle(self):
        fg, acc = TH["fg"], TH["acc"]; done = self.sel >= 0
        bg = rgba(TH["bub"]) if isinstance(TH.get("bub"), (tuple, list)) else str(TH.get("bub"))
        bd = rgba((*TH["border"], 165)) if isinstance(TH.get("border"), (tuple, list)) else str(TH.get("border"))
        self.setStyleSheet(f"QFrame#choicecard{{background:{bg};border:1px solid {bd};border-radius:17px}}QLabel{{color:{fg};background:transparent;border:none}}")
        f = ufont(13, 700)
        for i, b in enumerate(self.btns):
            b.setFont(f); chosen = done and i == self.sel
            if chosen: css = f"QPushButton{{background:{acc};color:#ffffff;border:1px solid {acc};border-radius:12px;padding:6px 12px}}"
            elif done: css = f"QPushButton{{background:transparent;color:{fg};border:1px solid rgba(127,127,127,.25);border-radius:12px;padding:6px 12px}}"
            else: css = (f"QPushButton{{background:rgba(127,127,127,.14);color:{fg};border:1px solid {acc};border-radius:12px;padding:6px 12px}}"
                         f"QPushButton:hover{{background:{acc};color:#ffffff}}")
            b.setStyleSheet(css); b.setEnabled(not done); b.setCursor(Qt.CursorShape.ArrowCursor if done else Qt.CursorShape.PointingHandCursor)
            if done and not chosen: eff = QGraphicsOpacityEffect(b); eff.setOpacity(.45); b.setGraphicsEffect(eff)
    def heightForWidth(self, w):
        return self.layout().heightForWidth(w) if self.layout().hasHeightForWidth() else self.sizeHint().height()

GEN_PHRASES = {
    "uk": ["беру пензлик…", "змішую фарби…", "малюю контури…", "додаю світло й тіні…", "підфарбовую деталі…", "ще трошки штрихів…"],
    "ru": ["беру кисточку…", "смешиваю краски…", "рисую контуры…", "добавляю свет и тени…", "дорисовываю детали…", "ещё немного штрихов…"],
    "en": ["picking up my brush…", "mixing colours…", "sketching outlines…", "adding light and shadow…", "painting the details…", "a few more strokes…"],
}
class GenPlaceholder(QWidget):
    """Живе «полотно» на місці майбутньої картинки: переливи, пензлик-іскорка й підпис про те, що Лура робить.
    Коли картинка готова — полотно плавно міняє розмір на розмір фото і перетікає в нього (див. morph_to)."""
    done = pyqtSignal()
    def __init__(self, w=256, h=256, parent=None):
        super().__init__(parent); self.setFixedSize(int(w), int(h)); self.t0 = time.monotonic(); self.pix = None; self.fade = 0.0; self.phrase_i = 0; self.finishing = False
        self.clock = QTimer(self); self.clock.setInterval(16); self.clock.timeout.connect(self._tick); self.clock.start()
        self.anim = None; self.lang = LANG
    def phrase(self):
        ph = GEN_PHRASES.get(LANG, GEN_PHRASES["uk"]); return ph[int((time.monotonic() - self.t0) / 2.6) % len(ph)]
    def _tick(self):
        if self.finishing and self.pix is not None: self.fade = min(1.0, self.fade + .045)
        self.update()
    def morph_to(self, path, final_w, final_h, on_done=None):
        """Картинка готова: розмір полотна → розмір фото (OutCubic), картинка проявляється з розмиття."""
        pix = QPixmap(str(path))
        if pix.isNull(): self.fail(); return
        self.pix = pix; self.finishing = True; self.fade = 0.0; self.on_done = on_done
        self.anim = QPropertyAnimation(self, b"minimumSize", self); self.anim.setDuration(520); self.anim.setStartValue(self.size()); self.anim.setEndValue(QSize(int(final_w), int(final_h)))
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(lambda v: self.setFixedSize(v)); self.anim.finished.connect(self._finished); self.anim.start()
    def _finished(self):
        self.clock.stop()
        if getattr(self, "on_done", None): self.on_done()
        self.done.emit()
    def fail(self):
        self.clock.stop(); self.done.emit()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()); path = QPainterPath(); path.addRoundedRect(r.adjusted(.5, .5, -.5, -.5), 16, 16); p.setClipPath(path)
        tt = time.monotonic() - self.t0; acc = qcol(TH["acc"]); base = qcol(TH["bub"] if not isinstance(TH.get("bub"), str) else "#2a2230")
        p.fillRect(r, QColor(base.red(), base.green(), base.blue(), 255))
        # переливи: кілька м'яких кольорових плям, що пливуть
        for i in range(4):
            a = tt * (.55 + i * .17) + i * 1.7; cx = r.width() * (.5 + .36 * math.sin(a)); cy = r.height() * (.5 + .36 * math.cos(a * .83 + i))
            rad = max(r.width(), r.height()) * (.55 + .12 * math.sin(tt + i)); g = QRadialGradient(QPointF(cx, cy), rad)
            c = QColor(acc); c.setHsv((c.hue() + i * 38) % 360, min(255, c.saturation() + 20), min(255, c.value() + 10)); c.setAlpha(120)
            c0 = QColor(c); c0.setAlpha(0); g.setColorAt(0, c); g.setColorAt(1, c0); p.fillRect(r, QBrush(g))
        # смуга-«відблиск», що проходить полотном
        sx = ((tt * .55) % 1.6 - .3) * r.width(); lg = QLinearGradient(sx - 60, 0, sx + 60, 0); w0 = QColor(255, 255, 255, 0); w1 = QColor(255, 255, 255, 46)
        lg.setColorAt(0, w0); lg.setColorAt(.5, w1); lg.setColorAt(1, w0); p.fillRect(r, QBrush(lg))
        # пензлик-іскорка малює хвилясту лінію
        if not self.finishing:
            bx = r.width() * (.5 + .30 * math.sin(tt * 1.3)); by = r.height() * (.5 + .22 * math.sin(tt * 2.1 + 1))
            for k in range(14):
                f = k / 14.0; tx = r.width() * (.5 + .30 * math.sin((tt - f * .45) * 1.3)); ty = r.height() * (.5 + .22 * math.sin((tt - f * .45) * 2.1 + 1))
                c = QColor(255, 255, 255, int(150 * (1 - f))); p.setPen(Qt.PenStyle.NoPen); p.setBrush(c); p.drawEllipse(QPointF(tx, ty), 4.5 * (1 - f) + 1, 4.5 * (1 - f) + 1)
            p.setBrush(QColor(255, 255, 255, 235)); p.drawEllipse(QPointF(bx, by), 5.5, 5.5)
            f_ = ufont(12, 700); p.setFont(f_); txt = self.phrase(); fm = QFontMetrics(f_); tw = fm.horizontalAdvance(txt) + 22
            pill = QRectF((r.width() - tw) / 2, r.height() - 36, tw, 24); p.setBrush(QColor(0, 0, 0, 105)); p.drawRoundedRect(pill, 12, 12); p.setPen(QColor(255, 255, 255, 235)); p.drawText(pill, Qt.AlignmentFlag.AlignCenter, txt)
        if self.pix is not None and self.fade > 0:
            p.setOpacity(self.fade * self.fade * (3 - 2 * self.fade)); src = self.pix; sc = max(r.width() / src.width(), r.height() / src.height()) * 1.04
            tw_, th_ = src.width() * sc, src.height() * sc; p.drawPixmap(QRectF((r.width() - tw_) / 2, (r.height() - th_) / 2, tw_, th_), src, QRectF(src.rect())); p.setOpacity(1.0)
        p.setClipping(False); p.setPen(QPen(qcol(TH["border"], 150), 1.2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path); p.end()

class HotkeyCapture(QPushButton):
    """Запис гарячої клавіші: клік → натискаєш будь-яку клавішу АБО комбінацію (Ctrl+Shift+K, Alt+F2, медіа-клавіші…).
    Клік ще раз — записуєш нову, стара замінюється. Esc — скасувати запис. Окремий «×» — очистити."""
    changed = pyqtSignal(str)
    MODS = {Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R, Qt.Key.Key_CapsLock, Qt.Key.Key_NumLock}
    def __init__(self, seq=""):
        super().__init__(); self.seq = str(seq or ""); self.rec = False; self.setObjectName("browse"); self.setMinimumHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus); self.clicked.connect(self.start); self._label()
    def _label(self):
        self.setText(T("Натисни клавіші…") if self.rec else (self.seq.replace("+", " + ") if self.seq else T("Не задано")))
        self.setProperty("rec", self.rec); self.style().unpolish(self); self.style().polish(self)
        self.setStyleSheet(f"QPushButton{{border:2px solid {TH['acc']};}}" if self.rec else "")
    def start(self):
        if self.rec: return
        self.rec = True; self.grabKeyboard(); self._label()
    def stop(self):
        if not self.rec: return
        self.rec = False; self.releaseKeyboard(); self._label()
    def set_seq(self, seq): self.seq = str(seq or ""); self._label()
    def focusOutEvent(self, e): self.stop(); super().focusOutEvent(e)
    def mousePressEvent(self, e):
        if self.rec and e.button() != Qt.MouseButton.LeftButton: self.stop(); return
        super().mousePressEvent(e)
    def keyPressEvent(self, e):
        if not self.rec: super().keyPressEvent(e); return
        k = e.key()
        if k == Qt.Key.Key_Escape: self.stop(); return
        if k in self.MODS or k == Qt.Key.Key_unknown:                      # лише модифікатор — показуємо, що зажато, і чекаємо основну клавішу
            m = e.modifiers(); parts = [n for f, n in ((Qt.KeyboardModifier.ControlModifier, "Ctrl"), (Qt.KeyboardModifier.AltModifier, "Alt"), (Qt.KeyboardModifier.ShiftModifier, "Shift"), (Qt.KeyboardModifier.MetaModifier, "Meta")) if m & f]
            self.setText(" + ".join(parts + ["…"]) if parts else T("Натисни клавіші…")); return
        kc = e.keyCombination(); mods = kc.keyboardModifiers() & ~Qt.KeyboardModifier.KeypadModifier
        seq = QKeySequence(QKeyCombination(mods, kc.key())).toString(QKeySequence.SequenceFormat.PortableText)
        self.seq = seq; self.rec = False; self.releaseKeyboard(); self._label(); self.changed.emit(seq)
    def keyReleaseEvent(self, e):
        if self.rec: e.accept()

class SlashHighlighter(QSyntaxHighlighter):
    """Підсвічує команду виклику («/draw …») у полі вводу кольором поточної емоції Лури."""
    def __init__(self, doc, app):
        super().__init__(doc); self.app = app
    def highlightBlock(self, text):
        if self.currentBlock().blockNumber() != 0: return
        m = re.match(r"^(/[\w\-]+)", text or "")
        if m and m.group(1)[1:].lower() in self.app.command_ids():
            f = QTextCharFormat(); f.setForeground(self.app.glow_color()); f.setFontWeight(800); self.setFormat(0, len(m.group(1)), f)

class Bubble(QLabel):
    """Бульбашка; фон користувача малюється тут, тож колір панелі змінюється без перестилізації."""
    def __init__(self, role):
        super().__init__(); self.role = role; self.big = False
        # Розкладка має питати в бульбашки, скільки їй місця треба під текст.
        # Без heightForWidth Qt бере стару висоту — і довге повідомлення обрізається.
        pol = self.sizePolicy(); pol.setHeightForWidth(True); self.setSizePolicy(pol)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse)   # увесь текст можна виділити й скопіювати
        self.setOpenExternalLinks(True); self.raw_text = ""; self._sel_pal()
    def _sel_pal(self):
        pal = self.palette(); pal.setColor(pal.ColorRole.Highlight, qcol(TH["acc"])); pal.setColor(pal.ColorRole.HighlightedText, QColor("#ffffff")); self.setPalette(pal)
    def contextMenuEvent(self, e):
        w = self.window(); m = QMenu(self)
        if self.hasSelectedText(): m.addAction(T("Копіювати"), lambda: QApplication.clipboard().setText(self.selectedText()))
        m.addAction(T("Копіювати повідомлення"), lambda: QApplication.clipboard().setText(str(getattr(self, "raw_text", "") or self.text())))
        if hasattr(w, "copy_chat_text"): m.addAction(T("Копіювати весь чат"), w.copy_chat_text)
        m.exec(e.globalPos())
    # Поля: padding 12+12 по ширині, 8+8 по висоті + рамка 1px + прихований відступ QLabel (~4px) і запас (див. style_bubble).
    # Значення підібрано піксельним тестом: з меншим PADX текст у вужчих бульбашках переносився раніше за розрахунок і обрізався.
    PADX, PADY = 32, 18
    def _doc(self, text_w):
        """Той самий розклад тексту, що малює QLabel: звідси і ширина, і висота (текст не обрізається).
        Документ кешуємо — HTML не парситься щоразу: у довгих чатах перенос стає помітно швидшим."""
        from PyQt6.QtGui import QTextDocument
        doc = getattr(self, "_doc_cache", None)
        if doc is None:
            doc = QTextDocument(); doc.setDocumentMargin(0)
            try: doc.setDefaultFont(self.font())
            except Exception: pass
            from PyQt6.QtGui import QTextOption
            opt = doc.defaultTextOption(); opt.setWrapMode(QTextOption.WrapMode.WordWrap); doc.setDefaultTextOption(opt)   # як у QLabel
            doc.setHtml(self.text()); self._doc_cache = doc
        doc.setTextWidth(max(30, text_w)); return doc
    def _memo(self):
        """Кеш розмірів: Qt питає heightForWidth сотні разів за кадр при зміні розміру вікна — рахуємо кожну ширину один раз.
        Скидається лише за подією (setText / зміна шрифту чи стилю), а не перерахунком ключа на кожен виклик."""
        d = self.__dict__.get("_memo_d")
        if d is None: d = self._memo_d = {}
        return d
    def _reset_layout_cache(self): self._memo_d = None; self._doc_cache = None
    def setText(self, t): self._reset_layout_cache(); super().setText(t)
    def changeEvent(self, e):
        if e.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange): self._reset_layout_cache()
        super().changeEvent(e)
    def fit_width(self, avail):
        """Ширина бульбашки, що облягає текст, але не більша за avail."""
        m = self._memo(); k = ("f", int(avail))
        if k not in m:
            doc = self._doc(avail - self.PADX)
            m[k] = int(min(max(math.ceil(doc.idealWidth()) + self.PADX + 3, 48), avail))
        return m[k]
    def heightForWidth(self, w):
        # +4 px запасу: підпіксельний перенос рядка не має «з'їдати» останній рядок
        m = self._memo(); k = ("h", int(w))
        if k not in m: m[k] = int(math.ceil(self._doc(w - self.PADX).size().height())) + self.PADY + 4
        if len(m) > 400: m.clear()
        return m[k]
    def sizeHint(self):
        w = self.fit_width(max(60, self.maximumWidth())); return QSize(w, self.heightForWidth(w))
    def minimumSizeHint(self):
        w = max(48, self.minimumWidth()); return QSize(w, self.heightForWidth(w))
    def paintEvent(self, e):
        if self.role == "user" and not self.big:
            p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(TH["ubub"])); p.drawRoundedRect(QRectF(self.rect()), 17, 17); p.end()
        super().paintEvent(e)

class ChatImage(QWidget):
    """Фото в чаті. Саме фото не міняємо, але показуємо трохи збільшеним і обрізаним заокругленою рамкою —
    квадратні кути ховаються під рамкою, виходить охайно. Клік — відкрити оригінал."""
    OVERSCAN = 1.045
    @staticmethod
    def fit_size(pix_w, pix_h, maxw=240, maxh=190):
        if pix_w <= 0 or pix_h <= 0: return maxw, maxh
        k = min(maxw / pix_w, maxh / pix_h, 1.0 if max(pix_w, pix_h) < 120 else 99.0)
        return max(64, int(pix_w * k)), max(64, int(pix_h * k))
    def __init__(self, path, parent=None, maxw=240, maxh=190):
        super().__init__(parent); self.path = str(path); self.src = QPixmap(self.path); self._cache = None; self._cache_key = None
        self.ok = not self.src.isNull()
        if self.ok: self.setFixedSize(*self.fit_size(self.src.width(), self.src.height(), maxw, maxh))
        else: self.setFixedSize(180, 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.setToolTip(Path(self.path).name)
    def _scaled(self):
        dpr = self.devicePixelRatioF() or 1.0; key = (self.width(), self.height(), dpr)
        if self._cache is None or self._cache_key != key:
            tw, th = self.width() * self.OVERSCAN, self.height() * self.OVERSCAN
            k = max(tw / self.src.width(), th / self.src.height())
            pm = self.src.scaled(QSize(int(self.src.width() * k * dpr), int(self.src.height() * k * dpr)), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr); self._cache = pm; self._cache_key = key
        return self._cache
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()); path = QPainterPath(); path.addRoundedRect(r.adjusted(.5, .5, -.5, -.5), 15, 15)
        if not self.ok:
            p.setPen(qcol(TH["border"], 120)); p.setBrush(qcol(TH["bub"] if not isinstance(TH.get("bub"), str) else "#2a2230")); p.drawPath(path)
            p.setPen(qcol(TH["fg"])); p.setFont(ufont(12, 600)); p.drawText(r.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, QFontMetrics(ufont(12, 600)).elidedText(Path(self.path).name, Qt.TextElideMode.ElideMiddle, int(r.width() - 20))); p.end(); return
        p.setClipPath(path); pm = self._scaled(); pw, ph = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
        p.drawPixmap(QPointF((r.width() - pw) / 2, (r.height() - ph) / 2), pm); p.setClipping(False)
        p.setPen(QPen(qcol(TH["border"], 140), 1.2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path); p.end()
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))

class FileCard(QWidget):
    """Картка файлу в чаті: назва, тип, розмір і короткий уривок (не весь файл). Клік — відкрити."""
    def __init__(self, path, role="user"):
        super().__init__(); self.path = Path(path); self.role = role
        self.preview = file_preview_lines(self.path, 3, 200)
        h = 58 + (40 if self.preview else 0)
        self.setFixedHeight(h); self.setMinimumWidth(200); self.setMaximumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed); self.setCursor(Qt.CursorShape.PointingHandCursor); self.setToolTip(str(self.path))
        try: self.size_txt = fmt_size(self.path.stat().st_size)
        except OSError: self.size_txt = "—"
        self.ext = self.path.suffix.lstrip(".").upper()[:5] or "FILE"
    def sizeHint(self): return QSize(260, self.height())
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect())
        c1 = TH["ufg"] if self.role == "user" else TH["fg"]
        c2 = TH["ubub"] if self.role == "user" else TH["bub"]
        fg = QColor(*c1) if isinstance(c1, (tuple, list)) else QColor(c1)
        bg = QColor(*c2) if isinstance(c2, (tuple, list)) else QColor(c2)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(bg); p.drawRoundedRect(r, 17, 17)
        ir = QRectF(10, 10, 38, 38); p.setBrush(QColor(255, 255, 255, 46 if self.role == "user" else 28)); p.drawRoundedRect(ir, 11, 11)
        draw_icon(p, "file", QRectF(ir.x() + 10, ir.y() + 1, 18, 20), fg)
        p.setPen(fg); p.setFont(ufont(9, 800)); p.drawText(QRectF(ir.x(), ir.y() + 25, 38, 11), Qt.AlignmentFlag.AlignCenter, self.ext)
        f = ufont(13, 700); fm = QFontMetrics(f); p.setFont(f)
        p.drawText(QRectF(58, 9, r.width() - 70, 20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, fm.elidedText(self.path.name, Qt.TextElideMode.ElideMiddle, int(r.width() - 70)))
        meta = QColor(fg); meta.setAlpha(190); p.setPen(meta); p.setFont(ufont(11, 500))
        p.drawText(QRectF(58, 29, r.width() - 70, 18), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.size_txt)
        if self.preview:
            dim = QColor(fg); dim.setAlpha(160); p.setPen(dim); pf = ufont(10, 500); p.setFont(pf)
            pfm = QFontMetrics(pf); y, tw = 52, int(r.width() - 24)
            for line in self.preview.split("\n")[:2]:
                p.drawText(QRectF(12, y, tw, 16), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           pfm.elidedText(line, Qt.TextElideMode.ElideRight, tw))
                y += 16
        p.end()
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            try: launch(str(self.path))
            except Exception: pass

class AttachBar(QWidget):
    """Рядок чипів із файлами, які щойно прикріпили (над полем вводу)."""
    removed = pyqtSignal(int)
    def __init__(self):
        super().__init__(); self.files = []; self.hit = []; self.setFixedHeight(0); self.hide()
    def set_files(self, files):
        self.files = list(files); self.setFixedHeight(34 if self.files else 0); self.setVisible(bool(self.files)); self.update()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); f = ufont(12, 600); p.setFont(f); fm = QFontMetrics(f); x = 0.0; self.hit = []
        for i, fp in enumerate(self.files):
            name = fm.elidedText(fp.name, Qt.TextElideMode.ElideMiddle, 130); w = 36 + fm.horizontalAdvance(name) + 30
            if x + w > self.width() and i > 0:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(*TH["btn"])); p.drawRoundedRect(QRectF(x, 2, 44, 30), 15, 15)
                p.setPen(QColor(TH["fg"])); p.drawText(QRectF(x, 2, 44, 30), Qt.AlignmentFlag.AlignCenter, f"+{len(self.files) - i}"); break
            rect = QRectF(x, 2, w, 30); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(*TH["btn"])); p.drawRoundedRect(rect, 15, 15)
            draw_icon(p, "file", QRectF(x + 10, 7, 14, 18), QColor(*TH["icon"]))
            p.setPen(QColor(TH["fg"])); p.drawText(QRectF(x + 30, 2, w - 56, 30), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
            draw_icon(p, "close", QRectF(rect.right() - 24, 8, 16, 16), QColor(*TH["icon"])); self.hit.append((QRectF(rect.right() - 30, 2, 30, 30), i)); x += w + 6
    def mousePressEvent(self, e):
        for r, i in self.hit:
            if r.contains(QPointF(e.position())): self.removed.emit(i); return

def corner_path(x, y, w, h, tl, tr, br, bl):
    """Прямокутник із різними радіусами кутів (0 → гострий кут)."""
    path = QPainterPath(); path.moveTo(x + tl, y)
    path.lineTo(x + w - tr, y)
    if tr > .5: path.arcTo(x + w - 2 * tr, y, 2 * tr, 2 * tr, 90, -90)
    else: path.lineTo(x + w, y)
    path.lineTo(x + w, y + h - br)
    if br > .5: path.arcTo(x + w - 2 * br, y + h - 2 * br, 2 * br, 2 * br, 0, -90)
    else: path.lineTo(x + w, y + h)
    path.lineTo(x + bl, y + h)
    if bl > .5: path.arcTo(x, y + h - 2 * bl, 2 * bl, 2 * bl, 270, -90)
    else: path.lineTo(x, y + h)
    path.lineTo(x, y + tl)
    if tl > .5: path.arcTo(x, y, 2 * tl, 2 * tl, 180, -90)
    path.closeSubpath(); return path

class ResizeGrip(QWidget):
    """Прозорий трикутник у правому нижньому куті для зміни розміру вікна."""
    def __init__(self, win):
        super().__init__(win); self.win = win; self.hover = False; self.setFixedSize(GRIP, GRIP)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor); self.setMouseTracking(True)
    def enterEvent(self, e): self.hover = True; self.update()
    def leaveEvent(self, e): self.hover = False; self.update()
    def paintEvent(self, _):
        pass        # невидимий: правий нижній кут вікна гострий (малює Lura.paint_bg), тягнути за нього можна як раніше
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton: self.win.begin_resize("rb", e.globalPosition().toPoint())
    def mouseMoveEvent(self, e):
        if self.win.resizing: self.win.resize_move(e.globalPosition().toPoint())
    def mouseReleaseEvent(self, e): self.win.end_resize()

class Lura(QWidget):
    def __init__(self, bridge):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground); self.setMouseTracking(True); self.setAcceptDrops(True)
        self._morph = 0.0; self._sp = 0.0; self._menu_extra = 0; self._music_extra = 0; self.mode = "chat"; self.busy = False; self.unread = False; self.settings_open = False; self.menu_open = False; self.music_open = False
        self.bridge = bridge; self.cfg = load_cfg(); self.lock = threading.RLock(); self.sticky = ""
        self._win = self.cfg.get("window_mode") == "window"          # «звичайне вікно» замість плаваючого кружечка
        if self._win:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint); self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowTitle("Lura"); self.setMinimumSize(self.WIN_MIN_W, 520)
        self.cw, self.ch = int(clamp(self.cfg["chat_w"], MIN_W, MAX_W)), int(clamp(self.cfg["chat_h"], MIN_H, MAX_H))
        if self._win:
            g0 = self._win_geometry(); self.cw, self.ch = g0.width(), g0.height()
        self._taps = 0; self._tap_t = 0.0; self._swipes = []
        self._ch_base = self.ch; self._input_extra = 0     # висота чату без «розростання» поля вводу
        self.ow = int(clamp(self.cfg.get("orb_size", ORB_SIZE), 60, 160))     # розмір кружечка — з налаштувань
        self.resizing = False; self._rs = None; self._rs_pending = None; self._rs_last = 0.0; self._was_bottom = True
        self.attachments = []; self.cards = []; self.session_files = []   # файли цієї розмови (можна редагувати пізніше)
        self.pc = [float(v) for v in self.cfg["face_rgb"]]; self.pa = None; self._inp_t = 0.0; self._pal_reset_at = 0.0
        self.hc = 1.0 if self.target_compact() else 0.0
        self.mem = jload(MEM_P, {}, backup=True); self.mem.setdefault("facts", {}); self.mem.setdefault("prefs", []); self.mem.setdefault("notes", [])
        self.rem = jload(REM_P, [])
        # чати-сесії, як у мобільній версії: список чатів + поточний; стара історія мігрує в «Старий чат»
        self.sessions = jload(CHATS_P, [], backup=True)
        if not isinstance(self.sessions, list): self.sessions = []
        old_hist = jload(HIST_P, [])
        if not self.sessions and old_hist:
            self.sessions = [{"id": self._new_chat_id(), "title": T("Старий чат"), "created": time.time(), "messages": old_hist[-80:]}]
        if not self.sessions: self.sessions = [{"id": self._new_chat_id(), "title": "Новий чат", "created": time.time(), "messages": []}]
        if str(self.cfg.get("chat_id", "")) not in [s["id"] for s in self.sessions]: self.cfg["chat_id"] = self.sessions[0]["id"]
        self.history = list(self.current_session().get("messages", []))
        Path(self.cfg["shortcuts_dir"]).mkdir(parents=True, exist_ok=True)
        self.face = Face(); self.tools = Tools(self); self.toast = Toast(); self.toast.clicked.connect(self.expand)
        self.face.base_spec = "happy"; self.face.set("happy", hold=0)
        self.server = LocalServer(self); self.server.msg.connect(self.set_sticky)
        self.last_touch = time.time(); self._last = time.time(); self._press = None; self._rs = None; self._fallback = None; self.talk_until = 0.0
        self.miss_level = 0; self.typing_row = None; self.bubbles = []; self.worker = None; self.stream = self.new_stream()
        self._user_emotion = None; self._user_emotion_until = 0.0; self._last_pet = 0.0; self._pet = None
        self._user_touched = False   # чи встиг користувач написати першим (тоді стартове привітання не треба)
        self._voice_span = None      # де в полі вводу лежить фрагмент розпізнаного мовлення
        self._voice_prev = ""        # текст поля після нашої останньої вставки
        self._voice_updating = False # наша вставка (щоб не реагувати на себе)
        self._voice_used = False     # у цьому повідомленні було голосове мовлення
        ag = QGuiApplication.primaryScreen().availableGeometry()
        self.chat_rect = QRect(ag.right() - self.cw - 24, ag.bottom() - self.ch - 24, self.cw, self.ch)
        a = self.anchor(self.cw); self.orb_rect = QRect(int(self.chat_rect.x() + a.x() - self.ow / 2), int(self.chat_rect.y() + a.y() - self.ow / 2), self.ow, self.ow)
        self.setGeometry(self.chat_rect)
        self.next_pro = time.time() + random.uniform(self.cfg["proactive_min"], self.cfg["proactive_max"]) * 60
        self.anim = QPropertyAnimation(self, b"morph", self); self.anim.setDuration(560)
        self.anim.setEasingCurve(QEasingCurve.Type.InOutCubic); self.anim.finished.connect(self._anim_done)
        self._nsp = 0.0; self.nodes_open = False; self.nodes_page = None; self._pre_nodes = None
        self.nsp_anim = QPropertyAnimation(self, b"nsp", self); self.nsp_anim.setDuration(380); self.nsp_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.templates = LN.TemplateRunner(self, TEMPLATES_P) if LN else None
        if LN: LN.VOICE_API.update(names=self.voice_cmd_names, record=self.voice_cmd_record)
        QTimer.singleShot(0, self.apply_hotkeys); QTimer.singleShot(1500, lambda: self.purge_voice_files(30))
        self.plugins = PL.PluginHost(SKILLS_DIR, self._plugin_bridge(), approve=self._plugin_approve, language=LANG,
                                     enabled=self.cfg.setdefault("plugins_enabled", {}), modes=self.cfg.setdefault("plugin_modes", {}), on_change=lambda: (jsave(CFG_P, self.cfg), QTimer.singleShot(0, self._plugins_changed))) if PL else None
        QTimer.singleShot(900, self.plugins_start)
        self.sp_anim = QPropertyAnimation(self, b"sp", self); self.sp_anim.setDuration(380); self.sp_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.rs_timer = QTimer(self); self.rs_timer.setSingleShot(True); self.rs_timer.timeout.connect(self._rs_flush)
        self.ping = None
        if QSoundEffect is not None:
            try:
                if not PING_P.exists(): make_ping(PING_P)
                self.ping = QSoundEffect(self); self.ping.setSource(QUrl.fromLocalFile(str(PING_P))); self.ping.setVolume(.7)
            except Exception: self.ping = None
        self.openlura_server, self.openlura_url = start_openlura_assets() if QWebEngineView is not None else (None, "")
        self.face_view = None; self.face_view_ready = False; self._face_view_size = (max(1, self.cw-16), 112)
        self._web_compact = None; self._web_scale = 1.0
        self._queued_face_emotion = (self._base_face_name(), .8, 0); self._queued_face_mode = ("think", False)
        self._face_thinking = False
        self.build_ui(); self.build_tray(); self.apply_theme(); self.drop_hint = DropHint(self); self.disable_child_drops()
        if EMO_SIG is not None: EMO_SIG.ready.connect(self.rerender_soon)
        self.re_t = QTimer(self); self.re_t.setSingleShot(True); self.re_t.timeout.connect(self.rerender)
        self.t_anim = QTimer(self); self.t_anim.timeout.connect(self.tick); self.t_anim.start(TICK_FAST_MS)
        self.t_slow = QTimer(self); self.t_slow.timeout.connect(self.slow); self.t_slow.start(1000)
        self.render_history()
        QTimer.singleShot(2500, self.check_disk_space)     # попередити, якщо на диску мало місця
        if self.cfg["provider"] == "local": QTimer.singleShot(800, self.server.ensure)
        if self.configured():
            QTimer.singleShot(2500, self.maybe_startup_greeting)
        else:
            greeting = startup_greeting()
            info = T("Привіт! Я Лура. Мордашка реагує на твої слова й без моделі. Щоб я могла відповідати текстом, під'єднай OpenRouter, Google Gemini (ключ у налаштуваннях) або локальну модель.")
            self.add_bubble(greeting + " " + info, "lura")

    # ── геометрія шапки: велике обличчя ↔ «віконечко» (компактний режим)
    def maybe_startup_greeting(self):
        """Привітання при запуску — без дублів: якщо користувач уже написав першим або чат уже
        починається з привітання Лури, окреме привітання не потрібне. Нотатка — мовою з налаштувань."""
        if self._user_touched or self.busy: return
        h = self.history
        if h and h[-1]["role"] == "assistant" and not any(m["role"] == "user" for m in h[-4:]): return
        # Do not call the model for a greeting: small local models may leak their
        # prompt/configuration or invoke tools for this unnecessary turn.
        self.add_bubble(startup_greeting(LANG), "lura")
        self.set_face_emotion("happy", 3)
    def target_compact(self): return self.settings_open or self.cw < 340 or self.ch < 500
    def hdr_h(self): return lerp(164, 64, self.hc)
    def anchor(self, w):
        return QPointF(lerp(w / 2, 12 + 38 * self._sp + PW / 2, self.hc), lerp(FACE_CY, 10 + PH / 2 + 2, self.hc))
    def face_center_local(self):
        t, a, b = self._morph, self.chat_rect, self.orb_rect
        if t <= 0.0005 and self.mode == "chat":
            an = self.anchor(self.cw); return QPointF(self.body.x() + an.x(), an.y())      # спокій: місце лиця задано розкладкою, а не позицією вікна
        an = self.anchor(a.width())
        fx = lerp(a.x() + an.x(), b.x() + b.width() / 2, t); fy = lerp(a.y() + an.y(), b.y() + b.height() / 2, t)
        return QPointF(fx - self.x(), fy - self.y())
    def face_scale(self):
        big = clamp(self.cw / 370, .78, 1.1) * .84
        return lerp(lerp(big, .34, self.hc), .46 * self.ow / 84, self._morph)

    # ── анімації: згортання в кружечок та перехід у налаштування
    def _get_morph(self): return self._morph
    def _set_morph(self, t):
        self._morph = t; a, b = self.chat_rect, self.orb_rect
        self.setGeometry(*[round(lerp(x, y, t)) for x, y in ((a.x(), b.x()), (a.y(), b.y()), (a.width(), b.width()), (a.height(), b.height()))])
        if self.mode == "orb" and t > .5: self.body.hide()   # у кружечку текст чату не має обрізатись по краях
        # Згортаємо вміст м'яко протягом усього руху, а не ховаємо його різко на першій половині.
        self.layout_face_view(); self.update()
    morph = pyqtProperty(float, _get_morph, _set_morph)
    def _get_sp(self): return self._sp
    def _set_sp(self, v): self._sp = v; self.layout_body(); self.update()
    sp = pyqtProperty(float, _get_sp, _set_sp)
    def _get_nsp(self): return self._nsp
    def _set_nsp(self, v): self._nsp = v; self.layout_body(); self.update()
    nsp = pyqtProperty(float, _get_nsp, _set_nsp)
    def animating(self): return self.anim.state() == QPropertyAnimation.State.Running
    def _anim_done(self):
        if self.mode == "orb": self.body.hide()
        else: self.layout_body(); self.inp.setFocus(); self.scroll_bottom()
    def collapse(self):
        if self._win: self.showMinimized(); return
        self.orb_msg_end(True)
        if self.menu_open: self.close_menu_panel(); return
        if self.mode != "chat" or self.animating() or self.resizing: return
        self.grip.hide()
        self.chat_rect = self.geometry(); an = self.anchor(self.chat_rect.width())
        cx, cy = self.chat_rect.x() + an.x(), self.chat_rect.y() + an.y()
        self.orb_rect = QRect(int(cx - self.ow / 2), int(cy - self.ow / 2), self.ow, self.ow); self.mode = "orb"
        self.sync_face_compact()      # CSS-перехід мордашки стартує разом із рухом вікна — одна анімація, без стрибка
        self.anim.setStartValue(0.0); self.anim.setEndValue(1.0); self.anim.start()
    def expand(self):
        if self._win:
            self.showNormal(); self.raise_(); self.activateWindow(); return
        self.orb_msg_end(True)
        if self.mode != "orb" or self.animating(): return
        self.orb_rect = self.geometry(); c = self.orb_rect.center(); an = self.anchor(self.cw)
        ag = (QGuiApplication.screenAt(c) or QGuiApplication.primaryScreen()).availableGeometry()
        x = int(clamp(c.x() - an.x(), ag.left() + 6, ag.right() - self.cw - 6)); y = int(clamp(c.y() - an.y(), ag.top() + 6, ag.bottom() - self.ch - 6))
        self.chat_rect = QRect(x, y, self.cw, self.ch); self.mode = "chat"; self.unread = False; self.toast.hide(); self.body.show()
        self.sync_face_compact()
        self.last_touch=time.time(); self.miss_level=0
        self.anim.setStartValue(1.0); self.anim.setEndValue(0.0); self.anim.start()
    def toggle(self): self.expand() if self.mode == "orb" else self.collapse()
    def set_orb_size(self, n):
        n = int(clamp(n, 60, 160))
        if n == self.ow: return
        self.ow = n; self.cfg["orb_size"] = n; jsave(CFG_P, self.cfg)
        if self.mode == "orb":      # кружечок уже на екрані — міняємо розмір одразу, разом із мордашкою
            c = self.geometry().center()
            self.orb_rect = QRect(int(c.x() - n / 2), int(c.y() - n / 2), n, n)
            self.setGeometry(self.orb_rect); self.layout_face_view()
        self.sync_face_compact()
    def open_settings(self):
        if self.menu_open: self.close_menu_panel(); return
        if self.mode == "orb": self.expand()
        self.settings_open = True; self.settings.sync(); self.settings.restyle()
        self.sp_anim.stop(); self.sp_anim.setStartValue(self._sp); self.sp_anim.setEndValue(1.0); self.sp_anim.start()
        self.sync_face_compact()
    @property
    def busy(self): return getattr(self, "_busy", False)
    @busy.setter
    def busy(self, v):
        self._busy = bool(v); go = getattr(self, "go", None)
        if go is not None:                           # відправити ↔ зупинити (квадратик із закругленими кутами)
            name = "stop" if self._busy else "send"
            if go.icon_name != name: go.icon_name = name; go.setToolTip(T("Зупинити") if self._busy else ""); go.update()
    # ── голос: запис і розпізнавання мовлення
    def download_whisper(self, name):
        """Завантажити модель Whisper у фоні (якщо її ще немає)."""
        name = str(name or "").strip()
        if not name: return
        dl = getattr(self, "_whisper_dl", None)
        if dl is not None and dl.isRunning(): return
        try:
            from lura_v3.voice import WhisperModelManager
            mgr = WhisperModelManager(voice_models_dir(self.cfg))
            if mgr.find_ready(name):
                return
        except Exception:
            return
        dl = WhisperDownloader(mgr, name); self._whisper_dl = dl
        dl.progress.connect(self.on_whisper_progress)
        dl.done.connect(self.on_whisper_done)
        dl.start()
        self.set_status(T("Завантажую модель Whisper…"))

    def on_whisper_progress(self, done, total, label):
        try:
            pct = int(done * 100 / max(1, total))
            mb = done / 1048576.0
            self.set_status(T("Завантажую модель Whisper") + f" — {pct}% ({mb:.0f} МБ)")
        except Exception:
            pass

    def on_whisper_done(self, path, error):
        if error:
            self.set_status("")
            self.flash_status(T("Помилка завантаження: ") + str(error)[:200], 5000)
        else:
            self.set_status("")
            self.flash_status(T("Модель Whisper готова"), 4000)
        try:
            if hasattr(self.settings, "update_voice_ui"): self.settings.update_voice_ui()
        except Exception:
            pass

    def voice_engine_name(self):
        """Що саме зараз розпізнає мовлення — показую в налаштуваннях і рядку стану."""
        eng = str(self.cfg.get("voice_engine") or "local")
        if eng == "off":
            return T("Вимкнено")
        if eng == "api":
            svc = str(self.cfg.get("voice_api_service") or "openai")
            model = str(self.cfg.get("voice_api_model") or "whisper-1").strip()
            return f"API · {svc}" + (f" · {model}" if model else "")
        try:
            from lura_v3.voice import LocalWhisper
            lw = LocalWhisper(model_name=str(self.cfg.get("voice_whisper_model") or "large-v3-turbo"),
                              device=str(self.cfg.get("voice_whisper_device") or "auto"),
                              compute_type=str(self.cfg.get("voice_whisper_compute") or "auto"),
                              model_path=str(self.cfg.get("voice_whisper_dir") or ""), models_dir=str(voice_models_dir(self.cfg)))
            return lw.describe()
        except Exception:
            return "Whisper"
    def voice_engine_ready(self):
        """Чи готовий рушій розпізнавання. (текст проблеми або "")"""
        eng = str(self.cfg.get("voice_engine") or "local")
        if eng == "off": return T("Розпізнавання вимкнено")
        if eng == "api":
            svc = str(self.cfg.get("voice_api_service") or "openai")
            key = str(self.cfg.get("voice_api_key") or "").strip() or (svc_key(self.cfg, svc) if svc in CLOUD_SERVICES else "")
            if not key: return T("Немає ключа API для розпізнавання")
            return ""
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            return T("faster-whisper не встановлено — pip install faster-whisper")
        return ""

    def voice_transcriber(self):
        """Розпізнавач із налаштувань: локальний Whisper або API."""
        cfg = self.cfg
        if str(cfg.get("voice_engine") or "local") == "local":
            from lura_v3.voice import LocalWhisper
            return LocalWhisper(model_name=str(cfg.get("voice_whisper_model") or "large-v3-turbo"),
                                device=str(cfg.get("voice_whisper_device") or "auto"),
                                compute_type=str(cfg.get("voice_whisper_compute") or "auto"),
                                model_path=str(cfg.get("voice_whisper_dir") or ""),
                                models_dir=str(voice_models_dir(cfg)),
                                status_cb=lambda m: self.bridge.post(lambda: self.flash_status(m, 3000)))
        from lura_v3.voice import ApiTranscriber, stt_target
        svc = str(cfg.get("voice_api_service") or "openai")
        key = str(cfg.get("voice_api_key") or "").strip()
        base = str(cfg.get("voice_api_base") or "").strip()
        model = str(cfg.get("voice_api_model") or "").strip()
        if svc in CLOUD_SERVICES:
            key = key or svc_key(cfg, svc)
        if svc == "google":
            model = model or svc_model(cfg, "google")
        else:
            base, model = stt_target(svc, base, model)       # для OpenAI/Groq — своя адреса й модель (раніше скрізь whisper-1)
        return ApiTranscriber(service=svc, base=base, key=key, model=model)

    # ── озвучення відповідей (Fish Audio)
    def set_tts_enabled(self, on):
        self.cfg["tts_enabled"] = bool(on); jsave(CFG_P, self.cfg)
        if hasattr(self.settings, "update_voice_ui"): self.settings.update_voice_ui()
        if not on: self.stop_voice_audio()
    def tts_client(self):
        from lura_v3.voice import FishTTS, FISH_VOICE_ID
        return FishTTS(key=str(self.cfg.get("tts_key") or ""),
                        voice_id=FISH_VOICE_ID,
                        model=str(self.cfg.get("tts_model") or "s2.1-pro-free"),
                        base=str(self.cfg.get("tts_base") or "https://api.fish.audio/v1/tts"),
                        fmt=str(self.cfg.get("tts_format") or "mp3"),
                        lang=self.voice_language())
    def tts_ready(self):
        """Чи все готове до озвучення: потрібен лише ключ (голос зафіксований)."""
        missing = []
        if not str(self.cfg.get("tts_key") or "").strip(): missing.append("key")
        return (not missing), missing
    def voice_will_speak(self):
        """Озвучення ввімкнене й готове — тоді рот рухається за ЗВУКОМ, а не за текстом."""
        return bool(self.cfg.get("tts_enabled")) and bool(str(self.cfg.get("tts_key") or "").strip())
    def _lip(self):
        if getattr(self, "_lipsync", None) is None:
            from lura_v3.lipsync import LipSync
            def mk(ms, cb):
                t = QTimer(self); t.setInterval(ms); t.timeout.connect(cb); return t
            self._lipsync = LipSync(self._fv, mk)
        return self._lipsync
    def _lip_text(self, text, force=False):
        """Рот за текстом — лише коли голосу не буде (або озвучення не вдалось)."""
        if not force and self.voice_will_speak(): return
        self._fv("window.luraSpeak(%s)" % json.dumps(str(text)[:600]))
    def speak_reply(self, text, force=False, emos=None, react=None):
        """Лура промовляє відповідь (force — навіть якщо озвучення вимкнено). Губи рухаються за справжнім звуком."""
        if not force and not self.cfg.get("tts_enabled"): return
        text = speakable_text(text)
        if not text: return
        text, auto = laugh_prepare(text, emos, self.voice_language(), bool(self.cfg.get("tts_laugh", True)))
        react = react or auto
        try:
            client = self.tts_client()
        except Exception as exc:
            self.tts_error(str(exc)); return
        token = object(); self._tts_token = token      # цю відповідь можна скасувати
        def fail(msg, code=0):
            self.tts_error(msg, code)
            self.bridge.post(lambda: self._lip_text(text, True))     # озвучення не вийшло — хоч губами за текстом
        def worker():
            try:
                data = client.synthesize(text)
            except Exception as exc:
                fail(str(exc), getattr(exc, "code", 0)); return
            if not data:
                fail(T("Fish Audio: порожня відповідь")); return
            if getattr(client, "fallback_voice", False):
                self.tts_fallback_voice()
            try:
                # унікальне ім'я: два озвучення не повинні писати в один файл
                path = HOME / f"lura_voice_{int(time.time() * 1000)}.{client.fmt or 'mp3'}"
                path.write_bytes(data)
            except Exception as exc:
                fail(str(exc)); return
            try: self._cleanup_voice_files(path)
            except Exception: pass
            # поки синтезували, користувач уже почав друкувати — озвучувати вже не треба
            if getattr(self, "_tts_token", None) is not token: return
            dur = len(data) / (32000 if (client.fmt or "mp3") == "wav" else 16000)
            try:
                from lura_v3 import lipsync as LS
                try: levels, dur = LS.envelope(path)               # справжня гучність файлу
                except Exception: levels = LS.text_envelope(text, dur)   # немає декодера — ритм за текстом на реальну тривалість
            except Exception:
                levels = []
            self._voice_mute_until = time.time() + dur + 1.0       # голосові команди не слухають, поки Лура говорить
            self.bridge.post(lambda: self._play_voice_synced(path, levels, dur, react))
        threading.Thread(target=worker, daemon=True).start()
    # ── потокове озвучення: перше ж речення звучить, поки модель ще пише наступні
    SQ_SENT = re.compile(r'[.!?…]+["»”)\]]*\s+|\n+')
    def _sq_reset(self):
        self._sq = {"gen": getattr(self, "_sq", {}).get("gen", 0) + 1, "pending": [], "ready": [], "busy": False, "playing": False}
    def sq_feed(self, plain, final=False, emos=None):
        """Викликається з on_delta (final=False) і з on_reply (final=True): вирізає завершені речення з нового тексту й ставить їх у чергу."""
        st = self.stream
        if not hasattr(self, "_sq") or not isinstance(self._sq, dict): self._sq_reset()
        pos = int(st.get("tts_pos", 0) or 0)
        if len(plain) < pos: pos = 0                                    # новий раунд відповіді почався з чистого тексту
        text = plain[pos:]
        if not text.strip(): st["tts_pos"] = len(plain) if final else pos; return
        if final: cut = len(text)
        else:
            cut = 0; min_len = 18 if not st.get("tts_sent") else 42
            for m_ in self.SQ_SENT.finditer(text):
                if m_.end() >= min_len: cut = m_.end(); break
            if not cut and len(text) > 260:                              # довге речення без крапки — ріжемо по комі/пробілу
                k = max(text.rfind(", ", 0, 240), text.rfind(" ", 0, 240)); cut = k + 1 if k > 60 else 0
            if not cut: return
        chunk = text[:cut]; st["tts_pos"] = pos + cut
        if not chunk.strip(): return
        st["tts_stream"] = True
        if final and not st.get("tts_sent"): st["tts_sent"] = True
        st["tts_sent"] = True
        self._sq["pending"].append((chunk, list(emos or [])))
        self._sq_kick()
    def _sq_kick(self):
        q = self._sq
        if q["busy"] or not q["pending"] or len(q["ready"]) >= 2: return
        chunk, emos = q["pending"].pop(0); text = speakable_text(chunk)
        if not text: self._sq_kick(); return
        text, auto = laugh_prepare(text, emos, self.voice_language(), bool(self.cfg.get("tts_laugh", True)))
        try: client = self.tts_client()
        except Exception as exc: self.tts_error(str(exc)); q["pending"].clear(); return
        q["busy"] = True; gen = q["gen"]
        def worker():
            try: data = client.synthesize(text)
            except Exception as exc:
                self.tts_error(str(exc), getattr(exc, "code", 0)); self.bridge.post(lambda: self._sq_synth_done(gen, None)); return
            if not data: self.tts_error(T("Fish Audio: порожня відповідь")); self.bridge.post(lambda: self._sq_synth_done(gen, None)); return
            try:
                path = HOME / f"lura_voice_{int(time.time() * 1000)}_{random.randint(100, 999)}.{client.fmt or 'mp3'}"; path.write_bytes(data)
            except Exception as exc: self.tts_error(str(exc)); self.bridge.post(lambda: self._sq_synth_done(gen, None)); return
            try: self._cleanup_voice_files(path, keep=14)
            except Exception: pass
            dur = len(data) / (32000 if (client.fmt or "mp3") == "wav" else 16000)
            try:
                from lura_v3 import lipsync as LS
                try: levels, dur = LS.envelope(path)
                except Exception: levels = LS.text_envelope(text, dur)
            except Exception: levels = []
            self.bridge.post(lambda: self._sq_synth_done(gen, (path, levels, dur, auto)))
        threading.Thread(target=worker, daemon=True).start()
    def _sq_synth_done(self, gen, item):
        q = self._sq
        if gen != q["gen"]: return
        q["busy"] = False
        if item is not None: q["ready"].append(item)
        self._sq_pump(); self._sq_kick()
    def _sq_pump(self):
        q = self._sq
        if q["playing"] or not q["ready"]: return
        path, levels, dur, react = q["ready"].pop(0); q["playing"] = True; gen = q["gen"]
        self._voice_mute_until = time.time() + dur + 1.0
        self._play_voice_synced(path, levels, dur, react)
        def played():
            if gen != self._sq["gen"]: return
            self._sq["playing"] = False; self._sq_pump(); self._sq_kick()
        QTimer.singleShot(int(dur * 1000) + 90, played)
    def _play_voice_synced(self, path, levels, dur, react=None):
        used = self._play_voice(path)
        if not used:
            self._lip_text("", True); return used
        QTimer.singleShot(int((dur + 4) * 1000), lambda p=path: self._rm_voice(p))     # озвучку не копимо — видаляємо після відтворення
        lat = 0.08 if used == "qt" else 0.25        # ffplay стартує повільніше за Qt
        if not self._lip().start(levels, lat):
            self._lip_text("", True)
        if react:
            self._fv("window.luraReact && window.luraReact(%s, %d)" % (json.dumps(react), int(min(dur, 6) * 1000)))
        return used
    def _tts_error_ui(self, full):
        """Показ помилки озвучення — викликається з головного потоку."""
        try: self.flash_status(T("Не вдалося озвучити: ") + str(full)[:180], 6000)
        except Exception: pass
        try:
            if hasattr(self.settings, "tts_hint"):
                self.settings.tts_hint.setText(T("Помилка озвучення: ") + str(full))
        except Exception: pass
    def _cleanup_voice_files(self, current=None, keep=10):
        """Прибираємо старі голосові файли — щоб у папці Лури не сміття."""
        try:
            files = sorted(HOME.glob("lura_voice*.*"), key=lambda p: p.stat().st_mtime)
            if len(files) <= keep: return
            for p in files[:-keep]:
                if current is not None and str(p) == str(current): continue
                try: p.unlink()
                except Exception: pass
        except Exception:
            pass
    def _cleanup_voice_files(self, current=None, keep=10):
        """Прибираємо старі голосові файли — щоб у папці Лури не сміття."""
        try:
            files = sorted(HOME.glob("lura_voice*.*"), key=lambda p: p.stat().st_mtime)
            if len(files) <= keep: return
            for p in files[:-keep]:
                if current is not None and str(p) == str(current): continue
                try: p.unlink()
                except Exception: pass
        except Exception:
            pass
    def _rm_voice(self, path, tries=3):
        try: Path(path).unlink()
        except FileNotFoundError: pass
        except Exception:
            if tries > 0: QTimer.singleShot(4000, lambda: self._rm_voice(path, tries - 1))     # Windows: файл ще відкритий програвачем
    def purge_voice_files(self, older=0):
        now = time.time()
        for pth in list(HOME.glob("lura_voice*.*")) + list((HOME / "pasted").glob("*.txt")) if (HOME / "pasted").exists() else list(HOME.glob("lura_voice*.*")):
            try:
                if pth.name.startswith("lura_voice") and now - pth.stat().st_mtime > older: pth.unlink()
                elif pth.parent.name == "pasted" and now - pth.stat().st_mtime > 3 * 86400: pth.unlink()
            except Exception: pass
    def tts_fallback_voice(self):
        """ID голосу не спрацював — сервер дав стандартний голос. Кажемо про це."""
        msg = T("Голос не знайдено — використано стандартний")
        try: voice_log("TTS: " + msg)
        except Exception: pass
        self.bridge.post(lambda: self._tts_fallback_ui(msg))
    def _tts_fallback_ui(self, msg):
        try: self.flash_status(msg, 4000)
        except Exception: pass
        try:
            if hasattr(self.settings, "tts_hint"):
                self.settings.tts_hint.setText(msg + " · " + self.settings.tts_hint.text())
        except Exception: pass
    def tts_error(self, message, code=0):
        """Помилка озвучення — показуємо користувачу, а не ховаємо."""
        msg = str(message or "")
        hint = ""
        c = int(code or 0)
        if c == 401: hint = T("неправильний ключ Fish Audio")
        elif c == 402: hint = T("немає кредиту — обери безкоштовну модель s2.1-pro-free")
        elif c == 404: hint = T("голос недоступний — спробуй пізніше")
        elif c == 429: hint = T("забагато запитів — зачекай трохи")
        elif c == 400: hint = T("сервер не прийняв запит — перевір голос і формат")
        full = msg[:400] + ((" — " + hint) if hint else "")
        try: voice_log(f"TTS [{c}]: {full}")
        except Exception: pass
        # Qt-віджети можна чіпати лише з головного потоку — інакше падіння
        self.bridge.post(lambda: self._tts_error_ui(full))
    def test_tts(self):
        """Перевірити голос: синтезуємо тестову фразу й відтворюємо її."""
        ok, missing = self.tts_ready()
        if not ok:
            self.tts_error(T("Fish Audio: не вказано ") + ", ".join(missing)); return
        try: self.flash_status(T("Готую голос…"), 3000)
        except Exception: pass
        text = T("Привіт! Це Лура. Якщо ти це чуєш — озвучення працює.")
        try:
            client = self.tts_client()
        except Exception as exc:
            self.tts_error(str(exc)); return
        def worker():
            try:
                data = client.synthesize(text)
            except Exception as exc:
                self.tts_error(str(exc), getattr(exc, "code", 0)); return
            if not data:
                self.tts_error(T("Fish Audio: порожня відповідь")); return
            try:
                path = HOME / f"lura_voice_test_{int(time.time() * 1000)}.{client.fmt or 'mp3'}"
                path.write_bytes(data)
            except Exception as exc:
                self.tts_error(str(exc)); return
            try: self._cleanup_voice_files(path)
            except Exception: pass
            self.bridge.post(lambda: self._play_voice(path))
        threading.Thread(target=worker, daemon=True).start()
    def _play_voice(self, path):
        """Відтворити звук: спершу Qt Multimedia, потім ffplay / програма системи."""
        try: self.stop_voice_audio(cancel_pending=False)   # попередній запис стоп, але наступну відповідь не чіпаємо
        except Exception: pass
        self._voice_path = str(path)
        used = ""
        try:                                   # ffplay — як у робочому syntez.py; найнадійніше, коли він є
            from lura_v3.voice import find_exe
            if find_exe("ffplay"): used = self._play_fallback(str(path))
        except Exception:
            used = ""
        if not used and QMediaPlayer is not None:
            try:
                if getattr(self, "_player", None) is None:
                    self._player = QMediaPlayer(self); self._audio_out = QAudioOutput(self)
                    self._audio_out.setVolume(1.0); self._player.setAudioOutput(self._audio_out)
                    # Qt не завжди вміє цей формат — тоді відтворимо системою.
                    # Сигнал errorOccurred має два аргументи, а шлях беремо зовсім свіжий
                    try:
                        self._player.errorOccurred.connect(self._on_player_error)
                    except Exception:
                        pass
                self._player.setSource(QUrl.fromLocalFile(str(path)))
                self._player.play()
                used = "qt"
            except Exception:
                used = ""
        if not used:
            used = self._play_fallback(str(path))
        if not used:
            self.tts_error(T("Немає чим відтворити звук — встанови ffmpeg (ffplay) або перевстанови PyQt6"))
        else:
            try: self.flash_status(T("Говорю"), 1500)
            except Exception: pass
        return used
    def _on_player_error(self, *args):
        """Qt не зміг відтворити файл — пробуємо системним програвачем."""
        path = str(getattr(self, "_voice_path", "") or "")
        if not path: return
        try: self._play_fallback(path)
        except Exception:
            pass
    def _play_fallback(self, path):
        """Запасне відтворення без Qt: ffplay → програма системи → winsound."""
        self._voice_path = str(path)
        try:
            from lura_v3.voice import play_audio_file
            return play_audio_file(path)
        except Exception:
            return ""
    def stop_voice_audio(self, cancel_pending=True):
        """Зупинити озвучення (наприклад, коли користувач щось написав).

        Зупиняємо і Qt-плеєр, і запасний програвач — інакше Лура говоритиме
        далі, попри те, що користувач уже друкує.

        `cancel_pending=True` скасовує й те, що ще синтезується. Коли
        `_play_voice` зупиняє попередній запис перед новим — те треба
        `cancel_pending=False`, щоб не загубити наступну відповідь.
        """
        try: self._lip().stop()
        except Exception: pass
        p = getattr(self, "_player", None)
        if p is not None:
            try: p.stop()
            except Exception: pass
        try:
            from lura_v3.voice import stop_audio_file
            stop_audio_file()
        except Exception:
            pass
        if cancel_pending:
            self._tts_token = None                          # синтез, що ще в ланцюжку, скасовуємо
            self._sq_reset()
    def voice_language(self):
        """Мова розпізнавання — та сама, що вибрана в налаштуваннях програми (uk/ru/en)."""
        lang = str(self.cfg.get("language") or "en").strip().lower()
        return lang if lang in ("uk", "ru", "en") else "en"
    def set_voice_engine(self, engine):
        self.cfg["voice_engine"] = engine; jsave(CFG_P, self.cfg)
        if hasattr(self.settings, "update_voice_ui"): self.settings.update_voice_ui()
        self.update_mic_button()
    def toggle_voice(self):
        """Кнопка мікрофона: почати або припинити запис мовлення."""
        if getattr(self, "_voice_on", False): self.stop_voice()
        else: self.start_voice()
    def update_mic_button(self):
        """Якщо розпізнавання вимкнене — кнопки мікрофона в чаті немає, поле вводу ширше."""
        try:
            show = str(self.cfg.get("voice_engine") or "local") != "off"
            self.mic.setVisible(show)
            if hasattr(self, "body") and hasattr(self, "cw"): self.layout_body()
        except Exception:
            pass
    def start_voice(self):
        if str(self.cfg.get("voice_engine") or "api") == "off":
            self.flash_status(T("Мовлення вимкнене"), 2500); return
        try:
            from lura_v3.voice import VoiceInput
        except Exception as exc:
            self.flash_status(str(exc)[:200], 3000); return
        try:
            transcriber = self.voice_transcriber()
        except Exception as exc:
            self.flash_status(str(exc)[:200], 3000); return
        vi = getattr(self, "_voice", None)
        if vi is None:
            vi = VoiceInput(on_partial=self.on_voice_partial, on_final=self.on_voice_final,
                            on_error=self.on_voice_error, oneshot=False)
            self._voice = vi
        vi.set_transcriber(transcriber)
        vi.lang = self.voice_language()
        try:                      # модель Whisper вантажиться у фоні — поки вантажиться, говорити можна
            if hasattr(transcriber, "warmup"): transcriber.warmup()
        except Exception:
            pass
        if str(self.cfg.get("voice_engine") or "local") == "local":
            try:                  # моделі ще немає — качаємо її самі
                name = str(self.cfg.get("voice_whisper_model") or "large-v3-turbo").strip()
                from lura_v3.voice import WhisperModelManager
                mgr = WhisperModelManager(voice_models_dir(self.cfg))
                if not mgr.find_ready(name): self.download_whisper(name)
            except Exception:
                pass
        thr = float(self.cfg.get("voice_threshold") or 0)
        vi.set_threshold(thr if thr > 0 else None)
        err = vi.start()
        if err:
            self.flash_status(T("Не вдалося відкрити мікрофон") + ": " + str(err)[:160], 4000); return
        self._voice_on = True
        self._voice_span = None; self._voice_prev = self.inp.toPlainText(); self._voice_used = False
        self._voice_max_level = 0.0; self._voice_silent = False; self._voice_started_at = time.time()
        self.mic.accent = True; self.mic.glow = 0.0; self.mic.update()
        self.set_status(T("Слухаю…") + " · " + self.voice_engine_name())
        t = getattr(self, "_voice_timer", None)
        if t is None:
            t = QTimer(self); t.timeout.connect(self.voice_tick); self._voice_timer = t
        t.start(300)
    def stop_voice(self):
        """Припинити запис вручну й розпізнати те, що вже сказали."""
        vi = getattr(self, "_voice", None)
        if vi is None or not getattr(self, "_voice_on", False): return
        audio = vi.stop()
        self._voice_on = False
        self.set_status("")
        self.mic.accent = False; self.mic.glow = 0.0; self.mic.update()
        t = getattr(self, "_voice_timer", None)
        if t is not None: t.stop()
        if not audio:
            self.set_status(""); self.flash_status(T("Нічого не почула"), 2500); return
        self.set_status(T("Розпізнаю…") + " · " + self.voice_engine_name())
        threading.Thread(target=self._voice_transcribe, args=(vi, audio), daemon=True).start()
    def _voice_transcribe(self, vi, audio):
        try:
            text, _lang = vi.transcriber.transcribe(audio, vi.lang)
        except Exception as exc:
            self.on_voice_error(str(exc)); return
        self.on_voice_final(text or "")
    def voice_tick(self):
        vi = getattr(self, "_voice", None)
        if vi is None or not getattr(self, "_voice_on", False): return
        vi.tick()
        try:                      # кнопка світиться тим яскравіше, чим голосніше звук
            lvl = float(vi.level or 0.0)
            if hasattr(self.settings, "thr_slider"): self.settings.thr_slider.set_level(lvl)
            self.mic.glow = min(1.0, lvl * 14.0)
            self.mic.update()
            # якщо мікрофон зовсім мовчить — скажемо про це, а не мовчки чекатимемо
            self._voice_max_level = max(getattr(self, "_voice_max_level", 0.0), lvl)
            if (not getattr(self, "_voice_silent", False) and
                    time.time() - getattr(self, "_voice_started_at", time.time()) > 2.5 and
                    self._voice_max_level < 0.004):
                self._voice_silent = True
                self.set_status(T("Слухаю…") + " · " + T("мікрофон мовчить — перевір пристрій"))
        except Exception:
            pass
        if not vi.recording:      # фраза завершилася сама
            self._voice_on = False
            self.mic.accent = False; self.mic.glow = 0.0; self.mic.update()
            t = getattr(self, "_voice_timer", None)
            if t is not None: t.stop()
    def on_voice_partial(self, text):
        # приходить із робочого потоку — переносимо в головний потік інтерфейсу
        if text: self.bridge.post(lambda: self._voice_merge(text))
    def _voice_merge(self, spoken):
        """Розпізнане мовлення з'являється НОВИМ повідомленням (тьмяним, поки ти говориш), а не в полі вводу."""
        try:
            lab = getattr(self, "_voice_bubble", None)
            if lab is None or getattr(lab, "_sent", False):
                lab = self.add_bubble(str(spoken), "user"); self._voice_bubble = lab
                eff = QGraphicsOpacityEffect(lab); eff.setOpacity(.42); lab.setGraphicsEffect(eff); lab._ghost_eff = eff   # тьмяне
            else:
                self.set_bubble(lab, str(spoken))
            lab._voice_text = str(spoken)
            self._voice_used = True
            self.scroll_bottom()
        except Exception:
            pass
    def _voice_text_changed(self):
        """Користувач пише під час диктовки — стежимо, щоб не затерти його текст."""
        if getattr(self, "_voice_updating", False): return
        try:
            from lura_v3.voice import shift_span
            cur = self.inp.toPlainText()
            prev = getattr(self, "_voice_prev", cur)
            span = getattr(self, "_voice_span", None)
            if span:
                new_span = shift_span(prev, cur, span)
                if new_span is None: self._voice_span = None      # користувач правив сам фрагмент
                else: self._voice_span = new_span
            self._voice_prev = cur
        except Exception:
            pass
    def on_voice_final(self, text):
        self.bridge.post(lambda: self._voice_final_ui(text))
    def on_voice_error(self, message):
        self.bridge.post(lambda: self._voice_error_ui(message))
    def _voice_final_ui(self, text):
        self.set_status("")
        lab = getattr(self, "_voice_bubble", None)
        if not text:
            if lab is not None: self.remove_bubble(lab); self._voice_bubble = None
            self.flash_status(T("Нічого не почула"), 2500); return
        self._voice_merge(text)
        lab = self._voice_bubble
        eff = getattr(lab, "_ghost_eff", None)
        if eff is not None:                                   # договорив — повідомлення стає звичайним (плавно)
            anim = QPropertyAnimation(eff, b"opacity", lab); anim.setDuration(260); anim.setStartValue(eff.opacity()); anim.setEndValue(1.0)
            anim.finished.connect(lambda l=lab: l.setGraphicsEffect(None)); lab._ghost_anim = anim; anim.start()
        lab._sent = True
        if self.cfg.get("voice_autosend", True) and not self.busy:
            QTimer.singleShot(280, lambda t=str(text): self.on_send(override=t))      # відправляємо як звичайне повідомлення
        else:
            self.inp.setPlainText(str(text)); self._voice_bubble = None; self.remove_bubble(lab); self.inp.setFocus()
    def _voice_error_ui(self, message):
        self.set_status("")
        self._voice_on = False
        try:
            self.mic.accent = False; self.mic.glow = 0.0; self.mic.update()
            t = getattr(self, "_voice_timer", None)
            if t is not None: t.stop()
        except Exception: pass
        msg = str(message)
        self.flash_status(T("Розпізнавання не вдалося: ") + msg[:90], 6000)
        if time.time() - getattr(self, "_stt_err_t", 0) > 20 and len(msg) > 60:      # повний текст — у чат, інакше рядок стану його обрізає
            self._stt_err_t = time.time(); self.add_bubble("⚠ " + T("Розпізнавання не вдалося: ") + msg[:600], "lura")
    def calibrate_voice(self):
        """Підібрати поріг гучності за тишею (1,6 секунди)."""
        try:
            from lura_v3.voice import VoiceInput
        except Exception as exc:
            self.flash_status(str(exc)[:200], 3000); return
        self.flash_status(T("Калібрую… говорити не треба"), 3000)
        vi = VoiceInput()
        vi.calibrate_threshold(on_done=lambda thr, err: self.bridge.post(lambda: self._calib_done_ui(thr, err)))
    def _calib_done_ui(self, threshold, error):
        if error or threshold is None:
            self.flash_status(T("Розпізнавання не вдалося: ") + str(error)[:160], 4000); return
        self.cfg["voice_threshold"] = round(float(threshold), 5); jsave(CFG_P, self.cfg)
        try:
            if hasattr(self.settings, "thr_slider"): self.settings.thr_slider.setValue(self.cfg["voice_threshold"])
        except Exception:
            pass
        self.flash_status(T("Поріг підібрано: ") + f"{threshold:.4f}", 4000)
    # ── самоперевірка: мікрофон і рушій розпізнавання
    def _check_result(self, text, ok=True):
        """Показуємо результат перевірки в налаштуваннях і в рядку стану."""
        msg = str(text or "")
        try: voice_log("CHECK: " + msg.replace("\n", " | ")[:400])
        except Exception: pass
        try:
            if hasattr(self.settings, "check_hint"): self.settings.check_hint.setText(msg)
        except Exception: pass
        try: self.flash_status(msg.replace("\n", " · ")[:220], 5000)
        except Exception: pass
    def check_mic(self):
        """Перевірити мікрофон: 2 секунди запису — покажемо, чи чуємо звук."""
        try:
            from lura_v3.voice import Microphone, rms
        except Exception as exc:
            self._check_result(T("Мікрофон недоступний: ") + str(exc)[:180]); return
        self._check_result(T("Записую 2 секунди…"))
        def worker():
            mic = Microphone(); blocks = []; backend = ""; err = ""
            try:
                backend = mic.start(lambda b: blocks.append(b)) or ""
            except Exception as exc:
                err = str(exc)
            if not err:
                t0 = time.time()
                while time.time() - t0 < 2.0:
                    time.sleep(.05)
                try: mic.stop()
                except Exception: pass
            try: peak = max([rms(b) for b in blocks] or [0.0])
            except Exception: peak = 0.0
            self.bridge.post(lambda: self._mic_check_done(backend, err, peak, len(blocks)))
        threading.Thread(target=worker, daemon=True).start()
    def _mic_check_done(self, backend, err, peak, blocks):
        if err:
            self._check_result(T("Мікрофон не відкрився: ") + err[:200]); return
        name = backend or T("невідомо")
        if blocks <= 0:
            self._check_result(T("Мікрофон відкрився (") + name + T("), але звуку не прийшло — перевір пристрій і дозволи мікрофон")); return
        if peak < 0.005:
            self._check_result(T("Мікрофон відкрився (") + name + T("), але тиша — скажи щось у цей момент")); return
        self._check_result(T("Мікрофон працює (") + name + T(") · найгучніше ") + f"{peak:.4f}" + T(" · блоків: ") + str(blocks))
    def check_stt(self):
        """Перевірити рушій розпізнавання: Whisper локально чи API."""
        eng = str(self.cfg.get("voice_engine") or "local")
        if eng == "off":
            self._check_result(T("Розпізнавання вимкнено")); return
        self._check_result(T("Перевіряю рушій розпізнавання…"))
        cfg = dict(self.cfg)
        def worker():
            lines = []
            try:
                if eng == "api":
                    svc = str(cfg.get("voice_api_service") or "openai")
                    key = str(cfg.get("voice_api_key") or "").strip() or (svc_key(cfg, svc) if svc in CLOUD_SERVICES else "")
                    lines.append(T("Сервіс: ") + svc)
                    lines.append(T("Ключ: ") + (T("є") if key else T("не вказано")))
                    tr = self.voice_transcriber()
                    lines.append(T("Модель: ") + str(getattr(tr, "model", "")))
                    if not key and svc != "custom":
                        lines.append(T("Вкажи ключ API — без нього сервіс не відповість"))
                    else:
                        try:                       # справжній пробний запит: ключ, адреса, модель
                            import math as _m
                            tone = [0.2 * _m.sin(2 * _m.pi * 220 * i / 16000) for i in range(16000)]
                            tr.transcribe(tone, "")
                            lines.append(T("Сервіс відповів — розпізнавання працює"))
                        except Exception as exc:
                            lines.append(T("Помилка сервісу: ") + str(exc)[:400])
                else:
                    try:
                        import faster_whisper  # noqa: F401
                        lines.append(T("faster-whisper встановлено"))
                    except Exception:
                        lines.append(T("faster-whisper не встановлено — pip install faster-whisper"))
                    from lura_v3.voice import WhisperModelManager, LocalWhisper
                    name = str(cfg.get("voice_whisper_model") or "large-v3-turbo")
                    mgr = WhisperModelManager(voice_models_dir(cfg))
                    ready = mgr.find_ready(name)
                    lines.append(T("Модель: ") + name + (T(" — готова") if ready else T(" — завантажиться автоматично")))
                    lw = LocalWhisper(model_name=name,
                                      device=str(cfg.get("voice_whisper_device") or "auto"),
                                      compute_type=str(cfg.get("voice_whisper_compute") or "auto"),
                                      model_path=str(cfg.get("voice_whisper_dir") or ""), models_dir=str(voice_models_dir(cfg)))
                    lines.append(lw.describe())
                    if ready:
                        try:
                            lw._load()
                            lines.append(T("Модель завантажилась — все готово"))
                        except Exception as exc:
                            lines.append(T("Помилка моделі: ") + str(exc)[:200])
            except Exception as exc:
                lines.append(T("Помилка перевірки: ") + str(exc)[:200])
            self.bridge.post(lambda: self._check_result("\n".join(lines)))
        threading.Thread(target=worker, daemon=True).start()
    def on_go(self):
        if self.busy: self.stop_generation()
        else: self.on_send()
    def stop_generation(self):
        w = getattr(self, "worker", None)
        if w is not None and w.isRunning(): w.stop_ev.set()
        for ag in (getattr(self.tools, "code_agent", None), getattr(self.tools, "document_agent", None)):
            try: ag.client.cancel_ev.set()
            except Exception: pass
        self.set_status(T("зупиняю…"))
        QTimer.singleShot(4000, lambda: self.on_halted() if self.busy and getattr(self, "worker", None) is w else None)   # якщо запит завис — зупиняємо інтерфейс примусово
    def on_halted(self):
        st = self.stream; plain = (st.get("plain") or "").strip()
        self.hide_typing(); self.set_face_mode("think", False); self.face.talking = False; self.face.typing = False
        self.set_face_thinking(False)
        if plain: self.history.append({"role": "assistant", "content": plain}); self._save_chat()
        self.stream = self.new_stream(); self.busy = False; self.set_status(""); self.flash_status(T("Зупинено"), 2200)
        self.set_face_emotion(self._base_face_name(), 0)
    def templates_mode(self):
        return self.templates is not None and self.cfg.get("provider") == "local" and self.cfg.get("local_backend") == "templates"
    def on_back(self):
        if self.nodes_open: self.close_nodes(None)
        else: self.close_settings()
    def open_nodes(self, tid=None):
        """Плавний перехід із налаштувань у редактор нодів (той самий слайд, що й чат → налаштування)."""
        if self.nodes_page is None or self.nodes_open or self.mode != "chat": return
        tpl = self.templates.get(tid) if tid else None
        tpl = tpl or LN.example_template()
        LN.set_lang(LANG)
        self._apply_nodes_theme(force=True)
        self.nodes_page.retranslate(); self.nodes_page.restyle(); self.nodes_page.load(tpl)
        self._nodes_resize(True); self.nodes_open = True
        self.nsp_anim.stop(); self.nsp_anim.setStartValue(self._nsp); self.nsp_anim.setEndValue(1.0); self.nsp_anim.start()
    def close_nodes(self, tpl=None):
        if not self.nodes_open: return
        try:
            tpl = tpl if isinstance(tpl, dict) else self.nodes_page.to_dict()
            self.templates.upsert(tpl); self.settings.fill_templates()
        except Exception as ex: log_api_error("nodes_save", str(ex), "")
        self.nodes_open = False; self.nsp_anim.stop(); self.nsp_anim.setStartValue(self._nsp); self.nsp_anim.setEndValue(0.0); self.nsp_anim.start()
        self._nodes_resize(False)
    def _apply_nodes_theme(self, force=False):
        now = time.monotonic()
        if not force and now - getattr(self, "_nodes_theme_at", 0) < .08: return
        self._nodes_theme_at = now
        if TH["name"] == "dark":
            bg, panel = "#111013", "#211c22"
            line = QColor(TH["acc"]).darker(190).name()
        else:
            bg = QColor(*TH["bg1"]).darker(104).name()
            panel = QColor(*TH["bg0"]).lighter(150).name()
            line = QColor(panel).lighter(170).name()
        LN.set_theme({"bg": bg, "panel": panel, "fg": TH["fg"], "fg2": TH["fg2"], "acc": TH["acc"], "line": line})
        if self.nodes_page is not None and self.nodes_open:
            self.nodes_page.restyle()
    def _nodes_resize(self, grow):
        """Редактору потрібно більше місця: вікно розширюється, а після виходу повертається до попереднього розміру."""
        try:
            g = self.geometry()
            if grow:
                self._pre_nodes = (g.width(), g.height())
                ag = (QGuiApplication.screenAt(g.center()) or QGuiApplication.primaryScreen()).availableGeometry()
                w = int(min(max(g.width(), 720), ag.width() - 20)); h = int(min(max(g.height(), 580), ag.height() - 20))
                x = min(g.x(), ag.right() - w - 6); y = min(g.y(), ag.bottom() - h - 6)
                self.setGeometry(max(ag.left() + 4, x), max(ag.top() + 4, y), w, h)
            elif self._pre_nodes:
                w, h = self._pre_nodes; self._pre_nodes = None; self.setGeometry(g.x(), g.y(), w, h)
        except Exception as ex: log_api_error("nodes_resize", str(ex), "")
    def delete_template(self, tid):
        if ask_dialog(T("Видалити шаблон") + "?") not in ("yes", "always"): return
        self.templates.remove(tid); self.settings.fill_templates()
    def templ_say(self, text, voice=True):
        text = str(text or "").strip()
        if not text: return
        if voice: self.speak_reply(text)          # раніше в режимі «Шаблони» озвучення не викликалось взагалі
        self.busy = False; self.add_bubble(text, "lura")
        self.history.append({"role": "assistant", "content": text}); self._save_chat(); self.scroll_bottom()
        self._lip_text(text, force=not voice)
        if self.mode == "orb" or not self.isVisible(): self.notify_orb(text)
    # ── ноди: голос, звук, музика, голосові команди
    def templ_speak(self, text):
        self.speak_reply(text, force=True)
    # ── гарячі клавіші: список {keys, action}
    def hk_list(self):
        lst = self.cfg.get("hotkey_list")
        if not isinstance(lst, list):                         # міграція зі старого формату {дія: клавіша}
            old = self.cfg.get("hotkeys") if isinstance(self.cfg.get("hotkeys"), dict) else {}
            lst = [{"keys": v, "action": k} for k, v in old.items() if v]
            self.cfg["hotkey_list"] = lst
        return lst
    def hk_add(self):
        self.hk_list().append({"keys": "", "action": ""}); jsave(CFG_P, self.cfg)
    def hk_del(self, i):
        lst = self.hk_list()
        if 0 <= i < len(lst): lst.pop(i)
        jsave(CFG_P, self.cfg); self.apply_hotkeys()
    def hk_set(self, i, keys=None, action=None):
        lst = self.hk_list()
        if not (0 <= i < len(lst)): return
        if keys is not None:
            lst[i]["keys"] = keys
            if keys:
                for j, b in enumerate(lst):
                    if j != i and b.get("keys") == keys:          # одна комбінація — одна дія
                        b["keys"] = ""; self.flash_status(T("Ця клавіша вже була зайнята — перенесено"), 3000)
                        QTimer.singleShot(0, self.settings.rebuild_hotkeys)
        if action is not None: lst[i]["action"] = action
        jsave(CFG_P, self.cfg); self.apply_hotkeys()
    def set_hotkeys_global(self, v):
        self.cfg["hotkeys_global"] = bool(v); jsave(CFG_P, self.cfg); self.apply_hotkeys()
    def apply_hotkeys(self):
        """Клавіші у вікні (QShortcut) і, за бажанням, глобальні (Windows). Дві системи одну клавішу не ділять."""
        if HK is None: return
        for sc in getattr(self, "_hk_shortcuts", []):
            try: sc.setEnabled(False); sc.setParent(None); sc.deleteLater()
            except Exception: pass
        self._hk_shortcuts = []
        bind = {}                                              # унікальний ключ → (клавіші, дія)
        for n, b in enumerate(self.hk_list()):
            if b.get("keys") and (b.get("action") in HK.BY_ID or str(b.get("action", "")).startswith("plugin:")): bind[f"{n}:{b['action']}"] = (b["keys"], b["action"])
        rest = dict(bind); gh = getattr(self, "_gh", None)
        if self.cfg.get("hotkeys_global") and HK.GlobalHotkeys.supported:
            if gh is None: gh = self._gh = HK.GlobalHotkeys(lambda a: self.bridge.post(lambda: self.run_hotkey(a.split(":", 1)[1])))
            glob = {k: v[0] for k, v in bind.items() if HK.to_win(v[0])}
            gh.start(glob); rest = {k: v for k, v in bind.items() if k not in glob}
            if gh.failed: self.flash_status(T("Не вдалося зайняти клавішу (зайнята іншою програмою): ") + ", ".join(gh.failed), 5000)
        elif gh is not None:
            gh.stop()
        for key, (seq, aid) in rest.items():
            sc = QShortcut(QKeySequence(seq), self); sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
            sc.activated.connect(lambda a=aid: self.run_hotkey(a)); self._hk_shortcuts.append(sc)
    def toggle_flag(self, key):
        v = not bool(self.cfg.get(key)); self.cfg[key] = v; jsave(CFG_P, self.cfg)
        sw = getattr(self.settings, "_switches", {}).get(key)
        if sw is not None: sw.set_on(v)
        if key == "proactive": self.reset_pro()
        return v
    def run_hotkey(self, aid):
        if str(aid).startswith("plugin:"):
            for pid, title, cb, info in self.plugin_hotkey_actions():
                if pid == aid: self.plugins._safe(info, cb); return
            return
        a = HK.BY_ID.get(aid)
        if not a: return
        try:
            typ = a[4]; msg = None
            if typ.startswith("flag:"):
                v = self.toggle_flag(typ[5:]); msg = T(a[1]) + ": " + T("увімкнено" if v else "вимкнено")
            elif aid == "toggle_theme": self.toggle_theme()
            elif aid == "open_music": self.toggle_music_panel()
            elif aid == "music_toggle": self.templ_music("toggle")
            elif aid == "sys_music_toggle": self.templ_music("sys_toggle")
            elif aid == "sys_music_next": self.templ_music("sys_next")
            elif aid == "sys_music_prev": self.templ_music("sys_prev")
            elif aid == "music_next": self.templ_music("next")
            elif aid == "music_prev": self.templ_music("prev")
            elif aid == "open_settings": self.toggle_settings()
            elif aid == "collapse": self.expand() if self.mode == "orb" else self.collapse()
            elif aid == "toggle_agent_mode": self.set_chat_mode("chat" if self.agent_mode() else "agent")
            elif aid == "toggle_window_mode": self.set_window_mode("float" if self._win else "window")
            elif aid == "show_hide":
                if self.isVisible() and not self.isMinimized(): self.hide()
                else: self.show(); self.raise_(); self.activateWindow()
            elif aid == "focus_input":
                if self.mode == "orb": self.expand()
                self.show(); self.raise_(); self.activateWindow(); self.inp.setFocus()
            elif aid == "new_chat": self.new_chat()
            elif aid == "toggle_voice": self.toggle_voice()
            elif aid == "stop_speaking": self.stop_voice_audio()
            elif aid == "laugh": self.templ_laugh("laugh", True)
            elif aid == "toggle_tts":
                on = not bool(self.cfg.get("tts_enabled")); self.set_tts_enabled(on)
                msg = T(a[1]) + ": " + T("увімкнено" if on else "вимкнено")
            elif aid == "toggle_voice_cmds" and self.templates is not None:
                self.templates.voice_off = not self.templates.voice_off; self.templ_voice_sync(self.templates.want_voice())
                msg = T(a[1]) + ": " + T("вимкнено" if self.templates.voice_off else "увімкнено")
            if msg: self.flash_status(msg, 2200)
        except Exception as ex:
            log_api_error("hotkey", f"{aid}: {ex}", "")
    def templ_laugh(self, kind="laugh", voice=True):
        """Нода «Засміятися»: обличчя + (за бажанням) голосовий сміх."""
        lang = self.voice_language(); big, small = LAUGH_TXT.get(lang, LAUGH_TXT["en"])
        text = {"laugh": big, "giggle": small, "belly": big.replace("-", "-") + " " + big}.get(kind, big)
        react = "giggle" if kind == "giggle" else ("laughcry" if kind == "belly" else "laugh")
        if voice and str(self.cfg.get("tts_key") or "").strip():
            self.speak_reply(text, force=True, react=react)
        else:
            self._fv("window.luraReact && window.luraReact(%s, 2200)" % json.dumps(react))
    def templ_play_audio(self, path, volume=100):
        """Власна озвучка користувача: грає звуковий файл (окремий плеєр, не заважає TTS і музиці)."""
        p = Path(str(path or ""))
        if not p.is_file():
            self.flash_status(T("Файл звуку не знайдено: ") + str(p)[:120], 4000); return
        vol = max(0.0, min(1.0, float(volume) / 100.0))
        if QMediaPlayer is not None:
            try:
                pl = QMediaPlayer(self); ao = QAudioOutput(self); ao.setVolume(vol); pl.setAudioOutput(ao)
                pl.setSource(QUrl.fromLocalFile(str(p)))
                pl.durationChanged.connect(lambda d: setattr(self, "_voice_mute_until", time.time() + d / 1000.0 + 0.6))
                pl.errorOccurred.connect(lambda *a, f=str(p): self._play_fallback(f))
                pl.play()
                keep = getattr(self, "_sfx", []); keep.append((pl, ao)); self._sfx = keep[-6:]
                return
            except Exception: pass
        self._play_fallback(str(p))
    def templ_music(self, op, query=""):
        page = getattr(self, "music_page", None)
        if page is None and op not in ("sys_toggle", "sys_next", "sys_prev", "stream"): return
        try:
            if op == "play":
                if query: page.play_matching(query)
                elif page.index >= 0 and page.player: page.player.play()
                else: page.play_matching("")
            elif op == "pause": page.pause()
            elif op == "toggle": page.play_or_pause()
            elif op == "next": page.next()
            elif op == "prev": page.previous()
            elif op == "stop": page.stop()
            elif op == "volume":
                v = max(0.0, min(1.0, float(str(query).replace(",", ".") or 50) / 100.0))
                if page.audio: page.audio.setVolume(v)
            elif op == "add": page.add_paths(str(query).strip().strip('"'), "")
            elif op == "open": self.open_music_panel()
            elif op in ("sys_toggle", "sys_next", "sys_prev"):
                if getattr(self, "_sysmedia", None) is None:
                    from lura_v3.media_control import SystemMedia
                    self._sysmedia = SystemMedia()
                self._sysmedia.key({"sys_toggle": "play_pause", "sys_next": "next", "sys_prev": "prev"}[op])
            elif op == "stream":
                from lura_v3 import media_control as MC
                key, q = MC.resolve_service(query)
                QDesktopServices.openUrl(QUrl(MC.service_url(key, q)))
        except Exception as ex: log_api_error("nodes_music", str(ex), "")
    def voice_store(self):
        if getattr(self, "_vstore", None) is None:
            from lura_v3.voice_commands import CommandStore
            self._vstore = CommandStore(HOME / "voice_commands")
        return self._vstore
    def voice_cmd_names(self):
        try: return self.voice_store().names()
        except Exception: return []
    def voice_cmd_changed(self):
        self._vcmd_retry = 0
        l = getattr(self, "_vcmd", None)
        if l is not None: l.stop()           # наступний тік таймера запустить слухача знову з новими записами
    def voice_cmd_record(self, preset=""):
        from lura_v3.voice_commands import open_dialog
        open_dialog(self, self.voice_store(), T, preset, self.voice_cmd_changed)
    def templ_voice_enable(self, on):
        if self.templates is not None: self.templates.voice_off = not on
        self.templ_voice_sync(bool(on))
    def templ_voice_sync(self, want):
        l = getattr(self, "_vcmd", None)
        if want and (l is None or not l.running):
            if time.time() < getattr(self, "_vcmd_retry", 0): return
            from lura_v3 import voice_commands as vc
            miss = vc.missing_packages()
            if miss:
                self._vcmd_retry = time.time() + 3600
                self.flash_status(T("Для голосових команд встанови: ") + "pip install " + " ".join(miss), 6000); return
            if l is None:
                l = vc.VoiceCommandListener(self.voice_store(), on_phrase=lambda t: self.bridge.post(lambda: self._vcmd_phrase(t)),
                                            on_error=lambda m: self.bridge.post(lambda: self._vcmd_error(m)),
                                            is_muted=lambda: time.time() < getattr(self, "_voice_mute_until", 0))
                self._vcmd = l
            l.start(); self.flash_status(T("Слухаю голосові команди…"), 2500)
        elif not want and l is not None and l.running:
            l.stop()
    def _vcmd_error(self, msg):
        self._vcmd_retry = time.time() + 30
        self.flash_status(T("Голосові команди: ") + str(msg)[:160], 5000)
    def _vcmd_phrase(self, text):
        if not self.templates_mode() or not self.templates: return
        self.add_bubble(text, "user")
        self.touch(); self.scroll_bottom()
        self.templates.handle_voice(text)
    def templ_ask(self, text):
        m = QMessageBox(self); m.setWindowTitle("Lura"); m.setText(str(text))
        m.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        y = m.addButton(T("Так"), QMessageBox.ButtonRole.AcceptRole); m.addButton(T("Ні"), QMessageBox.ButtonRole.RejectRole)
        m.exec(); return m.clickedButton() is y
    def templ_input(self, text):
        from PyQt6.QtWidgets import QInputDialog
        dlg = QInputDialog(self); dlg.setWindowTitle("Lura"); dlg.setLabelText(str(text))
        dlg.setOkButtonText(T("Гаразд")); dlg.setCancelButtonText(T("Скасувати"))
        return dlg.text() if dlg.exec() else None
    def templ_base(self, name):
        self.cfg["face_base"] = str(name); jsave(CFG_P, self.cfg); self.set_face_emotion(self._base_face_name(), 0)
    def templ_confirm(self, cmd):
        for pat in self.cfg.get("allowed_cmds", []):
            if fnmatch.fnmatch(cmd.lower(), str(pat).lower()): return True
        r = ask_dialog(T("Виконати команду") + f": {cmd[:120]}?")
        if r == "always": self.cfg.setdefault("allowed_cmds", []).append(cmd); jsave(CFG_P, self.cfg)
        return r in ("yes", "always")
    def close_settings(self):
        if self.nodes_open: self.close_nodes(None)
        self.settings.commit(); self.settings_open = False; self.sp_anim.stop(); self.sp_anim.setStartValue(self._sp); self.sp_anim.setEndValue(0.0); self.sp_anim.start()
        self.refresh_provider_ui(); self.sync_face_compact()
    def toggle_settings(self): self.close_settings() if self.settings_open else self.open_settings()
    def toggle_menu_panel(self):
        if self.settings_open: self.close_settings()
        if self.menu_open: self.close_menu_panel()
        else: self.open_menu_panel()
    def snapshot_face(self):
        if not self.face_view or not self.face_view.isVisible(): return None
        try:
            pixmap = self.face_view.grab()
            origin = self.face_view.mapToGlobal(QPoint(0, 0))
            return pixmap, QRect(origin, self.face_view.size())
        except Exception: return None
    def toggle_music_panel(self):
        if self.mode == "orb": self.expand()
        if self.settings_open: self.close_settings(); QTimer.singleShot(340, self.open_music_panel); return
        if self.music_open: self.close_music_panel()
        else: self.open_music_panel()
    def open_music_panel(self):
        if self._win:
            if self.menu_open: self.menu_open = False
            self.music_open = True; self._overlay_panels(True); return
        if self.music_open: return
        if self.menu_open:
            self.close_menu_panel(); QTimer.singleShot(390, self.open_music_panel); return
        self.music_open = True
        g = self.geometry(); self._music_base_x = g.x(); target_x = g.x(); target_w = g.width() + MENU_W
        try:
            ag = QGuiApplication.primaryScreen().availableGeometry()
            target_x = max(ag.left(), min(target_x, ag.right() + 1 - target_w))
        except Exception: pass
        target = QRect(target_x, g.y(), target_w, g.height())
        self._music_anim_start = QRect(g); self._music_anim_end = QRect(target)
        self.music_panel.setGeometry(self.menu_w() + self.cw, 0, 0, self.ch)
        self.music_panel.show(); self.music_panel.raise_()
        self.music_anim.stop(); self.music_anim.setStartValue(g); self.music_anim.setEndValue(target); self.music_anim.start()
    def close_music_panel(self):
        if self._win:
            self.music_open = False; self._overlay_panels(True); return
        if not self.music_open: return
        self.music_open = False
        g = self.geometry(); cur = self.music_w(); target_x = getattr(self, "_music_base_x", g.x())
        try:
            ag = QGuiApplication.primaryScreen().availableGeometry()
            target_x = min(target_x, ag.right() + 1 - (g.width() - cur))
            target_x = max(ag.left(), target_x)
        except Exception: pass
        target = QRect(target_x, g.y(), max(1, g.width() - cur), g.height())
        self._music_anim_start = QRect(g); self._music_anim_end = QRect(target)
        self.music_anim.stop(); self.music_anim.setStartValue(g); self.music_anim.setEndValue(target); self.music_anim.start()
    def music_w(self):
        return 0 if self._win else int(getattr(self, "_music_extra", 0) or 0)
    def _music_anim_step(self, rect):
        a, b = self._music_anim_start, self._music_anim_end
        span = b.width() - a.width()
        k = 1.0 if span == 0 else min(1.0, max(0.0, (rect.width() - a.width()) / span))
        self._music_extra = max(0, int(round(MENU_W * k)))
        self.chat_rect = QRect(rect.x() + self.menu_w(), rect.y(), self.cw, self.ch)
        self.layout_body()
    def _music_anim_finished(self):
        self._music_extra = MENU_W if self.music_open else 0
        if not self.music_open:
            self.chat_rect = QRect(self.x() + self.menu_w(), self.y(), self.cw, self.ch)
        self.layout_body()
        if not self.music_open: self.music_panel.hide()
        QTimer.singleShot(0, self.settle_face)

    def menu_w(self):
        """Скільки місця забрала шторка (під час анімації — поступово)."""
        return 0 if self._win else int(getattr(self, "_menu_extra", 0) or 0)
    CAP_H = 34
    WIN_MIN_W = 420
    def _win_geometry(self):
        """Початковий розмір вікна — пів екрана по центру; далі користувач міняє руками, розмір запам'ятовується."""
        scr = QGuiApplication.primaryScreen().availableGeometry()
        g = self.cfg.get("win_geo")
        if isinstance(g, list) and len(g) == 4:
            r = QRect(*[int(v) for v in g])
            if r.width() >= self.WIN_MIN_W and r.height() >= 520 and scr.intersects(r): return r
        w, h = max(self.WIN_MIN_W, int(scr.width() * .5)), max(520, int(scr.height() * .86))
        return QRect(scr.x() + (scr.width() - w) // 2, scr.y() + (scr.height() - h) // 2, w, h)
    def toggle_maximize(self):
        if self.isMaximized(): self.showNormal()
        else: self.showMaximized()
        self.settle_face()
    def _win_widgets(self):
        """Кнопки вікна, краї для ресайзу й затемнення — створюємо лише в режимі «Вікно»."""
        if getattr(self, "caption", None) is None:
            # кнопки вікна — ті самі круглі IconButton, що й решта шапки (налаштування, меню, тема)
            self.cap_min = IconButton("min", self); self.cap_max = IconButton("maxi", self); self.cap_close = IconButton("close", self)
            self.cap_close.danger = True
            for b_, tip, fn in ((self.cap_min, T("Згорнути"), self.showMinimized), (self.cap_max, T("На весь екран"), self.toggle_maximize), (self.cap_close, T("Вийти"), self.quit_app)):
                b_.setFixedSize(30, 30); b_.setToolTip(tip); b_.clicked.connect(fn)
            self.caption = self.cap_close; self.scrim = Scrim(self)
            E = Qt.Edge; self.grips = [EdgeGrip(self, e) for e in (E.LeftEdge, E.RightEdge, E.TopEdge, E.BottomEdge, E.LeftEdge | E.TopEdge,
                                                                    E.RightEdge | E.TopEdge, E.LeftEdge | E.BottomEdge, E.RightEdge | E.BottomEdge)]
    def _win_layout(self):
        """Розставляє кнопки, краї й затемнення (викликається з layout_body)."""
        self._win_widgets(); w, h = self.width(), self.height(); G, C = 5, 12; mx = self.isMaximized()
        y0 = int(lerp(12, 18, getattr(self, "hc", 0.0)))
        for b_, off in ((self.cap_close, 46), (self.cap_max, 82), (self.cap_min, 118)): b_.move(w - off, y0); b_.show()
        self.cap_max.icon_name = "restore" if mx else "maxi"; self.cap_max.setToolTip(T("Повернути розмір") if mx else T("На весь екран")); self.cap_max.update()
        geo = ((0, C, G, h - 2 * C), (w - G, C, G, h - 2 * C), (C, 0, w - 2 * C, G), (C, h - G, w - 2 * C, G),
               (0, 0, C, C), (w - C, 0, C, C), (0, h - C, C, C), (w - C, h - C, C, C))
        for gr, g in zip(self.grips, geo):
            gr.setGeometry(*g); gr.setVisible(not mx); gr.raise_()
        self.scrim.setGeometry(0, 0, w, h)
        self._overlay_panels()
        for b_ in (self.cap_min, self.cap_max, self.cap_close): b_.raise_()
    # ── плеєр / меню поверх чату: затемнення + виїзд збоку
    def _ov_names(self): return ("menu_panel", "music_panel") + tuple(self.__dict__.get("dock_panels", {}))
    def _ov_open(self, name):
        if name.startswith("dock:"): return getattr(self, "dock_open", None) == name
        return bool(self.menu_open if name == "menu_panel" else self.music_open)
    def _ov_left(self, name):
        if name.startswith("dock:"): return self.dock_panels[name].property("dock_side") == "left"
        return name == "menu_panel"
    def _ov_geo(self, name, opened):
        cw, ch = self.width(), self.height(); pw = min(cw, 860 if (name == 'music_panel' and cw >= 1000) else 700); top = 50; left = self._ov_left(name)
        x = (0 if left else cw - pw) if opened else (-pw if left else cw)
        return QRect(x, top, pw, ch - top)
    def open_plugin_dock(self, info, slot, title, factory):
        """Панель плагіна збоку (slot left/right). У «Вікні» — поверх чату; в плаваючому режимі — окреме вікно."""
        if not self._win: return False
        name = f"dock:{info.id}:{slot}:{PL.localized(title, LANG)}"; docks = self.__dict__.setdefault("dock_panels", {})
        if name not in docks:
            fr = QFrame(self); fr.setObjectName("pluginDock"); fr.setProperty("dock_side", "left" if slot == "left" else "right"); fr.hide()
            fr.setStyleSheet(plugin_qss() + f"#pluginDock{{background:{QColor(*TH['bg0'][:3]).name()};border:1px solid {TH['acc']};border-radius:16px}}")
            lay = QVBoxLayout(fr); lay.setContentsMargins(12, 10, 12, 12); lay.setSpacing(8)
            head = QHBoxLayout(); t = QLabel(PL.localized(title, LANG)); t.setObjectName("ctitle"); xb = IconButton("close", fr); xb.setFixedSize(30, 30); xb.setToolTip(T("Закрити"))
            xb.clicked.connect(self.close_plugin_dock); head.addWidget(t, 1); head.addWidget(xb); lay.addLayout(head)
            try: lay.addWidget(factory(fr), 1)
            except Exception as ex: fr.deleteLater(); info.error = f"{type(ex).__name__}: {ex}"; return True
            docks[name] = fr
        self.menu_open = self.music_open = False
        if self.settings_open: self.close_settings()
        self.dock_open = name; self._overlay_panels(True); return True
    def close_plugin_dock(self):
        self.dock_open = None; self._overlay_panels(True)
    def _overlay_panels(self, animate=False):
        """Звичайне вікно: меню/календар і плеєр лежать ПОВЕРХ чату, основний екран затемнюється."""
        if not self._win: return
        self._win_widgets()
        anims = self.__dict__.setdefault("_ov_anims", {})
        any_open = False
        for name in self._ov_names():
            pn = getattr(self, name, None) or self.__dict__.get("dock_panels", {}).get(name)
            if pn is None: continue
            op = self._ov_open(name); any_open |= op
            run = anims.get(name)
            if run is not None and run.state() == QPropertyAnimation.State.Running and not animate: continue    # не заважаємо анімації
            if run is not None: run.stop()
            end = self._ov_geo(name, op)
            if not animate or not self.isVisible():
                pn.setGeometry(end); pn.setVisible(op)
            else:
                if op: pn.setGeometry(self._ov_geo(name, False)); pn.show()
                a = QPropertyAnimation(pn, b"geometry", self); a.setDuration(300); a.setStartValue(pn.geometry()); a.setEndValue(end)
                a.setEasingCurve(QEasingCurve.Type.OutCubic)
                if not op: a.finished.connect(lambda pn=pn, nm=name: pn.hide() if not self._ov_open(nm) else None)
                anims[name] = a; a.start()
        sc = self.scrim; sc.setGeometry(0, 0, self.width(), self.height())
        target = 1.0 if any_open else 0.0
        if abs(sc.getA() - target) > .01 or (any_open != sc.isVisible()):
            old = anims.get("scrim")
            if old is not None: old.stop()
            if any_open: sc.show()
            sa = QPropertyAnimation(sc, b"a", self); sa.setDuration(300 if animate else 1); sa.setStartValue(sc.getA()); sa.setEndValue(target)
            if not any_open: sa.finished.connect(lambda: sc.hide() if not (self.menu_open or self.music_open or getattr(self, "dock_open", None)) else None)
            anims["scrim"] = sa; sa.start()
        sc.raise_()
        for name in self._ov_names():
            pn = getattr(self, name, None) or self.__dict__.get("dock_panels", {}).get(name)
            if pn is not None and pn.isVisible(): pn.raise_()
        for b_ in (self.cap_min, self.cap_max, self.cap_close): b_.raise_()
        for b in (self.b_gear, self.b_menu, self.b_theme):
            if any_open: b.lower()
        # Chromium-віконце лиця — окреме нативне вікно: поверх нього не малюється нічого зі Qt, тому на час панелі ховаємо
        if self.face_view is not None:
            if any_open and self.face_view.isVisible(): self.face_view.hide(); self._face_hid_ov = True
            elif not any_open and getattr(self, "_face_hid_ov", False): self.face_view.show(); self._face_hid_ov = False
    def close_overlays(self):
        self.menu_open = self.music_open = False; self.dock_open = None; self._overlay_panels(True)
    def open_menu_panel(self):
        if self._win:
            if self.music_open: self.music_open = False
            if self.settings_open: self.close_settings()
            self.menu_open = True; self._overlay_panels(True); return
        if self.mode == "orb": self.expand()
        if self.music_open:
            self.close_music_panel(); QTimer.singleShot(390, self.open_menu_panel); return
        if self.menu_open: return
        self.menu_open = True
        self._menu_anim_to(MENU_W)
    def close_menu_panel(self):
        if self._win:
            self.menu_open = False; self._overlay_panels(True); return
        if not self.menu_open: return
        self.menu_open = False
        self._menu_anim_to(0)
    def _menu_anim_to(self, extra):
        """Вікно розкривається вліво на ширину шторки.

        Правий край вікна лишається на місці, чат не зрухається — панель меню
        просто «виповзає» з-за краю вікна, як шторка.
        """
        g = self.geometry()
        cur = self.menu_w()                      # скільки забрала шторка зараз
        base_x = g.x() + cur                     # лівий край чату (без шторки)
        chat_w = max(MIN_W, g.width() - cur)     # ширина самого чату
        nx = base_x - extra
        try:
            ag = QGuiApplication.primaryScreen().availableGeometry()
            nx = max(ag.left(), nx)
        except Exception: pass
        shift = max(0, base_x - nx)              # скільки реально розсунулись
        target = QRect(nx, g.y(), chat_w + shift, g.height())
        self.menu_anim.stop()
        if abs(target.x() - g.x()) < 2 and abs(target.width() - g.width()) < 2:
            self._menu_extra = extra; self.menu_panel.setVisible(extra > 0); self.layout_body(); return
        self._menu_start_x = g.x(); self._menu_end_x = target.x()
        self._menu_extra_start = cur; self._menu_extra_end = extra
        self.menu_anim.setStartValue(QRect(g)); self.menu_anim.setEndValue(target); self.menu_anim.start()
    def _menu_anim_step(self, rect):
        s = getattr(self, "_menu_start_x", rect.x()); e = getattr(self, "_menu_end_x", rect.x())
        span = abs(e - s)
        k = 1.0 if span < 1 else min(1.0, abs(rect.x() - s) / span)
        a = getattr(self, "_menu_extra_start", 0); b = getattr(self, "_menu_extra_end", 0)
        self._menu_extra = max(0, int(round(a + (b - a) * k)))
        self.layout_body()
    def _menu_anim_done(self):
        self.layout_body()
        if not self.menu_open:
            self._menu_extra = 0; self.menu_panel.hide(); self.layout_body()
        QTimer.singleShot(0, self.settle_face)
    # ── побудова інтерфейсу
    def build_ui(self):
        self.body = QWidget(self); self.body.setMouseTracking(True)
        self.chat_page = ChatPage(self.body); self.chat_page.owner = self; self.chat_page.setMouseTracking(True)
        v = QVBoxLayout(self.chat_page); v.setContentsMargins(12, 4, 12, 12); v.setSpacing(8)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.scroll.setMouseTracking(True)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none}"); self.scroll.viewport().setAutoFillBackground(False)
        self.msgs = QWidget(); self.msgs.setObjectName("msgs"); self.msgs.setStyleSheet("#msgs{background:transparent}"); self.mv = QVBoxLayout(self.msgs)
        self.mv.setContentsMargins(4, 26, 4 + self.RIGHT_GAP, 4); self.mv.setSpacing(6); self.mv.addStretch(1); self.scroll.setWidget(self.msgs)
        self.status = QLabel(); self.status.setFixedHeight(16)
        row = QHBoxLayout(); row.setSpacing(6)
        self.inp = Input(); self.inp.setPlaceholderText(T("Напиши мені…")); self.inp.setFixedHeight(44); self.inp.send.connect(self.on_send); self.inp.big_paste.connect(self.on_big_paste); self.inp_hl = SlashHighlighter(self.inp.document(), self)
        self.inp.typed.connect(self.on_user_typing)
        self.inp.textChanged.connect(self._voice_text_changed)   # пишемо під час диктовки — не затираємо
        self.inp.grew.connect(self._on_input_grow)
        self.inp.textChanged.connect(lambda: self.set_face_mode("listen", bool(self.inp.toPlainText().strip())))
        self.eye = IconButton("eye", checkable=True); self.eye.setToolTip(T("Показати Лурі екран разом із повідомленням"))
        self.go = IconButton("send"); self.go.accent = True; self.go.clicked.connect(self.on_go)
        self.attach = IconButton("clip"); self.attach.setToolTip(T("Прикріпити файл")); self.attach.clicked.connect(self.pick_files)
        self.mic = IconButton("mic"); self.mic.setToolTip(T("Говорити голосом")); self.mic.clicked.connect(self.toggle_voice)
        self.attach_bar = AttachBar(); self.attach_bar.removed.connect(self.remove_attachment)
        for b in (self.attach, self.eye, self.mic, self.go): b.setFixedSize(40, 40)
        row.addWidget(self.inp, 1); row.addWidget(self.attach); row.addWidget(self.eye); row.addWidget(self.mic); row.addWidget(self.go)
        self.update_mic_button()
        # рядок розпізнавання мовлення (показується, поки Лура слухає)
        self.mini = MiniPlayer(self); self.mini.b_prev.clicked.connect(lambda: self.templ_music("prev")); self.mini.b_next.clicked.connect(lambda: self.templ_music("next"))
        self.mini.b_play.clicked.connect(lambda: self.templ_music("toggle")); self.mini_t = QTimer(self); self.mini_t.timeout.connect(self.update_mini_player); self.mini_t.start(700)
        v.addWidget(self.mini); v.addWidget(self.scroll, 1); v.addWidget(self.status); v.addWidget(self.attach_bar); v.addLayout(row)
        self.chat_page.fade = Fade(self, self.chat_page); self.chat_page.fade.raise_()
        self.settings = SettingsPage(self, self.body)
        if LN is not None:
            self.nodes_page = LN.NodeEditor(self.body); self.nodes_page.hide(); self.nodes_page.finished.connect(self.close_nodes)
        self.seg = Segmented([T("API-хмара"), T("Локальна")], 0 if self.cfg.get("provider", "cloud") == "cloud" else 1, 28); self.seg.setParent(self.body); self.seg.changed.connect(lambda i: self.set_provider("cloud" if i == 0 else "local"))
        self.seg2 = Segmented([T("Спілкування"), T("Агент")], 1 if self.cfg.get("chat_mode") == "agent" else 0, 28); self.seg2.setParent(self.body)
        self.seg2.changed.connect(lambda i: self.set_chat_mode("agent" if i == 1 else "chat"))
        globals()["AGENT_MODE"] = self.cfg.get("chat_mode") == "agent"
        self.b_back = IconButton("back", self.body); self.b_back.clicked.connect(self.on_back); self.b_back.setToolTip(T("Назад до чату"))
        self.b_close = IconButton("close", self.body); self.b_close.setToolTip(T("Вийти")); self.b_close.clicked.connect(self.quit_app)
        self.b_min = IconButton("min", self.body); self.b_min.setToolTip(T("Згорнути в кружечок")); self.b_min.clicked.connect(self.collapse)
        self.b_gear = IconButton("gear", self.body); self.b_gear.setToolTip(T("Налаштування")); self.b_gear.clicked.connect(self.toggle_settings)
        self.b_menu = IconButton("menu", self.body); self.b_menu.setToolTip(T("Меню — календар і чати")); self.b_menu.clicked.connect(self.toggle_menu_panel)
        self.b_theme = IconButton("sun", self.body); self.b_theme.setToolTip(T("Світла / темна тема")); self.b_theme.clicked.connect(self.toggle_theme)
        for b in (self.b_back, self.b_close, self.b_min, self.b_gear, self.b_menu, self.b_theme): b.setFixedSize(32, 32)
        if QWebEngineView is not None and self.openlura_url:
            self.face_view = QWebEngineView(self); self.face_view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.face_view.setStyleSheet("background: transparent; border: none;")
            self.face_view.page().setBackgroundColor(QColor(0, 0, 0, 0))
            self.face_view.loadFinished.connect(self.openlura_loaded); self.face_view.load(QUrl(self.openlura_url))
            self.face_view.show()
        self.theme_snapshot = ThemeSnapshot(self); self.theme_snapshot.hide()
        self.menu_panel = MenuPanel(self); self.menu_panel.hide()
        self.music_panel = QFrame(self); self.music_panel.setObjectName("musicDrawer"); self.music_panel.hide()
        self.music_layout = QVBoxLayout(self.music_panel); self.music_layout.setContentsMargins(12,10,12,12); self.music_layout.setSpacing(8)
        music_head = QHBoxLayout(); self.music_title = QLabel(T("Музика")); self.music_title.setStyleSheet("font-size:18px;font-weight:700;color:%s;background:transparent" % TH["acc"])
        from lura_v3.music import IconButton as MusicIconButton
        self.music_close = MusicIconButton("close", self.close_music_panel, size=32)
        music_head.addWidget(self.music_title,1); music_head.addWidget(self.music_close); self.music_layout.addLayout(music_head)
        # MusicPage must be parented to the actual drawer. A detached QWidget here
        # kept its default 640x480 geometry and painted an opaque black rectangle
        # over the chat while the top-level window expanded.
        self.music_owner = self.music_panel; self.music_owner.language = LANG
        from lura_v3.music import MusicPage
        self.music_page = MusicPage(self.music_panel, app=self)
        self.music_layout.addWidget(self.music_page,1)
        self._style_music_panel()
        self.skill_popup = QListWidget(self.body); self.skill_popup.hide()
        self.skill_popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.skill_popup.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.skill_popup.setItemDelegate(SkillRowDelegate(self.skill_popup)); self.skill_popup.setMouseTracking(True)
        self.skill_popup.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.skill_popup.setStyleSheet("QListWidget{background:#211c22;border:1px solid %s;border-radius:16px;padding:6px;outline:none} QListWidget::item{border:none;background:transparent} QScrollBar:vertical{width:6px;background:transparent} QScrollBar::handle:vertical{background:rgba(128,128,128,90);border-radius:3px} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}" % TH["acc"])
        self.skill_popup.itemClicked.connect(self.select_chat_skill)
        self.inp.skill_popup = self.skill_popup; self.inp.skill_accept = self.select_chat_skill
        self.inp.textChanged.connect(self.update_skill_suggestions)
        self.music_anim = QPropertyAnimation(self, b"geometry", self); self.music_anim.setDuration(360); self.music_anim.setEasingCurve(QEasingCurve.Type.InOutCubic); self.music_anim.valueChanged.connect(self._music_anim_step); self.music_anim.finished.connect(self._music_anim_finished)
        self.menu_anim = QPropertyAnimation(self, b"geometry", self); self.menu_anim.setDuration(360)
        self.menu_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.menu_anim.valueChanged.connect(self._menu_anim_step)
        self.menu_anim.finished.connect(self._menu_anim_done)
        self.grip = ResizeGrip(self)
        self.refresh_provider_ui(); self.layout_body()
    RIGHT_GAP = 30
    def layout_body(self):
        cw, ch, hc, sp = self.cw, self.ch, self.hc, self._sp
        mw = self.menu_w()                                 # колонка меню: вікно розширене вліво
        self.body.setGeometry(mw, 0, cw, ch); H = int(self.hdr_h()); py = H - 4; ph = max(60, ch - py)
        nsp = getattr(self, "_nsp", 0.0); npg = getattr(self, "nodes_page", None)
        self.chat_page.setGeometry(int(-sp * cw), py, cw, ph); self.settings.setGeometry(int((1 - sp) * cw) + 8 - int(nsp * cw), py, cw - 16, ph)
        self.chat_page.setVisible(sp < .999); self.settings.setVisible(sp > .001 and nsp < .999)
        if npg is not None: npg.setGeometry(int((1 - nsp) * cw) + 8, py, cw - 16, ph); npg.setVisible(nsp > .001)
        if hasattr(self, "music_panel") and self.music_w() > 0:
            self.music_panel.setGeometry(mw + cw, 0, self.music_w(), ch)
            self.music_panel.show(); self.music_panel.raise_()
        if mw > 0:      # панель меню стоїть на місці на екрані; віконний край «відкриває» її зліва
            self.menu_panel.setGeometry(mw - MENU_W, 0, MENU_W, ch)
            self.menu_panel.show(); self.menu_panel.raise_()
        elif self.menu_anim.state() != QPropertyAnimation.State.Running:
            self.menu_panel.hide()
        y = int(lerp(12, 18, hc))
        dx = 36 if self._win else 0                          # у вікні праворуч стоять три кнопки вікна — решту зсуваємо
        for b, off in ((self.b_close, 34), (self.b_min, 70), (self.b_gear, 106 + dx), (self.b_menu, 142 + dx), (self.b_theme, 178 + dx)): b.move(cw - 12 - off, y)
        self.b_theme.setVisible(hc < .5)          # у вузькому вікні сонечко ховаємо — тема міняється в налаштуваннях і гарячою клавішею; self.b_gear.accent = sp > .5
        self.seg.setGeometry(12, 12, 156, 28)                                   # завжди той самий розмір (раніше стискався до ~116 px)
        self.seg.setVisible(hc < .5 and sp < .02)
        if hasattr(self, "seg2"):
            wide = cw >= 640                       # у великому вікні поруч із «хмара/локальна» з'являється «спілкування/агент»
            self.seg2.setGeometry(12 + 156 + 10, 12, 190, 28); self.seg2.setVisible(wide and hc < .5 and sp < .02)
        self.b_back.move(int(lerp(-34, 12, sp)), y); self.b_back.setVisible(sp > .02)
        self.layout_face_view()
        self.grip.setGeometry(cw + mw - GRIP, ch - GRIP, GRIP, GRIP); self.grip.setVisible(not self._win and self.mode == "chat" and self._morph < .02 and not self.menu_open and not self.music_open)
        if self._win:
            self.b_close.hide(); self.b_min.hide(); self._win_layout()
        # Ширину бульбашок обмежуємо завжди — інакше під час перетягування вони лишаються ширшими за чат.
        pm = self.chat_page.layout().contentsMargins(); vw = cw - pm.left() - pm.right()      # ширина в'юпорта чату
        avail = vw - 4 - 4 - self.RIGHT_GAP                      # місце під бульбашки: праворуч завжди лишається вільна смуга RIGHT_GAP px
        wmax = min(int(vw * .76), avail)
        if wmax != getattr(self, "_bubble_w", 0):
            self._bubble_w = wmax
            self._schedule_rewrap()   # переносимо не зараз, а коли вікно зупиниться — інакше лагає
        for lab in self.bubbles + self.cards:
            if getattr(lab, "is_agent", False): lab.fit(avail)
            else: lab.setMaximumWidth(wmax)
        if self.resizing: return            # під час перетягування важкі речі не чіпаємо
        if self.face_view:
            for b in (self.b_back, self.b_close, self.b_min, self.b_gear, self.b_menu, self.b_theme, self.seg, getattr(self, "seg2", None)):
                if b is not None: b.raise_()
        self.grip.raise_()
    def layout_face_view(self):
        if not self.face_view: return
        center = self.face_center_local()
        # Розмір змінюємо лише у спокійному розгорнутому чаті; під час анімацій і перетягування — лише рухаємо.
        # Віконце робимо вищим за шапку, а контент масштабуємо до .9 — лице трохи менше й не обрізається, коли «стрибає».
        if not self.hc and not self.animating() and not self.resizing and self.mode == "chat":
            h_ = max(1, int(self.hdr_h()) - 40)
            # Ширину обмежуємо: у великому вікні віконце лиця на всю ширину = величезна область, яку Chromium перемальовує щокадру (FPS 7–10)
            self._face_view_size = (max(1, min(self.cw - 16, max(320, int(h_ * 2.0)))), h_)
        w, h = self._face_view_size
        g = QRect(round(center.x() - w / 2), round(center.y() - h / 2), w, h)
        if self.face_view.geometry() != g: self.face_view.setGeometry(g)   # без зміни — не рухаємо (інакше лагає)
        self.face_view.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.hc > .5 or self._morph > .001 or self.mode == "orb")
        self.face_view.setVisible(True)
    def openlura_loaded(self, ok):
        self.face_view_ready=bool(ok)
        if not ok: return
        self._web_compact = None
        self.sync_face_compact()
        self.apply_face_palette()
        self._apply_face_emotion(); self._apply_face_mode()
    def _apply_face_emotion(self):
        if not self.face_view or not self.face_view_ready:return
        name,intensity,duration=self._queued_face_emotion
        js=f"window.luraSetEmotion({json.dumps(name)},{float(intensity):.3f},{float(duration):.0f})"
        self.face_view.page().runJavaScript(js)
    def _apply_face_mode(self):
        if not self.face_view or not self.face_view_ready:return
        mode,on=self._queued_face_mode
        call="luraSetThinking" if mode=="think" else "luraSetListening"
        self.face_view.page().runJavaScript(f"window.{call}({str(bool(on)).lower()})")
    def sync_face_compact(self):
        if not self.face_view or not self.face_view_ready: return
        orb = self.mode == "orb"
        compact = orb or self.settings_open or self.cw < 340 or self.ch < 500
        # у кружечку мордашка більша й масштабується разом із розміром кружечка; у чаті — трохи менша, щоб стрибки не обрізались
        scale = clamp(.32 * self.ow / 84, .14, .8) if orb else (.26 if compact else .9)
        if compact == self._web_compact and abs(scale - self._web_scale) < .004: return
        self._web_compact = compact; self._web_scale = scale
        self.face_view.page().runJavaScript(
            f"window.luraSetCompact({str(compact).lower()},{str(orb).lower()});"
            f"var s=document.getElementById('stage');if(s)s.style.transform='scale({scale:.3f})'")
    def _base_face_name(self):
        """Емоція базового стану мордашки. У config.json: "face_base" (happy / warm / calm...)."""
        name = str(self.cfg.get("face_base") or "smile").lower().strip().split(":")[0]
        if name in OPENLURA_FACE_EMOTIONS: return name
        return OPENLURA_EMOTIONS.get(name, "warm")
    def set_face_emotion(self,spec,hold=4):
        self.face.set(spec,hold)
        weights,_=parse_spec(spec)
        chosen=max(weights,key=weights.get) if weights else "neutral"
        raw=spec.split(":")[0].split(",")[0].strip().lower()      # перше слово специфікації...
        name=raw if raw in OPENLURA_EMOTIONS else OPENLURA_EMOTIONS.get(chosen,"calm")   # ...якщо рушій його знає (hurt, cozy, giggle)
        # Відкриті переходи OpenLura не мають різко обрізати попередній вираз.
        # hold=0 означає постійний базовий стан; інакше залишаємо реакцію на заданий час.
        self._queued_face_emotion=(name,.88,max(0,float(hold)*1000))
        if hold <= 0:
            self._queued_face_emotion = (self._base_face_name(), .78, 0)
        self._apply_face_emotion()
        self.apply_face_palette(name)
        self._pal_reset_at = (time.time() + hold) if hold > 0 else 0.0   # після емоції колір повертається до основного рожевого
    def set_face_mode(self,mode,on):
        self._queued_face_mode=(mode,bool(on)); self._apply_face_mode()
    def set_face_thinking(self,on):
        """Поки Лура думає або пише — рушій показує емоцію «thinking» з openlura-engine (та сама, що на фото).
        Коли робота скінчилась — повертаємо базове обличчя."""
        on=bool(on)
        if getattr(self,"_face_thinking",False)==on: return
        self._face_thinking=on
        if on:
            self.face.base_spec="thinking_write"; self.face.set("thinking_write",0)
            if self.face_view and self.face_view_ready:
                self.face_view.page().runJavaScript('window.luraSetEmotion("thinking",0.82,0)')
        else:
            self.face.base_spec="happy"; self.face.set("happy",0)
            if self.face_view and self.face_view_ready:
                self.face_view.page().runJavaScript('window.luraSetEmotion(%s,0.78,0)'%json.dumps(self._base_face_name()))
    def open_lura_folder(self):
        """Відкрити головну папку Лури (чати, файли, пам'ять) у провіднику."""
        try:
            from PyQt6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(HOME)))
        except Exception as ex:
            log_api_error("open_lura_folder", str(ex), "")
    def refresh_provider_ui(self, sync_settings=True):
        provider = self.cfg.get("provider", "cloud")
        self.seg.set_index(0 if provider == "cloud" else 1)
        self.seg.items = [T("API-хмара"), T("Локальна")]; self.seg.update()
        backend = api_provider(self.cfg)
        self.seg.setToolTip(T("Локально: ") + {"llamacpp": "llama.cpp", "lmstudio": "LM Studio", "templates": T("Шаблони")}.get(self.cfg["local_backend"], "llama.cpp") if provider == "local" else ("Google Gemini" if backend == "google" else "OpenRouter"))
        if sync_settings: self.settings.sync()
    def set_sticky(self, text=""):
        self.sticky = str(text or "")
        self.set_status("")
    def remember_session_file(self, path):
        """Пам'ятати файл розмови, щоб Лура могла повернутися до нього й відредагувати."""
        try:
            p = Path(str(path)).expanduser()
            if not p.is_file(): return
            lst = getattr(self, "session_files", None)
            if lst is None: lst = self.session_files = []
            if str(p) not in lst: lst.append(str(p))
            if len(lst) > 60: del lst[:-60]
        except Exception: pass
    def session_files_text(self, limit=12):
        """Список файлів розмови (шлях + тип) — щоб модель знала, що можна редагувати."""
        rows = []; seen = set()
        for p in reversed(getattr(self, "session_files", []) or []):
            key = str(p).lower()
            if key in seen: continue
            seen.add(key)
            path = Path(p)
            rows.append(f"- {path}  ({path.suffix.lstrip('.').lower() or 'файл'})")
            if len(rows) >= limit: break
        return "\n".join(reversed(rows))
    def build_system(self):
        """Build the localized system prompt used by Worker for every API request."""
        prompts = P(lang=LANG) or PROMPTS_FALLBACK.get(LANG, PROMPTS_FALLBACK["uk"])
        persona = str(prompts.get("persona", ""))
        # {emotions} раніше не підставлялось — модель бачила буквальний плейсхолдер і не знала повного списку емоцій
        persona = persona.replace("{emotions}", ", ".join(sorted((set(PRESETS) | set(OPENLURA_FACE_EMOTIONS)) - {"calm"})))
        custom = str(self.cfg.get("custom_prompt") or "").strip()
        if custom:                          # власний промт користувача — окремий блок, модель сприймає його як пряму вказівку
            head = {"uk": "ДОДАТКОВІ ІНСТРУКЦІЇ ВІД КОРИСТУВАЧА (виконуй їх):", "ru": "ДОПОЛНИТЕЛЬНЫЕ ИНСТРУКЦИИ ОТ ПОЛЬЗОВАТЕЛЯ (выполняй их):",
                    "en": "EXTRA INSTRUCTIONS FROM THE USER (follow them):"}.get(LANG, "EXTRA INSTRUCTIONS:")
            persona += "\n\n" + head + "\n" + custom[:6000]
        profile_template = str(prompts.get("profile", ""))
        facts = self.mem.get("facts", {})
        prefs = self.mem.get("prefs", [])
        facts_text = "\n".join([f"- {k}: {v}" for k, v in facts.items()] + [f"- ({T(WEB_CAT_NAME.get(n.get('cat'), 'Інше'))}) {n.get('text', '')}" for n in self.mem.get("notes", []) if isinstance(n, dict)]) or str(prompts.get("misc", {}).get("no_facts", ""))
        prefs_text = "\n".join(f"- {x.get('text', '')}" for x in prefs if isinstance(x, dict)) or str(prompts.get("misc", {}).get("no_prefs", ""))
        reminders = "\n".join(f"- {x.get('text', x)}" for x in self.rem if isinstance(x, (dict, str))) or str(prompts.get("misc", {}).get("no_rems", ""))
        profile = profile_template.format(now=dt.datetime.now().strftime("%Y-%m-%d %H:%M"), os=platform.system(), user=os.environ.get("USERNAME", os.environ.get("USER", "")), facts=facts_text, prefs=prefs_text, pro=self.cfg.get("proactive", True), snd=self.cfg.get("sound", True), cmds=", ".join(self.cfg.get("approved_commands", [])), rem=reminders)
        tool_rules = {
            "uk": "\n\nІНСТРУМЕНТИ: викликай інструмент лише для прямого прохання користувача. Не створюй, не редагуй і не зберігай файли для привітання, звичайної розмови, пояснення або прикладу коду в чаті. Створюй файл лише якщо користувач прямо просить створити/зберегти/згенерувати файл чи документ; редагуй наявний файл лише якщо просить його змінити. Для таких запитів використовуй відповідний інструмент. Не стверджуй про успіх, якщо інструмент не повернув SUCCESS і підтверджений шлях. Якщо змінюється прикріплений PPTX — edit_presentation; DOCX — edit_document; текст/код — edit_text_file або code_project. Не створюй новий документ замість редагування прикріпленого.",
            "ru": "\n\nИНСТРУМЕНТЫ: вызывай инструмент только по прямой просьбе пользователя. Не создавай, не редактируй и не сохраняй файлы для приветствия, обычного разговора, объяснения или примера кода в чате. Создавай файл, только если пользователь прямо просит создать/сохранить/сгенерировать файл или документ; редактируй существующий файл, только если просит его изменить. Для таких запросов используй подходящий инструмент. Не утверждай об успехе, если инструмент не вернул SUCCESS и подтверждённый путь. Если меняется приложенный PPTX — edit_presentation; DOCX — edit_document; текст/код — edit_text_file или code_project. Не создавай новый документ вместо редактирования приложенного.",
            "en": "\n\nTOOLS: call a tool only to fulfill the user's direct request. Do not create, edit, or save files for a greeting, ordinary conversation, explanation, or code example in chat. Create a file only when the user explicitly asks to create/save/generate a file or document; edit an existing file only when asked to change it. Choose the matching tool for those requests. Never claim success unless the tool returns SUCCESS and a confirmed path. For an attached PPTX use edit_presentation; DOCX use edit_document; text/code use edit_text_file or code_project. Do not create a new document instead of editing the attached one."
        }
        tools_rule = tool_rules.get(LANG, tool_rules["uk"])
        if self.agent_mode(): tools_rule += AGENT_RULES.get(LANG, AGENT_RULES["uk"])
        files_text = self.session_files_text()
        # Avoid dumping workspace filenames into every local-model turn; tools can find them when requested.
        ws_text = "" if self.cfg.get("provider") == "local" else workspace_files_text(25)
        if ws_text: tools_rule += "\n\nТВІЙ WORKSPACE (" + str(WORKSPACE) + ") — це лише довідкова наявність файлів. Переглядай, редагуй або створюй файли тільки за прямим проханням користувача:\n" + ws_text
        files_rule = ("\n\nФАЙЛИ ЦЬОГО ЧАТУ — їх можна прочитати й відредагувати (редагування не змінює оригінал, а створює новий файл):\n" + files_text) if files_text else ""
        known, sites = self.mem.get("apps", {}) or {}, self.mem.get("sites", {}) or {}
        known_rule = ""
        if known:
            known_rule += "\n\nЗНАЙОМІ ПРОГРАМИ (ти їх уже відкривала — відкривай знову сама через open_app, без уточнень):\n" + "\n".join(f"- {k} → {v}" for k, v in list(known.items())[:40])
        if sites:
            known_rule += "\n\nЗНАЙОМІ САЙТИ (останні посилання, які ти відкривала — відкривай знову саме їх):\n" + "\n".join(f"- {k} → {v}" for k, v in list(sites.items())[:40])
        files_econ_rule = {
            "uk": "\n\nФАЙЛИ: створюй файл лише на пряме прохання. Його вміст передавай тільки інструменту, а у відповіді коротко підтверди результат.",
            "ru": "\n\nФАЙЛЫ: создавай файл только по прямой просьбе. Его содержимое передавай только инструменту, а в ответе кратко подтверди результат.",
            "en": "\n\nFILES: create a file only on direct request. Pass its contents only to the tool and briefly confirm the result in your reply."
        }.get(LANG, "\n\nФАЙЛИ: створюй файл лише на пряме прохання.")
        memory_rules = {
            "uk": "\n\nПАМ’ЯТЬ ЧАТУ: перед тобою лише останні повідомлення активного чату. Якщо користувач посилається на давніше обговорення, деталь, рішення чи файл, яких не видно, не вгадуй — виклич search_chat_history із коротким точним запитом. Інструмент поверне тільки релевантні уривки з пов’язаними відповідями. Не викликай його без потреби й не копіюй у контекст усю історію.",
            "ru": "\n\nПАМЯТЬ ЧАТА: тебе переданы только последние сообщения активного чата. Если пользователь ссылается на давнее обсуждение, деталь, решение или файл, которых не видно, не угадывай — вызови search_chat_history с коротким точным запросом. Инструмент вернёт только подходящие фрагменты и связанные ответы. Не вызывай его без необходимости и не загружай в контекст всю историю.",
            "en": "\n\nCHAT MEMORY: only recent messages from the active chat are in context. If the user refers to an older discussion, detail, decision, or file that is not visible, do not guess; call search_chat_history with a focused query. It returns a few relevant excerpts and linked replies. Use it only when needed; never load the full history into context.",
        }
        memory_rule = memory_rules.get(LANG, memory_rules["uk"])
        emo_rule = ("\n\nЕМОЦІЇ: починай кожну відповідь з тегу емоції [[назва]] (напр. [[happy]], [[tender]], [[sarcastic]], [[cozy]], [[bored]]) — мордашка має бути живою, не порожньою. "
                    "У довгій відповіді можеш додати другий тег, коли настрій змінюється. Не пиши більше одного тегу на фразі, не пояснюй емоцію словами й не пиши назву емоції в тексті.")
        return "\n\n".join(x for x in (persona, profile, tools_rule, files_econ_rule, memory_rule, emo_rule, files_rule, known_rule, str(prompts.get("lang_rule", ""))) if x)

    def set_status(self, text=""):
        shown = str(text or self.sticky or "")
        self.status_raw = shown
        if not shown or self.mode == "orb":
            self.status.setText("")
            return
        display = f"✦ {T(shown)}"
        if self.status.width() > 60:
            display = QFontMetrics(self.status.font()).elidedText(display, Qt.TextElideMode.ElideRight, self.status.width() - 12)
        self.status.setText(display)

    # Methods used by UI signals and the async worker. Keep these in Lura so startup
    # validates every connected callback instead of failing later on first click.
    def rerender_soon(self):
        QTimer.singleShot(0, self.rerender)
    def rerender(self):
        """Емодзі підвантажились / змінився набір: переносимо текст бульбашок заново. Чат НЕ перебудовуємо з історії —
        інакше щойно надіслане повідомлення (з фото) зникало, бо в історію воно потрапляє лише після відповіді."""
        if not hasattr(self, "bubbles"): return
        self.rewrap_bubbles(restyle=False); self.update()
    def configured(self):
        if self.cfg.get("provider") == "local":
            return True
        service = api_provider(self.cfg)
        if service == "google":
            try: return bool(load_google_keys(self.cfg))
            except RuntimeError: return False
        return bool(svc_key(self.cfg, service))
    def touch(self):
        self.last_touch = time.time(); self.miss_level = 0
    def face_tap(self, x, y):
        """Тап по мордашці як на телефоні: по оку — «ай!» (удруге — дметься), далі «буп» по наростаючій, 20 тапів — злиться."""
        if self.templates_mode() and self.templates.handle_event("touch", "tap"): return
        now = time.time()
        if now - self._tap_t > 3.5: self._taps = 0
        self._tap_t = now; self._taps += 1; n = self._taps
        on_eye = min(math.hypot(x - .29, y - .40), math.hypot(x - .71, y - .40)) < .2
        if n >= 20:
            self._taps = 0
            if not self._fv('window.luraReact("angry",2500)'): self.set_face_emotion("angry", 2.5)
            self._touch_say("overpoke"); return
        if on_eye:
            self._fv(f"window.luraTap({x:.3f},{y:.3f})")
            if not self.face_view_ready: self.set_face_emotion("surprised", .6)
            self._touch_say("eye"); return
        if self._fv(f"window.luraTap({x:.3f},{y:.3f})"): return       # у рушії своя ескалація «буп»
        mood = "angry" if n >= 16 else "irritated" if n >= 10 else "pout" if n >= 6 else "giggle" if n >= 4 else "playful" if n >= 3 else "wink" if n == 2 else random.choice(("surprised", "shy", "playful", "curious"))
        self.set_face_emotion(mood, 1.6)
    def style_bubble(self, label):
        if label is None: return
        if getattr(label, "is_agent", False): label.restyle(); return
        # Keep chat messages visibly framed: user bubbles are painted by Bubble,
        # assistant bubbles use a translucent fill and a thin theme-colored outline.
        if getattr(label, "role", "lura") == "user":
            css = f"QLabel{{color:{TH['ufg'] if isinstance(TH['ufg'], str) else '#ffffff'};background:transparent;border:none;padding:8px 12px}} QLabel a{{color:{TH['acc']}}} pre{{white-space:pre-wrap}} code{{background:rgba(255,255,255,24);border-radius:4px;padding:2px}}"
        else:
            bg = rgba(TH["bub"]) if isinstance(TH.get("bub"), (tuple, list)) else str(TH.get("bub", "rgba(255,255,255,24)"))
            # Рамка повідомлення — колір емоції (TH["border"] оновлюється разом із палітрою).
            if isinstance(TH.get("border"), (tuple, list)): border = rgba((*TH["border"], 165))
            else: border = str(TH.get("border", "rgba(255,255,255,70)"))
            css = f"QLabel{{color:{TH['fg']};background:{bg};border:1px solid {border};border-radius:17px;padding:8px 12px}} QLabel a{{color:{TH['acc']}}} pre{{white-space:pre-wrap}} code{{background:rgba(255,255,255,24);border-radius:4px;padding:2px}}"
        # той самий стиль — не перемальовуємо бульбашку ще раз (економія на довгих чатах)
        if getattr(label, "_lura_css", None) != css:
            label._lura_css = css; label.setStyleSheet(css)
    def _bubble_size(self, label, html, avail):
        """Розмір бульбашки: Qt розкладає текст (мінімум рядків), ми беремо готовий результат.

        Два проходи: спершу міряємо на найширшій можливій ширині — щоб знайти, скільки
        рядків буде і яка найдовша стрічка; потім міряємо ще раз на реальній ширині
        бульбашки — щоб висота точно збігалась із тим, що бачить користувач (текст не обріжеться).
        """
        pad_x, pad_y = 28, 22          # поля бульбашки (12+12 та 8+8) із запасом на рамку
        try: font = label.font()
        except Exception: font = None
        def measure(text_width):
            doc = QTextDocument(); doc.setDocumentMargin(0)
            if font is not None:
                try: doc.setDefaultFont(font)
                except Exception: pass
            doc.setHtml(html)
            doc.setTextWidth(max(40, text_width))      # Qt розкладає текст
            lay = doc.documentLayout()                 # готовий розклад — саме те, що видно користувачу
            maxw = 0.0
            try:
                for i in range(lay.lineCount()):
                    ln = lay.lineAt(i)
                    if ln is not None: maxw = max(maxw, float(ln.naturalTextWidth()))
            except Exception:
                maxw = float(doc.idealWidth())
            return maxw, float(doc.size().height())
        maxw, _ = measure(avail - 24)
        w = int(min(max(maxw + pad_x, 48), avail))
        _, h = measure(w - 24)
        return w, max(int(h) + pad_y, 30)
    def set_bubble(self, label, text, restyle=True):
        if label is None: return
        if getattr(label, "is_agent", False):            # картка агента: markdown-блоки, код із кнопкою «Копіювати»
            label.set_markdown(str(text)); label.fit(int(self.cw * .96))
            if restyle: label.restyle()
            return
        avail = max(140, int(self.cw * .76))
        size = 40 if getattr(label, "big", False) else 20
        # Текст іде в бульбашку як є — переносить Qt, рядків буде якнайменше.
        # Переноси рядків, які користувач натиснув сам (Enter), зберігаються (to_html ставить <br>).
        html = to_html_cached(str(text), size)[0]
        mcmd = re.match(r"^\s*/([\w\-]+)", str(text)) if getattr(label, "role", "") == "user" else None
        if mcmd and mcmd.group(1).lower() in self.command_ids():          # викликаний скіл у бульбашці — кольором емоції Лури
            col = getattr(label, "_cmd_color", None) or self.glow_color().name(); label._cmd_color = col
            html = html.replace("/" + mcmd.group(1), f'<span style="color:{col};font-weight:800">/{mcmd.group(1)}</span>', 1)
        label.setText(html)
        label._doc_cache = None            # текст змінився — розклад треба перерахувати
        label.raw_text = str(text)
        if restyle: self.style_bubble(label)
        label.setWordWrap(True)
        label.setMaximumWidth(avail)
        # Ширина — за готовим текстом (бульбашка облягає текст).
        # Висоту НЕ задаємо: Qt рахує її сам (heightForWidth) під фактичну ширину →
        # текст не обрізається, а рядок у чаті не накривається сусіднім.
        if hasattr(label, "fit_width"):
            w = label.fit_width(avail); h = label.heightForWidth(w)       # міряє сама бульбашка — розмір завжди збігається з малюнком
        else:
            w, h = self._bubble_size(label, html, avail)
        label.setMinimumWidth(min(w, avail))
        label.setMinimumHeight(h)     # страховка: текст лишається видимим навіть якщо розкладка дала менше
        label.updateGeometry()
        if hasattr(label, "row"):
            label.row.adjustSize()
            try: label.row.layout().activate()
            except Exception: pass
    def _schedule_rewrap(self):
        """Перенос робимо не під час перетягування вікна, а коли воно зупинилося — інакше лагає."""
        t = getattr(self, "_rewrap_timer", None)
        if t is None:
            t = QTimer(self); t.setSingleShot(True)
            t.timeout.connect(lambda: self.rewrap_bubbles())
            self._rewrap_timer = t
        t.start(160)      # таймер перезапускається — перенос буде один раз, після зупинки
    def rewrap_bubbles(self, restyle=False):
        """Переносимо текст у бульбашках заново — під нову ширину чату або новий шрифт."""
        for lab in list(self.bubbles):
            raw = getattr(lab, "raw_text", None)
            if raw is None:
                if restyle: self.style_bubble(lab)
                continue
            self.set_bubble(lab, raw, restyle=restyle)

    def fade_in(self, w, dur=240, start=0.0):
        """Плавна поява віджета: замість появи миттємо — повідомлення проявляється.

        Ті самі QGraphicsOpacityEffect + OutCubic, що й для переходу теми.
        Ефект прибирається після анімації — далі віджет малюється як завжди,
        тож ніяких зайвих витрат на малювання.
        """
        if w is None: return
        try:
            eff = QGraphicsOpacityEffect(w); eff.setOpacity(start)
            w.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", w); anim.setDuration(dur)
            anim.setStartValue(start); anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            def _done():
                try:
                    if w is not None and w.graphicsEffect() is eff: w.setGraphicsEffect(None)
                except Exception: pass
            anim.finished.connect(_done)
            anim.start()
            w._fade_anim = anim
        except Exception:
            pass

    def agent_mode(self): return self.cfg.get("chat_mode") == "agent"
    def set_chat_mode(self, mode):
        """«Спілкування» ↔ «Агент». Уже написане лишається як є: вигляд повідомлення визначає прапорець у самій історії."""
        global AGENT_MODE
        mode = "agent" if mode == "agent" else "chat"
        self.cfg["chat_mode"] = mode; AGENT_MODE = mode == "agent"; jsave(CFG_P, self.cfg)
        for sg, i in ((getattr(self, "seg2", None), 1 if mode == "agent" else 0),):
            if sg is not None and sg.idx != i: sg.set_index(i)
        try: self.settings.sync_mode()
        except Exception: pass
        self.flash_status(T("Режим: ") + (T("Агент") if mode == "agent" else T("Спілкування")), 2200)
    def add_bubble(self, text, role="lura", attached_files=None, agent=None, streaming=False):
        if role == "lura":
            text, events = split_tags(str(text))
            if events: self.set_face_emotion(events[-1][1])
        if role == "user": text = strip_voice_hint(text)
        if agent is None: agent = role == "lura" and self.agent_mode()
        if agent and role == "lura" and AV is not None:
            label = AV.AgentBubble(); self.set_bubble(label, str(text))
        else:
            agent = False
            label = Bubble(role); label.big = False
            label.setWordWrap(True); label.setTextFormat(Qt.TextFormat.RichText)
            self.style_bubble(label); self.set_bubble(label, str(text))
        row = QWidget(); layout = QVBoxLayout(row); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(5)
        has_text = bool(str(text or "").strip())
        if role == "user": layout.addStretch(1); layout.addWidget(label, 0, Qt.AlignmentFlag.AlignRight)
        else: layout.addWidget(label, 0, Qt.AlignmentFlag.AlignLeft)
        if not has_text and attached_files and not streaming: label.hide()          # тільки фото/файли — порожньої бульбашки не буде
        align = Qt.AlignmentFlag.AlignRight if role == "user" else Qt.AlignmentFlag.AlignLeft
        # кнопка копіювання — одна на повідомлення, значок без тексту, майже непомітний
        cb = CopyBtn(lambda lab=label: str(getattr(lab, "raw_text", "") or ""), row); layout.addWidget(cb, 0, align); row.copy_btn = cb
        cb.setVisible(has_text and not streaming)
        for path in attached_files or []:
            if Path(path).is_file() and Path(path).stat().st_size > 0:
                if Path(path).suffix.lower() in IMG_EXT:
                    preview = ChatImage(path, row); layout.insertWidget(layout.indexOf(cb), preview, 0, align)
                else:
                    card = FileCard(path, role); card.setMaximumWidth(int(self.cw * .82)); layout.insertWidget(layout.indexOf(cb), card, 0, align)
                    self.cards.append(card); card.row = row
        if role == "user": layout.addStretch(1)
        label.row = row; self.bubbles.append(label)
        if hasattr(self, "mv"):
            self.mv.insertWidget(max(0, self.mv.count() - 1), row)
        if not getattr(self, "_batch_ui", False):
            self.layout_body() if hasattr(self, "body") and hasattr(self, "cw") else None
            if role == "user": self.scroll_bottom()          # своє повідомлення — завжди до низу
            else: self.follow_bottom()                       # відповідь — лише якщо користувач сам не гортає вгору
            self.fade_in(row)          # повідомлення проявляється плавно (при відкритті чату — без анімації)
        return label
    def attach_file_cards_to_bubble(self, label, paths):
        row = getattr(label, "row", None)
        if row is None: return
        layout = row.layout()
        if not isinstance(layout, QVBoxLayout): return
        align = Qt.AlignmentFlag.AlignRight if getattr(label, "role", "lura") == "user" else Qt.AlignmentFlag.AlignLeft
        cb = getattr(row, "copy_btn", None); at = layout.indexOf(cb) if cb is not None else -1
        for path in paths:
            p = Path(path)
            if not p.is_file() or p.stat().st_size <= 0: continue
            if p.suffix.lower() in IMG_EXT: w_ = ChatImage(p, row, 280, 260)
            else:
                w_ = FileCard(p, getattr(label, "role", "lura")); w_.setMaximumWidth(int(self.cw * .82)); self.cards.append(w_); w_.row = row
            if at >= 0: layout.insertWidget(at, w_, 0, align); at += 1
            else: layout.addWidget(w_, 0, align)
        row.adjustSize(); self.follow_bottom()
    def remove_bubble(self, label):
        if label in self.bubbles: self.bubbles.remove(label)
        row = getattr(label, "row", None)
        if row is not None:
            self.cards = [card for card in self.cards if getattr(card, "row", None) is not row]
            row.deleteLater()
        elif label is not None: label.deleteLater()
    def scroll_bottom(self, force=True):
        """Прокрутка до останнього повідомлення. force=True — дія користувача (своє повідомлення, відкриття чату): завжди вниз.
        force=False — стрімінг відповіді: їдемо вниз, лише якщо користувач сам не прогорнув угору (він може читати вище, поки Лура пише)."""
        if not hasattr(self, "scroll"): return
        if force: self._stick = True
        self._hook_scroll()
        if not getattr(self, "_stick", True): self._update_down_btn(); return
        for ms in (0, 40, 120, 300): QTimer.singleShot(ms, self._stick_now)
    def follow_bottom(self): self.scroll_bottom(force=False)
    def _stick_now(self):
        if getattr(self, "_stick", True):
            sb = self.scroll.verticalScrollBar(); self._prog = True; sb.setValue(sb.maximum()); self._prog = False
        self._update_down_btn()
    def _hook_scroll(self):
        if getattr(self, "_scroll_hooked", False): return
        self._scroll_hooked = True; sb = self.scroll.verticalScrollBar(); self._stick = getattr(self, "_stick", True)
        sb.rangeChanged.connect(lambda *_: self._stick_now())
        def moved(v):
            if not getattr(self, "_prog", False): self._stick = v >= sb.maximum() - 6      # користувач гортає вгору → не смикаємо
            self._update_down_btn()
        sb.valueChanged.connect(moved)
        self._chat_filter = _ChatFilter(self); self.scroll.viewport().installEventFilter(self._chat_filter); QApplication.instance().installEventFilter(self._chat_filter)
        self.down_btn = DownBtn(self.scroll.viewport()); self.down_btn.clicked.connect(self.scroll_bottom_smooth); self._place_down_btn()
    def _place_down_btn(self):
        b = getattr(self, "down_btn", None)
        if b is None: return
        vp = self.scroll.viewport(); b.move(max(0, (vp.width() - b.width()) // 2), max(0, vp.height() - b.height() - 10)); b.raise_()
    def _update_down_btn(self):
        b = getattr(self, "down_btn", None)
        if b is None: return
        sb = self.scroll.verticalScrollBar(); b.set_want(sb.maximum() - sb.value() > 140 and not getattr(self, "_prog", False)); self._place_down_btn()
    def scroll_bottom_smooth(self):
        sb = self.scroll.verticalScrollBar(); self._stick = True
        a = getattr(self, "_sb_anim", None)
        if a is None:
            a = QPropertyAnimation(sb, b"value", self); a.setDuration(340); a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(lambda: (setattr(self, "_prog", False), self._stick_now())); self._sb_anim = a
        a.stop(); a.setStartValue(sb.value()); a.setEndValue(sb.maximum()); self._prog = True; a.start()
    def copy_chat_text(self):
        """Весь текст чату — у буфер обміну (хто сказав — перед кожним повідомленням)."""
        who = {"user": T("Ти"), "lura": "Lura"}; out = []
        for lab in self.bubbles:
            t = str(getattr(lab, "raw_text", "") or "").strip()
            if t: out.append(f"{who.get(getattr(lab, 'role', 'lura'), 'Lura')}: {t}")
        QApplication.clipboard().setText("\n\n".join(out)); self.flash_status(T("Чат скопійовано"), 2000)
    def show_typing(self):
        if getattr(self, "typing_row", None) is not None: return
        self.typing = Typing(); self.typing_row = self.typing
        if hasattr(self, "mv"): self.mv.insertWidget(max(0, self.mv.count() - 1), self.typing)
        self.typing.show(); self.follow_bottom()
        self.fade_in(self.typing, dur=200)
    def hide_typing(self):
        widget = getattr(self, "typing_row", None)
        if widget is not None:
            widget.hide(); widget.deleteLater()
        self.typing_row = None; self.typing = None
    def system_turn(self, note, fallback=None):
        if self.busy: return False
        self._fallback = fallback
        self.start_worker(P("svc_mark") + str(note), system=True)
        return True
    def set_font_scale(self, k):
        """Розмір шрифту: чат, поле вводу й підписи міняються одразу; вікно налаштувань і меню — повністю після перезапуску."""
        global FONT_SCALE
        FONT_SCALE = clamp(float(k), .8, 1.8); self.cfg["font_scale"] = round(FONT_SCALE, 2); jsave(CFG_P, self.cfg)
        QApplication.instance().setFont(ufont(14))          # шрифт за замовчуванням — його беруть бульбашки й більшість підписів
        for lab in self.bubbles: lab.setFont(QApplication.instance().font())
        self.apply_theme(); self.layout_body(); self.scroll_bottom(); self.flash_status(T("Розмір шрифту") + f": {round(FONT_SCALE * 100)}%", 1800)
    def apply_theme(self):
        set_theme(self.cfg["theme"]); self.apply_rgb_theme(); QApplication.instance().setStyleSheet(qss())
        self.apply_face_palette(to_base=True)      # тема завжди застосовується з основного рожевого, а не з відтінку минулої емоції
        self.b_theme.icon_name = "sun" if self.cfg["theme"] == "dark" else "moon"
        self.style_input()
        self.inp.setFont(ufont(14)); self.status.setFont(ufont(12)); self.status.setStyleSheet(f"color:{TH['fg2']}")
        self.toast.restyle(); self.settings.restyle()
        self.rewrap_bubbles(restyle=True)      # шрифт/тема змінились — переносимо текст під новий
        self.set_status(""); self.update()
        for w in self.body.findChildren(IconButton): w.update()
    def _on_input_grow(self, h):
        """Поле вводу виросло — розтягуємо й вікно, щоб повідомлення не тіснилися."""
        extra = max(0, int(h) - Input.DEFAULT_HEIGHT)
        if self._win: self._input_extra = 0; return         # у вікні поле росте всередині, вікно не чіпаємо
        if extra == self._input_extra: return
        self._input_extra = extra
        if self.mode != "chat" or self.animating() or self.resizing or self.menu_open: return
        self._set_window_height(self._ch_base + extra)
    def _set_window_height(self, h):
        h = int(clamp(h, MIN_H, MAX_H))
        try:
            ag = QGuiApplication.primaryScreen().availableGeometry()
            g = self.geometry()
            h = int(min(h, g.height() + max(0, g.y() - ag.top())))   # верхній край не виходить за екран
        except Exception: g = self.geometry()
        if abs(g.height() - h) < 2: return
        self.setGeometry(g.x(), g.bottom() - h + 1, g.width(), h)   # нижній край лишається на місці
    def style_input(self):
        self.inp.setStyleSheet(f"QPlainTextEdit{{background:{rgba(TH['inp'])};color:{TH['fg']};border:1px solid {rgba(TH['inpb'])};border-radius:18px;padding:7px 13px}}")

    def apply_rgb_theme(self):
        rgb = [int(clamp(round(v), 0, 255)) for v in self.pc]  # поточний колір панелі (залежить від емоції)
        color = QColor(*rgb);
        accent_color = QColor(color)
        if TH["name"] == "dark":
            hue, sat, val, _ = accent_color.getHsv()
            accent_color = QColor.fromHsv(330 if hue < 0 else hue, max(155, sat), max(220, val))
        accent = accent_color.name()
        TH["acc"] = accent;
        TH["ubub"] = accent
        TH["border"] = tuple(rgb);
        TH["hatch"] = tuple(rgb);
        TH["dlgb"] = accent

        # ДОДАЄМО ОСЬ ЦЕ: примусово прив'язуємо рамку полів вводу до активного кольору емоції/акценту
        TH["inpb"] = (*rgb, 180)  # 180 — це прозорість (альфа-канал), щоб рамка була м'якшою

        TH["btn"] = (*rgb, 35);
        TH["btnh"] = (*rgb, 65)
        if TH["name"] == "dark":
            # Keep surfaces neutral and dark regardless of the face's emotion.
            TH["bg0"] = (0, 0, 0)
            TH["bg1"] = (0, 0, 0)
            TH["dlg"] = "#19191c"
            TH["fg2"] = "#aaa5ab"
            TH["icon"] = (225, 221, 225)
            ar, ag, ab, _ = accent_color.getRgb()
            TH["inpb"] = (ar, ag, ab, 175)
            TH["btn"] = (ar, ag, ab, 68)
            TH["btnh"] = (ar, ag, ab, 112)
            TH["border"] = (ar, ag, ab)
        else:
            TH["bg0"] = tuple(round(255 * .90 + v * .10) for v in rgb);
            TH["bg1"] = tuple(round(255 * .95 + v * .05) for v in rgb)
            TH["dlg"] = QColor(round(255 * .96 + rgb[0] * .04), round(255 * .96 + rgb[1] * .04),
                               round(255 * .96 + rgb[2] * .04)).name()
            TH["fg2"] = QColor(*(round(v * .52 + d * .48) for v, d in zip(rgb, (95, 40, 62)))).name()
            TH["icon"] = tuple(round(v * .55 + d * .45) for v, d in zip(rgb, (92, 42, 66)))
        if getattr(self, "music_page", None):
            self.music_page.set_palette(TH["acc"], TH["bg0"], TH["bg1"], TH["fg"], TH["fg2"])
            self._style_music_panel()
        if getattr(self, "skill_popup", None):
            popup_bg = "#211c22" if TH["name"] == "dark" else QColor(*TH["bg0"]).name()
            self.skill_popup.setStyleSheet(
                f"QListWidget{{background:{popup_bg};border:1px solid {TH['acc']};border-radius:16px;padding:6px;outline:none}}"
                f"QListWidget::item{{border:none;background:transparent}}"
                f"QScrollBar:vertical{{width:6px;background:transparent}} QScrollBar::handle:vertical{{background:rgba(128,128,128,90);border-radius:3px}}"
                f"QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{{height:0}}"
            )
        if getattr(self, "nodes_open", False): self._apply_nodes_theme()
    def _style_music_panel(self):
        if not getattr(self, "music_panel", None): return
        bg = "#000000" if TH["name"] == "dark" else (QColor(*TH["bg0"]).name() if isinstance(TH.get("bg0"), (tuple, list)) else str(TH.get("bg0")))
        self.music_panel.setStyleSheet(f"QFrame#musicDrawer{{background:{bg};border:0;border-top-left-radius:0;border-bottom-left-radius:0;border-top-right-radius:24px;border-bottom-right-radius:0}} QLabel{{color:{TH['fg']};background:transparent}}")
        if getattr(self, "music_title", None): self.music_title.setStyleSheet(f"font-size:18px;font-weight:700;color:{TH['acc']};background:transparent")
        if getattr(self, "music_close", None): self.music_close.update()
    def set_panel_target(self, color):
        to = (color.red(), color.green(), color.blue())
        if max(abs(a - b) for a, b in zip(self.pc, to)) < 1.5:
            self.pa = None      # вже на місці — скасовуємо і стару анімацію, щоб колір не «втік» до попередньої емоції
            return
        self.pa = (time.time(), tuple(self.pc), to)
    def step_panel(self, now):
        """Плавно (≈0.6 с, як і аура мордашки) змінюємо колір усієї панелі за емоцією."""
        if not self.pa: return
        t0, a, b = self.pa; k = clamp((now - t0) / .62, 0, 1); k = k * k * (3 - 2 * k)
        self.pc = [lerp(x, y, k) for x, y in zip(a, b)]
        # Bound expensive child-style updates; the face glow still animates every frame.
        if k >= 1 or now - getattr(self, "_palette_ui_at", 0) >= .075:
            self._palette_ui_at = now
            self.apply_rgb_theme()
        if k >= 1 or now - self._inp_t > .18:
            self._inp_t = now; self.style_input()
            self.status.setStyleSheet(f"color:{TH['fg2']}")   # статус теж кольору емоції, а не зашитий сіро-рожевий
            if self.settings.isVisible(): self.settings.restyle()   # рамки полів і заголовки карток — той самий колір емоції (хована сторінка не торкається)
            for lab in self.bubbles: self.style_bubble(lab)   # рамки повідомлень — теж колір емоції
            if k >= 1: QApplication.instance().setStyleSheet(qss())
        if k >= 1:
            self.pa = None
        self.update()
        # діти малюють колір панелі у своїх paintEvent — без примусового repaint вони
        # лишаються «рожевими» після зміни емоції (бульбашки, календар, сегмент, кнопки)
        for w in (self.seg, self.menu_panel, self.chat_page, self.grip, self.attach_bar,
                  *self.bubbles, *self.cards, self.b_back, self.b_close, self.b_min,
                  self.b_gear, self.b_menu, self.b_theme):
            w.update()
    def apply_face_palette(self, emotion=None, to_base=False):
        if emotion is None and not to_base: emotion = self._queued_face_emotion[0]
        rgb = [int(clamp(int(v), 0, 255)) for v in self.cfg.get("face_rgb", DEFAULT_CFG["face_rgb"])]
        base = QColor(*rgb)      # основний колір — рожевий
        if not to_base and emotion:
            # колір емоції: весело — тепле, сумно — холодне, зло — червоне, здивування — бірюзове
            hue = {"content": 335, "cheerful": 45, "hopeful": 200, "amazed": 190, "touched": 325, "flirty": 320, "grateful": 335,
               "nervous": 210, "yearning": 235, "sassy": 285, "teasing": 300, "sheepish": 345,
               "happy": 330, "warm": 333, "smile": 330, "joy": 40, "playful": 280, "giggle": 45, "delighted": 320,
                   "sparkle": 278, "love": 345, "shy": 336, "tender": 22, "cozy": 28, "proud": 45,
                   "excited": 38, "laugh": 42, "bliss": 328, "relief": 165, "relieved": 165,
                   "sad": 215, "crying": 210, "hurt": 205, "worried": 265, "scared": 262, "fear": 265,
                   "angry": 4, "irritated": 12, "pout": 352, "surprised": 190, "shocked": 185,
                   "thinking": 258, "curious": 235, "focused": 250, "listening": 225, "bored": 215,
                   "confused": 275, "skeptical": 268, "mischievous": 290, "calm": 205, "neutral": 210,
                   "tired": 215, "sleepy": 225, "sleeping": 230, "party": 300}.get(emotion, 330)
            base = QColor.fromHsv(hue, max(115, base.saturation()), max(180, base.value()))   # досить насичено — у світлій темі не тускніє
        self.set_panel_target(base)
        blush = QColor(int(lerp(base.red(), 255, .16)), int(lerp(base.green(), 255, .16)), int(lerp(base.blue(), 255, .16)))
        ink = "#161016" if self.cfg.get("theme") == "light" else "#ffffff"
        if self.face_view and self.face_view_ready:
            self.face_view.page().runJavaScript(f"window.luraSetPalette({json.dumps(base.name())},{json.dumps(blush.name())},{json.dumps(ink)})")
            self.face_view.page().runJavaScript(f"window.luraSetEmotion({json.dumps(self._base_face_name())},0.78,0)")
        self.update()
    def toggle_theme(self): self.set_theme_name("light" if self.cfg["theme"] == "dark" else "dark")
    def set_theme_name(self, n):
        if self.cfg["theme"] == n: return
        snapshot = self.grab()
        self.cfg["theme"] = n; jsave(CFG_P, self.cfg)
        self.pc = [float(v) for v in self.cfg["face_rgb"]]; self.pa = None      # нова тема стартує з чистого рожевого
        self.apply_theme(); self.settings.sync()
        if hasattr(self, "theme_snapshot"): self.theme_snapshot.fade_from(snapshot)
    def set_language(self, language):
        global LANG
        if language not in LANG_NAMES: return
        snapshot = self.grab()                                            # старий вигляд — перехід буде плавним
        LANG = language; self.cfg["language"] = language; jsave(CFG_P, self.cfg)
        self.settings.retranslate(); self.settings.sync()
        self.seg.items = [T("API-хмара"), T("Локальна")]; self.seg.update()
        self.inp.setPlaceholderText(T("Напиши мені…"))
        if hasattr(self, "music_owner"):
            self.music_owner.language = language
            self.music_title.setText(T("Музика"))
            self.music_page.retranslate()
        self.eye.setToolTip({"en":"Include a screenshot with your message", "uk":"Показати Лурі екран разом із повідомленням", "ru":"Приложить снимок экрана к сообщению"}[LANG])
        for button, key in ((self.b_back,"Назад до чату"),(self.b_close,"Вийти"),(self.b_min,"Згорнути в кружечок"),(self.b_gear,"Налаштування"),(self.b_menu,"Меню — календар і чати"),(self.b_theme,"Світла / темна тема")):
            button.setToolTip(T(key))
        self.set_status(getattr(self, "status_raw", ""))
        if hasattr(self, "theme_snapshot"): self.theme_snapshot.fade_from(snapshot)   # як при зміні теми: старий кадр розчиняється
    def set_emoji_set(self, n):
        global EMOJI_SET
        EMOJI_SET = n; self.cfg["emoji_set"] = n; jsave(CFG_P, self.cfg); self.rerender()
    def set_provider(self, name):
        if self.cfg["provider"] == name: return
        if name not in ("cloud", "local"): return
        self.cfg["provider"] = name; jsave(CFG_P, self.cfg); self.refresh_provider_ui(); self.server.ensure()
        self._reinit_agents()
    def set_character(self, name):
        if name not in ("restrained", "lively", "bright"): return
        self.cfg["emotionality"] = name; jsave(CFG_P, self.cfg)
    def set_cloud_provider(self, name):
        if name not in CLOUD_SERVICES: return
        self.cfg["cloud_provider"] = name; jsave(CFG_P, self.cfg)
        self.settings.fill_service_ui(); self.settings.update_groups(); self.refresh_provider_ui(sync_settings=False)
        try:
            if getattr(self, "tools", None): self.tools._sync_agents()
        except Exception as ex: log_api_error("tool", str(ex), "agents")
    def set_backend(self, name):
        if self.cfg["local_backend"] == name: return
        self.cfg["local_backend"] = name; jsave(CFG_P, self.cfg); self.settings.update_groups(); self.refresh_provider_ui(); self.server.ensure()
        self._reinit_agents()
    def _reinit_agents(self):
        """Перепідключити файлових агентів до нового провайдера/моделі."""
        try:
            if getattr(self, "tools", None): self.tools._init_agents()
        except Exception as ex:
            log_api_error("tool", str(ex), "agents")
    def show_memory_web(self):
        """Павутина відкривається у тій самій висувній панелі, де календар і чати."""
        try:
            if not self.menu_open: self.toggle_menu_panel()
            self.menu_panel.set_page("web")
        except Exception as ex: log_api_error("web", str(ex), "")
    def reset_pro(self): self.next_pro = time.time() + random.uniform(self.cfg["proactive_min"], self.cfg["proactive_max"]) * 60
    def build_tray(self):
        pm = QPixmap(64, 64); pm.fill(Qt.GlobalColor.transparent); p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(12, 18, 42)); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(1, 1, 62, 62)
        old = dict(TH); set_theme("dark"); draw_face(p, QPointF(32, 32), .2, Face(), 0); TH.clear(); TH.update(old); p.end()
        self.tray = QSystemTrayIcon(QIcon(pm), self); m = QMenu()
        m.addAction(T("Показати / згорнути"), self.toggle); m.addAction(T("Новий чат"), self.new_chat); m.addAction(T("Пам'ять — павутина"), self.show_memory_web)
        m.addAction(T("Налаштування"), self.open_settings); m.addAction(T("Вийти"), self.quit_app)
        self.tray.setContextMenu(m); self.tray.activated.connect(lambda r: self.toggle() if r == QSystemTrayIcon.ActivationReason.Trigger else None); self.tray.show()
    def own_hwnds(self): return {int(self.winId()), int(self.toast.winId())}

    # ── чати (як у мобільній версії): новий / очистити / видалити / перемкнути
    def _new_chat_id(self): return f"{int(time.time() * 1000):x}-{random.randint(100, 999)}"
    def _chat_id(self): return str(self.cfg.get("chat_id", ""))
    def search_chat_history(self, query, limit=4):
        """Create a temporary message graph and retrieve only relevant old turns."""
        from lura_v3.chat_memory import retrieve_chat_context
        return retrieve_chat_context(self.sessions, self._chat_id(), list(self.history), str(query), int(limit))
    def current_session(self): return next((s for s in self.sessions if s["id"] == self._chat_id()), self.sessions[0])
    def _save_chat(self):
        ses = self.current_session()
        ok = True
        if ses is not None:
            ses["messages"] = list(self.history)          # увесь чат, без обрізання
            if not ses.get("title") or ses["title"] == "Новий чат":
                first = next((m["content"] for m in self.history if m.get("role") == "user"), "")
                if first: ses["title"] = first.strip()[:42]
            ok = jsave(CHATS_P, self.sessions, backup=True)
        ok = jsave(HIST_P, list(self.history)) and ok
        if not ok: self._warn_save()
    def _warn_save(self):
        """Повідомити, що чат не зберегся (найчастіше — скінчилося місце на диску).
        Старі чати при цьому цілі: запис атомарний, плюс є резервна копія .bak."""
        if getattr(self, "_save_warned", False): return
        self._save_warned = True
        msg = T("Не вдалося зберегти чат — скінчилося місце на диску? Уже збережені чати не постраждали.")
        try: self.toast.pop(msg, self.geometry())
        except Exception: pass
        try: self.set_status(T("не вдалося зберегти чат"))
        except Exception: pass
    def check_disk_space(self):
        """Попередити, якщо на диску мало місця — тоді чати можуть не зберігатися."""
        try: free = shutil.disk_usage(str(HOME)).free
        except Exception: return
        if free < 300 * 1024 * 1024:
            msg = T("Мало вільного місця на диску ({n} МБ) — чати можуть не зберігатися.").replace("{n}", str(int(free // (1024 * 1024))))
            try: self.toast.pop(msg, self.geometry())
            except Exception: pass
    def render_history(self):
        # файли, про які йшла мова в цьому чаті — щоб можна було повернутися й відредагувати
        for m in self.history:
            content = str(m.get("content") or "")
            for pth in re.findall(r"\[\[файл:(.+?)\]\]", content):
                self.remember_session_file(pth)
            for pth in re.findall(r"\[(?:attached_file_path|attached_document_path|attached_presentation_path):\s*([^\]]+)\]", content, re.I):
                self.remember_session_file(pth)
        for lab in list(self.bubbles): lab.row.deleteLater()
        self.bubbles = []
        for card in list(self.cards): card.row.deleteLater()
        self.cards = []
        self._batch_ui = True        # весь чат перемальовуємо один раз, а не після кожної бульбашки
        try:
            self._render_history_rows()
        finally:
            self._batch_ui = False
        self.layout_body(); self.scroll_bottom()

    def _render_history_rows(self):
        for m in self.history[-500:]:        # показуємо весь чат (було лише останні 8 — через це після перезапуску здавалося, що повідомлення зникли)
            c = m["content"]
            if m["role"] == "user" and SYS_RE.match(c): continue
            if m["role"] == "assistant":
                files = [p for p in extract_outfiles(c) if Path(p).is_file() and Path(p).stat().st_size > 0]; txt = split_tags(c)[0]
                if txt or files: self.add_bubble(txt, "lura", attached_files=files, agent=bool(m.get("agent")))
                continue
            ui = m.get("ui") if isinstance(m.get("ui"), dict) else None
            if ui is not None:
                file_paths = [pth for pth in ui.get("files", []) if Path(pth).is_file() and Path(pth).stat().st_size > 0]; txt = str(ui.get("text") or "").strip()
            else:
                file_paths = [pth for pth in re.findall(r"\[\[файл:(.+?)\]\]", c) if Path(pth).is_file() and Path(pth).stat().st_size > 0]
                txt = re.sub(r"\s*\[\[файл:.+?\]\]", "", c).strip()
            if txt or file_paths: self.add_bubble(txt, "user", attached_files=file_paths)
    def new_chat(self):
        self._save_chat()
        self.sessions.append({"id": self._new_chat_id(), "title": "Новий чат", "created": time.time(), "messages": []})
        self.load_chat(self.sessions[-1]["id"])
        greet = NEW_CHAT_GREETING.get(LANG, NEW_CHAT_GREETING["uk"])
        self.history.append({"role": "assistant", "content": greet}); self.add_bubble(greet, "lura"); self._save_chat()
        self.flash_status(T("Новий чат"), 2200)
    def clear_chat(self):
        if ask_dialog(T("Очистити чат") + "?") not in ("yes", "always"): return
        self.history = []; self.render_history()
        greet = NEW_CHAT_GREETING.get(LANG, NEW_CHAT_GREETING["uk"])
        self.history.append({"role": "assistant", "content": greet}); self.add_bubble(greet, "lura"); self._save_chat()
        self.flash_status(T("Очистити чат") + " ✓", 2200)
    def delete_chat(self): self.remove_chat(self._chat_id())
    def remove_chat(self, sid):
        """Видалити чат за id. Раніше кнопка × у меню викликала неіснуючий метод (виліт), а load_chat() після
        видалення перезаписував історією видаленого чату інший чат."""
        try:
            if self.busy: self.flash_status(T("зачекай, я ще думаю…"), 2200); return
            idx = next((i for i, s in enumerate(self.sessions) if s["id"] == sid), None)
            if idx is None: return
            if len(self.sessions) <= 1:
                if sid == self._chat_id(): self.clear_chat()
                return
            if ask_dialog(T("Видалити чат") + "?") not in ("yes", "always"): return
            was_current = sid == self._chat_id()
            self.sessions.pop(idx)
            if was_current:
                nxt = self.sessions[max(0, idx - 1)]
                self.cfg["chat_id"] = nxt["id"]; jsave(CFG_P, self.cfg)
                self.history = list(nxt.get("messages", []))
                self.render_history(); self.scroll_bottom()
            jsave(CHATS_P, self.sessions, backup=True); jsave(HIST_P, list(self.history))
            self.flash_status(T("Видалити чат") + " ✓", 2200)
        except Exception as ex:
            log_api_error("remove_chat", str(ex), "")
    def load_chat(self, sid):
        self._save_chat()
        self.cfg["chat_id"] = sid; jsave(CFG_P, self.cfg)
        self.history = list(self.current_session().get("messages", []))
        self.render_history(); self._save_chat(); self.scroll_bottom()

    # ── гладження і торкання мордашки (як у мобільній версії)
    def _face_zone(self, pos):
        """Коло мордашки у локальних координатах; поза ним — звичайне перетягування вікна."""
        if self.mode == "orb": return True
        if self.settings_open or pos.y() >= self.hdr_h() + 30: return False
        fc = self.face_center_local(); return math.hypot(pos.x() - fc.x(), pos.y() - fc.y()) < max(60, self.face_scale() * 110)
    def _fv(self, js):
        """Виконати JS у мордашці OpenLura; False — якщо WebEngine нема (тоді працюємо через set_face_emotion)."""
        if self.face_view is not None and self.face_view_ready:
            try: self.face_view.page().runJavaScript(js); return True
            except Exception: return False
        return False
    def _face_norm(self, gpos):
        """Глобальна точка → координати відносно мордашки (0..1 у колі лиця)."""
        p = self.mapFromGlobal(gpos); fc = self.face_center_local(); r = max(60, self.face_scale() * 110)
        return clamp((p.x() - fc.x()) / (2 * r) + .5, -.4, 1.4), clamp((p.y() - fc.y()) / (2 * r) + .5, -.4, 1.4)
    def _face_look(self, gpos):
        nx, ny = self._face_norm(gpos)
        if not self._fv(f"window.luraLook({(nx - .5) * 2.4:.2f},{(ny - .5) * 2.4:.2f},1.4)"): pass
    def _touch_say(self, kind, hold=0):
        """Коротка репліка на дотик (не частіше, ніж раз на 6 с)."""
        if self.templates_mode() and self.templates.handle_event("touch", kind): return
        if time.time() - self._last_pet < 6: return
        self._last_pet = time.time(); lines = TOUCH_LINES.get(kind, {}).get(LANG) or TOUCH_LINES.get(kind, {}).get("uk") or []
        if not lines: return
        line = random.choice(lines); self.add_bubble(line, "lura")
        self.history.append({"role": "assistant", "content": line})
        self._save_chat(); self.scroll_bottom()
    def _pet_hold(self):
        """Затиснули на мордашці без руху — Лура муркоче (як довге натискання на телефоні)."""
        pet = self._pet
        if pet is None or pet["petting"] or pet["moved"] > 10 or self._press is None or self.mode != "chat": return
        pet["petting"] = True
        if not self._fv("window.luraPet(true)"): self.set_face_emotion("cozy:0.6,happy:0.4", 60)
        self.pet_chat()
    def _pet_end(self):
        if not self._fv("window.luraPet(false)"): self.set_face_emotion("happy", 1.4)
    def _face_swipe(self, dx):
        now = time.time(); self._swipes = [t for t in self._swipes if now - t < 1.5] + [now]
        self._fv(f"window.luraLook({1 if dx > 0 else -1},0,0.5)")
        if len(self._swipes) >= 3:            # три швидкі свайпи → паморочиться голова
            self._swipes = []
            if not self._fv('window.luraSeq([["dizzy",2200],["oops",1100]])'):
                self.set_face_emotion("dizzy", 2.2); QTimer.singleShot(2200, lambda: self.set_face_emotion("oops", 1.1))
            self._touch_say("dizzy")
    def _pet_start(self, gpos):
        self._pet = {"x": gpos.x(), "y": gpos.y(), "lastX": gpos.x(), "lastDx": 0, "turns": 0, "moved": 0.0, "petting": False,
                     "t0": time.time(), "path": 0.0, "lastY": gpos.y(), "tturns": 0, "tdx": 0}
        if self.mode == "chat": QTimer.singleShot(520, self._pet_hold)
    def _pet_move(self, gpos):
        pet = self._pet
        dx = gpos.x() - pet["lastX"]
        if abs(dx) > 4:
            if pet["lastDx"] != 0 and (dx > 0) != (pet["lastDx"] > 0): pet["turns"] += 1
            pet["lastDx"] = dx
        pet["lastX"] = gpos.x()
        pet["moved"] = max(pet["moved"], math.hypot(gpos.x() - pet["x"], gpos.y() - pet["y"]))
        pet["path"] += abs(dx) + abs(gpos.y() - pet["lastY"]); pet["lastY"] = gpos.y()
        self._face_look(gpos)                                    # дивиться за курсором
        if abs(dx) > 3:                                          # лоскіт: багато дрібних рухів туди-сюди
            if pet["tdx"] and (dx > 0) != (pet["tdx"] > 0): pet["tturns"] += 1
            pet["tdx"] = dx
        if not pet["petting"] and pet["tturns"] >= 6 and pet["path"] > 260 and time.time() - pet["t0"] < 1.6:
            pet["tturns"] = 0; pet["path"] = 0.0
            if not self._fv('window.luraReact("giggle",1800)'): self.set_face_emotion("giggle", 1.8)
            self._touch_say("tickle"); return True
        if not pet["petting"] and pet["turns"] >= 2 and 16 < pet["moved"] < 40:
            pet["petting"] = True
            if not self._fv("window.luraPet(true)"): self.set_face_emotion("cozy:0.6,happy:0.4", 5)
            self.pet_chat()
        return pet["petting"]
    def new_stream(self):
        return {"lab": None, "applied": 0, "t": 0.0, "plain": "", "writing": False, "spoken": 0}
    def pet_chat(self):
        if self.templates_mode() and self.templates.handle_event("touch", "pet"): return
        if time.time() - self._last_pet < 7: return          # не частіше, ніж раз на 7 с
        self._last_pet = time.time()
        line = pet_line()
        self.add_bubble(line, "lura")
        self.history.append({"role": "assistant", "content": line})
        self._save_chat(); self.scroll_bottom()
        self.set_face_emotion("shy", 4)

    def _end_plugin_turn(self):
        try:
            if getattr(self, "plugins", None): self.plugins.end_turn()
        except Exception: pass
        self._turn_plugin = None
    def on_reply(self, raw, user_text, system):
        self.hide_typing(); self._end_plugin_turn()
        made = list(getattr(self.tools, "made_files", []) or []); self.tools.made_files = []
        made = [str(Path(p).resolve()) for p in made if Path(p).is_file() and Path(p).stat().st_size > 0]
        for p in made: self.remember_session_file(p)
        if made: raw = (raw or "") + "".join(f"[[файл:{p}]]" for p in made)
        shown = [p for p in dict.fromkeys(str(Path(p).resolve()) for p in getattr(self, "_media_shown", []) if Path(p).is_file())]; self._media_shown = []
        if shown: raw = (raw or "") + "".join(f"[[файл:{p}]]" for p in shown if f"[[файл:{p}]]" not in (raw or ""))
        files = [str(Path(p).resolve()) for p in extract_outfiles(raw) if Path(p).is_file() and Path(p).stat().st_size > 0]
        for p in files: self.remember_session_file(p)
        plain, ev = split_tags(raw); st = self.stream
        plain = humanize_tool_text(re.sub(r"\s*\[\[файл:.+?\]\]", "", plain).strip())
        skipped = any(s.strip().lower() == "skip" for _, s in ev)
        if skipped: ev = [(i, s) for i, s in ev if s.strip().lower() != "skip"]
        if (skipped or (system and not plain)) and not files:
            if st["lab"] is not None: self.remove_bubble(st["lab"])
            self.stream = self.new_stream(); self.busy = False; self.set_status("")
            self.face.typing = False; self.face.talking = False; self.set_face_mode("think", False); self.set_face_thinking(False)
            if not skipped and self._fallback:
                fb = self._fallback; self._fallback = None; self.deliver(*split_tags(fb))
            else:
                self.face.base_spec = "happy"; self.set_face_emotion(self.face.base_spec, 0)
            return
        if "ERROR:" in str(raw) and not files:
            plain = humanize_tool_text(str(raw).strip())
        elif not (plain or "").strip() and files:
            fl = FEEDBACK_LINES.get(LANG, FEEDBACK_LINES["uk"])
            ext = Path(files[-1]).suffix.lower()
            key = {".pptx": "create_presentation", ".docx": "create_document", ".xlsx": "create_spreadsheet", ".md": "create_document", ".txt": "create_document"}.get(ext, "*")
            plain = random.choice(fl.get(key, fl["*"]))
        _lab = st.get("lab"); _ag = bool(getattr(_lab, "is_agent", False)) if _lab is not None else self.agent_mode()
        _um = {"role": "user", "content": user_text}
        if not system and getattr(self, "_pending_ui", None): _um["ui"] = self._pending_ui
        self._pending_ui = None
        self.history += [_um, ({"role": "assistant", "content": raw, "agent": True} if _ag else {"role": "assistant", "content": raw})]
        self._save_chat()
        self.face.typing = False; self.set_face_mode("think", False); self.set_face_thinking(False); self.face.base_spec = "happy"; self._fallback = None
        assistant_bubble = st.get("lab")
        if st["lab"] is not None:
            prev_applied = int(st.get("applied", 0) or 0)      # емоції, що вже показані під час стрімінгу, не повторюємо
            self.set_bubble(st["lab"], plain); st["applied"] = len(ev)
            if ev:
                for _, s in ev[prev_applied:]: self.set_face_emotion(s, 9)
            else:
                guess = local_emotion(plain)          # модель забула тег — підберемо за змістом
                if guess != "neutral": self.set_face_emotion(guess, 9)
                else: self.set_face_emotion(self._base_face_name(), 0)
            self.face.talking = False; self.busy = False; self.set_status(""); self.follow_bottom()
            self._show_copy(st["lab"], plain)
            if st.get("tts_stream") and self.voice_will_speak():
                try: self.sq_feed(plain, True, [v for _, v in (ev or [])])        # вже говорить по реченнях — лише дозвучити хвіст
                except Exception as ex: log_api_error("tts_stream", str(ex), "")
            else: self.speak_reply(plain, emos=[v for _, v in (ev or [])])
            if getattr(self, "plugins", None): self.plugins.emit("reply", plain)
        elif plain:
            assistant_bubble = self.deliver(plain, ev)
            self.speak_reply(plain, emos=[v for _, v in (ev or [])])
            if getattr(self, "plugins", None): self.plugins.emit("reply", plain)
        else:
            self.busy = False; self.set_status(""); self.face.talking = False
        files = [f for f in files if f not in shown]          # картинки, що вже показані в чаті, повторно не вкладаємо
        if assistant_bubble is not None and files:
            self.attach_file_cards_to_bubble(assistant_bubble, files)
        self.stream = self.new_stream()

    # ── анімація генерації картинки: полотно → фото
    def gen_begin(self, args=None):
        if getattr(self, "_gen", None): return
        try: w_ = int((args or {}).get("width") or 1024); h_ = int((args or {}).get("height") or 1024)
        except Exception: w_ = h_ = 1024
        fw, fh = ChatImage.fit_size(w_, h_, 280, 260); fw, fh = max(fw, 160), max(fh, 160)
        ph = GenPlaceholder(fw, fh); row = QWidget(); lay = QVBoxLayout(row); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(ph, 0, Qt.AlignmentFlag.AlignLeft)
        self.hide_typing(); self.mv.insertWidget(max(0, self.mv.count() - 1), row); self._gen = {"row": row, "ph": ph}
        self.fade_in(row); self.follow_bottom(); self.set_face_emotion("focused", 30)
    def gen_finish(self, path, cap=""):
        g = getattr(self, "_gen", None)
        if not g: return
        self._gen = None; ph = g["ph"]; row = g["row"]; pm = QPixmap(str(path))
        if pm.isNull(): row.deleteLater(); self.add_bubble(cap, "lura", attached_files=[path]); return
        fw, fh = ChatImage.fit_size(pm.width(), pm.height(), 280, 260)
        def done():
            try:
                lay = row.layout(); img = ChatImage(path, row, 280, 260); lay.replaceWidget(ph, img); ph.deleteLater()
                if cap and str(cap).strip(): self.add_bubble(cap, "lura")
                self.follow_bottom(); self.set_face_emotion("happy", 5)
            except RuntimeError: pass
        ph.morph_to(path, fw, fh, on_done=done); QTimer.singleShot(60, self.follow_bottom)
        for ms in (160, 320, 560): QTimer.singleShot(ms, self.follow_bottom)
    def gen_cleanup(self):
        """Інструмент завершився без картинки (помилка/скасовано) — полотно плавно зникає."""
        g = getattr(self, "_gen", None)
        if not g: return
        self._gen = None; g["ph"].fail(); row = g["row"]
        eff = QGraphicsOpacityEffect(row); row.setGraphicsEffect(eff); a = QPropertyAnimation(eff, b"opacity", row); a.setDuration(260); a.setStartValue(1.0); a.setEndValue(0.0)
        a.finished.connect(row.deleteLater); a.start(); row._fade = a
    def ask_choice(self, text, options, callback, agent=False):
        """Картка з кнопками прямо в чаті (як у Telegram-боті). callback(index) викликається після натискання."""
        card = ChoiceCard(text, options); row = QWidget(); lay = QVBoxLayout(row); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(card, 0, Qt.AlignmentFlag.AlignLeft)
        self.hide_typing(); self.mv.insertWidget(max(0, self.mv.count() - 1), row); card.row = row; self.fade_in(row); self.follow_bottom()
        card.picked.connect(lambda i: (self.follow_bottom(), callback(i))); self._choice_cards = getattr(self, "_choice_cards", []) + [card]
        self.set_face_emotion("curious", 6); return card
    def ask_file_mode(self, text, files):
        """У режимі «Спілкування» просять створити файл: пропонуємо перейти в «Агент» чи лишитись."""
        t = {"uk": "Щоб створити файл, мені треба режим «Агент». Перейти в нього чи залишитись у спілкуванні?",
             "ru": "Чтобы создать файл, мне нужен режим «Агент». Перейти в него или остаться в общении?",
             "en": "To create a file I need Agent mode. Switch to it or stay in chat?"}.get(LANG, "")
        o = {"uk": ["Перейти в «Агент»", "Залишитись"], "ru": ["Перейти в «Агент»", "Остаться"], "en": ["Switch to Agent", "Stay in chat"]}.get(LANG, ["Switch", "Stay"])
        def pick(i):
            global DENY_FILES
            if i == 0: self.set_chat_mode("agent"); DENY_FILES = False
            else: DENY_FILES = True
            self._file_choice_resume = True; self.attachments = list(files); self.on_send(override=text)
        self.ask_choice(t, o, pick)

    def _show_copy(self, label, text=None):
        """Відповідь дописана — під нею з'являється кнопка копіювання."""
        row = getattr(label, "row", None); cb = getattr(row, "copy_btn", None) if row is not None else None
        if cb is not None: cb.setVisible(bool(str(text if text is not None else getattr(label, "raw_text", "")).strip()))
    def on_user_typing(self):
        """Користувач пише — мордашка слухає: дивиться у бік і не кліпає."""
        try: self.stop_voice_audio()      # якщо Лура ще говорить — перестає
        except Exception: pass
        try: txt = self.inp.toPlainText().strip()
        except Exception: txt = ""
        self.face.listening = bool(txt)
        if txt and not self.busy and not self.face.hold_until:
            self.set_face_emotion(SITUATION_EMOTIONS["user_typing"], 5)
    def command_ids(self):
        """Усі відомі команди виклику (без «/», нижній регістр): скіли-інструкції, плагіни, команди плагінів."""
        out = set()
        try:
            out |= {str(r["id"]).lower() for r in self._skill_catalog()}
            if getattr(self, "plugins", None):
                out |= {c.lower() for c, _n, _d, _i in self.plugins.invocable()}
                out |= {name.lower() for name, _i, _h in self.plugins.all_commands()}
        except Exception: pass
        return out
    def _skill_catalog(self):
        rows = []
        try: folders = sorted(d for d in SKILLS_DIR.iterdir() if d.is_dir())
        except OSError: return rows
        for folder in folders:
            manifest = {}
            try:
                mf = folder / "manifest.json"
                if mf.is_file(): manifest = json.loads(mf.read_text("utf-8"))
            except Exception: manifest = {}
            if (folder / str(manifest.get("entrypoint") or "main.py")).is_file(): continue      # Python-плагін — він у «Налаштування → Плагіни»
            guide = next((folder / name for name in ("SKILL.md", "instructions.md", "README.md") if (folder / name).is_file()), None)
            if not guide and not manifest.get("description"):
                continue
            sid = str(manifest.get("id") or folder.name)
            name = manifest.get("name", sid)
            if isinstance(name, dict): name = name.get(LANG) or name.get("en") or sid
            rows.append({"id": sid, "name": str(name), "folder": folder, "guide": guide, "manifest": manifest})
        return rows
    def update_skill_suggestions(self):
        if not hasattr(self, "skill_popup"): return
        match = re.match(r"^/([^/\s]*)$", self.inp.toPlainText())
        if not match:
            self.skill_popup.hide(); return
        query = match.group(1).casefold()
        rows = [row for row in self._skill_catalog()
                if query in row["id"].casefold() or query in row["name"].casefold()]
        self.skill_popup.clear()
        try:
            for cmd, nm, desc, info_ in (self.plugins.invocable() if getattr(self, "plugins", None) else []):
                if query in cmd.casefold() or query in nm.casefold():
                    rows.append({"id": cmd, "name": nm, "manifest": {"description": desc, "icon": "🧩"}})
        except Exception: pass
        for row in rows:
            item = QListWidgetItem(row["name"])
            item.setData(Qt.ItemDataRole.UserRole, row["id"])
            desc = row["manifest"].get("description", "")
            if isinstance(desc, dict): desc = desc.get(LANG) or desc.get("en") or next(iter(desc.values()), "")
            item.setData(Qt.ItemDataRole.UserRole + 1, " ".join(str(desc).split())[:140])
            item.setData(Qt.ItemDataRole.UserRole + 2, str(row["manifest"].get("icon") or ""))
            item.setSizeHint(QSize(0, SkillRowDelegate.ROW_H))
            self.skill_popup.addItem(item)
        if not rows:
            self.skill_popup.hide(); return
        safe = self.body.rect().adjusted(8, 8, -8, -8)
        if safe.width() < 1 or safe.height() < 1:
            self.skill_popup.hide(); return
        width = min(max(320, self.inp.width()), safe.width())
        height = min(SkillRowDelegate.ROW_H * 4 + 16, SkillRowDelegate.ROW_H * len(rows) + 16, safe.height())
        pos = self.inp.mapTo(self.body, QPoint(0, 0))
        x = max(safe.left(), min(pos.x(), safe.right() - width + 1))
        above = pos.y() - safe.top() - 8
        if above >= min(height, 90): y = pos.y() - height - 8
        else: y = min(safe.bottom() - height + 1, pos.y() + self.inp.height() + 8)
        self.skill_popup.setGeometry(x, max(safe.top(), y), width, height)
        self.skill_popup.setCurrentRow(0)
        self.skill_popup.show(); self.skill_popup.raise_()
    def _choose_chat_skill(self):
        self._pending_skill_text = self.inp.toPlainText().strip()
        self.inp.setPlainText("/")
        self.inp.setFocus()
        self.update_skill_suggestions()
    def select_chat_skill(self, item=None):
        if item is None:
            item = self.skill_popup.currentItem() if hasattr(self, "skill_popup") else None
        if item is None: return
        sid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        pending = str(getattr(self, "_pending_skill_text", "") or "")
        self._pending_skill_text = ""
        self.skill_popup.hide()
        self.inp.setPlainText(f"/{sid} " + pending)
        self.inp.moveCursor(QTextCursor.MoveOperation.End)
        self.inp.setFocus()
    def _skill_context(self, text):
        ids = []
        match = re.match(r"^/([a-zA-Z0-9_-]+)(?:\s+|$)", text or "")
        if match:
            sid = match.group(1)
            row = next((row for row in self._skill_catalog() if row["id"] == sid), None)
            if row:
                ids.append(row)
                text = text[match.end():]
        blocks = []
        for row in ids:
            guide = row["guide"]
            content = guide.read_text("utf-8")[:24000] if guide else str(row["manifest"].get("description", ""))
            blocks.append(f"<attached_skill id={row['id']} name={row['name']}>\n{content}\n</attached_skill>")
        return text, ("\n\nUse this attached skill for the user's request:\n" + "\n\n".join(blocks) if blocks else "")
    def on_send(self, *_, override=None):
        if self.busy: return
        text = (str(override).strip() if override is not None else self.inp.toPlainText().strip()); files = list(self.attachments)
        ghost = getattr(self, "_voice_bubble", None) if override is not None else None
        if not text and not files and not self.eye.isChecked(): return
        if self.busy:
            self.set_status(T("зачекай, я ще думаю…")); return
        if override is None: self.inp.clear(); self.inp.reset_height()
        self.touch(); self._user_touched = True; self.face.listening = False
        self.attachments.clear(); self.attach_bar.set_files([])
        global DENY_FILES
        if not getattr(self, "_file_choice_resume", False): DENY_FILES = False
        self._pending_ui = {"text": text, "files": [str(Path(p).resolve()) for p in files]}
        if ghost is not None: self._voice_bubble = None          # повідомлення від голосу вже в чаті — удруге не додаємо
        elif getattr(self, "_file_choice_resume", False): pass     # бульбашка вже є — це продовження після вибору кнопки
        elif text or files: self.add_bubble(text, "user", attached_files=files)
        if (text and not self.agent_mode() and not getattr(self, "_file_choice_resume", False) and not self.templates_mode()
                and self.configured() and FILE_REQUEST_RE.search(text)):
            self.ask_file_mode(text, files); return
        self._file_choice_resume = False
        if (self.cfg.get("provider") == "local" and not files and
                re.fullmatch(r"(?:привіт|вітаю|добрий день|доброго ранку|добрий вечір|привет|здравствуй|добрый день|доброе утро|добрый вечер|hi|hello|hey)[!. ,]*", text, re.I)):
            g = startup_greeting(LANG); self.add_bubble(g, "lura"); self.speak_reply(g)
            self.set_face_emotion("happy", 3)
            return
        if text and not files and not self.templates_mode():
            try:
                from lura_v3.calculator import looks_like_math, safe_calculate
                if looks_like_math(text):                # повідомлення — просто вираз: рахуємо миттєво, без моделі
                    r = safe_calculate(text)
                    if not r.startswith("ERROR"):
                        ans = "= " + r.replace("\n", "\n= "); self.add_bubble(ans, "lura"); self.speak_reply(ans)
                        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": ans}]; self._save_chat(); return
            except Exception: pass
        if self.templates_mode():            # Лура без ШІ: відповідають шаблони
            if not self.templates.handle_message(text, detect_user_emotion):
                self.set_face_emotion("curious", 3); self.add_bubble(T("Я ще не знаю, що на це відповісти. Додай шаблон: налаштування → Шаблони."), "lura")
            return
        if not self.configured():
            self.set_face_emotion(local_emotion(text or "файл"), 4)
            self.add_bubble(T("Я відреагувала настрієм офлайн. Для текстової відповіді під'єднай модель у налаштуваннях."), "lura")
            return
        if text and not files and getattr(self, "plugins", None):
            hit = self.plugins.find_command(text)
            if hit:                                       # /команда плагіна — без звернення до моделі
                info, cb, args_ = hit
                if override is None: self.inp.clear(); self.inp.reset_height()
                self.add_bubble(text, "user")
                def run_cmd(cb=cb, args_=args_, info=info, text=text):
                    try: res = cb(args_)
                    except Exception as ex: res = f"{type(ex).__name__}: {ex}"; info.logs.append(res)
                    if res: self.bridge.post(lambda r=str(res): (self.add_bubble(r, "lura"), self.history.extend([{"role": "user", "content": text}, {"role": "assistant", "content": r}])))
                threading.Thread(target=run_cmd, daemon=True).start(); return
        if text and getattr(self, "plugins", None): self.plugins.emit("message", text)
        screen_req = bool(text) and wants_screen(text); eye_on = self.eye.isChecked()
        self._screen_user_asked = bool(screen_req or eye_on)     # інструмент look_at_screen знає, що користувач сам просив
        if screen_req or eye_on:                     # «подивись на екран» словами — те саме, що кнопка ока
            refuse = self.screen_refusal(screen_req, eye_on)
            if refuse:
                self.eye.setChecked(False); self.set_face_emotion("curious", 3); self.add_bubble(refuse, "lura")
                self.history += [{"role": "user", "content": text or T("[екран]")}, {"role": "assistant", "content": refuse}]; self._save_chat(); return
            self._shot_now = True
        inv = self.plugins.match_invoke(text) if (text and getattr(self, "plugins", None)) else None
        if inv:
            info_, rest_ = inv; self.plugins.begin_turn(info_); self._turn_plugin = info_
            skill_text, skill_context = (rest_ or text), (f"\n\nThe user invoked the «{info_.title(LANG)}» skill with the command /{self.plugins.effective_command(info_)}. "
                                                         f"Fulfil the request with its tools ({', '.join(info_.tools)}): {rest_ or '—'}")
        else:
            skill_text, skill_context = self._skill_context(text)
        span = getattr(self, "_voice_span", None)
        if (span and span[1] > span[0]) or getattr(self, "_voice_used", False):       # у повідомленні справді є розпізнане мовлення
            # повідомлення було проговорене голосом — кажемо моделі, щоб вона знала, що це усне мовлення
            prepared_hint = ("[Користувач проговорив це голосом — це дослівно те, що він сказав усно. "
                             "Спілкуйся так, наче він це промовив вголос.]\n\n")
        else:
            prepared_hint = ""
        self._voice_used = False; self._voice_span = None; self._voice_prev = ""
        self._voice_updating = False
        prepared, images = self.prepare_attachments(skill_text, files)
        prepared = (prepared or "") + skill_context
        image_paths = [p for p in files if p.suffix.lower() in IMG_EXT]
        if image_paths:
            prepared += "\n\n" + "\n".join(f"[[файл:{p.resolve()}]]" for p in image_paths)
        audio_paths = [p for p in files if p.suffix.lower() in {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus"}]
        if audio_paths:
            prepared += "\n\nПрикріплені аудіофайли (повні шляхи):\n" + "\n".join(str(p.resolve()) for p in audio_paths)
            if image_paths:
                prepared += "\nФото також прикріплене; якщо користувач просить додати цю музику до плеєра, використовуй перше фото як cover_path інструмента music_add."
        if self.eye.isChecked() or getattr(self, "_shot_now", False):             # знімок екрана — кнопкою ока або словами
            try:
                shot = self.grab_screen()[0]; images = list(images) + [shot]
                if not (prepared or "").strip(): prepared = T("Ось мій екран:")
            except Exception as ex: log_api_error("screenshot", str(ex), "")
            self.eye.setChecked(False); self._shot_now = False
        self.start_worker((prepared_hint + (prepared or " ")).strip(), images, user_request=skill_text)

    def prepare_attachments(self, text, files):
        images = []
        for path in files:
            ext = path.suffix.lower()
            self.remember_session_file(path)     # файл лишається в пам'яті розмови — можна повернутися й відредагувати
            if ext in IMG_EXT and len(images) < 4:
                data = read_image_data_url(path)
                if data: images.append(data); continue
            content = read_file_content(path)
            if ext == ".pptx":
                text = (text or "") + f"\n\n[attached_presentation_path: {path.resolve()}]\n" + ((content or "")[:30000])
            elif ext == ".docx":
                text = (text or "") + f"\n\n[attached_document_path: {path.resolve()}]\n" + ((content or "")[:30000])
            elif ext == ".xlsx":
                text = (text or "") + f"\n\n[attached_file_path: {path.resolve()}]\n" + ((content or "")[:30000])
            elif content is not None:
                text = (text or "") + f"\n\n[файл: {path.name}]\n{content}"
            else:
                text = (text or "") + f"\n[[файл:{path}]]"
        return text, images

    def start_worker(self, text, images=None, system=False, user_request=None):
        if self.templates_mode(): self.busy = False; return        # у режимі «Шаблони» моделі немає
        self.busy = True; self.stream = self.new_stream(); self.face.typing = True; self.face.talking = False
        self.set_face_mode("listen", False); self.set_face_mode("think", True); self.set_face_thinking(True); self.set_status(T("думаю…"))
        if self.mode == "chat": self.show_typing()
        images = images or []
        if images:
            content = [{"type": "text", "text": text or T("Ось файли:")}]
            for data in images:
                content.append({"type": "image_url", "image_url": {"url": data if data.startswith("data:") else "data:image/jpeg;base64," + data}})
        else:
            content = text
        worker = Worker(self, list(self.history), content, user_request=user_request)
        worker.status.connect(self.set_status); worker.delta.connect(self.on_delta); worker.newround.connect(self.on_newround)
        worker.ok.connect(lambda result: self.on_reply(result, text, system)); worker.err.connect(lambda error: self.on_error(error, system))
        worker.halted.connect(self.on_halted)
        for ag in (getattr(self.tools, "code_agent", None), getattr(self.tools, "document_agent", None)):
            try: ag.client.cancel_ev.clear()
            except Exception: pass
        self.worker = worker; worker.start()

    def on_newround(self):
        state = self.stream
        if state.get("lab") is not None and state.get("plain"):
            self.set_bubble(state["lab"], state["plain"])
        self.stream = self.new_stream()
        if self.mode == "chat": self.show_typing()

    def on_delta(self, raw):
        plain, _events = partial_plain(raw); state = self.stream
        # Перший же текст → Лура вже не «думає», а «пише»: прибираємо pose з поглядом угору й рухаємо ротом.
        if plain and not state.get("writing"):
            state["writing"] = True; self.set_face_mode("think", False); self.face.talking = True
            if self.voice_will_speak() and self.mode != "orb": self._sq_reset()                     # нова відповідь — нова черга
        if plain and self.voice_will_speak():
            try: self.sq_feed(plain, False, [v for _, v in (_events or [])])
            except Exception as ex: log_api_error("tts_stream", str(ex), "")
        # Емоція з тегу [[...]] показується відразу, а не лише в кінці відповіді.
        done = int(state.get("applied", 0) or 0)
        if _events and len(_events) > done:
            state["applied"] = len(_events); self.set_face_emotion(_events[-1][1], 9)
        if plain and self.face_view and self.face_view_ready and not self.voice_will_speak():
            sp = int(state.get("spoken", 0) or 0)
            if len(plain) > sp:
                self.face_view.page().runJavaScript(f"window.luraSpeak({json.dumps(plain[sp:sp + 160])})"); state["spoken"] = min(len(plain), sp + 160)
        if self.mode != "chat": return
        if state.get("lab") is None:
            if not plain: return
            self.hide_typing(); state["lab"] = self.add_bubble("", "lura", streaming=True)
        state["plain"] = plain
        now = time.time()
        if now - state.get("t", 0) > .04:
            self.set_bubble(state["lab"], plain); state["t"] = now; self.follow_bottom()

    def on_error(self, msg, system):
        self._end_plugin_turn(); msg0 = msg
        low_ = str(msg).lower()
        if (any(k in low_ for k in ("image", "vision", "multimodal", "image_url", "does not support")) and
                any(k in low_ for k in ("support", "unsupported", "invalid", "not allowed", "cannot", "can't", "only text"))) and \
                any(k in low_ for k in ("image", "vision", "multimodal")):
            self.hide_typing(); self.busy = False; self.face.typing = False; self.face.talking = False; self.set_status("")
            self.set_face_emotion("curious", 3)
            self.add_bubble(T("Моя модель не вміє бачити зображення, тому подивитися на екран я не можу. Обери модель з позначкою 👁 або окрему модель зору в налаштуваннях."), "lura"); return
        self.hide_typing(); self.busy = False; self.face.typing = False; self.face.talking = False; self.set_face_mode("think",False)
        self.set_face_thinking(False)
        self.face.base_spec = "happy"; self.set_status(""); self.set_face_emotion("sad", 4)
        if system:
            if self._fallback:        # у службової репліки є запасний текст — показуємо його
                fb = self._fallback; self._fallback = None; self.deliver(*split_tags(fb)); return
            # без запасного тексту (напр., ініціатива) — показуємо помилку, щоб повідомлення не губились мовчки
        backend = api_provider(self.cfg)
        if backend == "google" and ("429" in msg or "quota" in msg.lower()):
            msg = {"uk": "Google Gemini вичерпав квоту або ліміт запитів для ключа. Перевір квоти ключів або додай інші ключі.",
                   "en": "Google Gemini quota or request limits were reached for the key. Check the key quotas or add more keys.",
                   "ru": "Для ключа исчерпана квота или лимит запросов Google Gemini. Проверь квоты ключей или добавь другие ключи."}.get(LANG, "Google Gemini вичерпав квоту для ключа.")
        elif backend == "openrouter" and "free-models-per-day" in msg.lower():
            msg = {
                "uk": "OpenRouter вичерпав денний ліміт безкоштовних моделей. Дочекайся скидання ліміту або вибери платну модель у налаштуваннях і поповни баланс OpenRouter.",
                "en": "OpenRouter's daily limit for free models has been reached. Wait for the limit to reset, or choose a paid model in Settings and add credits to your OpenRouter balance.",
                "ru": "Дневной лимит бесплатных моделей OpenRouter исчерпан. Дождись сброса лимита или выбери платную модель в настройках и пополни баланс OpenRouter.",
            }.get(LANG, "OpenRouter вичерпав денний ліміт безкоштовних моделей. Дочекайся скидання ліміту або вибери платну модель у налаштуваннях і поповни баланс OpenRouter.")
        elif backend == "openrouter" and (msg.startswith("404") or "No endpoints found" in msg):
            model = self.cfg.get("openrouter_model", "").strip()
            msg = {"uk": f"OpenRouter не знайшов модель «{model}» (404). Перевір її назву в налаштуваннях; стандартна модель Лури — google/gemini-3.8-flash.",
                   "ru": f"OpenRouter не нашёл модель «{model}» (404). Проверь её название в настройках; стандартная модель Луры — google/gemini-3.8-flash.",
                   "en": f"OpenRouter could not find the model «{model}» (404). Check its name in Settings; Lura's default model is google/gemini-3.8-flash."}.get(LANG, "")
        if self.cfg["provider"] == "local" and any(k in msg for k in ("Connection", "refused", "503", "Max retries")):
            msg = {"uk": "локальний сервер ще не готовий — зачекай, поки внизу зникне напис про завантаження.",
                   "ru": "локальный сервер ещё не готов — подожди, пока внизу исчезнет надпись о загрузке.",
                   "en": "the local server isn't ready yet — wait until the loading note at the bottom disappears."}.get(LANG, "")
        if "exceeds the available context" in msg or "context size" in msg.lower() or "maximum context" in msg.lower() or "too many tokens" in msg.lower():
            jsave(HIST_P, list(self.history))   # чат лишається повним; у контекст моделі й так береться лише останнє
            msg = {"uk": "контекст моделі переповнився. Я прибрала найстарішу частину нашої розмови — напиши ще раз, тепер має поміститись.",
                   "en": "The model context overflowed. I trimmed the oldest part of our conversation — send it again, it should fit now.",
                   "ru": "Контекст модели переполнен. Я убрала самую старую часть нашего разговора — напиши ещё раз, теперь должно поместиться."}.get(LANG, "контекст моделі переповнився — я обрізала стару частину розмови, спробуй ще раз")
        self.add_bubble(T("Помилка: ") + (msg if msg != msg0 else friendly_error(msg)), "lura")
    def orb_msg_start(self, text):
        """Кружечок плавно стає прямокутником із закругленими кутами, у якому з боку видно повідомлення; потім знову кружечок."""
        if self.mode != "orb" or not self.isVisible() or self.animating(): return False
        try:
            self.orb_msg_end(True)
            ow = self.orb_rect.width(); ag = QGuiApplication.screenAt(self.orb_rect.center()) or QGuiApplication.primaryScreen(); sg = ag.availableGeometry()
            room_r = sg.right() - self.orb_rect.right(); room_l = self.orb_rect.left() - sg.left()
            side = "right" if room_r >= room_l else "left"; room = max(room_r, room_l)
            tw = int(clamp(room - ow - 40, 120, 300))
            doc = QTextDocument(); doc.setDocumentMargin(0); doc.setDefaultFont(ufont(13)); doc.setHtml(to_html(text[:420], 13)[0]); doc.setTextWidth(tw)
            tw = int(min(tw, math.ceil(doc.idealWidth()) + 2)); doc.setTextWidth(tw)
            h = int(max(ow, doc.size().height() + 26)); w = ow + 10 + tw + 18
            x = self.orb_rect.x() if side == "right" else self.orb_rect.right() + 1 - w
            y = int(clamp(self.orb_rect.center().y() - h / 2, sg.top() + 4, sg.bottom() - h - 4))
            self._omsg = {"doc": doc, "side": side, "w": w, "ow": ow, "tw": tw}
            if not hasattr(self, "omsg_anim"):
                self.omsg_anim = QPropertyAnimation(self, b"geometry", self); self.omsg_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                self.omsg_anim.valueChanged.connect(lambda _v: (self.layout_face_view(), self.update()))
                self.omsg_anim.finished.connect(self._omsg_anim_done)
                self.omsg_timer = QTimer(self); self.omsg_timer.setSingleShot(True); self.omsg_timer.timeout.connect(self.orb_msg_end)
            self.omsg_anim.stop(); self.omsg_anim.setDuration(300)
            self.omsg_anim.setStartValue(self.geometry()); self.omsg_anim.setEndValue(QRect(x, y, w, h)); self.omsg_anim.start()
            self.omsg_timer.start(int(clamp(3200 + len(text) * 55, 4000, 11000))); return True
        except Exception as ex:
            log_api_error("orb_msg", str(ex), ""); self._omsg = None; return False
    def _omsg_anim_done(self):
        if getattr(self, "_omsg", None) is None and self.mode == "orb": self.setGeometry(self.orb_rect); self.layout_face_view(); self.update()
    def orb_msg_end(self, immediate=False):
        if getattr(self, "_omsg", None) is None: return
        try:
            self.omsg_timer.stop(); self.omsg_anim.stop()
            if immediate or self.mode != "orb":
                self._omsg = None
                if self.mode == "orb": self.setGeometry(self.orb_rect)
                self.layout_face_view(); self.update(); return
            self._omsg["closing"] = True
            self.omsg_anim.setDuration(260); self.omsg_anim.setStartValue(self.geometry()); self.omsg_anim.setEndValue(QRect(self.orb_rect)); self.omsg_anim.start()
            QTimer.singleShot(280, self._omsg_clear)
        except Exception: self._omsg = None
    def _omsg_clear(self):
        if getattr(self, "_omsg", None) and self._omsg.get("closing"): self._omsg = None; self.update()
    def notify_orb(self, plain):          # звук і сповіщення — лише коли Лура згорнута в кружечок
        self.unread = True; self.update()
        if not self.orb_msg_start(plain): self.toast.pop(plain, self.geometry())
        self.play_ping()
        self.face.talking = True; QTimer.singleShot(1500, lambda: setattr(self.face, "talking", False))
    def play_ping(self):
        """Короткий «дзінь» повідомлення. Якщо файл не завантажився — свисток системи."""
        if not self.cfg["sound"]: return
        p = getattr(self, "ping", None)
        if p is not None:
            try:
                if p.status() == QSoundEffect.Status.Error:
                    QApplication.beep(); return
                p.play(); return
            except Exception:
                pass
        try: QApplication.beep()
        except Exception: pass
    def deliver(self, plain, ev):
        if not ev: ev = [(0, next((v for k, v in EMO.items() if k in plain), "happy:.5"))]
        self.busy = False; self.set_status(""); self.face.base_spec = "happy"
        self.set_face_thinking(False)
        bubble = self.add_bubble(plain, "lura"); self.set_face_emotion(ev[-1][1], 9)
        self._lip_text(plain)
        if self.mode == "orb" or not self.isVisible(): self.notify_orb(plain)
        return bubble

    def grab_screen(self, max_w=1600):
        self.setWindowOpacity(0.0); QApplication.processEvents(); QThread.msleep(130); QApplication.processEvents()
        pm = QGuiApplication.primaryScreen().grabWindow(0); self.setWindowOpacity(1.0)
        real = (pm.width(), pm.height())
        if pm.width() > max_w: pm = pm.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); pm.save(buf, "JPEG", 72)
        return base64.b64encode(bytes(buf.data())).decode(), (pm.width(), pm.height()), real

    # ── цикли
    def tick(self):
        now = time.time(); d = min(now - self._last, .1); self._last = now
        if self.resizing and not (QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
            self.end_resize()      # мишу відпустили поза трикутником — не лишаємо вікно «залиплим»
        if self._pal_reset_at and now > self._pal_reset_at and not self.busy:
            self._pal_reset_at = 0.0; self.apply_face_palette(to_base=True)   # після емоції — назад у рожевий
            if not getattr(self,"_face_thinking",False) and not self.face.hold_until and not self.face.talking: self.set_face_emotion(self.face.base_spec or "happy", 0)
        if self.mode == "orb" and self._morph > .99 and self.body.isVisible(): self.body.hide()
        if not self.face_view_ready:
            fc = self.face_center_local(); cur = QCursor.pos()
            vx, vy = cur.x() - (self.x() + fc.x()), cur.y() - (self.y() + fc.y())
            self.face.step(now, d, (math.tanh(vx / 260), math.tanh(vy / 260)))
        if self.face.talking and self.stream["lab"] is not None and now > self.talk_until: self.face.talking = False
        self.step_panel(now)
        if not self.resizing:
            tgt = 1.0 if self.target_compact() else 0.0
            if abs(self.hc - tgt) > .003 and not self.animating():
                self.hc += (tgt - self.hc) * (1 - math.exp(-d * 9)); self.hc = tgt if abs(self.hc - tgt) < .004 else self.hc; self.layout_body()
            self.sync_face_compact()
        if self.typing_row: self.typing.update()
        self._set_tick_rate()
        if self.face_view_ready:
            return
        if self.mode == "chat" and not self.animating() and self.isVisible():
            self.update(0, 0, self.width(), int(self.hdr_h()) + 50)
        else: self.update()

    # ── навантаження: частота кадрів залежить від того, що відбувається
    def _set_tick_rate(self):
        """Як часто оновлювати вікно. Коли все спить — кадрів у рази менше,
        і процесор не працює впусту. Вигляд при цьому той самий."""
        tgt = 1.0 if self.target_compact() else 0.0
        if self.animating() or self.pa is not None or abs(self.hc - tgt) > .003 or self.typing_row is not None or self.resizing:
            want = TICK_FAST_MS
        elif not self.face_view_ready:
            want = TICK_FACE_MS          # мордашка Qt рухається сама — але повільніше
        elif self.busy:
            want = TICK_BUSY_MS
        else:
            want = TICK_IDLE_MS
        if self.t_anim.interval() != want: self.t_anim.setInterval(want)
    def slow(self):
        try:
            if self.inp.toPlainText().startswith("/"): self.inp_hl.rehighlight()
        except Exception: pass
        try:
            if (self.mode == "chat" and not self.animating() and not getattr(self, "_transitioning", False) and not self.resizing
                    and self.menu_anim.state() != QPropertyAnimation.State.Running and self.music_anim.state() != QPropertyAnimation.State.Running):
                self._reconcile_geometry(); self.layout_face_view()
        except Exception: pass
        now = time.time(); idle = now - self.last_touch
        if not self.busy:
            with self.lock: due = [r for r in self.rem if r["due"] <= now]
            if due:   # нагадування спрацьовують ЗАВЖДИ — навіть якщо «не писати першою»
                r = due[0]
                with self.lock:
                    if r.get("repeat"): r["due"] = now + r["repeat"] * 60
                    else: self.rem.remove(r)
                    jsave(REM_P, self.rem)
                self.system_turn(P("note_reminder").replace("{text}", r["text"]),
                                 fallback=f"[[excited]] {P('word_reminder')}: {r['text']}"); return
            if self.cfg["proactive"] and self.configured() and idle > 180 and now > self.next_pro:
                self.reset_pro()
                note = (P("note_proactive").replace("{time}", dt.datetime.now().strftime("%H:%M"))
                        .replace("{mins}", str(int(idle // 60))))
                self.system_turn(note)
        miss = clamp((idle - 600) / 1800, 0, 1); lvl = int(miss * 8)     # нудить, коли їй давно не пишуть
        self.face.base_spec = f"{SITUATION_EMOTIONS['idle']}:{.8 * miss:.2f}" if miss > .12 else "happy"
        if lvl != self.miss_level and not self.busy and not self.face.hold_until and not self.face.talking:
            self.miss_level = lvl; self.set_face_emotion(self.face.base_spec, hold=0)

    # ── малювання
    def glow_color(self): return QColor(*[int(clamp(round(v), 0, 255)) for v in self.pc])
    def paint_bg(self, p):
        t, w, h = self._morph, self.width(), self.height(); drawers = bool(self.menu_w() or self.music_w())
        rad = 24 if drawers else lerp(24, min(w, h) / 2, t); hce = self.hc * (1 - t)
        om = getattr(self, "_omsg", None)
        if om and t > .9:      # кружечок з повідомленням: стає прямокутником із закругленими кутами
            k = clamp((w - om["ow"]) / max(1, om["w"] - om["ow"]), 0, 1); rad = lerp(min(w, h) / 2, min(24, min(w, h) / 2), k)
        # правий нижній кут — гострий («продовження вікна» як ручка зміни розміру), решта згладжені; у кружечку все кругле
        # The minimized orb must stay a circle. Interpolate its last corner only
        # while morphing; the full chat/drawers keep the bottom-right corner square.
        br = lerp(0, rad, t)
        inset = 0 if drawers else 1
        path = corner_path(inset, inset, w - 2 * inset, h - 2 * inset, rad, rad, br, rad)
        if self._win:
            path = QPainterPath(); path.addRect(QRectF(0, 0, w, h))        # без заокруглень: вікно має рамку ОС
        g = QLinearGradient(0, 0, 0, h); g.setColorAt(0, QColor(*TH["bg0"])); g.setColorAt(1, QColor(*TH["bg1"])); p.fillPath(path, g)
        col = self.glow_color(); fc = self.face_center_local(); p.save(); p.setClipPath(path)
        rad = lerp(lerp(230, 150, self.hc), 70, t) * (self.ow / 84 if t > .5 else 1)
        rg = QRadialGradient(fc, rad); c1 = QColor(col); c1.setAlpha(int(TH["glow"] * (1 - .75 * hce))); c0 = QColor(col); c0.setAlpha(0)
        rg.setColorAt(0, c1); rg.setColorAt(1, c0)
        # за межами радіуса градієнт уже прозорий — малюємо лише потрібний шматочок,
        # а не все вікно: картинка та сама, навантаження значно менше
        gr = QRectF(fc.x() - rad, fc.y() - rad, rad * 2, rad * 2).intersected(QRectF(self.rect()))
        if not gr.isEmpty(): p.fillRect(gr, QBrush(rg))
        p.restore(); return path
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); now = time.time(); t = self._morph
        path = self.paint_bg(p); fc = self.face_center_local(); st = self.face.cur; hce = self.hc * (1 - t)
        bc = QColor(*TH["border"]); bc.setAlpha(int(lerp(45, 150, t) + (70 * abs(math.sin(now * 3)) if self.busy and t > .9 else 0)))
        if not (self.menu_w() or self.music_w()):
            p.setPen(QPen(bc, 1.6)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path)
        if hce > .02:    # «віконечко» з мордашкою (компактний режим / налаштування)
            pill = QRectF(12 + 38 * self._sp, 10, PW, PH); pp = QPainterPath(); pp.addRoundedRect(pill, PH / 2, PH / 2)
            p.save(); p.setOpacity(hce); p.fillPath(pp, QColor(*TH["pill"])); p.setClipPath(pp)
            gc = self.glow_color(); gc2 = QColor(gc); gc2.setAlpha(int(TH["glow"] * .8)); g0 = QColor(gc); g0.setAlpha(0)
            rg = QRadialGradient(fc, PW * .6); rg.setColorAt(0, gc2); rg.setColorAt(1, g0); p.fillRect(pill, QBrush(rg)); p.setClipping(False)
            bc2 = QColor(*TH["border"]); bc2.setAlpha(90); p.setPen(QPen(bc2, 1.3)); p.drawPath(pp); p.restore()
        if not self.face_view_ready and st["hearts"] > .05 and t < .6 and self.hc < .5:   # fallback для систем без WebEngine
            hc = QColor(*TH["hatch"])
            for i in range(10):
                ph = (now * .12 + i / 10) % 1; seed = ((i * 7919) % 97) / 97
                x = fc.x() + (seed - .5) * self.width() * .85; y = fc.y() + 55 - ph * 110
                hc.setAlpha(int(230 * clamp(st["hearts"], 0, 1) * math.sin(math.pi * ph) * (1 - t)))
                p.save(); p.translate(x, y); p.setPen(QPen(hc, 1.5)); p.setBrush(Qt.BrushStyle.NoBrush)
                if i % 3: p.drawPath(heart_path(2.4 + (i % 3) * 1.3))
                else: p.setBrush(hc); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(QPointF(0, 0), 1.8, 1.8)
                p.restore()
        if not self.face_view_ready: draw_face(p, fc, self.face_scale(), self.face, now)
        om = getattr(self, "_omsg", None)
        if om and t > .9 and not om.get("closing"):
            k = clamp((self.width() - om["ow"]) / max(1, om["w"] - om["ow"]), 0, 1)
            if k > .5:
                p.save(); p.setOpacity((k - .5) * 2); p.setPen(QColor(TH["fg"]))
                x0 = om["ow"] + 6 if om["side"] == "right" else 14
                p.translate(x0, (self.height() - om["doc"].size().height()) / 2)
                om["doc"].drawContents(p, QRectF(0, 0, om["tw"], om["doc"].size().height() + 4)); p.restore()
        if self.unread and t > .9 and self.cfg.get("orb_dot", True):
            p.setPen(QPen(QColor(*TH["bg0"]), 2)); p.setBrush(QColor(255, 80, 130)); p.drawEllipse(QPointF(self.width() - 14, 14), 7, 7)
        if t > .9 and self.cfg.get("orb_mic", True) and self.mic_listening():       # у кружечку видно, що Лура зараз слухає
            r_ = max(9.0, min(self.width(), self.height()) * .17); c_ = QPointF(self.width() - r_ - 3, self.height() - r_ - 3)
            pulse = .5 + .5 * math.sin(time.time() * 5.0)
            ac = QColor(TH["acc"]); ring = QColor(ac); ring.setAlphaF(.35 * pulse); p.setPen(Qt.PenStyle.NoPen); p.setBrush(ring); p.drawEllipse(c_, r_ + 4 * pulse, r_ + 4 * pulse)
            p.setBrush(ac); p.drawEllipse(c_, r_, r_); draw_icon(p, "mic", QRectF(c_.x() - r_ * .55, c_.y() - r_ * .55, r_ * 1.1, r_ * 1.1), QColor("#ffffff"))

    # ── плавна зміна розміру: Chromium і бульбашки заморожуються, поки тягнемо
    def begin_resize(self, ed, gpos):
        if self.mode != "chat" or self.animating() or self.resizing or self.menu_open: return
        self.resizing = True; self._rs = (ed, QRect(self.geometry()), gpos); self._rs_pending = None; self._rs_last = 0.0
        bar = self.scroll.verticalScrollBar(); self._was_bottom = bar.value() >= bar.maximum() - 4
        for sa in (self.scroll, self.settings): sa.setWidgetResizable(False)   # без перерахунку тексту на кожному кадрі
        self.grip.update()
    def resize_move(self, gpos):
        if not self._rs: return
        ed, g, p0 = self._rs; d = gpos - p0; x, y, w, h = g.x(), g.y(), g.width(), g.height()
        if "l" in ed: nw = int(clamp(w - d.x(), MIN_W, MAX_W)); x = x + w - nw; w = nw
        if "r" in ed: w = int(clamp(w + d.x(), MIN_W, MAX_W))
        if "b" in ed: h = int(clamp(h + d.y(), MIN_H, MAX_H))
        self._rs_pending = (x, y, w, h)
        if time.perf_counter() - self._rs_last >= .012: self._rs_flush()      # не частіше ~80 разів/с
        elif not self.rs_timer.isActive(): self.rs_timer.start(12)
    def _rs_flush(self):
        g = self._rs_pending
        if not g or not self.resizing: return
        self._rs_pending = None; self._rs_last = time.perf_counter(); self.setGeometry(*g)
    def end_resize(self):
        if not self.resizing: return
        self.rs_timer.stop(); self._rs_flush(); self.resizing = False; self._rs = None
        for sa in (self.scroll, self.settings): sa.setWidgetResizable(True)
        self.cw = max(MIN_W, self.width() - self.menu_w()); self.ch = self.height()
        self._ch_base = max(MIN_H, self.ch - self._input_extra)
        self.chat_rect = QRect(self.x() + self.menu_w(), self.y(), self.cw, self.ch)
        self.layout_body()
        if self._was_bottom: self.scroll_bottom()
        self.grip.update()
        self.cfg["chat_w"], self.cfg["chat_h"] = self.cw, self.ch; jsave(CFG_P, self.cfg)

    # ── прикріплення файлів (без перетворення в текст)
    def pick_files(self):
        menu = QMenu(self)
        menu.addAction(T("Вибрати скіл"), self._choose_chat_skill)
        menu.addAction(T("Вибрати файли…"), self._browse_chat_files)
        menu.exec(self.attach.mapToGlobal(QPoint(0, -menu.sizeHint().height())))
    def _browse_chat_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, T("Прикріпити файл"))
        if files: self.add_attachments([Path(f) for f in files])
    def on_big_paste(self, text):
        """Великий текст = файл-вкладення (поле вводу лишається чистим)."""
        try:
            d = HOME / "pasted"; d.mkdir(parents=True, exist_ok=True)
            p = d / (T("вставлений_текст") + time.strftime("_%H%M%S") + ".txt"); p.write_text(text, "utf-8")
            self.add_attachments([p]); self.flash_status(T("Великий текст додано як файл"), 3500)
        except Exception as ex: log_api_error("big_paste", str(ex), "")
    def _persist_attachment(self, f):
        """Копія вкладення в HOME/attachments: після перезапуску фото й файли лишаються в чаті, навіть якщо оригінал зник."""
        try:
            f = Path(f).resolve()
            if HOME.resolve() in f.parents: return f           # уже всередині домашньої папки Лури
            ATT_DIR.mkdir(parents=True, exist_ok=True)
            dst = ATT_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_{random.randint(100, 999)}_{f.name}"
            shutil.copy2(f, dst); return dst
        except Exception as ex:
            log_api_error("persist_attachment", str(ex), ""); return Path(f)
    def add_attachments(self, files):
        for f in files:
            f = Path(f)
            if f.is_file() and len(self.attachments) < 8:
                f = self._persist_attachment(f)
                if f not in self.attachments: self.attachments.append(f)
        self.attach_bar.set_files(self.attachments); self.scroll_bottom()
    def remove_attachment(self, i):
        if 0 <= i < len(self.attachments): self.attachments.pop(i)
        self.attach_bar.set_files(self.attachments)
    def add_file_card(self, path, role="user"):
        card = FileCard(path, role); card.setMaximumWidth(int(self.cw * .82)); self.cards.append(card)
        rw = QWidget(); r = QHBoxLayout(rw); r.setContentsMargins(0, 0, 0, 0)
        if role == "user": r.addStretch(1); r.addWidget(card)
        else: r.addWidget(card); r.addStretch(1)
        self.mv.addWidget(rw); card.row = rw; self.scroll_bottom(); return card

    # ── перетягування файлів у вікно (шрифт — змінити шрифт, решта — прикріпити)
    def disable_child_drops(self):
        """Поля вводу самі «з'їдають» файли — вимикаємо, щоб подія дійшла до вікна."""
        for w in self.findChildren((QLineEdit, QPlainTextEdit)):
            w.setAcceptDrops(False)
            if isinstance(w, QPlainTextEdit): w.viewport().setAcceptDrops(False)
    def dragEnterEvent(self, e):
        files = dropped_files(e.mimeData())
        if not files: e.ignore(); return
        exts = [f.suffix.lower() for f in files]
        if all(x in FONT_EXT for x in exts): self.drop_hint.text = "Відпусти файл шрифту тут"
        elif all(x in (".lnk", ".url") for x in exts): self.drop_hint.text = T("Відпусти ярлик — покладу в папку з ярликами")
        elif all(x in SC_EXT for x in exts): self.drop_hint.text = T("Відпусти програму — запам'ятаю шлях")
        else: self.drop_hint.text = "Відпусти файли тут, щоб прикріпити"
        self.drop_hint.setGeometry(self.rect()); self.drop_hint.raise_(); self.drop_hint.show(); self.drop_hint.update(); e.acceptProposedAction()
    def dragLeaveEvent(self, e): self.drop_hint.hide()
    def dropEvent(self, e):
        self.drop_hint.hide(); files = dropped_files(e.mimeData())
        if not files: return
        e.acceptProposedAction()
        if all(f.suffix.lower() in FONT_EXT for f in files): self.apply_font_files(files); return
        if self.mode == "orb": self.expand()
        progs = [f for f in files if f.suffix.lower() in SC_EXT]
        if progs:
            self.handle_dropped_programs(progs)
            files = [f for f in files if f not in progs]
            if not files: return
        regular, templates = [], []
        for f in files:
            if template_allowed(f):
                answer = self.choose_drop_mode(f)
                if answer == "template": templates.append(f)
                elif answer == "file": regular.append(f)
            else:
                regular.append(f)
        for f in templates: self.save_template(f)
        if regular: self.add_attachments(regular)
    def handle_dropped_programs(self, files):
        """Кинули в вікно ярлики чи програми: ярлик → у папку з ярликами, програму → у пам'ять (за шляхом)."""
        folder = Path(self.cfg.get("shortcuts_dir") or (HOME / "games"))
        links, apps, target = [], [], ""
        for f in files:
            ext = f.suffix.lower()
            try:
                if ext in (".lnk", ".url"):
                    folder.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, folder / f.name); links.append(f.name)
                    tgt = shortcut_target(f)
                    if ext == ".url" and tgt.lower().startswith("http"):
                        host = re.sub(r"^www\.", "", (urlparse(tgt).netloc or "").lower())
                        if host: self.mem.setdefault("sites", {})[host] = tgt
                    elif tgt and not tgt.lower().startswith("http"):
                        self.mem.setdefault("apps", {})[f.stem] = tgt; apps.append(f.stem)
                        target = target or tgt
                else:
                    self.mem.setdefault("apps", {})[f.stem] = str(f.resolve()); apps.append(f.stem)
                    target = target or str(f.resolve())
            except Exception as ex:
                self.flash_status(localized_error("file", str(ex), "shortcuts"))
        if apps or links: jsave(MEM_P, self.mem, backup=True)
        pending = getattr(self, "pending_app", "")
        if pending and target:                    # Лура просила ярлик — відкриваємо кинуте
            try:
                launch(target); self.pending_app = ""
                self.mem.setdefault("apps", {})[pending] = target; jsave(MEM_P, self.mem, backup=True)
                self.flash_status(T("Відкрила") + f" «{pending}»")
                return
            except Exception as ex:
                self.flash_status(localized_error("tool", str(ex), "open_app"))
        if links: self.flash_status(T("Ярлик у папці з ярликами") + ": " + ", ".join(links[:5]))
        if apps: self.flash_status(T("Запам'ятала шлях") + ": " + ", ".join(apps[:5]))
    def choose_drop_mode(self, path):
        # Двомірна зона вибору: ліва половина — файл, права — шаблон.
        dialog = QDialog(self); dialog.setWindowTitle(T("Додати файл")); dialog.setModal(True); dialog.resize(640, 260)
        root = QVBoxLayout(dialog); root.setContentsMargins(16, 16, 16, 16)
        label = QLabel(f"{path.name}\n\n{T('Перетягування')}"); label.setAlignment(Qt.AlignmentFlag.AlignCenter); root.addWidget(label)
        row = QHBoxLayout(); file_btn = QPushButton(T("Як файл")); template_btn = QPushButton(T("Як шаблон")); row.addWidget(file_btn, 1); row.addWidget(template_btn, 1); root.addLayout(row)
        cancel_btn = QPushButton(T("Скасувати")); root.addWidget(cancel_btn)
        result = ["cancel"]; file_btn.clicked.connect(lambda: (result.__setitem__(0, "file"), dialog.accept())); template_btn.clicked.connect(lambda: (result.__setitem__(0, "template"), dialog.accept())); cancel_btn.clicked.connect(dialog.reject)
        dialog.exec(); return result[0]
    def save_template(self, path):
        if not template_allowed(path): self.flash_status(T("Цей формат не можна використовувати як шаблон")); return False
        folder = template_folder_for(path); folder.mkdir(parents=True, exist_ok=True); target = folder / path.name
        try:
            shutil.copy2(path, target); self.flash_status(T("Шаблон збережено") + f": {target.name}"); return True
        except Exception as ex:
            log_api_error("file", str(ex), "templates"); self.flash_status(localized_error("file", str(ex), "templates")); return False
    def flash_status(self, msg, ms=4000):
        self.set_sticky(msg); QTimer.singleShot(ms, lambda: self.set_sticky("") if self.sticky == msg else None)
    def apply_font_files(self, files):
        """Скопіювати шрифт у папку fonts поруч зі скриптом, встановити для програми й запам'ятати."""
        global FONT
        dest = APP_DIR / "fonts"
        try: dest.mkdir(exist_ok=True)
        except OSError: dest = FONT_DIR; dest.mkdir(exist_ok=True)
        families = []
        for f in files:
            target = dest / f.name
            try:
                if f.resolve() != target.resolve(): shutil.copy2(f, target)
            except OSError:
                try: FONT_DIR.mkdir(exist_ok=True); target = FONT_DIR / f.name; shutil.copy2(f, target)
                except OSError: target = f           # не вдалося скопіювати — користуємось файлом на місці
            fid = QFontDatabase.addApplicationFont(str(target))
            if fid >= 0: families.extend(QFontDatabase.applicationFontFamilies(fid))
        if not families: self.flash_status(T("не вдалося прочитати шрифт")); return
        FONT = families[0]; self.cfg["font"] = FONT; jsave(CFG_P, self.cfg)
        QApplication.instance().setFont(ufont(14)); self.apply_theme()
        for key, le, num in self.settings.edits:
            if key == "font": le.setText(FONT)
        self.set_face_emotion("happy:.7,sparkle:.3", 3); self.flash_status(T("шрифт змінено") + f": {FONT}")

    # ── мишка: перетягування, розмір, клік по мордашці
    def face_click(self, pos): return False
    def edges_at(self, pos):
        if self._win: return ""
        if self.mode != "chat" or self.animating() or self.menu_open or self.music_open: return ""
        m, s = 8, ""
        if pos.x() < m: s += "l"
        if pos.x() > self.width() - m: s += "r"
        if pos.y() > self.height() - m: s += "b"
        return s
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.animating(): return
        if getattr(self, "_omsg", None): self.orb_msg_end(True); return      # клік по повідомленню в кружечку — просто ховаємо
        self._press = e.globalPosition().toPoint(); self._wpos = self.pos(); self._moved = False; self._ppos = e.position().toPoint()
        ed = self.edges_at(self._ppos)
        if ed: self.begin_resize(ed, self._press); return
        face_zone = self._face_zone(self._ppos)
        if face_zone: self._pet_start(self._press)            # погладжування = рух туди-сюди по мордашці
        self._can_drag = (self.mode == "orb" or e.position().y() < self.hdr_h()) and not (face_zone and self.mode == "chat") and not self._win
        if self._win and e.position().y() < self.hdr_h() and not face_zone and self.windowHandle() is not None and not self.isMaximized():
            self._press = None; self.windowHandle().startSystemMove(); return
    def mouseMoveEvent(self, e):
        if self._press is None:
            ed = self.edges_at(e.position().toPoint())
            cur = {"lb": Qt.CursorShape.SizeBDiagCursor, "rb": Qt.CursorShape.SizeFDiagCursor, "l": Qt.CursorShape.SizeHorCursor,
                   "r": Qt.CursorShape.SizeHorCursor, "b": Qt.CursorShape.SizeVerCursor}.get(ed)
            self.setCursor(cur) if cur else self.unsetCursor(); return
        d = e.globalPosition().toPoint() - self._press
        if self.resizing: self.resize_move(e.globalPosition().toPoint()); return
        if self._pet is not None and self._pet_move(e.globalPosition().toPoint()): return   # гладимо — вікно не рухається
        if not self._can_drag: return
        if self.mode == "orb" and d.manhattanLength() < 12: return   # спершу зрозуміло: перетягування чи погладжування
        if d.manhattanLength() > 5: self._moved = True
        if self._moved:
            self.move(self._wpos + d)
            if self.mode == "orb": self.orb_rect = self.geometry()
            # з меню чат-прямокутник має лишатись «звуженим» — інакше після закриття меню лице з'їде вліво
            else: self.chat_rect = QRect(self.x() + self.menu_w(), self.y(), self.cw, self.ch)
    def mouseReleaseEvent(self, e):
        if self.resizing: self.end_resize(); self._press = None; return
        pet, self._pet = self._pet, None
        if pet is not None and pet["petting"]:
            self._pet_end(); self._press = None; self._rs = None; return                   # погладили — не розгортаємо
        if pet is not None and self.mode == "chat" and pet["moved"] >= 60 and time.time() - pet["t0"] < .28 \
                and abs(e.globalPosition().toPoint().x() - pet["x"]) > 2 * abs(e.globalPosition().toPoint().y() - pet["y"]):
            self._face_swipe(e.globalPosition().toPoint().x() - pet["x"]); self._press = None; self._rs = None; return
        if pet is not None and pet["moved"] < 12 and self.mode == "chat":
            fc = self.face_center_local(); r = max(60, self.face_scale() * 110); pos = e.position().toPoint()
            self.face_tap(clamp((pos.x() - fc.x()) / (2 * r) + .5, 0, 1), clamp((pos.y() - fc.y()) / (2 * r) + .5, 0, 1))
            self._press = None; self._rs = None; return
        if self._press is not None and e.button() == Qt.MouseButton.LeftButton and not self._moved and not self._rs:
            if self.mode == "orb": self.expand()
            elif self._can_drag: self.face_click(e.position().toPoint())
        self._press = None; self._rs = None
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.mode == "chat" and hasattr(self, "settings") and (self._win or (not self.animating() and not self._menu_extra and not self._music_extra and self.menu_anim.state() != QPropertyAnimation.State.Running and self.music_anim.state() != QPropertyAnimation.State.Running)):
            self.cw, self.ch = self.width(), self.height()
            self._ch_base = max(MIN_H, self.ch - self._input_extra)
            self.chat_rect = self.geometry(); self.layout_body()
            if self._win: self._win_save_soon()
    def mouseDoubleClickEvent(self, e):
        if self._win and e.position().y() < self.hdr_h() and not self._face_zone(e.position().toPoint()): self.toggle_maximize()
        else: super().mouseDoubleClickEvent(e)
    def moveEvent(self, e):
        super().moveEvent(e)
        if self._win: self._win_save_soon()
    def _win_save_soon(self):
        t = getattr(self, "_win_save_timer", None)
        if t is None:
            t = QTimer(self); t.setSingleShot(True); t.timeout.connect(self._win_save_now); self._win_save_timer = t
        t.start(500)
    def _win_save_now(self):
        if self._win and not self.isMaximized() and not self.isMinimized() and self.isVisible():
            g = self.geometry(); self.cfg["win_geo"] = [g.x(), g.y(), g.width(), g.height()]; jsave(CFG_P, self.cfg)
    def wheelEvent(self, e): e.ignore()      # розмір вікна міняється трикутником; кружечок — завжди один розмір
    def enterEvent(self, e):
        pass
    def contextMenuEvent(self, e):
        m = QMenu()
        m.addAction(T("Новий чат"), self.new_chat)
        m.addAction(T("Очистити чат"), self.clear_chat)
        m.addAction(T("Видалити чат"), self.delete_chat)
        chats = m.addMenu(T("Чати"))
        for s in self.sessions[:20]:
            mark = "• " if s["id"] == self._chat_id() else ""
            a = chats.addAction(mark + (s.get("title") or "Новий чат")[:42])
            a.triggered.connect(lambda _=False, sid=s["id"]: self.load_chat(sid))
        m.addSeparator()
        m.addAction(T("Музичний плеєр"), self.toggle_music_panel)
        m.addSeparator()
        m.addAction(T("Пам'ять — павутина"), self.show_memory_web)
        m.addSeparator()
        m.addAction(T("Налаштування"), self.toggle_settings)
        m.addAction(T("Режим чату") + ": " + (T("Спілкування") if self.agent_mode() else T("Агент")), lambda: self.set_chat_mode("chat" if self.agent_mode() else "agent"))
        m.addAction(T("Режим вікна") + ": " + (T("Плаваюче") if self._win else T("Вікно")), lambda: self.set_window_mode("float" if self._win else "window"))
        if self._win: pass
        elif self.mode == "chat": m.addAction(T("Згорнути в кружечок"), self.collapse)
        else: m.addAction(T("Згорнути / розгорнути"), self.expand)
        m.addSeparator()
        m.addAction(T("Вийти"), self.quit_app)
        m.exec(e.globalPos())
    def can_see_images(self):
        """Чи зможе обрана модель (або окрема модель зору) побачити знімок. Невідомо → чесно кажемо «ні», а не ловимо помилку API."""
        c = self.cfg
        try:
            if c.get("provider") == "local":
                if c.get("local_backend") == "llamacpp": return bool((c.get("llama_vision_model") or "").strip())
                return bool((c.get("lmstudio_vision_model") or "").strip()) or model_sees(c.get("local_model") or "", "")
            svc = api_provider(c)
            return bool(svc_vision_model(c, svc)) or model_sees(svc_model(c, svc), svc)
        except Exception:
            return False
    def screen_refusal(self, screen_req, eye_on):
        """Текст ввічливої відмови або "" (можна дивитися)."""
        if screen_req and not eye_on and not self.cfg.get("screen_on_command", True):
            return T("Дивитися на екран за командою вимкнено в налаштуваннях (Поведінка → «Лура може дивитися на екран, коли я прошу»).")
        if not self.can_see_images():
            return T("Моя модель не вміє бачити зображення, тому подивитися на екран я не можу. Обери модель з позначкою 👁 або окрему модель зору в налаштуваннях.")
        return ""
    # ── плагіни
    def _plugin_bridge(self):
        post = self.bridge.post
        def say(t, v):
            def go():
                self.add_bubble(t, "lura")
                if v: self.speak_reply(t)
            post(go)
        def media(path, cap):
            def go():
                try: self._media_shown = getattr(self, "_media_shown", []) + [str(Path(path).resolve())]
                except Exception: pass
                if getattr(self, "_gen", None) and Path(str(path)).suffix.lower() in IMG_EXT:
                    self.gen_finish(path, cap); return
                self.add_bubble(cap, "lura", attached_files=[path])
            post(go)
        def screenshot():
            def go():
                b64, _sz, _real = self.grab_screen(); d = HOME / "plugin_shots"; d.mkdir(parents=True, exist_ok=True)
                f_ = d / f"shot_{int(time.time() * 1000)}.jpg"; f_.write_bytes(base64.b64decode(b64)); return str(f_)
            return self.bridge.call(go)
        def complete(prompt, system):
            msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
            m = llm_chat(self.cfg, msgs); c = m.get("content") if isinstance(m, dict) else str(m)
            if isinstance(c, list): c = "".join(x.get("text", "") for x in c if isinstance(x, dict))
            return str(c or "")
        def reg_tool(spec, run):
            nm = spec["function"]["name"]; TOOLS[:] = [t for t in TOOLS if t.get("function", {}).get("name") != nm] + [spec]; PLUGIN_TOOLS[nm] = run
        def unreg_tool(nm):
            TOOLS[:] = [t for t in TOOLS if t.get("function", {}).get("name") != nm]; PLUGIN_TOOLS.pop(nm, None)
        return {"ui": post, "say": say, "ask": lambda t: post(lambda: self.on_send(override=t)), "speak": lambda t: post(lambda: self.speak_reply(t, force=True)),
                "show_image": media, "show_file": media, "notify": lambda t, ms: post(lambda: self.flash_status(t, ms)),
                "emotion": lambda n, sec: post(lambda: self.set_face_emotion(n, sec)), "screenshot": screenshot, "complete": complete,
                "register_tool": reg_tool, "unregister_tool": unreg_tool,
                "register_node": lambda k, d, run: LN and LN.register_plugin_node(k, d, run), "unregister_node": lambda k: LN and LN.unregister_plugin_node(k)}
    def _plugin_approve(self, info):
        perms = "\n".join("• " + PL.localized(PL.PERM_TEXT[p], LANG) for p in info.permissions) or "—"
        box = QMessageBox(self); box.setWindowTitle(T("Новий плагін")); box.setIcon(QMessageBox.Icon.Question); box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(f"<b>{info.title(LANG)}</b> &nbsp; v{info.version}<br>{PL.localized(info.description, LANG)}")
        box.setInformativeText(T("Плагін отримає такі можливості:") + "\n" + perms + "\n\n" + T("Плагін працює з правами Лури і не ізольований. Дозволити?"))
        yes = box.addButton(T("Дозволити"), QMessageBox.ButtonRole.AcceptRole); box.addButton(T("Відхилити"), QMessageBox.ButtonRole.RejectRole)
        box.exec(); return box.clickedButton() is yes
    def plugins_start(self):
        if PL is None: return
        try: self.plugins.load_all(); self.plugins.emit("startup")
        except Exception as ex: log_api_error("plugins", str(ex), "")
        self._plugins_changed()
    def _plugins_changed(self):
        try:
            if hasattr(self.settings, "plug_page"): self.settings.plug_page.refresh()
            if hasattr(self.settings, "rebuild_hotkeys"): self.settings.rebuild_hotkeys()
        except Exception: pass
    def plugin_hotkey_actions(self): return self.plugins.hotkey_actions() if getattr(self, "plugins", None) else []
    def mic_listening(self):
        """Мікрофон зараз слухає: диктовка або голосові команди."""
        vi = getattr(self, "_voice", None); vc = getattr(self, "_vcmd", None)
        return bool((vi is not None and getattr(vi, "recording", False)) or (vc is not None and vc.running))
    def update_mini_player(self):
        """Показуємо смужку, лише коли є трек (грає чи на паузі) і це дозволено в налаштуваннях."""
        pg = getattr(self, "music_page", None); mini = getattr(self, "mini", None)
        if mini is None: return
        want = False; title = ""; playing = False
        if self.cfg.get("show_mini_player", True) and pg is not None and getattr(pg, "player", None) is not None and not self.settings_open:
            try:
                st = pg.player.playbackState(); playing = st == QMediaPlayer.PlaybackState.PlayingState
                paused = st == QMediaPlayer.PlaybackState.PausedState
                if (playing or paused) and 0 <= pg.index < len(pg.tracks):
                    row = pg.tracks[pg.index]; want = True
                    title = (row.get("title") or Path(row["path"]).stem) + ((" — " + row["artist"]) if row.get("artist") else "")
            except Exception: pass
        was = mini.isVisible()
        if want:
            mini.set_state(title, playing)
            if not was: mini.show()
        elif was: mini.hide()
        if want != was:
            cp = self.chat_page; QTimer.singleShot(0, lambda: cp.resizeEvent(QResizeEvent(cp.size(), cp.size())))
    def _face_active(self, on):
        """Сховане/згорнуте вікно не повинно рахувати анімацію мордашки — заморожуємо Chromium (менше навантаження)."""
        try:
            from PyQt6.QtWebEngineCore import QWebEnginePage as _P
            if self.face_view:
                pg = self.face_view.page()
                if on: pg.setLifecycleState(_P.LifecycleState.Active); pg.setVisible(True)
                else: pg.setVisible(False); pg.setLifecycleState(_P.LifecycleState.Frozen)
        except Exception:
            pass
    def hideEvent(self, e): super().hideEvent(e); self._face_active(False)
    def showEvent(self, e): super().showEvent(e); self._face_active(True)
    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.Type.WindowStateChange: self._face_active(not self.isMinimized())
    def closeEvent(self, e):
        if self._win and not getattr(self, "_quitting", False):
            e.ignore(); self.quit_app()
        else:
            super().closeEvent(e)
    def set_window_mode(self, mode):
        """Перемикання «плаваюче» ↔ «звичайне вікно». Прапорці вікна змінюються під прозорістю 0, а прозорість фону
        (WA_TranslucentBackground) не чіпаємо взагалі — через це раніше з'являвся чорний квадрат навколо вікна."""
        mode = "window" if mode == "window" else "float"
        if self.cfg.get("window_mode") == mode: return
        self.settings.commit(); self.cfg["window_mode"] = mode
        if mode == "window": self.cfg["chat_w"], self.cfg["chat_h"] = self.cw, self.ch   # запам'ятати розмір плаваючого
        jsave(CFG_P, self.cfg)
        self.stop_voice_audio() if hasattr(self, "stop_voice_audio") else None
        self.menu_open = self.music_open = False; self._menu_extra = self._music_extra = 0
        for an in (getattr(self, "menu_anim", None), getattr(self, "music_anim", None)):
            if an is not None: an.stop()
        self._win = mode == "window"; vis = self.isVisible(); old = self.geometry()
        self._transitioning = True; self.setWindowOpacity(0.0)
        if self.face_view is not None: self.face_view.hide()
        if self._win:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint); self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowTitle("Lura"); self.setMinimumSize(self.WIN_MIN_W, 520); self.setMaximumSize(16777215, 16777215)
            self.mode = "chat"; self._morph = 0.0; self.hc = 0.0
            g0 = self._win_geometry(); self.cw, self.ch = g0.width(), g0.height(); self.setGeometry(g0)
        else:
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setMinimumSize(0, 0); self.setMaximumSize(16777215, 16777215)
            self.cw, self.ch = int(clamp(self.cfg["chat_w"], MIN_W, MAX_W)), int(clamp(self.cfg["chat_h"], MIN_H, MAX_H))
            self.setGeometry(old.x(), old.y(), self.cw, self.ch)
            self.b_close.show(); self.b_min.show()
            for nm in ("cap_min", "cap_max", "cap_close", "scrim"):
                w_ = getattr(self, nm, None)
                if w_ is not None: w_.hide()
            self._face_hid_ov = False
            for g_ in getattr(self, "grips", []): g_.hide()
            for nm in ("menu_panel", "music_panel"):
                if getattr(self, nm, None) is not None: getattr(self, nm).hide()
            self.dock_open = None
            for fr_ in self.__dict__.get("dock_panels", {}).values(): fr_.hide()
        self.chat_rect = QRect(self.geometry()); self.mode = "chat"
        self.body.show()
        if vis: self.show()
        self.layout_body(); self.update()
        self.settle_face(); self._fade_window_in()
        self.flash_status(T("Режим вікна: ") + (T("звичайне вікно") if self._win else T("плаваюче")), 2500)
    def _fade_window_in(self):
        """Вікно проявляється після того, як лице стало на місце (≈140 мс), а не блимає на півдорозі."""
        def go():
            self._transitioning = False; self.settle_face()
            a = QPropertyAnimation(self, b"windowOpacity", self); a.setDuration(180); a.setStartValue(0.0); a.setEndValue(1.0); a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(lambda: self.setWindowOpacity(1.0)); a.start(); self._fade_anim = a
        QTimer.singleShot(140, go)
    def settle_face(self):
        """Єдина точка, що ставить лице рівно на своє місце: узгоджує розміри з реальним вікном і кілька разів
        перераховує позицію (Qt віддає остаточну геометрію з запізненням після maximize / зміни прапорців / повернення з меню)."""
        def once():
            try:
                if self.mode == "chat" and not self.animating() and not self.menu_anim.state() == QPropertyAnimation.State.Running and not self.music_anim.state() == QPropertyAnimation.State.Running:
                    self._reconcile_geometry()
                    self.layout_body()
                if self.face_view is not None and not getattr(self, "_transitioning", False): self.face_view.show()
                self.update()
            except RuntimeError: pass
        once()
        for ms in (30, 90, 220, 480): QTimer.singleShot(ms, once)
    def _reconcile_geometry(self):
        """Розмір вікна = розмір чату (cw×ch) + відкриті шторки. Якщо після відкриття/закриття календаря чи плеєра
        щось розійшлось (перервана анімація, ресайз), повертаємо вікно до правильного розміру."""
        if self.mode != "chat": return
        if self._win:
            self.cw, self.ch = self.width(), self.height(); self._ch_base = max(MIN_H, self.ch - self._input_extra); self.chat_rect = self.geometry(); return
        mx = MENU_W if self.menu_open else 0; mu = MENU_W if self.music_open else 0
        self._menu_extra, self._music_extra = mx, mu
        want_w, want_h = self.cw + mx + mu, self.ch; g = self.geometry()
        if g.width() != want_w or g.height() != want_h:
            self.setGeometry(g.x(), g.y(), want_w, want_h)
        self.chat_rect = QRect(self.x() + mx, self.y(), self.cw, self.ch)
    def quit_app(self):
        self._quitting = True
        try:
            if getattr(self, "plugins", None): self.plugins.emit("shutdown")
        except Exception: pass
        try: self.purge_voice_files(0)
        except Exception: pass
        if self._win:
            self.cfg["win_w"], self.cfg["win_h"] = self.width(), self.height()
        self.settings.commit()
        if not self._win: self.cfg["chat_w"], self.cfg["chat_h"] = self.cw, self.ch
        self.cfg["orb_size"] = self.ow
        if self.openlura_server:
            try:self.openlura_server.shutdown(); self.openlura_server.server_close()
            except Exception:pass
        jsave(CFG_P, self.cfg); self._save_chat(); jsave(MEM_P, self.mem, backup=True); self.server.stop_now(); self.tray.hide()
        QApplication.quit()


def _qt_preflight():
    """Перевірка Qt ДО створення QApplication.

    На Windows найчастіша причина миттєвого падіння з кодом 0xC0000409 —
    Qt не знаходить платформний плагін qwindows.dll. Тут це ловимо
    й кажемо, що робити, замість мовчки падати з незрозумілим кодом.
    """
    if os.name != "nt":
        return True
    try:
        import PyQt6
    except Exception:
        return True                                   # PyQt6 не встановлено — і так зрозуміло
    try:
        pkg = Path(PyQt6.__file__).resolve().parent
        qt6 = pkg / "Qt6"
        bindir = qt6 / "bin"
        plat = qt6 / "plugins" / "platforms"

        # 1) биті змінні оточення: Qt зупиняє пошук і не знаходить нічого
        for var in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_PLUGIN_PATH"):
            val = os.environ.get(var)
            if val and not Path(val).is_dir():
                os.environ.pop(var, None)

        # 2) DLL-и Qt (Qt6Core тощо) — Windows має їх знаходити
        if bindir.is_dir():
            try: os.add_dll_directory(str(bindir))
            except Exception: pass

        # 3) платформний плагін
        if not (plat / "qwindows.dll").exists():
            print("Лура не запустилась: у PyQt6 немає платформного плагіна qwindows.dll.",
                  file=sys.stderr)
            print("Виправлення:  python -m pip install --force-reinstall --no-cache-dir PyQt6 PyQt6-WebEngine",
                  file=sys.stderr)
            print("Якщо не допомогло — встанови Visual C++ Redistributable 2015-2022 (x64).",
                  file=sys.stderr)
            return False
        if not os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH"):
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plat)
        return True
    except Exception:
        return True



def _guard_qt_events():
    """Неспійманий виняток у Qt-події (paintEvent, mousePressEvent…) у PyQt6
    викликає abort() — програма помирає з кодом 0xC0000409 без жодного
    повідомлення. Обгортаємо всі такі методи, щоб одна помилка в малюванні
    не вимикала Луру повністю.
    """
    import functools, types
    VIRTUALS = ("paintEvent", "resizeEvent", "mousePressEvent", "mouseMoveEvent",
                "mouseReleaseEvent", "mouseDoubleClickEvent", "wheelEvent",
                "keyPressEvent", "keyReleaseEvent", "closeEvent", "showEvent",
                "hideEvent", "focusInEvent", "focusOutEvent", "enterEvent",
                "leaveEvent", "eventFilter", "dragEnterEvent", "dropEvent")
    def wrap(fn):
        @functools.wraps(fn)
        def inner(self, *a, **kw):
            try:
                return fn(self, *a, **kw)
            except Exception:
                traceback.print_exc()
                return None
        inner._lura_guarded = True
        return inner
    try:
        _mod = globals().get("__name__", "")
        for obj in list(globals().values()):
            if not isinstance(obj, type): continue
            # Тільки класи, визначені в цьому файлі. Класи PyQt6 (QLabel, QWidget…) теж
            # лежать у globals(), і обгортання їхніх методів ламало б увесь Qt.
            if getattr(obj, "__module__", None) != _mod: continue
            for attr in VIRTUALS:
                fn = obj.__dict__.get(attr)
                if fn is None or getattr(fn, "_lura_guarded", False): continue
                if not isinstance(fn, types.FunctionType): continue    # sip-дескриптори не чіпаємо
                try: setattr(obj, attr, wrap(fn))
                except Exception: pass
    except Exception:
        traceback.print_exc()      # запобіжник не має ламати запуск


def main():
    global FONT, FONT_SCALE, EMOJI_SET, EMO_SIG, LANG
    _guard_qt_events()
    if not _qt_preflight(): sys.exit(1)
    app = QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    cfg = load_cfg(); LANG = cfg.get("language", "en") if cfg.get("language") in LANG_NAMES else "en"; cfg["language"] = LANG; FONT = cfg["font"]; EMOJI_SET = cfg["emoji_set"]; EMO_SIG = EmoSig()
    try: FONT_SCALE = clamp(float(cfg.get("font_scale", 1.1)), .8, 1.8)
    except Exception: FONT_SCALE = 1.1
    families, local = load_fonts(); set_theme(cfg["theme"])
    want = FONT.strip().casefold()
    installed = next((x for x in families if x.casefold() == want), None) or (local[0] if local else None)   # шрифт з папки поруч — пріоритетний
    if installed: FONT = installed
    app.setFont(ufont(14))
    w = Lura(Bridge()); w.show()
    if QWebEngineView is None:
        QTimer.singleShot(1200, lambda: w.flash_status(T("Для нових анімацій встанови залежності з requirements.txt"), 9000))
    elif not w.face_view:
        QTimer.singleShot(1200, lambda: w.flash_status(T("Не знайшла openlura-engine поруч із програмою"), 9000))
    if not installed:
        w.set_sticky("поклади файл шрифту (.ttf) поруч із lura.py"); QTimer.singleShot(8000, lambda: w.set_sticky(""))
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
