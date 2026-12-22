"""Telegram для Лури — БЕЗ власного вікна й кнопок: Лура сама має доступ до твого акаунта через інструменти.

Лура може: показати чати й кількість непрочитаних, прочитати переписку, написати повідомлення, надіслати файл,
позначити прочитаним. Просто попроси: «що нового в Telegram?», «напиши Мамі, що я скоро буду».
Вхід (api_id / api_hash з https://my.telegram.org → API development tools, телефон, код) — у «Налаштування → Плагіни → Telegram».
Потрібно: pip install telethon. Ключі й сесія лежать у теці даних скіла, не в коді.

Правила безпеки: Лура пише чи надсилає у Telegram ЛИШЕ коли ти прямо про це попросив; між повідомленнями є пауза проти спаму.
"""
from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path

TX = {
    "uk": dict(need="Встанови бібліотеку: pip install telethon", nokeys="Спершу введи api_id, api_hash і телефон у налаштуваннях плагіна Telegram.",
               notin="Telegram ще не підключений: відкрий налаштування плагіна, введи ключі, телефон і код.", code_sent="Код надіслано в Telegram. Введи його в налаштуваннях і натисни «Увійти».",
               need_pw="Потрібен пароль 2FA — введи його й натисни «Увійти» ще раз.", ok="Підключено до Telegram ✓", bye="Вийшла з акаунта Telegram",
               nochat="Не знайшла чат: ", sent="Надіслано.", wait="Зачекай секунду між повідомленнями.", unread="Непрочитаних у Telegram: ", none="(порожньо)", err="Помилка Telegram: "),
    "ru": dict(need="Установи библиотеку: pip install telethon", nokeys="Сначала введи api_id, api_hash и телефон в настройках плагина Telegram.",
               notin="Telegram ещё не подключён: открой настройки плагина, введи ключи, телефон и код.", code_sent="Код отправлен в Telegram. Введи его в настройках и нажми «Войти».",
               need_pw="Нужен пароль 2FA — введи его и нажми «Войти» ещё раз.", ok="Подключено к Telegram ✓", bye="Вышла из аккаунта Telegram",
               nochat="Не нашла чат: ", sent="Отправлено.", wait="Подожди секунду между сообщениями.", unread="Непрочитанных в Telegram: ", none="(пусто)", err="Ошибка Telegram: "),
    "en": dict(need="Install the library: pip install telethon", nokeys="Enter api_id, api_hash and phone in the Telegram plugin settings first.",
               notin="Telegram is not connected yet: open the plugin settings and enter keys, phone and code.", code_sent="Code sent to Telegram. Enter it in settings and press Sign in.",
               need_pw="2FA password needed — enter it and press Sign in again.", ok="Connected to Telegram ✓", bye="Signed out of Telegram",
               nochat="Chat not found: ", sent="Sent.", wait="Wait a second between messages.", unread="Unread in Telegram: ", none="(empty)", err="Telegram error: "),
}


