"""Синхронізація губ зі справжнім звуком озвучення.

Раніше рот рухався за ТЕКСТОМ відразу, як з'являлась бульбашка, — тобто задовго до того,
як Fish Audio синтезує й почне грати голос. Тепер:

1. З готового аудіофайлу (mp3/wav/opus) береться огинаюча гучності (envelope);
2. у момент старту відтворення таймер кожні ~33 мс шле в мордашку рівень 0..1 (luraMouth);
3. рот відкривається рівно настільки, наскільки голосно звучить голос.

Огинаюча читається через ffmpeg (є, коли є ffplay), WAV — через wave, а як нічого нема —
малюється ритм за текстом на реальну тривалість файлу (оцінка за розміром).
"""
from __future__ import annotations

import io
import math
import shutil
import subprocess
import time
import wave

HOP = 0.02          # крок огинаючої, с
RATE = 16000


def _pcm_from_wav(data: bytes):
    import numpy as np
    with wave.open(io.BytesIO(data), "rb") as w:
        n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("wav width")
    a = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, fr


def decode_pcm(path):
    """Файл → (float32 моно, частота). Кидає виняток, якщо жоден шлях не спрацював."""
    import numpy as np
    from pathlib import Path
    data = Path(path).read_bytes()
    if data[:4] == b"RIFF":
        try:
            return _pcm_from_wav(data)
        except Exception:
            pass
    ff = shutil.which("ffmpeg")
    if ff:
        kw = {}
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW
        r = subprocess.run([ff, "-v", "quiet", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                           capture_output=True, timeout=30, **kw)
        if r.returncode == 0 and r.stdout:
            return np.frombuffer(r.stdout, dtype="<i2").astype("float32") / 32768.0, RATE
    try:
        import miniaudio
        d = miniaudio.decode(data, nchannels=1, sample_rate=RATE, output_format=miniaudio.SampleFormat.SIGNED16)
        return np.frombuffer(d.samples, dtype="<i2").astype("float32") / 32768.0, RATE
    except Exception:
        pass
    raise RuntimeError("no decoder")


def envelope(path):
    """Рівні відкриття рота 0..1 з кроком HOP. Повертає (levels, duration_s)."""
    import numpy as np
    a, fr = decode_pcm(path)
    dur = len(a) / float(fr)
    hop = max(1, int(fr * HOP))
    n = len(a) // hop
    if n < 2:
        return [], dur
    rms = np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    ref = float(np.percentile(rms, 95)) or 1e-6
    lv = np.clip(rms / ref, 0, 1.15)
    floor = 0.10                                  # тихий шум/дихання — рот закритий
    lv = np.where(lv < floor, 0.0, (lv - floor) / (1 - floor))
    lv = np.clip(lv, 0, 1) ** 0.7                 # стиснення: тихі склади теж видно
    k = np.array([0.25, 0.5, 0.25])               # легке згладжування, щоб не «тремтіло»
    lv = np.convolve(lv, k, mode="same")
    return [round(float(x), 3) for x in lv], dur


def text_envelope(text, duration):
    """Запасний варіант без декодера: склади за текстом, розтягнуті на реальну тривалість."""
    vow = set("аяоёуюиыеэіїєaeiouy")
    seq = []
    for ch in str(text).lower():
        if ch in vow:
            seq.append(1.0)
        elif ch in ",.!?…—:;\n":
            seq += [0.0, 0.0]
        elif ch in "бпмвфbpmvf":
            seq.append(0.0)
    if not seq:
        return []
    n = max(2, int(duration / HOP))
    out = []
    for i in range(n):
        v = seq[int(i * len(seq) / n)]
        phase = (i * len(seq) / n) % 1.0
        out.append(round(v * (0.55 + 0.45 * math.sin(phase * math.pi)), 3))
    return out


class LipSync:
    """Таймер у GUI-потоці: за годинником відтворення шле рівень рота в JS."""

    def __init__(self, send_js, make_timer):
        self._js = send_js
        self._timer = make_timer(33, self._tick)
        self._levels, self._t0, self._on, self._peak_t = [], 0.0, False, 0.0
        self.active = False

    def start(self, levels, latency=0.0):
        """levels — з envelope(); latency — скільки програвач «запізнюється» до реального звуку."""
        if not levels:
            return False
        self._levels, self._t0 = levels, time.monotonic() + latency
        self.active = True
        self._timer.start()
        return True

    def stop(self):
        if self.active:
            self._js("window.luraMouth && window.luraMouth(-1)")
        self.active = False
        self._levels = []
        self._timer.stop()

    def _tick(self):
        if not self.active:
            return
        i = int((time.monotonic() - self._t0) / HOP)
        if i < 0:
            return
        if i >= len(self._levels):
            self.stop()
            return
        self._js("window.luraMouth && window.luraMouth(%.2f)" % self._levels[i])
