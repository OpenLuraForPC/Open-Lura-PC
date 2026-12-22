"""Прості голосові команди без ШІ: порівняння з твоїми власними записами (DTW).

Це твої transcribe.py + add_words.py, зібрані в один модуль для Лури:

* CommandStore   — сховище записів (замість words.txt): папка voice_commands/
* record_sample  — запис однієї команди (сам зупиняється, коли ти замовк)
* make_recognizer— розбиває фразу на слова/шаблони й складає текст
* VoiceCommandListener — фоновий потік: слухає мікрофон, віддає фрази в on_phrase
* VoiceCommandDialog   — вікно «Записати команду» для редактора нодів

Потрібні пакети (лише для цього режиму): numpy, sounddevice, librosa, scipy
(numba — за бажанням, прискорює DTW у десятки разів).
"""
from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path

SR = 16000
BLOCK = 480                   # 30 мс
PHRASE_END = 0.7              # секунд тиші = фраза закінчилась
PRE_ROLL = 0.2
MIN_LEN, MAX_LEN = 0.15, 8.0  # допустима довжина фрази, с

MAX_DISTANCE = 60.0
TOLERANCE = 1.15
TOP_N = 50
MIN_F = 5
MAX_WORD_F = 50
DIP = 0.5
MAX_BOUNDS = 14
SEG_PENALTY = 30.0
LEN_BOUNDS = True
MAX_LEN_BOUNDS = 24
LEN_PENALTY = 10.0
DEBUG = False


def missing_packages():
    """Яких пакетів бракує (список імен для pip)."""
    out = []
    for mod, pip in (("numpy", "numpy"), ("sounddevice", "sounddevice"), ("librosa", "librosa"), ("scipy", "scipy")):
        try:
            __import__(mod)
        except Exception:
            out.append(pip)
    return out


