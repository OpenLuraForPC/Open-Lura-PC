"""Гарячі клавіші Лури.

* Дії (відкрити плеєр, змінити тему, озвучення вкл/викл…) і перемикачі з налаштувань
  (кожне «вкл/викл» можна повісити на свою комбінацію).
* У вікні Лури працюють завжди (QShortcut). Додатково можна ввімкнути ГЛОБАЛЬНІ клавіші —
  працюють, коли Лура згорнута чи в фокусі інша програма. Глобальні поки що лише для Windows
  (RegisterHotKey); на інших системах лишаються клавіші всередині вікна.
"""
from __future__ import annotations

import sys
import threading

# (id, uk, en, ru, тип): тип "action" — разова дія; "flag:<ключ cfg>" — перемикач
ACTIONS = [
    ("toggle_theme", "Змінити тему (темна/світла)", "Switch theme (dark/light)", "Сменить тему (тёмная/светлая)", "action"),
    ("open_music", "Відкрити / закрити плеєр", "Open / close the player", "Открыть / закрыть плеер", "action"),
    ("music_toggle", "Музика: грати / пауза", "Music: play / pause", "Музыка: играть / пауза", "action"),
    ("music_next", "Музика: наступний трек", "Music: next track", "Музыка: следующий трек", "action"),
    ("music_prev", "Музика: попередній трек", "Music: previous track", "Музыка: предыдущий трек", "action"),
    ("sys_music_toggle", "Зовнішній плеєр (YouTube Music…): грати / пауза", "External player (YouTube Music…): play / pause", "Внешний плеер (YouTube Music…): играть / пауза", "action"),
    ("sys_music_next", "Зовнішній плеєр: наступний трек", "External player: next track", "Внешний плеер: следующий трек", "action"),
    ("sys_music_prev", "Зовнішній плеєр: попередній трек", "External player: previous track", "Внешний плеер: предыдущий трек", "action"),
    ("open_settings", "Відкрити / закрити налаштування", "Open / close settings", "Открыть / закрыть настройки", "action"),
    ("collapse", "Згорнути в кружечок / розгорнути", "Collapse to orb / expand", "Свернуть в кружок / развернуть", "action"),
    ("toggle_agent_mode", "Режим: спілкування ↔ агент", "Mode: chat ↔ agent", "Режим: общение ↔ агент", "action"),
    ("toggle_window_mode", "Режим: плаваюче ↔ звичайне вікно", "Mode: floating ↔ regular window", "Режим: плавающее ↔ обычное окно", "action"),
    ("show_hide", "Показати / сховати Луру", "Show / hide Lura", "Показать / скрыть Луру", "action"),
    ("focus_input", "Перейти до поля вводу", "Focus the input box", "Перейти к полю ввода", "action"),
    ("new_chat", "Новий чат", "New chat", "Новый чат", "action"),
    ("toggle_voice", "Мікрофон: диктувати повідомлення", "Microphone: dictate a message", "Микрофон: диктовать сообщение", "action"),
    ("stop_speaking", "Замовкнути (зупинити озвучення)", "Stop speaking", "Замолчать (остановить озвучку)", "action"),
    ("laugh", "Засміятися", "Laugh", "Засмеяться", "action"),
    ("toggle_tts", "Озвучення відповідей: вкл/викл", "Voice-over of replies: on/off", "Озвучка ответов: вкл/выкл", "action"),
    ("toggle_voice_cmds", "Голосові команди: слухати вкл/викл", "Voice commands: listen on/off", "Голосовые команды: слушать вкл/выкл", "action"),
    # перемикачі з налаштувань — назви ті самі, що в налаштуваннях (перекладаються через T)
    ("flag_sarcasm", "Сарказм: легкі підколи", "Sarcasm: light teasing", "Сарказм: лёгкие подколы", "flag:sarcasm"),
    ("flag_hurt", "Може обиджатися на грубість", "Can be hurt by rudeness", "Может обижаться на грубость", "flag:hurt"),
    ("flag_vision", "Бачити екран (потрібна vision-модель)", "See the screen (needs a vision model)", "Видеть экран (нужна vision-модель)", "flag:vision"),
    ("flag_confirm", "Питати дозволу на небезпечні дії", "Ask permission for risky actions", "Спрашивать разрешение на опасные действия", "flag:confirm_dangerous"),
    ("flag_proactive", "Може писати першою", "May write first", "Может писать первой", "flag:proactive"),
    ("flag_sound", "Звук повідомлень (коли згорнута)", "Message sound (when collapsed)", "Звук сообщений (когда свёрнута)", "flag:sound"),
    ("flag_laugh", "Сміятися вголос", "Laugh out loud", "Смеяться вслух", "flag:tts_laugh"),
    ("flag_llama", "Запускати сервер автоматично", "Start the server automatically", "Запускать сервер автоматически", "flag:llama_autostart"),
    ("flag_browser", "Підключатися до вже запущеного Chrome", "Attach to a running Chrome", "Подключаться к уже запущенному Chrome", "flag:browser_attach"),
]
BY_ID = {a[0]: a for a in ACTIONS}


