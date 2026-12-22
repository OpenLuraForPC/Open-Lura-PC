"""Керування плеєрами, які ВЖЕ є на ПК (YouTube Music у браузері/застосунку, Spotify, Apple Music, VLC…),
і запуск стрімінгових сервісів. Лура нічого не качає й не обходить — вона лише тисне «медіа-клавіші» ОС
та відкриває сайти/застосунки сервісів.

* Windows: медіа-клавіші (play/pause, next, prev, stop) + «що зараз грає» через системний медіа-сеанс
  (потрібен необов'язковий пакет:  pip install winsdk).
* Linux: playerctl (MPRIS): повні команди й назва треку.   sudo apt install playerctl
* macOS: Spotify / Music через osascript.
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import threading
import urllib.parse

# назва → (шаблон пошуку, головна сторінка)
SERVICES = {
    "youtube_music": ("YouTube Music", "https://music.youtube.com/search?q={q}", "https://music.youtube.com/"),
    "spotify":       ("Spotify", "https://open.spotify.com/search/{q}", "https://open.spotify.com/"),
    "apple_music":   ("Apple Music", "https://music.apple.com/search?term={q}", "https://music.apple.com/"),
    "soundcloud":    ("SoundCloud", "https://soundcloud.com/search?q={q}", "https://soundcloud.com/"),
    "deezer":        ("Deezer", "https://www.deezer.com/search/{q}", "https://www.deezer.com/"),
    "youtube":       ("YouTube", "https://www.youtube.com/results?search_query={q}", "https://www.youtube.com/"),
}


def service_url(key, query=""):
    """Адреса сервісу: пошук за запитом або головна сторінка."""
    name, search, home = SERVICES.get(key, SERVICES["youtube_music"])
    q = str(query or "").strip()
    return search.format(q=urllib.parse.quote(q)) if q else home


def resolve_service(text):
    """«spotify: queen» → ('spotify', 'queen'); без префікса — YouTube Music."""
    t = str(text or "").strip()
    for key, (title, _s, _h) in SERVICES.items():
        for alias in (key, key.replace("_", " "), title.lower()):
            if t.lower().startswith(alias + ":"):
                return key, t[len(alias) + 1:].strip()
    return "youtube_music", t


def _run(cmd, timeout=3):
    kw = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


class SystemMedia:
    """Один інтерфейс для всіх систем. Усі методи безпечні: повертають False/None, якщо нічого не вийшло."""

    VK = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2}

    def backend(self):
        if sys.platform.startswith("win"):
            return "windows"
        if sys.platform == "darwin":
            return "macos"
        return "linux" if shutil.which("playerctl") else "none"

    def key(self, action):
        """action: play_pause | next | prev | stop."""
        b = self.backend()
        try:
            if b == "windows":
                import ctypes
                vk = self.VK[action]
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk, 0, 2, 0)          # KEYEVENTF_KEYUP
                return True
            if b == "linux":
                cmd = {"play_pause": "play-pause", "next": "next", "prev": "previous", "stop": "stop"}[action]
                return _run(["playerctl", cmd]).returncode == 0
            if b == "macos":
                verb = {"play_pause": "playpause", "next": "next track", "prev": "previous track", "stop": "pause"}[action]
                for app in ("Spotify", "Music"):
                    r = _run(["osascript", "-e", f'if application "{app}" is running then tell application "{app}" to {verb}'])
                    if r.returncode == 0 and r.stdout.strip() != "missing value":
                        return True
        except Exception:
            pass
        return False

    def now_playing(self):
        """{'title','artist','app','playing'} або None (ніщо не грає / система не віддає)."""
        b = self.backend()
        try:
            if b == "linux":
                r = _run(["playerctl", "metadata", "--format", "{{title}}\t{{artist}}\t{{playerName}}\t{{status}}"])
                if r.returncode == 0 and r.stdout.strip():
                    t, a, app, st = (r.stdout.strip().split("\t") + ["", "", "", ""])[:4]
                    return {"title": t, "artist": a, "app": app, "playing": st.lower() == "playing"}
            elif b == "windows":
                return self._win_now()
            elif b == "macos":
                for app in ("Spotify", "Music"):
                    r = _run(["osascript", "-e", f'if application "{app}" is running then tell application "{app}" to '
                              f'(name of current track) & "\\t" & (artist of current track) & "\\t" & (player state as string)'])
                    if r.returncode == 0 and r.stdout.strip():
                        t, a, st = (r.stdout.strip().split("\t") + ["", "", ""])[:3]
                        return {"title": t, "artist": a, "app": app, "playing": st.lower().startswith("play")}
        except Exception:
            pass
        return None

    @staticmethod
    def _win_now():
        try:
            from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
        except Exception:
            return None

        async def go():
            mgr = await M.request_async()
            s = mgr.get_current_session()
            if s is None:
                return None
            p = await s.try_get_media_properties_async()
            st = s.get_playback_info().playback_status
            return {"title": p.title or "", "artist": p.artist or "", "app": (s.source_app_user_model_id or "").split("!")[0],
                    "playing": int(st) == 4}               # 4 = Playing
        res = {}
        th = threading.Thread(target=lambda: res.setdefault("v", asyncio.run(go())), daemon=True)
        th.start(); th.join(3)
        return res.get("v")