class Tg:
    """Один клієнт Telethon у власному потоці asyncio. Методи блокуючі — їх викликають інструменти (фоновий потік) і кнопки."""
    def __init__(self, data_dir: Path, lang: str, cfg):
        self.t = TX.get(lang, TX["en"]); self.dir = Path(data_dir); self.cfg = cfg
        self.client = None; self.loop = None; self._thread = None; self._last_send = 0.0; self._dialogs = []; self.on_new = None

    @staticmethod
    def available():
        try:
            import telethon  # noqa: F401
            return True
        except Exception:
            return False

    def _ensure_loop(self):
        if self._thread is None:
            self.loop = asyncio.new_event_loop()
            self._thread = threading.Thread(target=self.loop.run_forever, daemon=True, name="lura-telegram"); self._thread.start()

    def call(self, coro, timeout=45):
        self._ensure_loop()
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    async def _client(self):
        from telethon import TelegramClient, events
        a, h = self.cfg.get("api_id"), self.cfg.get("api_hash")
        if not (a and h):
            raise RuntimeError(self.t["nokeys"])
        if self.client is None:
            self.client = TelegramClient(str(self.dir / "session"), int(a), str(h))
            self.client.add_event_handler(self._new, events.NewMessage(incoming=True))
        if not self.client.is_connected():
            await self.client.connect()
        return self.client

    async def _new(self, event):
        try:
            if self.on_new:
                s = await event.get_sender(); name = getattr(s, "first_name", None) or getattr(s, "title", None) or "?"
                self.on_new(name, (event.message.message or "")[:120])
        except Exception:
            pass

    async def _authorized(self):
        c = await self._client()
        if not await c.is_user_authorized():
            raise RuntimeError(self.t["notin"])
        return c

    # ── вхід (кнопки налаштувань)
    def request_code(self):
        async def go():
            c = await self._client()
            if await c.is_user_authorized():
                return self.t["ok"]
            await c.send_code_request(str(self.cfg.get("phone", "")).strip())
            return self.t["code_sent"]
        return self.call(go())

    def sign_in(self):
        async def go():
            from telethon.errors import SessionPasswordNeededError
            c = await self._client()
            if await c.is_user_authorized():
                return self.t["ok"]
            try:
                await c.sign_in(str(self.cfg.get("phone", "")).strip(), str(self.cfg.get("code", "")).strip())
            except SessionPasswordNeededError:
                pw = str(self.cfg.get("password", "")).strip()
                if not pw:
                    return self.t["need_pw"]
                await c.sign_in(password=pw)
            return self.t["ok"]
        return self.call(go())

    def logout(self):
        async def go():
            if self.client:
                await self.client.log_out()
            return self.t["bye"]
        return self.call(go())

    # ── що вміє Лура
    async def _find(self, c, chat):
        chat = str(chat).strip()
        if chat.lstrip("-").isdigit():
            return int(chat)
        if chat.lower() in ("me", "saved", "я", "збережене", "избранное"):
            return "me"
        low = chat.lower(); best = None
        async for d in c.iter_dialogs(limit=200):
            nm = (d.name or "").lower()
            if nm == low:
                return d.id
            if low in nm and best is None:
                best = d.id
        return best

    def chats(self, limit=15, only_unread=False):
        async def go():
            c = await self._authorized(); out = []
            async for d in c.iter_dialogs(limit=100):
                if only_unread and not d.unread_count:
                    continue
                last = (d.message.message or "") if d.message else ""
                out.append(f"{d.name or d.id} (id {d.id})" + (f" · непрочитаних: {d.unread_count}" if d.unread_count else "") + (f" · {last[:60]}" if last else ""))
                if len(out) >= int(limit):
                    break
            return "\n".join(out) or self.t["none"]
        return self.call(go())

    def read(self, chat, limit=15):
        async def go():
            c = await self._authorized(); cid = await self._find(c, chat)
            if cid is None:
                return self.t["nochat"] + str(chat)
            rows = []
            async for m in c.iter_messages(cid, limit=max(1, min(int(limit), 40))):
                who = "я" if m.out else ((getattr(await m.get_sender(), "first_name", None) or "?") if m.sender_id else "?")
                txt = m.message or ("[" + type(m.media).__name__ + "]" if m.media else "")
                rows.append(f"[{m.date.astimezone().strftime('%d.%m %H:%M')}] {who}: {txt}")
            return "\n".join(reversed(rows)) or self.t["none"]
        return self.call(go())

    def send(self, chat, text="", file=None):
        if time.time() - self._last_send < 1.0:
            return self.t["wait"]
        async def go():
            c = await self._authorized(); cid = await self._find(c, chat)
            if cid is None:
                return self.t["nochat"] + str(chat)
            if file:
                await c.send_file(cid, str(file), caption=text or None)
            elif text:
                await c.send_message(cid, text)
            return self.t["sent"]
        r = self.call(go(), 120); self._last_send = time.time(); return r

    def mark_read(self, chat):
        async def go():
            c = await self._authorized(); cid = await self._find(c, chat)
            if cid is None:
                return self.t["nochat"] + str(chat)
            await c.send_read_acknowledge(cid)
            return "OK"
        return self.call(go())

    def unread_total(self):
        async def go():
            c = await self._authorized(); n = 0
            async for d in c.iter_dialogs(limit=100):
                n += d.unread_count or 0
            return self.t["unread"] + str(n)
        return self.call(go())


