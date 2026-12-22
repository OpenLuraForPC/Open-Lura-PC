"""Керування браузером Chrome через Chrome DevTools Protocol.

Жодних зовнішніх залежностей: мінімальний WebSocket-клієнт (RFC 6455) написаний тут,
на стандартній бібліотеці. Працює з будь-якою версією Chrome, Edge, Chromium, Brave —
все, що вміє DevTools Protocol.

Як працює:
  * Chrome запускається з --remote-debugging-port (або ми підключаємось до вже запущеного);
  * далі — звичайні команди CDP: Page.*, Runtime.*, Input.*, Target.*;
  * кліки та введення — справжні події миші/клавіатури (Input.*), а не el.click(),
    тож сайти поводиться так само, як від живої людини.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

IS_WIN = sys.platform.startswith("win")

DEFAULT_PORT = 9222


class WebSocketError(RuntimeError):
    """Помилка з'єднання з Chrome (незакритий WebSocket, обрив, таймаут)."""


class ChromeError(RuntimeError):
    """Chrome відповів помилкою або не відповів узагалі."""


# ───────────────────────────────────────────────────────────── WebSocket-клієнт
class WebSocketClient:
    """Мінімальний клієнт WebSocket: надсилає й читає текстові кадри."""

    def __init__(self, url: str, timeout: float = 30.0):
        self.url = url
        self.timeout = timeout
        self.sock: socket.socket | None = None
        self._buf = b""

    # --- з'єднання
    def connect(self) -> "WebSocketClient":
        u = urllib.parse.urlparse(self.url)
        host = u.hostname or "127.0.0.1"
        port = u.port or 80
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        try:
            self.sock = socket.create_connection((host, port), timeout=self.timeout)
            self.sock.settimeout(self.timeout)
        except OSError as exc:
            raise WebSocketError(f"не вдалося підключитися до {host}:{port} ({exc})") from exc
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        try:
            self.sock.sendall(request.encode("ascii"))
            head = self._read_until(b"\r\n\r\n")
        except OSError as exc:
            self.close()
            raise WebSocketError(str(exc)) from exc
        status = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        if " 101" not in status:
            self.close()
            raise WebSocketError(f"Chrome не погодив WebSocket ({status.strip()})")
        return self

    def close(self) -> None:
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass
        self.sock = None

    # --- внутрішнє
    def _read_until(self, marker: bytes) -> bytes:
        while marker not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WebSocketError("з'єднання закрите під час рукостикання")
            self._buf += chunk
        idx = self._buf.index(marker) + len(marker)
        head, self._buf = self._buf[:idx], self._buf[idx:]
        return head

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            try:
                chunk = self.sock.recv(max(4096, n - len(self._buf)))
            except socket.timeout as exc:
                raise TimeoutError("Chrome не відповів вчасно") from exc
            except OSError as exc:
                raise WebSocketError(str(exc)) from exc
            if not chunk:
                raise WebSocketError("з'єднання закрите")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read_frame(self):
        head = self._read_exact(2)
        fin = bool(head[0] & 0x80)
        opcode = head[0] & 0x0F
        masked = bool(head[1] & 0x80)
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._read_exact(8))[0]
        if length > 96 * 1024 * 1024:
            raise WebSocketError("надто великий кадр від Chrome")
        mask = self._read_exact(4) if masked else None
        payload = self._read_exact(length) if length else b""
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self.sock is None:
            raise WebSocketError("з'єднання закрите")
        header = bytearray()
        header.append(0x80 | opcode)
        n = len(payload)
        mask = os.urandom(4)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        try:
            self.sock.sendall(bytes(header) + masked)
        except OSError as exc:
            raise WebSocketError(str(exc)) from exc

    # --- публічне
    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self, timeout: float | None = None) -> str:
        """Наступне текстове повідомлення (події CDP теж приходять сюди)."""
        if timeout is not None and self.sock is not None:
            self.sock.settimeout(timeout)
        try:
            frag = b""
            while True:
                fin, opcode, payload = self._read_frame()
                if opcode == 0x8:
                    raise WebSocketError("Chrome закрив з'єднання")
                if opcode == 0x9:
                    self._send_frame(0xA, payload)
                    continue
                if opcode == 0xA:
                    continue
                if opcode in (0x1, 0x2):
                    frag = payload
                elif opcode == 0x0:
                    frag += payload
                else:
                    continue
                if fin:
                    return frag.decode("utf-8", "replace")
        finally:
            if timeout is not None and self.sock is not None:
                try:
                    self.sock.settimeout(self.timeout)
                except OSError:
                    pass