def title(aid, lang="uk"):
    a = BY_ID.get(aid)
    return a and {"uk": a[1], "en": a[2], "ru": a[3]}.get(lang, a[1])


def translations():
    """Для TRANSLATIONS програми: {uk: {en:…, ru:…}}."""
    return {a[1]: {"en": a[2], "ru": a[3]} for a in ACTIONS}


# ── Qt-рядок комбінації → (модифікатори, віртуальний код Windows)
_VK = {"Space": 0x20, "Return": 0x0D, "Enter": 0x0D, "Esc": 0x1B, "Escape": 0x1B, "Tab": 0x09, "Backspace": 0x08,
       "Ins": 0x2D, "Del": 0x2E, "Home": 0x24, "End": 0x23, "PgUp": 0x21, "PgDown": 0x22,
       "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28,
       "Media Play": 0xB3, "Media Next": 0xB0, "Media Previous": 0xB1, "Media Stop": 0xB2,
       "Volume Up": 0xAF, "Volume Down": 0xAE, "Volume Mute": 0xAD,
       "-": 0xBD, "=": 0xBB, "+": 0xBB, ",": 0xBC, ".": 0xBE, ";": 0xBA, "/": 0xBF, "`": 0xC0, "[": 0xDB, "]": 0xDD, "\\": 0xDC, "'": 0xDE}
_MOD = {"Alt": 0x1, "Ctrl": 0x2, "Shift": 0x4, "Meta": 0x8}


def to_win(seq):
    """'Ctrl+Alt+M' → (mods, vk) або None, якщо клавіша не підтримується."""
    seq = str(seq or "").strip()
    if not seq:
        return None
    parts = seq.split("+") if not seq.endswith("++") else seq[:-2].split("+") + ["+"]
    mods, key = 0, ""
    for p in parts:
        p = p.strip()
        if p in _MOD:
            mods |= _MOD[p]
        elif p:
            key = p
    if not key:
        return None
    if key in _VK:
        return mods, _VK[key]
    if len(key) == 1 and key.isalnum() and key.isascii():
        return mods, ord(key.upper())
    if key.upper().startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return mods, 0x70 + int(key[1:]) - 1
    return None


class GlobalHotkeys:
    """Системні гарячі клавіші (Windows): окремий потік із циклом повідомлень."""

    supported = sys.platform.startswith("win")

    def __init__(self, on_hotkey):
        self.on_hotkey = on_hotkey          # викликається з робочого потоку: on_hotkey(action_id)
        self._thread = None
        self._tid = 0
        self.failed = []                    # комбінації, які система не дала зареєструвати (зайняті)

    def start(self, bindings):
        self.stop()
        self.failed = []
        if not self.supported or not bindings:
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(dict(bindings), ready), daemon=True, name="lura-hotkeys")
        self._thread.start()
        ready.wait(2)

    def stop(self):
        if self._thread is not None and self._tid:
            try:
                import ctypes
                ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)   # WM_QUIT
            except Exception:
                pass
            self._thread.join(timeout=1)
        self._thread, self._tid = None, 0

    def _run(self, bindings, ready):
        import ctypes
        from ctypes import wintypes
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._tid = k32.GetCurrentThreadId()
        ids = {}
        for n, (aid, seq) in enumerate(bindings.items(), start=1):
            w = to_win(seq)
            if not w or not u32.RegisterHotKey(None, n, w[0] | 0x4000, w[1]):   # 0x4000 = без автоповтору
                self.failed.append(seq)
                continue
            ids[n] = aid
        ready.set()
        msg = wintypes.MSG()
        try:
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam in ids:                    # WM_HOTKEY
                    try:
                        self.on_hotkey(ids[msg.wParam])
                    except Exception:
                        pass
        finally:
            for n in ids:
                u32.UnregisterHotKey(None, n)