def register(api):
    """Плагін НЕ додає жодних панелей чи кнопок «відкрити Telegram». Лише налаштування входу та інструменти для Лури."""
    state = {"tg": None}

    def tg():
        if state["tg"] is None:
            state["tg"] = Tg(api.data_dir(), api.language, api.config)
            state["tg"].on_new = on_new
        return state["tg"]

    def on_new(name, text):
        if api.config.get("notify", True):
            try:
                api.ui(lambda: api.notify(f"Telegram · {name}: {text}", 6000))
            except Exception:
                pass

    def safe(fn, *a, **kw):
        try:
            if not Tg.available():
                return TX.get(api.language, TX["en"])["need"]
            return fn(*a, **kw)
        except Exception as ex:
            return TX.get(api.language, TX["en"])["err"] + f"{type(ex).__name__}: {ex}"

    # ── інструменти (автоматичні — Лура користується ними сама)
    api.add_tool("chats", "Telegram: список чатів користувача з кількістю непрочитаних. Викликай, коли питають «що в Telegram», «хто мені писав».",
                 {"limit": {"type": "number", "description": "скільки чатів показати (типово 15)"}, "only_unread": {"type": "boolean", "description": "лише з непрочитаними"}},
                 lambda limit=15, only_unread=False: safe(lambda: tg().chats(limit, only_unread)))
    api.add_tool("read", "Telegram: прочитати останні повідомлення чату (за назвою/іменем або id).",
                 {"chat": {"type": "string", "description": "ім'я чату чи людини, або id"}, "limit": {"type": "number", "description": "скільки повідомлень (типово 15)"}, "_required": ["chat"]},
                 lambda chat, limit=15: safe(lambda: tg().read(chat, limit)))
    api.add_tool("send", "Telegram: написати повідомлення в чат. ВИКЛИКАЙ ЛИШЕ коли користувач прямо попросив надіслати; текст — саме той, що він хоче.",
                 {"chat": {"type": "string", "description": "ім'я чату/людини або id"}, "text": {"type": "string", "description": "текст повідомлення"}, "_required": ["chat", "text"]},
                 lambda chat, text: safe(lambda: tg().send(chat, text)))
    api.add_tool("send_file", "Telegram: надіслати файл у чат. ВИКЛИКАЙ ЛИШЕ коли користувач прямо попросив.",
                 {"chat": {"type": "string", "description": "ім'я чату/людини або id"}, "path": {"type": "string", "description": "повний шлях до файлу"},
                  "caption": {"type": "string", "description": "підпис (необов'язково)"}, "_required": ["chat", "path"]},
                 lambda chat, path, caption="": safe(lambda: tg().send(chat, caption, path) if Path(path).is_file() else "Файл не знайдено: " + str(path)))
    api.add_tool("mark_read", "Telegram: позначити чат прочитаним.", {"chat": {"type": "string", "description": "ім'я чату або id"}, "_required": ["chat"]},
                 lambda chat: safe(lambda: tg().mark_read(chat)))
    api.add_tool("unread", "Telegram: скільки всього непрочитаних повідомлень.", {}, lambda: safe(lambda: tg().unread_total()))

    # ── налаштування: вхід в акаунт (без окремого вікна)
    def act(fn):
        def run():
            def work():
                msg = safe(fn)
                api.ui(lambda: api.notify(str(msg), 6000))
            threading.Thread(target=work, daemon=True).start()
        return run

    L = lambda uk, ru, en: {"uk": uk, "ru": ru, "en": en}
    api.add_settings([
        {"type": "info", "label": L("Лура користується Telegram сама (читає, пише, надсилає файли) — окремого вікна немає. Ключі: my.telegram.org → API development tools. Потрібно: pip install telethon.",
                                    "Лура пользуется Telegram сама (читает, пишет, отправляет файлы) — отдельного окна нет. Ключи: my.telegram.org → API development tools. Нужно: pip install telethon.",
                                    "Lura uses Telegram herself (reads, writes, sends files) — there is no separate window. Keys: my.telegram.org → API development tools. Requires: pip install telethon.")},
        {"key": "api_id", "type": "text", "label": "api_id", "default": ""},
        {"key": "api_hash", "type": "password", "label": "api_hash", "default": ""},
        {"key": "phone", "type": "text", "label": L("Телефон (+380…)", "Телефон (+7…)", "Phone (+1…)"), "default": ""},
        {"type": "button", "label": L("Надіслати код", "Отправить код", "Send code"), "action": act(lambda: tg().request_code())},
        {"key": "code", "type": "text", "label": L("Код із Telegram", "Код из Telegram", "Code from Telegram"), "default": ""},
        {"key": "password", "type": "password", "label": L("Пароль 2FA (якщо є)", "Пароль 2FA (если есть)", "2FA password (if any)"), "default": ""},
        {"type": "button", "label": L("Увійти", "Войти", "Sign in"), "action": act(lambda: tg().sign_in())},
        {"key": "notify", "type": "bool", "label": L("Сповіщати про нові повідомлення", "Уведомлять о новых сообщениях", "Notify about new messages"), "default": True},
        {"type": "button", "label": L("Вийти з акаунта", "Выйти из аккаунта", "Sign out"), "action": act(lambda: tg().logout())},
    ])

    api.add_action(L("Скільки непрочитаних", "Сколько непрочитанных", "Unread count"), act(lambda: tg().unread_total()))
    api.add_hotkey_action("unread", L("Telegram: скільки непрочитаних", "Telegram: сколько непрочитанных", "Telegram: unread count"), act(lambda: tg().unread_total()))