# ─────────────────────────────────────────────────────────── Клавіші для Input
_MODIFIERS = {"ctrl": 2, "control": 2, "alt": 1, "shift": 8, "meta": 4, "cmd": 4, "command": 4, "win": 4, "super": 4}

# назва → (virtualKeyCode, code, key, text)
KEYS = {
    "enter": (13, "Enter", "Enter", "\r"), "return": (13, "Enter", "Enter", "\r"),
    "tab": (9, "Tab", "Tab", "\t"),
    "escape": (27, "Escape", "Escape", ""), "esc": (27, "Escape", "Escape", ""),
    "backspace": (8, "Backspace", "Backspace", ""),
    "delete": (46, "Delete", "Delete", ""), "del": (46, "Delete", "Delete", ""),
    "space": (32, "Space", " ", " "),
    "up": (38, "ArrowUp", "ArrowUp", ""), "down": (40, "ArrowDown", "ArrowDown", ""),
    "left": (37, "ArrowLeft", "ArrowLeft", ""), "right": (39, "ArrowRight", "ArrowRight", ""),
    "arrowup": (38, "ArrowUp", "ArrowUp", ""), "arrowdown": (40, "ArrowDown", "ArrowDown", ""),
    "arrowleft": (37, "ArrowLeft", "ArrowLeft", ""), "arrowright": (39, "ArrowRight", "ArrowRight", ""),
    "home": (36, "Home", "Home", ""), "end": (35, "End", "End", ""),
    "pageup": (33, "PageUp", "PageUp", ""), "pagedown": (34, "PageDown", "PageDown", ""),
    "f5": (116, "F5", "F5", ""), "f11": (122, "F11", "F11", ""),
    "ctrl+a": (65, "KeyA", "a", "a"), "ctrl+c": (67, "KeyC", "c", "c"),
    "ctrl+v": (86, "KeyV", "v", "v"), "ctrl+x": (88, "KeyX", "x", "x"),
    "ctrl+z": (90, "KeyZ", "z", "z"), "ctrl+s": (83, "KeyS", "s", "s"),
    "ctrl+f": (70, "KeyF", "f", "f"), "ctrl+l": (76, "KeyL", "l", "l"),
    "ctrl+r": (82, "KeyR", "r", "r"), "ctrl+w": (87, "KeyW", "w", "w"),
    "ctrl+t": (84, "KeyT", "t", "t"), "ctrl+n": (78, "KeyN", "n", "n"),
    "alt+left": (37, "ArrowLeft", "ArrowLeft", ""), "alt+right": (39, "ArrowRight", "ArrowRight", ""),
    "alt+home": (36, "Home", "Home", ""), "alt+down": (40, "ArrowDown", "ArrowDown", ""),
}