# ───────────────────────────── сховище
class CommandStore:
    """Шаблони команд: index.json {назва: [файли .npy]} + самі MFCC у .npy."""

    def __init__(self, folder):
        self.dir = Path(folder)
        self._lock = threading.Lock()
        self._cache = None            # [(name, mfcc)] — не читаємо диск щоразу

    @property
    def index_path(self):
        return self.dir / "index.json"

    def _index(self):
        try:
            d = json.loads(self.index_path.read_text("utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def names(self):
        return sorted(self._index())

    def counts(self):
        return {k: len(v) for k, v in self._index().items()}

    def load(self):
        import numpy as np
        with self._lock:
            if self._cache is not None:
                return list(self._cache)
            out = []
            for name, files in self._index().items():
                for f in files:
                    try:
                        out.append((name, np.load(self.dir / f)))
                    except Exception:
                        pass
            self._cache = out
            return list(out)

    def append(self, name, mf):
        import numpy as np
        name = str(name).strip()
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            idx = self._index()
            fn = f"{abs(hash(name)) % 10**8}_{int(time.time() * 1000)}.npy"
            np.save(self.dir / fn, mf.astype("float32"))
            idx.setdefault(name, []).append(fn)
            self.index_path.write_text(json.dumps(idx, ensure_ascii=False, indent=1), "utf-8")
            self._cache = None

    def delete(self, name):
        with self._lock:
            idx = self._index()
            for f in idx.pop(name, []):
                try:
                    (self.dir / f).unlink()
                except Exception:
                    pass
            self.index_path.write_text(json.dumps(idx, ensure_ascii=False, indent=1), "utf-8")
            self._cache = None


# ───────────────────────────── звук
def main_burst(audio, sr=SR, max_gap=0.15):
    """Лишає найгучніший суцільний фрагмент мовлення (з невеликими запасами)."""
    import numpy as np
    audio = np.asarray(audio, dtype="float32")
    hop = int(sr * 0.02)
    n = len(audio) // hop
    if n < 3:
        return audio
    rms = np.sqrt((audio[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    thr = max(float(rms.max()) * 0.15, 0.004)
    act = rms > thr
    segs, start, gap = [], None, 0
    gap_max = max(1, int(max_gap / 0.02))
    for i, a in enumerate(act):
        if a:
            if start is None:
                start = i
            gap = 0
            end = i
        elif start is not None:
            gap += 1
            if gap > gap_max:
                segs.append((start, end)); start = None
    if start is not None:
        segs.append((start, end))
    if not segs:
        return audio[:0]
    s, e = max(segs, key=lambda se: float(rms[se[0]:se[1] + 1].sum()))
    pad = 5
    return audio[max(0, s - pad) * hop:min(n, e + 1 + pad) * hop]


def features(audio):
    """MFCC 13×T з відніманням середнього (CMN)."""
    import librosa
    mf = librosa.feature.mfcc(y=audio, sr=SR, n_mfcc=13)
    return mf - mf.mean(axis=1, keepdims=True)


def record_sample(max_seconds=6.0, end_silence=0.7, on_level=None, stop_event=None):
    """Записує одну команду: стартує, коли заговориш, і сама зупиняється після паузи
    (або одразу, коли stop_event встановлено — у вікні це клавіша Enter).

    Повертає (MFCC або None, тривалість с). Блокує потік — викликати з робочого.
    """
    import numpy as np
    import sounddevice as sd
    q = queue.Queue()

    def cb(indata, frames, t, status):
        q.put(indata[:, 0].copy())

    noise = []
    buf, pre = [], []
    talking, silent, voiced = False, 0, 0
    sil_max = int(end_silence * SR / BLOCK)
    t0 = time.time()
    with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=BLOCK, callback=cb):
        while time.time() - t0 < 0.5:                       # калібрування шуму
            noise.append(float(np.sqrt(np.mean(q.get() ** 2))))
        thr = max(0.01, float(np.mean(noise)) * 3)
        t0 = time.time()
        while time.time() - t0 < max_seconds + 3:
            if stop_event is not None and stop_event.is_set():
                if buf:
                    drop = int(0.18 * SR / BLOCK)               # відрізаємо клацання Enter у кінці
                    buf = buf[:-drop] if len(buf) > drop + 4 else buf
                break
            try:
                b = q.get(timeout=0.25)
            except queue.Empty:
                continue
            r = float(np.sqrt(np.mean(b ** 2)))
            if on_level:
                on_level(r)
            if not talking:
                pre.append(b); pre = pre[-7:]
                if r > thr:
                    talking, buf, silent, voiced = True, list(pre), 0, 1
                    t0 = time.time() - 3             # ліміт рахуємо від початку мовлення
            else:
                buf.append(b)
                voiced += r > thr
                silent = silent + 1 if r < thr * 0.7 else 0
                if silent >= sil_max or len(buf) * BLOCK / SR >= max_seconds:
                    break
    if not buf or voiced < 4:
        return None, 0.0
    audio = main_burst(np.concatenate(buf), SR, max_gap=0.5)
    if len(audio) < SR * MIN_LEN:
        return None, 0.0
    return features(audio), len(audio) / SR


# ───────────────────────────── DTW
def _dtw_py(C):
    import numpy as np
    n, m = C.shape
    D = np.full((n + 1, m + 1), np.inf)
    D[0, 0] = 0.0
    L = np.zeros((n + 1, m + 1), dtype=np.int32)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            x, y, z = D[i - 1, j - 1], D[i - 1, j], D[i, j - 1]
            if x <= y and x <= z:
                D[i, j] = C[i - 1, j - 1] + x; L[i, j] = L[i - 1, j - 1] + 1
            elif y <= z:
                D[i, j] = C[i - 1, j - 1] + y; L[i, j] = L[i - 1, j] + 1
            else:
                D[i, j] = C[i - 1, j - 1] + z; L[i, j] = L[i, j - 1] + 1
    return D[n, m] / L[n, m]


_dtw_core = None


def _core():
    global _dtw_core
    if _dtw_core is None:
        try:                                  # numba прискорює DTW в десятки разів
            import numba
            import numpy as np
            _dtw_core = numba.njit(cache=True)(_dtw_py)
            _dtw_core(np.ones((2, 2)))
        except Exception:
            _dtw_core = _dtw_py
    return _dtw_core


def distance(a, b):
    from scipy.spatial.distance import cdist
    return _core()(cdist(a.T.astype("float64"), b.T.astype("float64")))


def signature(mf):
    import numpy as np
    return np.concatenate([p.mean(axis=1) for p in np.array_split(mf, 3, axis=1)])


def cmn(mf):
    return mf - mf.mean(axis=1, keepdims=True)


def boundaries(rms):
    import numpy as np
    T = len(rms)
    sm = np.convolve(rms, np.ones(3) / 3, mode="same")
    mean = rms.mean()
    cand = [i for i in range(MIN_F, T - MIN_F)
            if sm[i] <= sm[i - 1] and sm[i] <= sm[i + 1] and sm[i] < DIP * mean]
    cand.sort(key=lambda i: sm[i])
    chosen = []
    for i in cand:
        if all(abs(i - c) >= MIN_F for c in chosen):
            chosen.append(i)
        if len(chosen) >= MAX_BOUNDS:
            break
    return [0] + sorted(chosen) + [T]


def add_length_bounds(b, T, typ):
    import numpy as np
    pts, frontier = set(b), list(b)
    for _ in range(3):
        nxt = []
        for s in frontier:
            for L in typ:
                for p in (s + L, s - L):
                    if MIN_F <= p <= T - MIN_F and all(abs(p - h) >= 3 for h in pts):
                        pts.add(p); nxt.append(p)
        frontier = nxt
    new = sorted(pts - set(b))
    if len(new) > MAX_LEN_BOUNDS:
        idx = np.linspace(0, len(new) - 1, MAX_LEN_BOUNDS).astype(int)
        new = [new[i] for i in idx]
    return sorted(set(b) | set(new))


def make_recognizer(store):
    """Повертає decode(audio float32 16 кГц) -> текст. Кидає RuntimeError, якщо немає записів."""
    import librosa
    import numpy as np
    templates = [(n, mf, signature(mf), mf.shape[1]) for n, mf in store.load()]
    if not templates:
        raise RuntimeError("no_commands")
    sigs = np.stack([t[2] for t in templates])
    lens = np.array([t[3] for t in templates])
    seg_limit = max(MAX_WORD_F, int(1.5 * lens.max()))
    G = MAX_DISTANCE * TOLERANCE
    by_word = {}
    for n_, _, _, ln in templates:
        by_word.setdefault(n_, []).append(ln)
    typ = sorted({int(round(np.median(v) / 3.0) * 3) for v in by_word.values()})
    typ = [L for L in typ if MIN_F <= L <= seg_limit]
    if len(typ) > 8:
        typ = [typ[i] for i in np.linspace(0, len(typ) - 1, 8).astype(int)]
    distance(templates[0][1], templates[0][1])           # прогрів numba

    def best_word(seg):
        n = seg.shape[1]
        ratio = lens / n
        ok = np.where((ratio > 0.5) & (ratio < 2.0))[0]
        if len(ok) == 0:
            return None, np.inf
        d = np.linalg.norm(sigs[ok] - signature(seg), axis=1)
        best_name, best_d = None, np.inf
        for i in ok[np.argsort(d)[:TOP_N]]:
            dist = distance(seg, templates[i][1]) + LEN_PENALTY * abs(np.log(n / lens[i]))
            if dist < best_d:
                best_name, best_d = templates[i][0], dist
        return best_name, best_d

    def decode(audio):
        audio, _ = librosa.effects.trim(np.asarray(audio, dtype="float32"), top_db=25)
        if len(audio) < SR * MIN_LEN:
            return ""
        raw = librosa.feature.mfcc(y=audio, sr=SR, n_mfcc=13)
        rms = librosa.feature.rms(y=audio, frame_length=1024, hop_length=512)[0]
        T = min(raw.shape[1], len(rms))
        raw, rms = raw[:, :T], rms[:T]
        if T < MIN_F:
            return ""
        b = boundaries(rms)
        if LEN_BOUNDS and typ:
            b = add_length_bounds(b, T, typ)
        K = len(b)
        cache = {}

        def seg_score(a, c):
            if (a, c) not in cache:
                i, j = b[a], b[c]
                n = j - i
                cache[(a, c)] = (None, np.inf) if (n < MIN_F or n > seg_limit) else best_word(cmn(raw[:, i:j]))
            return cache[(a, c)]

        best = [np.inf] * K
        best[0] = 0.0
        back = [None] * K
        for c in range(1, K):
            for a in range(c):
                n = b[c] - b[a]
                name, d = seg_score(a, c)
                if name is None or d >= G:
                    cost, word = G * n + SEG_PENALTY, None
                else:
                    cost, word = d * n + SEG_PENALTY, name
                if best[a] + cost < best[c]:
                    best[c] = best[a] + cost
                    back[c] = (a, word, d)
        words, c = [], K - 1
        while c > 0:
            a, word, d = back[c]
            if DEBUG:
                print(f"   кадри {b[a]}-{b[c]}: {word} ({d:.1f})")
            if word:
                words.append(word)
            c = a
        return " ".join(reversed(words))

    return decode


# ───────────────────────────── слухач
class VoiceCommandListener:
    """Фоновий потік: слухає мікрофон і віддає розпізнані фрази.

    on_phrase(text) та on_error(msg) викликаються з робочого потоку.
    is_muted() -> True, поки Лура сама говорить (щоб не чути себе).
    """

    def __init__(self, store, on_phrase, on_error=None, is_muted=None):
        self.store, self.on_phrase, self.on_error = store, on_phrase, on_error
        self.is_muted = is_muted or (lambda: False)
        self._stop = threading.Event()
        self._thread = None
        self.level = 0.0

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="lura-voice-cmd")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def reload(self):
        """Після нового запису — перезапуск, щоб підхопити шаблони."""
        self.stop()
        t = self._thread
        if t is not None:
            t.join(timeout=2)
        self.start()

    def _err(self, msg):
        if self.on_error:
            try: self.on_error(msg)
            except Exception: pass

    def _run(self):
        try:
            import numpy as np
            import sounddevice as sd
            decode = make_recognizer(self.store)
        except RuntimeError as exc:
            self._err("Немає записаних команд" if str(exc) == "no_commands" else str(exc)); return
        except Exception as exc:
            self._err(f"{type(exc).__name__}: {exc}"); return
        q = queue.Queue()

        def cb(indata, frames, t, status):
            q.put(indata[:, 0].copy())

        try:
            stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=BLOCK, callback=cb)
            stream.start()
        except Exception as exc:
            self._err(f"Мікрофон: {exc}"); return
        try:
            noise, t0 = [], time.time()
            while time.time() - t0 < 1.0 and not self._stop.is_set():
                noise.append(float(np.sqrt(np.mean(q.get() ** 2))))
            start_thr = max(0.01, float(np.mean(noise or [0.0])) * 3)
            end_thr = start_thr * 0.7
            pre, pre_max = [], int(PRE_ROLL * SR / BLOCK)
            sil_max = int(PHRASE_END * SR / BLOCK)
            max_blocks = int(MAX_LEN * SR / BLOCK)
            recording, buf, silent = False, [], 0
            while not self._stop.is_set():
                try:
                    block = q.get(timeout=0.3)
                except queue.Empty:
                    continue
                if self.is_muted():                      # Лура говорить — ігноруємо звук
                    recording, buf, pre = False, [], []
                    continue
                rms = float(np.sqrt(np.mean(block ** 2)))
                self.level = rms
                if not recording:
                    pre.append(block); pre = pre[-pre_max:]
                    if rms > start_thr:
                        recording, buf, silent = True, list(pre), 0
                else:
                    buf.append(block)
                    silent = silent + 1 if rms < end_thr else 0
                    if silent >= sil_max or len(buf) >= max_blocks:
                        audio = np.concatenate(buf)
                        recording, buf, pre = False, [], []
                        try:
                            text = decode(audio)
                        except Exception as exc:
                            self._err(f"{type(exc).__name__}: {exc}"); continue
                        if text:
                            try: self.on_phrase(text)
                            except Exception: pass
        finally:
            try:
                stream.stop(); stream.close()
            except Exception:
                pass


# ───────────────────────────── вікно запису
def open_dialog(parent, store, tr=lambda s: s, preset="", on_change=None):
    """Модальне вікно: записати команду (кілька разів) і керувати записаними."""
    from PyQt6.QtCore import QObject, Qt, pyqtSignal
    from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                                 QSpinBox, QVBoxLayout)

    miss = missing_packages()
    if miss:
        QMessageBox.warning(parent, "Lura", tr("Для голосових команд встанови: ") + "pip install " + " ".join(miss) + " numba")
        return

    class Sig(QObject):
        status = pyqtSignal(str)
        done = pyqtSignal()

    class Dlg(QDialog):
        """Enter: коли йде запис — завершує його; коли ні — починає запис."""
        def keyPressEvent(self, e):
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                on_enter()
                return
            super().keyPressEvent(e)

    stop_evt = threading.Event()

    def on_enter():
        if busy["on"]:
            stop_evt.set()
        else:
            start()

    dlg = Dlg(parent)
    dlg.setWindowTitle(tr("Голосові команди"))
    dlg.setMinimumWidth(420)
    lay = QVBoxLayout(dlg)
    hint = QLabel(tr("Введи слово або фразу, натисни Enter (або «Записати») і промов її кілька разів. "
                     "Enter під час запису — закінчити цей запис; він також сам зупиняється, коли ти замовкаєш. Що більше записів, то краще розпізнає."))
    hint.setWordWrap(True)
    lay.addWidget(hint)
    name = QLineEdit(preset)
    name.setPlaceholderText(tr("Слово або фраза, напр. «увімкни музику»"))
    lay.addWidget(name)
    row = QHBoxLayout()
    row.addWidget(QLabel(tr("Скільки разів записати:")))
    cnt = QSpinBox(); cnt.setRange(1, 20); cnt.setValue(5)
    row.addWidget(cnt); row.addStretch(1)
    lay.addLayout(row)
    status = QLabel("")
    status.setWordWrap(True)
    lay.addWidget(status)
    rec = QPushButton(tr("Записати"))
    rec.setAutoDefault(False)
    rec.setDefault(False)
    lay.addWidget(rec)
    lst = QListWidget()
    lst.setMinimumHeight(120)
    lay.addWidget(lst)
    bottom = QHBoxLayout()
    delb = QPushButton(tr("Видалити вибрану"))
    closeb = QPushButton(tr("Готово"))
    delb.setAutoDefault(False)
    closeb.setAutoDefault(False)
    bottom.addWidget(delb); bottom.addStretch(1); bottom.addWidget(closeb)
    lay.addLayout(bottom)

    sig = Sig()
    sig.status.connect(status.setText)
    busy = {"on": False}

    def refill():
        lst.clear()
        for n, c in sorted(store.counts().items()):
            lst.addItem(f"{n}  ·  {c}")

    def pick():
        it = lst.currentItem()
        if it:
            name.setText(it.text().rsplit("  ·  ", 1)[0])

    lst.itemClicked.connect(lambda *_: pick())

    def finished():
        busy["on"] = False
        rec.setEnabled(True)
        refill()
        if on_change:
            try: on_change()
            except Exception: pass

    sig.done.connect(finished)

    def work(word, n):
        ok = 0
        try:
            for i in range(n):
                stop_evt.clear()
                sig.status.emit(f"[{i + 1}/{n}] " + tr("говори… (Enter — закінчити запис)"))
                mf, dur = record_sample(stop_event=stop_evt)
                if mf is None:
                    sig.status.emit(tr("Занадто тихо, ще раз")); time.sleep(0.8)
                    stop_evt.clear()
                    mf, dur = record_sample(stop_event=stop_evt)
                    if mf is None:
                        continue
                store.append(word, mf); ok += 1
                sig.status.emit(f"[{i + 1}/{n}] " + tr("записано") + f" {dur:.2f} " + tr("с"))
                time.sleep(0.7)
            sig.status.emit(tr("Готово: ") + f"«{word}» +{ok}")
        except Exception as exc:
            sig.status.emit(f"{type(exc).__name__}: {exc}")
        finally:
            sig.done.emit()

    def start():
        word = name.text().strip()
        if not word or busy["on"]:
            return
        busy["on"] = True
        rec.setEnabled(False)
        threading.Thread(target=work, args=(word, cnt.value()), daemon=True).start()

    def delete():
        it = lst.currentItem()
        if not it:
            return
        store.delete(it.text().rsplit("  ·  ", 1)[0])
        refill()
        if on_change:
            try: on_change()
            except Exception: pass

    rec.clicked.connect(on_enter)
    name.returnPressed.connect(on_enter)
    delb.clicked.connect(delete)
    closeb.clicked.connect(dlg.accept)
    refill()
    dlg.exec()