# ───────────────────────────────────────────────────────── сесія однієї вкладки
class PageSession:
    """Одна вкладка Chrome: надсилає команди CDP і чекає на відповідь із тим самим id."""

    def __init__(self, ws_url: str, timeout: float = 30.0):
        self.ws = WebSocketClient(ws_url, timeout).connect()
        self._next_id = 0
        self.events: list[dict] = []

    def close(self) -> None:
        self.ws.close()

    def call(self, method: str, params: dict | None = None, timeout: float | None = None) -> dict:
        self._next_id += 1
        mid = self._next_id
        self.ws.send_text(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + (timeout or self.ws.timeout)
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError(f"Chrome не відповів на «{method}»")
            try:
                raw = self.ws.recv_text(timeout=left)
            except TimeoutError:
                raise TimeoutError(f"Chrome не відповів на «{method}»") from None
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if msg.get("id") == mid:
                if msg.get("error"):
                    raise ChromeError(str(msg["error"]))
                return msg.get("result") or {}
            if "method" in msg:
                self.events.append(msg)
                if len(self.events) > 300:
                    del self.events[:100]

    def evaluate(self, expression: str, timeout: float | None = None):
        """Виконує JavaScript і повертає значення (за потреби — awaitPromise)."""
        res = self.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
            "userGesture": True, "allowUnsafeEvalBlockedByCSP": True,
        }, timeout=timeout)
        if res.get("exceptionDetails"):
            det = res["exceptionDetails"]
            text = det.get("exception", {}).get("description") or det.get("text") or "помилка в JS"
            raise ChromeError(str(text)[:400])
        return (res.get("result") or {}).get("value")

    def key(self, name: str) -> None:
        parts = [p.strip().lower() for p in str(name or "").split("+") if p.strip()]
        if not parts:
            return
        mods = 0
        for m in parts[:-1]:
            mods |= _MODIFIERS.get(m, 0)
        last = parts[-1]
        vk, code, key, text = KEYS.get(last, (0, "", last, ""))
        if vk == 0 and len(last) == 1:
            vk = ord(last.upper())
            code = "Key" + last.upper()
            key = last
            text = last
        down = {"windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk, "modifiers": mods,
                "key": key, "code": code}
        if text:
            self.call("Input.dispatchKeyEvent", {**down, "type": "keyDown", "text": text, "unmodifiedText": text})
        else:
            self.call("Input.dispatchKeyEvent", {**down, "type": "rawKeyDown"})
        self.call("Input.dispatchKeyEvent", {**down, "type": "keyUp"})

    def click_at(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        b = "left" if button in ("left", "", None) else ("right" if button == "right" else "middle")
        bt = {"left": 1, "right": 2, "middle": 4}.get(b, 1)
        common = {"x": int(x), "y": int(y), "button": b, "buttons": bt, "clickCount": 2 if double else 1}
        self.call("Input.dispatchMouseEvent", {**common, "type": "mouseMoved", "buttons": 0})
        self.call("Input.dispatchMouseEvent", {**common, "type": "mousePressed"})
        self.call("Input.dispatchMouseEvent", {**common, "type": "mouseReleased", "buttons": 0})

    def insert_text(self, text: str) -> None:
        if text:
            self.call("Input.insertText", {"text": text})


# ─────────────────────────────────────────────────────────── контролер Chrome
class BrowserController:
    """Керує Chrome: запуск, вкладки, навігація, читання, кліки, введення, скріншоти."""

    def __init__(self, port: int = DEFAULT_PORT, chrome_path: str = "", profile_dir: str = "",
                 attach_only: bool = False, timeout: float = 30.0):
        self.port = int(port or DEFAULT_PORT)
        self.chrome_path = str(chrome_path or "")
        self.profile_dir = str(profile_dir or "")
        self.attach_only = bool(attach_only)
        self.timeout = timeout
        self._lock = threading.RLock()
        self._page: PageSession | None = None
        self._target_id = ""
        self._browser_ws = ""
        self._started = False

    # ── HTTP-частина протоколу
    def _http(self, path: str, method: str = "GET", timeout: float = 8.0) -> str:
        url = f"http://127.0.0.1:{self.port}{path}"
        req = urllib.request.Request(url, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace")

    def version(self) -> dict:
        try:
            return json.loads(self._http("/json/version"))
        except Exception as exc:
            raise ChromeError(f"Chrome не відповідає на порту {self.port} ({exc})") from exc

    def targets(self) -> list[dict]:
        data = json.loads(self._http("/json/list"))
        return data if isinstance(data, list) else []

    def pages(self) -> list[dict]:
        return [t for t in self.targets() if t.get("type") == "page"]

    def is_running(self) -> bool:
        try:
            self.version()
            return True
        except Exception:
            return False

    # ── запуск Chrome
    def find_chrome(self) -> str:
        if self.chrome_path and os.path.exists(self.chrome_path):
            return self.chrome_path
        candidates: list[str] = []
        if IS_WIN:
            for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
                base = os.environ.get(var)
                if base:
                    candidates.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
            candidates.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome",
                                          "Application", "chrome.exe"))
        elif sys.platform == "darwin":
            candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                           "/Applications/Chromium.app/Contents/MacOS/Chromium",
                           "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
        else:
            for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                         "microsoft-edge", "brave-browser"):
                found = shutil.which(name)
                if found:
                    candidates.append(found)
        for c in candidates:
            if c and os.path.exists(c):
                return c
        return ""

    def ensure(self) -> tuple[bool, str]:
        """Підключається до Chrome або запускає його. Повертає (вдалося, повідомлення)."""
        with self._lock:
            if self.is_running():
                self._started = False
                return True, f"Chrome вже працює (порт {self.port})."
            if self.attach_only:
                return False, (f"Chrome не запущено з --remote-debugging-port={self.port}. "
                               "Запусти Chrome з цим прапорцем або вимкни «підключатись до наявного».")
            exe = self.find_chrome()
            if not exe:
                return False, ("не знайшов Chrome. Вкажи шлях до chrome.exe у налаштуваннях "
                               "або встанови Google Chrome.")
            profile = self.profile_dir or os.path.join(os.path.expanduser("~"), ".lura", "chrome-profile")
            args = [exe, f"--remote-debugging-port={self.port}", f"--user-data-dir={profile}",
                    "--no-first-run", "--no-default-browser-check", "--disable-features=Translate",
                    "--new-window", "about:blank"]
            try:
                subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 stdin=subprocess.DEVNULL)
            except OSError as exc:
                return False, f"не вдалося запустити Chrome: {exc}"
            self._started = True
            for _ in range(80):                       # до 20 секунд на старт
                time.sleep(.25)
                if self.is_running():
                    return True, f"Chrome запущено (порт {self.port})."
            return False, "Chrome запустився, але не відповідає на порту відладки."

    # ── сесія вкладки
    def _page_by_target(self, target_id: str) -> dict | None:
        for t in self.pages():
            if t.get("id") == target_id:
                return t
        return None

    def _session_for(self, target_id: str) -> PageSession:
        if self._page is not None and self._target_id == target_id:
            return self._page
        target = self._page_by_target(target_id)
        if not target:
            raise ChromeError("вкладку не знайдено")
        ws_url = target.get("webSocketDebuggerUrl") or ""
        if not ws_url:
            raise ChromeError("Chrome не дав адресу вкладки")
        if self._page is not None:
            try:
                self._page.close()
            except Exception:
                pass
        self._page = PageSession(ws_url, self.timeout)
        self._target_id = target_id
        try:
            self._page.call("Page.enable")
            self._page.call("Runtime.enable")
            self._page.call("Log.enable")
        except Exception:
            pass
        return self._page

    def session(self) -> PageSession:
        """Поточна вкладка (перша, якщо ще не вибрана)."""
        with self._lock:
            if self._page is not None and self._target_id:
                return self._page
            pages = self.pages()
            if not pages:
                raise ChromeError("у Chrome немає вкладок")
            return self._session_for(pages[0].get("id", ""))

    # ── браузерний рівень (вкладки, цілі)
    def _browser_session(self) -> PageSession:
        info = self.version()
        ws_url = info.get("webSocketDebuggerUrl") or ""
        if not ws_url:
            raise ChromeError("Chrome не дав адресу браузера")
        if not self._browser_ws:
            self._browser_ws = ws_url
        return PageSession(self._browser_ws, self.timeout)

    # ── дії ──────────────────────────────────────────────────────────────────
    def list_tabs(self) -> str:
        pages = self.pages()
        if not pages:
            return "У Chrome немає вкладок."
        lines = []
        for i, t in enumerate(pages):
            mark = "▶ " if t.get("id") == self._target_id else "  "
            title = (t.get("title") or "(без назви)").strip()[:70]
            url = (t.get("url") or "")[:140]
            lines.append(f"{mark}{i}. {title}\n    {url}")
        return "Вкладки Chrome:\n" + "\n".join(lines)

    def switch_tab(self, tab) -> str:
        pages = self.pages()
        if not pages:
            return "У Chrome немає вкладок."
        target = None
        try:
            idx = int(tab)
        except (TypeError, ValueError):
            idx = -1
        if 0 <= idx < len(pages):
            target = pages[idx]
        else:
            key = str(tab or "").strip().lower()
            for t in pages:
                if t.get("id", "").lower() == key or key and key in (t.get("title") or "").lower():
                    target = t
                    break
        if target is None:
            return f"Не знайшла вкладку «{tab}». Вкладки: {len(pages)}."
        self._session_for(target.get("id", ""))
        return f"Перейшла на вкладку: {(target.get('title') or '')[:70]}\n{target.get('url', '')}"

    def new_tab(self, url: str = "") -> str:
        target_url = self._normalize_url(url) if url else "about:blank"
        try:
            bs = self._browser_session()
            res = bs.call("Target.createTarget", {"url": target_url})
            bs.close()
            tid = res.get("targetId", "")
        except Exception:
            try:
                self._http("/json/new?" + urllib.parse.quote(target_url, safe=""), method="PUT")
            except Exception as exc:
                raise ChromeError(f"не вдалося відкрити вкладку: {exc}") from exc
            tid = ""
        if tid:
            for _ in range(20):
                t = self._page_by_target(tid)
                if t:
                    self._session_for(tid)
                    break
                time.sleep(.15)
        return f"Відкрила нову вкладку: {target_url}"

    def close_tab(self) -> str:
        if not self._target_id:
            return "Немає активної вкладки."
        tid, self._target_id = self._target_id, ""
        try:
            if self._page:
                self._page.close()
            self._page = None
        except Exception:
            self._page = None
        try:
            bs = self._browser_session()
            bs.call("Target.closeTarget", {"targetId": tid})
            bs.close()
        except Exception:
            pass
        return "Закрила вкладку."

    def navigate(self, url: str, wait: bool = True) -> str:
        target = self._normalize_url(url)
        s = self.session()
        try:
            s.call("Page.navigate", {"url": target})
        except ChromeError as exc:
            if "net::ERR_NAME_NOT_RESOLVED" in str(exc) or "ERR_" in str(exc):
                return f"Не вдалося відкрити {target}: {exc}"
            raise
        if wait:
            self.wait_ready()
        try:
            title = s.evaluate("document.title") or ""
            real = s.evaluate("location.href") or target
        except Exception:
            title, real = "", target
        return f"Відкрила {real}\nЗаголовок: {str(title)[:120]}"

    def wait_ready(self, timeout: float = 12.0) -> bool:
        s = self.session()
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if s.evaluate("document.readyState") in ("interactive", "complete"):
                    return True
            except Exception:
                pass
            time.sleep(.2)
        return False

    def read_page(self, max_chars: int = 6000) -> str:
        s = self.session()
        try:
            url = s.evaluate("location.href") or ""
            title = s.evaluate("document.title") or ""
        except Exception:
            url = title = ""
        text = s.evaluate(
            "(function(){const b=document.body;if(!b)return '';let t=b.innerText||'';"
            "return t.replace(/\\n{3,}/g,'\\n\\n').trim();})()") or ""
        text = re.sub(r"[ \t]{2,}", " ", text).strip()
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n… (обрізано, усього {len(text)} символів)"
        head = f"Сторінка: {url}\nЗаголовок: {title}\n" if url else ""
        return head + (text or "(тексту сторінки немає)")

    def find_text(self, query: str, limit: int = 12) -> str:
        s = self.session()
        js = """(function(){
          const q=%s.toLowerCase();const out=[];
          const sel='a,button,[role=button],input,textarea,label,h1,h2,h3,li,td,span,div,p';
          for(const el of document.querySelectorAll(sel)){
            if(out.length>=%d)break;
            const t=((el.innerText||el.value||el.getAttribute('aria-label')||el.getAttribute('placeholder')||'')+'').trim();
            if(!t)continue;
            const low=t.toLowerCase();
            if(low.indexOf(q)<0)continue;
            const r=el.getBoundingClientRect();
            out.push({text:t.slice(0,90),tag:el.tagName.toLowerCase(),x:Math.round(r.left+r.width/2),
                      y:Math.round(r.top+r.height/2),visible:r.width>0&&r.height>0});
          }
          return out;
        })()""" % (json.dumps(str(query)), int(limit))
        try:
            items = s.evaluate(js) or []
        except ChromeError as exc:
            return f"Не вдалося шукати: {exc}"
        if not items:
            return f"Не знайшла «{query}» на сторінці."
        lines = [f"Знайдено «{query}» — {len(items)} збігів:"]
        for it in items:
            pos = f"x={it['x']} y={it['y']}" if it.get("visible") else "поза екраном"
            lines.append(f"  • [{it.get('tag')}] {it.get('text')}  ({pos})")
        return "\n".join(lines)

    def _locate(self, selector: str = "", text: str = "") -> dict:
        """Знаходить елемент і повертає його координати (у системі вікна Chrome)."""
        s = self.session()
        if selector:
            js = """(function(){const el=document.querySelector(%s);
              if(!el)return {ok:false,error:'елемент не знайдено'};
              el.scrollIntoView({block:'center',inline:'center',behavior:'instant'});
              return {ok:true};})()""" % json.dumps(selector)
            s.evaluate(js)
            js2 = """(function(){const el=document.querySelector(%s);
              if(!el)return {ok:false,error:'елемент не знайдено'};
              const r=el.getBoundingClientRect();
              return {ok:true,x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),
                      text:((el.innerText||el.value||el.getAttribute('aria-label')||el.tagName)+'').trim().slice(0,120),
                      tag:el.tagName.toLowerCase()};})()""" % json.dumps(selector)
            return s.evaluate(js2) or {"ok": False, "error": "елемент не знайдено"}
        if text:
            js = """(function(){const q=%s.toLowerCase();let best=null;
              const sel='a,button,[role=button],input[type=button],input[type=submit],[onclick],label,li,td,span,p,div';
              for(const el of document.querySelectorAll(sel)){
                if(el.children.length>4)continue;
                const t=((el.innerText||el.value||el.getAttribute('aria-label')||'')+'').trim();
                if(!t)continue;const low=t.toLowerCase();
                if(low===q){best=el;break;}
                if(!best&&low.indexOf(q)>=0&&t.length<=q.length+80)best=el;
              }
              if(!best)return {ok:false,error:'текст не знайдено'};
              best.scrollIntoView({block:'center',inline:'center',behavior:'instant'});
              return {ok:true};})()""" % json.dumps(str(text))
            s.evaluate(js)
            js2 = """(function(){const q=%s.toLowerCase();let best=null;
              const sel='a,button,[role=button],input[type=button],input[type=submit],[onclick],label,li,td,span,p,div';
              for(const el of document.querySelectorAll(sel)){
                if(el.children.length>4)continue;
                const t=((el.innerText||el.value||el.getAttribute('aria-label')||'')+'').trim();
                if(!t)continue;const low=t.toLowerCase();
                if(low===q){best=el;break;}
                if(!best&&low.indexOf(q)>=0&&t.length<=q.length+80)best=el;
              }
              if(!best)return {ok:false,error:'текст не знайдено'};
              const r=best.getBoundingClientRect();
              return {ok:true,x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),
                      text:((best.innerText||best.value||'')+'').trim().slice(0,120),
                      tag:best.tagName.toLowerCase()};})()""" % json.dumps(str(text))
            return s.evaluate(js2) or {"ok": False, "error": "текст не знайдено"}
        return {"ok": False, "error": "не вказано selector або text"}

    def click(self, selector: str = "", text: str = "", x=None, y=None, button: str = "left",
              double: bool = False) -> str:
        s = self.session()
        if x is not None and y is not None:
            s.click_at(int(x), int(y), button, double)
            return f"Клікнула у точку x={int(x)} y={int(y)}."
        loc = self._locate(selector, text)
        if not loc.get("ok"):
            return f"Не знайшла що клікнути: {loc.get('error', 'невідомо')}."
        s.click_at(int(loc["x"]), int(loc["y"]), button, double)
        what = loc.get("text") or loc.get("tag") or ""
        return f"Клікнула: {what} (x={loc['x']}, y={loc['y']})."

    def type_text(self, text: str, selector: str = "", press_enter: bool = False) -> str:
        s = self.session()
        if selector:
            js = """(function(){const el=document.querySelector(%s);
              if(!el)return false;el.focus();return true;})()""" % json.dumps(selector)
            if not s.evaluate(js):
                return f"Не знайшла поле {selector}."
        s.insert_text(str(text))
        if press_enter:
            s.key("enter")
        return f"Надрукувала {len(str(text))} символів." + (" і натиснула Enter." if press_enter else "")

    def press(self, key: str) -> str:
        s = self.session()
        s.key(key)
        return f"Натиснула {key}."

    def scroll(self, amount: int = 400) -> str:
        s = self.session()
        js = """(function(){window.scrollBy({top:%d,left:0,behavior:'instant'});
          return {y:Math.round(window.scrollY),h:document.body?document.body.scrollHeight:0};})()""" % int(amount)
        try:
            info = s.evaluate(js) or {}
        except Exception:
            s.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 10, "y": 10,
                                               "deltaX": 0, "deltaY": int(amount)})
            return f"Прокрутила на {amount}."
        return f"Прокрутила на {amount} (позиція {info.get('y', '?')})."

    def evaluate(self, js: str) -> str:
        s = self.session()
        value = s.evaluate(js)
        try:
            out = json.dumps(value, ensure_ascii=False, indent=1)
        except Exception:
            out = str(value)
        if len(out) > 6000:
            out = out[:6000] + "\n… (обрізано)"
        return out

    def screenshot(self) -> tuple[bytes, str]:
        """PNG-знімок видимої частини сторінки + адреса сторінки."""
        s = self.session()
        try:
            url = s.evaluate("location.href") or ""
        except Exception:
            url = ""
        res = s.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False},
                     timeout=40)
        data = res.get("data") or ""
        if not data:
            raise ChromeError("Chrome не повернув знімок екрана")
        return base64.b64decode(data), url

    def console(self, limit: int = 25) -> str:
        s = self.session()
        out = []
        for ev in s.events[-400:]:
            m = ev.get("method")
            if m == "Runtime.consoleAPICalled":
                args = " ".join(str(a.get("value", a.get("description", ""))) for a in ev.get("params", {}).get("args", []))
                out.append(f"[{ev.get('params', {}).get('type', 'log')}] {args[:300]}")
            elif m == "Runtime.exceptionThrown":
                d = ev.get("params", {}).get("exceptionDetails", {})
                out.append(f"[помилка] {(d.get('exception') or {}).get('description', d.get('text', ''))[:300]}")
            elif m == "Log.entryAdded":
                e = ev.get("params", {}).get("entry", {})
                out.append(f"[{e.get('level', 'log')}] {str(e.get('text', ''))[:300]}")
        if not out:
            return "Консоль порожня (або її ще не читали)."
        return "Консоль сторінки:\n" + "\n".join(out[-limit:])

    def back(self) -> str:
        return self._history(-1)

    def forward(self) -> str:
        return self._history(1)

    def _history(self, delta: int) -> str:
        s = self.session()
        try:
            hist = s.call("Page.getNavigationHistory")
            entries = hist.get("entries") or []
            idx = hist.get("currentIndex", 0)
            new_idx = idx + delta
            if new_idx < 0 or new_idx >= len(entries):
                return "Історії в цьому напрямку немає."
            s.call("Page.navigateToHistoryEntry", {"entryId": entries[new_idx].get("id")})
            self.wait_ready()
            return f"Перейшла: {entries[new_idx].get('url', '')}"
        except Exception as exc:
            return f"Не вдалося змінити історію: {exc}"

    def reload(self) -> str:
        s = self.session()
        s.call("Page.reload")
        self.wait_ready()
        return "Перезавантажила сторінку."

    def set_content(self, html: str) -> str:
        s = self.session()
        s.call("Page.setDocumentContent", {"frameId": s.call("Page.getFrameTree").get("frameTree", {}).get("frame", {}).get("id", ""),
                                           "html": str(html)})
        return "Замінила вміст сторінки."

    # ── допоміжне
    def _normalize_url(self, url: str) -> str:
        u = str(url or "").strip()
        if not u:
            return "about:blank"
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", u):
            if u.startswith("//"):
                u = "https:" + u
            elif "." in u.split("/")[0] and " " not in u:
                u = "https://" + u
            else:
                u = "https://duckduckgo.com/?q=" + urllib.parse.quote(u)
        return u
