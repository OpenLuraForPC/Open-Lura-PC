"""Голос: запис з мікрофона, розпізнавання мовлення та озвучення відповідей.

Три шари, кожен працює окремо:

1. **Мікрофон** — numpy + sounddevice. Якщо sounddevice немає — запасний шлях
   через Qt (QAudioInput). Обидва дають моно 16 кГц float32.

2. **Голосова активність (VAD)** — поріг гучності, автокалібрування на тиші,
   буфер «перед» фразою (щоб не втратити перше слово) і кінець фрази за тишею.
   Це чистий Python — його можна перевіряти без Qt.

3. **Розпізнавання** — локальний Whisper (faster-whisper, модель качається
   сама) або API: OpenAI-сумісний (/audio/transcriptions) чи Google Gemini.

Промовлятися з Лурою: мікрофон у чаті → говориш → текст з'являється в полі
живо, як у ChatGPT; писати можна паралельно. Мова — з налаштувань програми.

Озвучення відповідей — окремо: Fish Audio синтезує голос (FishTTS), а
відтворення йде ланцюжком Qt Multimedia → ffplay → програма системи →
winsound (play_audio_file).
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# ═══════════════════════════════════════════════════════ мовні налаштування
LANGS = ("uk", "ru", "en")
LANG_NAMES = {"uk": "Українська", "ru": "Русский", "en": "English"}
SAMPLE_RATE = 16000
BLOCK_MS = 30
BLOCK = SAMPLE_RATE * BLOCK_MS // 1000

# Локальні моделі faster-whisper: назва → (репозиторій, приблизний розмір МБ)
HF_BASE = "https://huggingface.co"
HF_MIRRORS = ("https://huggingface.co", "https://hf-mirror.com")     # якщо основний недоступний — пробуємо дзеркало


def ascii_path(p):
    """ctranslate2 на Windows не відкриває файли в шляхах із кирилицею («Unable to open file model.bin»).
    Повертає ASCII-варіант шляху (короткий 8.3 на Windows) або None, якщо його не існує."""
    s_ = str(p)
    if s_.isascii():
        return s_
    if os.name == "nt":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(s_, buf, 1024) and buf.value.isascii():
                return buf.value
        except Exception:
            pass
    return None


def ascii_models_dir():
    """Тека для моделей, шлях до якої гарантовано без кирилиці."""
    cands = []
    if os.name == "nt":
        cands += [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Lura" / "whisper",
                  Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Lura" / "whisper"]
    cands += [Path.home() / ".lura" / "whisper", Path(__import__("tempfile").gettempdir()) / "lura_whisper"]
    for c in cands:
        if not str(c).isascii():
            continue
        try:
            c.mkdir(parents=True, exist_ok=True)
            probe = c / ".w"; probe.write_text("1"); probe.unlink()
            return c
        except Exception:
            continue
    return cands[-1]


def explain_stt_error(exc, service="", model=""):
    """Людське пояснення помилки розпізнавання (замість обрізаного «400: {»)."""
    t = str(exc)
    low = t.lower()
    m = re.search(r'"message"\s*:\s*"([^"]+)"', t)
    api_msg = m.group(1) if m else ""
    if "model.bin" in low or "unable to open" in low:
        return "Модель Whisper пошкоджена або шлях до неї містить кирилицю. Лура перекачає її в безпечну теку — спробуй ще раз."
    if "cublas" in low or "cudnn" in low or "cuda" in low:
        return "Відеокарта (CUDA) недоступна — перемикаюсь на процесор."
    if "faster-whisper" in low and "не встановлено" in low:
        return "Не встановлено faster-whisper: pip install faster-whisper"
    code = re.match(r"\s*(\d{3})", t)
    code = int(code.group(1)) if code else 0
    if code in (401, 403):
        return f"Ключ API не підходить для {service or 'сервісу'} ({code}). Перевір ключ у «Голос»."
    if code == 404:
        return f"{service or 'Сервіс'} не має розпізнавання мовлення за цією адресою (404). Обери OpenAI, Groq або Google, або Whisper локально."
    if code == 429:
        return "Забагато запитів або закінчився ліміт (429). Зачекай трохи."
    if code == 400 and ("model" in api_msg.lower() or "model" in low):
        return f"Сервіс не знає модель «{model}»: {(api_msg or 'невідома модель').rstrip('.')}. Для Groq — whisper-large-v3-turbo, для OpenAI — whisper-1."
    if code:
        return f"{service or 'API'} відповів {code}: {api_msg or t[:160]}"
    if "timed out" in low or "urlopen" in low or "getaddrinfo" in low or "connection" in low:
        return "Немає зв'язку з сервером розпізнавання. Перевір інтернет."
    return t[:200]


# Розпізнавання через API: де яка адреса й модель. Раніше для БУДЬ-ЯКОГО сервісу ставилась модель whisper-1 —
# Groq її не знає й відповідав 400.
STT_DEFAULTS = {
    "openai": ("https://api.openai.com/v1", "whisper-1", ("whisper-1", "gpt-4o-transcribe", "gpt-4o-mini-transcribe")),
    "groq":   ("https://api.groq.com/openai/v1", "whisper-large-v3-turbo",
               ("whisper-large-v3", "whisper-large-v3-turbo", "distil-whisper-large-v3-en")),
}


def stt_target(service, base="", model=""):
    """(адреса, модель) для сервісу: канонічна адреса й допустима модель; своє дозволено лише для «custom»."""
    svc = str(service or "openai").lower()
    if svc in STT_DEFAULTS:
        b0, m0, ok = STT_DEFAULTS[svc]
        model = str(model or "").strip()
        return b0, (model if model in ok else m0)
    return str(base or "").strip(), (str(model or "").strip() or "whisper-1")
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt",
               "vocabulary.json", "preprocessor_config.json")
LOCAL_MODELS = {
    "tiny":           ("Systran/faster-whisper-tiny", 78),
    "base":           ("Systran/faster-whisper-base", 148),
    "small":          ("Systran/faster-whisper-small", 486),
    "medium":         ("Systran/faster-whisper-medium", 1531),
    "large-v3-turbo": ("deepdml/faster-whisper-large-v3-turbo-ct2", 1622),
    "large-v3":       ("Systran/faster-whisper-large-v3", 3091),
}

# Whisper любить вигадувати фрази, коли звуку немає — відсікаємо їх
HALLUCINATIONS = {
    "дякую за перегляд", "дякуємо за перегляд", "продовження слідує", "субтитри",
    "спасибо за просмотр", "продолжение следует", "субтитры",
    "thanks for watching", "thank you for watching", "thank you", "you",
    "підписуйтеся", "подписывайтесь", "subscribe", "bye", "bye.",
}


def _fix_cuda_dll_paths():
    """Windows + faster-whisper на CUDA: DLL-и з nvidia-пакетів мають бути в PATH.

    Так само, як у твоєму скрипті voice_whisper.py.
    """
    if sys.platform != "win32":
        return
    try:
        import glob
        for p in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(p)
            except Exception:
                pass
            os.environ["PATH"] = p + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def to_float32(audio):
    """Що завгодно (список, масив, WAV-байти) → numpy float32 моно 16 кГц."""
    import numpy as np
    if isinstance(audio, (bytes, bytearray)):
        import wave
        with wave.open(io.BytesIO(bytes(audio)), "rb") as w:
            raw = w.readframes(w.getnframes())
        return np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    return np.asarray(audio, dtype="float32")


def rms(block) -> float:
    """Гучність блоку (середньоквадратичне) — чим більше, тим голосніше."""
    n = len(block)
    if not n:
        return 0.0
    try:
        import numpy as np
        a = np.asarray(block, dtype="float32")
        return float(np.sqrt(np.mean(a * a)))
    except Exception:
        pass
    acc = 0.0
    for v in block:
        acc += float(v) * float(v)
    return math.sqrt(acc / n)


# ═══════════════════════════════════════════════ 1. голосова активність (VAD)
class VoiceActivity:
    """Поріг голосу й межі фрази.

    threshold=None → поріг підбирається сам (калібрування на тиші).
    Живий текст: цикл живий, поки не набралося скільки-то голосних блоків.
    """

    def __init__(self, threshold=None, preroll=12, end_silence=27, min_voiced=8, max_blocks=1000,
                 calib_ms=600, block_ms=BLOCK_MS):
        self.threshold = threshold
        self.preroll = preroll
        self.end_silence = end_silence
        self.min_voiced = min_voiced
        self.max_blocks = max_blocks
        self.calib_ms = calib_ms
        self.block_ms = block_ms
        self.reset()

    def reset(self):
        self.chunks = []          # плоский список float32 — не копіюємо щоразу
        self.preroll_buf = []
        self.voiced = False
        self.silence = 0
        self.voiced_blocks = 0
        self.n_blocks = 0         # кількість блоків (не семплів!)
        self._calib = []

    def calibrate(self, blocks) -> float:
        """Поріг із тиші.

        Важливо: беремо найтихіші блоки. Людина часто починає говорити ще
        доти, як поріг підбереться — якщо взяти всі блоки, мовлення потрапило
        б у вимірку, поріг вийшов би завищеним, і Лура «слухала» б у порожнечу.
        """
        levels = sorted(rms(b) for b in blocks if len(b))
        if not levels:
            self.threshold = 0.01
            return self.threshold
        quiet = levels[:max(1, int(len(levels) * 0.5))]        # найтихіша половина
        k = max(0, int(len(quiet) * 0.9) - 1)
        thr = quiet[k] * 2.5
        # і вище 0,06 не піднімаємо: у шумному місці інакше ми нічого не почуємо
        self.threshold = max(0.004, min(thr, 0.06))
        return self.threshold

    def loud(self, block) -> bool:
        if self.threshold is None:
            return False
        return rms(block) > self.threshold

    def feed(self, block):
        """Віддає блок. Повертає "start" / "end" / None.

        Якщо поріг не заданий — перші ~0,6 с слугують для калібрування і за ними поріг
        підбирається сам."""
        if self.threshold is None:
            self._calib.append(block)
            if len(self._calib) * self.block_ms >= self.calib_ms:
                calib, self._calib = self._calib, []
                self.calibrate(calib)
                # Звук, накопичений під час калібрування, НЕ викидаємо: якщо людина почала говорити одразу,
                # її перші слова (раніше їх «з'їдало» калібрування) повертаються в початок фрази.
                first = next((i for i, b in enumerate(calib) if self.loud(b)), None)
                if first is None:
                    self.preroll_buf = list(calib[-self.preroll:])
                    return None
                tail = calib[max(0, first - self.preroll):]
                self.voiced, self.chunks, self.silence, self.voiced_blocks = True, [], 0, 0
                for b in tail: self.chunks.extend(b)
                self.n_blocks = len(tail)
                for b in calib[first:]:
                    if self.loud(b): self.silence, self.voiced_blocks = 0, self.voiced_blocks + 1
                    else: self.silence += 1
                return "start"
            return None
        if not self.voiced:
            self.preroll_buf.append(block)
            if len(self.preroll_buf) > self.preroll:
                del self.preroll_buf[0]
            if self.loud(block):
                self.voiced = True
                self.chunks = []
                for b in self.preroll_buf: self.chunks.extend(b)
                self.n_blocks = len(self.preroll_buf)
                self.silence = 0
                self.voiced_blocks = 1
                return "start"
            return None
        self.chunks.extend(block)
        self.n_blocks += 1
        if self.loud(block):
            self.silence = 0
            self.voiced_blocks += 1
        else:
            self.silence += 1
        if self.silence >= self.end_silence or self.n_blocks >= self.max_blocks:
            if self.voiced_blocks >= self.min_voiced:
                return "end"
            # замало голосного звуку — це не фраза (трік, стук): відкидаємо й слухаємо далі
            self.reset()
            return None
        return None

    def speaking(self) -> bool:
        return self.voiced and self.voiced_blocks >= self.min_voiced

    def audio(self):
        """Увесь запис фрази як один список float32."""
        return self.chunks
# Що просимо в Gemini, коли мова відома (або визначається сама)
LANG_PROMPTS = {
    "uk": ("Розпізнай мовлення з аудіо. Мова — українська. "
           "Поверни лише дослівний текст, без пояснень і без лапок."),
    "ru": ("Распознай речь на аудио. Язык — русский. "
           "Верни только дословный текст, без пояснений и без кавычек."),
    "en": ("Transcribe the speech in the audio. The language is English. "
           "Return only the verbatim text, no explanations, no quotes."),
    "": ("Розпізнай мовлення з аудіо (мова може бути українською, російською або "
         "англійською). Поверни лише дослівний текст, без пояснень і без лапок."),
}


class WhisperModelManager:
    """Де лежить модель Whisper і як її завантажити (з прогресом)."""

    def __init__(self, base_dir):
        self.base = Path(base_dir)

    def folder(self, name: str) -> Path:
        return self.base / str(name or "").strip()

    def repo(self, name: str) -> str:
        return LOCAL_MODELS.get(str(name or "").strip(), ("", 0))[0]

    def find_ready(self, name: str):
        """Готова модель: наша тека або кеш HuggingFace. None — треба качати."""
        name = str(name or "").strip()
        if not name: return None
        f = self.folder(name)
        if (f / "model.bin").is_file() and (f / "config.json").is_file() and (f / "model.bin").stat().st_size > 1_000_000:
            return f
        repo = self.repo(name)
        if repo:
            snap = Path.home() / ".cache" / "huggingface" / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots"
            if snap.is_dir():
                try:
                    for d in sorted(snap.iterdir()):
                        if (d / "model.bin").is_file() and (d / "config.json").is_file():
                            return d
                except OSError:
                    pass
        return None

    def _repo_files(self, repo):
        """Файли моделі в репозиторії (щоб качати саме потрібні)."""
        try:
            j = None
            for hb in HF_MIRRORS:
                try:
                    with urllib.request.urlopen(urllib.request.Request(f"{hb}/api/models/{repo}", headers={"User-Agent": "Mozilla/5.0 (Lura)"}), timeout=30) as r:
                        j = json.loads(r.read().decode("utf-8")); break
                except Exception:
                    continue
            if j is None: raise RuntimeError("hf")
            names = [s.get("rfilename") for s in (j.get("siblings") or [])]
            names = sorted(n for n in names if n and "/" not in n)
            return names or list(MODEL_FILES)
        except Exception:
            return list(MODEL_FILES)

    def download(self, name: str, progress=None, cancel=None):
        """Качає модель у нашу теку. progress(done, total, label) — прогрес."""
        name = str(name or "").strip()
        repo = self.repo(name)
        if not repo:
            raise RuntimeError("невідома модель Whisper: " + name)
        dest = self.folder(name)
        dest.mkdir(parents=True, exist_ok=True)
        files = self._repo_files(repo)
        total = 0
        for fname in files:
            for hb in HF_MIRRORS:
                try:
                    req = urllib.request.Request(f"{hb}/{repo}/resolve/main/{fname}", method="HEAD", headers={"User-Agent": "Mozilla/5.0 (Lura)"})
                    with urllib.request.urlopen(req, timeout=20) as r:
                        total += int(r.headers.get("Content-Length") or 0)
                    break
                except Exception:
                    continue
        done = 0
        for fname in files:
            if cancel and cancel(): raise RuntimeError("завантаження скасовано")
            tmp = dest / (fname + ".part"); last = None
            for hb in HF_MIRRORS:                       # основний сайт, потім дзеркало
                try:
                    req = urllib.request.Request(f"{hb}/{repo}/resolve/main/{fname}", headers={"User-Agent": "Mozilla/5.0 (Lura)"})
                    start = done
                    with urllib.request.urlopen(req, timeout=120) as r:
                        with open(tmp, "wb") as fh:
                            while True:
                                if cancel and cancel(): raise RuntimeError("завантаження скасовано")
                                chunk = r.read(262144)
                                if not chunk: break
                                fh.write(chunk); done += len(chunk)
                                if progress: progress(done, max(total, done), fname)
                    tmp.replace(dest / fname); last = None; break
                except Exception as exc:
                    done = start; last = exc
                    try: tmp.unlink()
                    except Exception: pass
                    if "скасовано" in str(exc): raise
            if last is not None:
                if fname in ("model.bin", "config.json"): raise last      # без цих файлів модель не працює
        mb = dest / "model.bin"
        if not mb.is_file() or mb.stat().st_size < 1_000_000: raise RuntimeError("Unable to open file 'model.bin': завантаження неповне")
        return dest


class LocalWhisper:
    """Локальне розпізнавання через faster-whisper — як у твоєму скрипті.

    Модель підвантажує faster-whisper сам (у кеш HuggingFace) — треба лише
    один раз дочекатися. CUDA-бібліотеки з pip підхоплюються автоматично.
    """

    def __init__(self, model_name="large-v3-turbo", device="auto", compute_type="auto",
                 model_path=None, langs=None, models_dir=None, status_cb=None):
        self.name = str(model_name or "large-v3-turbo").strip()
        self.device = str(device or "auto").strip().lower()
        self.compute_type = str(compute_type or "auto").strip().lower()
        self.model_path = str(model_path or "").strip()
        self.models_dir = str(models_dir or "").strip()
        self.status_cb = status_cb                      # status_cb("Завантажую модель… 35%") — у рядок стану
        self.langs = tuple(langs or LANGS)
        self._model = None
        self._lock = threading.Lock()

    # ── пристрій і тип обчислень
    def _cuda_ok(self):
        try:
            import ctranslate2
            return ctranslate2.get_cuda_device_count() > 0
        except Exception:
            return False
    def _resolve(self):
        """Що реально запускатимемо: пристрій і тип обчислень."""
        cuda = self._cuda_ok()
        device = self.device
        if device in ("", "auto"):
            device = "cuda" if cuda else "cpu"
        ct = self.compute_type
        if ct in ("", "auto"):
            ct = "float16" if device == "cuda" else "int8"
        return device, ct

    def _say(self, msg):
        if self.status_cb:
            try: self.status_cb(msg)
            except Exception: pass

    def _source(self, force_download=False):
        """Шлях до моделі, який гарантовано відкриється: готова теку (без кирилиці) або свіже завантаження."""
        if self.model_path and Path(self.model_path).is_dir():
            d = Path(self.model_path)
            if (d / "model.bin").is_file():
                ap = ascii_path(d)
                if ap: return ap
        bases = []
        if self.models_dir: bases.append(Path(self.models_dir))
        bases.append(ascii_models_dir())
        if not force_download:
            for b_ in bases:
                ready = WhisperModelManager(b_).find_ready(self.name)
                ap = ascii_path(ready) if ready else None
                if ap: return ap
            try:                                           # кеш HuggingFace — теж лише якщо шлях без кирилиці
                ready = WhisperModelManager(bases[0]).find_ready(self.name)
                ap = ascii_path(ready) if ready else None
                if ap: return ap
            except Exception:
                pass
        # не знайшли — качаємо в теку з ASCII-шляхом
        target = next((b_ for b_ in bases if str(b_).isascii()), ascii_models_dir())
        mgr = WhisperModelManager(target)
        if mgr.repo(self.name):
            try:
                import shutil
                shutil.rmtree(mgr.folder(self.name), ignore_errors=True)    # прибрати битий уламок
            except Exception:
                pass
            def prog(done, total, label):
                self._say(f"Завантажую модель Whisper {self.name}… {int(100 * done / max(total, 1))}%")
            self._say(f"Завантажую модель Whisper {self.name}…")
            return str(mgr.download(self.name, progress=prog))
        return self.name                                  # невідома назва — хай faster-whisper розбирається сам

    def _load(self):
        """Завантажує модель (один раз, у потоці)."""
        with self._lock:
            if self._model is not None:
                return self._model
            _fix_cuda_dll_paths()
            try:
                from faster_whisper import WhisperModel
            except Exception as exc:
                raise RuntimeError("не встановлено faster-whisper (pip install faster-whisper)") from exc
            device, ct = self._resolve()
            last = None
            for attempt in range(2):
                try:
                    src = self._source(force_download=attempt == 1)
                    try:
                        self._model = WhisperModel(src, device=device, compute_type=ct)
                    except Exception as exc:
                        if device == "cuda":                       # немає CUDA-бібліотек → процесор
                            device, ct = "cpu", "int8"
                            self._model = WhisperModel(src, device=device, compute_type=ct)
                        else:
                            raise exc
                    self._device_used, self._compute_used = device, ct
                    return self._model
                except Exception as exc:
                    last = exc                                     # пошкоджена модель → друга спроба з перекачуванням
            raise RuntimeError(explain_stt_error(last)) from last

    def warmup(self):
        """Завантажити модель у фоні, щоб перше слово не затрималося."""
        def worker():
            try:
                self._load()
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def describe(self):
        """Короткий опис рушія — показати в налаштуваннях і рядку стану."""
        device, ct = self._resolve()
        return f"Whisper {self.name} · {device}/{ct}"

    def detect_lang(self, audio):
        """Яку мову чуємо — за ймовірностями моделі (як у твоєму скрипті)."""
        try:
            model = self._load()
            res = model.detect_language(to_float32(audio))
            probs = dict(res[-1] if isinstance(res[-1], (list, tuple, dict)) else res[1])
            return max(self.langs, key=lambda l: probs.get(l, 0.0))
        except Exception:
            return self.langs[0] if self.langs else "uk"

    def transcribe(self, audio, lang=None):
        """audio — PCM (список float32). Повертає (текст, мова)."""
        # faster-whisper не вміє приймати сирі байти — лише шлях, файл або масив numpy.
        # Раніше сюди йшов WAV у bytes, тому розпізнавання падало на кожній фразі.
        wav = to_float32(audio)
        if len(wav) < SAMPLE_RATE * 0.2:
            return "", lang or ""
        lang = str(lang or "").strip().lower()
        if lang not in LANGS:
            lang = self.detect_lang(wav)
        try:
            model = self._load()
        except Exception as exc:
            raise RuntimeError(f"faster-whisper: {exc}") from exc
        def run(m):
            segs, _i = m.transcribe(
                wav, language=lang, beam_size=5,
                vad_filter=True, vad_parameters=dict(min_silence_duration_ms=500),
                condition_on_previous_text=False, no_speech_threshold=0.6,
            )
            return list(segs)                       # генератор виконується тут — помилки CUDA вилізуть саме тут
        try:
            segments = run(model)
        except Exception as exc:
            if any(w in str(exc).lower() for w in ("cublas", "cudnn", "cuda")):
                with self._lock:
                    self._model = None
                    self.device, self.compute_type = "cpu", "int8"
                segments = run(self._load())
            else:
                raise RuntimeError(explain_stt_error(exc)) from exc
        parts = []
        for s in segments:
            if getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -1.0:
                continue
            piece = (getattr(s, "text", "") or "").strip()
            if piece: parts.append(piece)
        text = " ".join(parts).strip()
        if text.lower().strip(" .!") in HALLUCINATIONS or len(text) < 2:
            text = ""
        return text, lang


class ApiTranscriber:
    """Розпізнавання через API: OpenAI-сумісний /audio/transcriptions або Google Gemini."""

    def __init__(self, service="openai", base="", key="", model="whisper-1"):
        self.service = str(service or "openai").lower()
        self.base = str(base or "").strip()
        self.key = str(key or "").strip()
        self.model = str(model or "whisper-1").strip()

    def _openai_endpoint(self):
        b = self.base.rstrip("/")
        if b.endswith("/audio/transcriptions"):
            return b
        if b.endswith("/v1"):
            return b + "/audio/transcriptions"
        return b + "/v1/audio/transcriptions"

    def _multipart(self, wav: bytes, lang=None, field="file", filename="audio.wav"):
        boundary = "----LuraVoice" + os.urandom(8).hex()
        out = io.BytesIO()
        def field_part(name, value):
            out.write(f"--{boundary}\r\n".encode())
            out.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            out.write(str(value).encode("utf-8"))
            out.write(b"\r\n")
        out.write(f"--{boundary}\r\n".encode())
        out.write(f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode())
        out.write(b"Content-Type: audio/wav\r\n\r\n")
        out.write(wav)
        out.write(b"\r\n")
        field_part("model", self.model)
        if lang and lang in LANGS:                 # сервер знає мову — не гадає
            field_part("language", lang)
        field_part("response_format", "json")
        out.write(f"--{boundary}--\r\n".encode())
        return out.getvalue(), f"multipart/form-data; boundary={boundary}"

    def transcribe(self, audio, lang=None):
        """audio — PCM (список float32) або готовий WAV. Повертає (текст, мова).

        Мова — з налаштувань програми (uk/ru/en). Якщо порожньо або невідома —
        сервер визначить сам.
        """
        wav = audio if isinstance(audio, (bytes, bytearray)) else pcm_to_wav(audio)
        lang = str(lang or "").strip().lower()
        lang = lang if lang in LANGS else ""
        if len(wav) < 44 + 2 * SAMPLE_RATE * 0.3:               # коротше 0,3 с сервіси відхиляють (400)
            return "", (lang or "auto")
        if self.service == "google":
            return self._transcribe_google(wav, lang), (lang or "auto")
        return self._transcribe_openai(wav, lang), (lang or "auto")

    def _transcribe_openai(self, wav: bytes, lang=None):
        body, ctype = self._multipart(wav, lang)
        url = self._openai_endpoint()
        headers = {"Content-Type": ctype, "User-Agent": "Mozilla/5.0 (Lura)"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:600]
            if exc.code == 400 and lang and "language" in detail.lower():      # сервер не знає цю мову — без підказки
                return self._transcribe_openai(wav, "")
            raise RuntimeError(explain_stt_error(f"{exc.code}: {detail}", self.service, self.model)) from exc
        except Exception as exc:
            raise RuntimeError(explain_stt_error(exc, self.service, self.model)) from exc
        try:
            j = json.loads(data)
        except Exception:
            return data.strip()
        if isinstance(j, dict) and j.get("text"):
            return str(j["text"]).strip()
        return str(data).strip()

    def _transcribe_google(self, wav: bytes, lang=None):
        if not self.key:
            raise RuntimeError("не вказано ключ Google API")
        from urllib.parse import quote
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{quote(self.model, safe='')}"
               ":generateContent")
        payload = {
            "contents": [{"role": "user", "parts": [
                {"inline_data": {"mime_type": "audio/wav", "data": __import__("base64").b64encode(wav).decode("ascii")}},
                {"text": (LANG_PROMPTS.get(lang) or LANG_PROMPTS[""])},
            ]}],
            "generationConfig": {"temperature": 0.0},
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": self.key},
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                j = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(explain_stt_error(f"{exc.code}: {exc.read().decode('utf-8','replace')[:600]}", "Google", self.model)) from exc
        except Exception as exc:
            raise RuntimeError(explain_stt_error(exc, "Google", self.model)) from exc
        parts = ((j.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts).strip()


# ═══════════════════════════════════════════════════════ 4. вставка в поле вводу
def merge_spoken(text, span, spoken):
    """Вставляє розпізнане мовлення в текст, не зачіпаючи те, що надрукував користувач.

    span — (початок, кінець) попереднього фрагмента мовлення в тексті (або None).
    Повертає (новий текст, новий span).
    """
    text = str(text or ""); spoken = str(spoken or "")
    n = len(text)
    s, e = span if span else (n, n)
    s = max(0, min(int(s), n)); e = max(s, min(int(e), n))
    return text[:s] + spoken + text[e:], (s, s + len(spoken))


def shift_span(prev, new, span):
    """Користувач надрукував у поле, поки ми говорили.

    • надрукував ПІСЛЯ фрагмента — фрагмент лишається на місці;
    • надрукував ПЕРЕД фрагментом — зсуваємо фрагмент на довжину надрукованого;
    • поправив сам фрагмент — більше не чіпаємо його (None).
    """
    if not span: return span
    prev = str(prev or ""); new = str(new or "")
    s, e = span
    if s > len(new): return None
    e = min(e, len(new))
    if new[s:e] != prev[s:e]: return None          # фрагмент змінили — не чіпаємо
    delta = len(new) - len(prev)
    if delta and new[:s] != prev[:s]:               # надруковано перед фрагментом
        return (s + delta, e + delta)
    return (s, e)


# ═══════════════════════════════════════════════════════ 5. озвучення відповідей (Fish Audio)
# Голос зафіксований розробником — користувач його не змінює (поле ID прибрано з налаштувань)
FISH_VOICE_ID = "a1bbf3357f924f1694502d87e06af66b"


class FishError(RuntimeError):
    """Помилка Fish Audio: повідомлення сервера + HTTP-код."""

    def __init__(self, message, code=0):
        super().__init__(message); self.code = int(code or 0)


class FishTTS:
    """Синтез мовлення через Fish Audio — Лура може говорити вголос.

    Документація: https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech

    * `POST https://api.fish.audio/v1/tts`, заголовок `model`:
      `s1` (застарілий), `s2-pro`, `s2.1-pro`, `s2.1-pro-free`, `drama-3`, `s3-pro`.
      Невідомий або відсутній — сервер сам бере `s2.1-pro`.
    * Тіло: `{"text": ..., "reference_id": <голос>, "format": "mp3|wav|opus"}`.
      `reference_id` **необов'язковий** — без нього працює стандартний голос.
    * `language` (BCP-47, напр. `uk`) — лише нормалізація чисел і дат.
    * Успіх — потік байтів аудіо (без JSON-обгортки).
    * Помилка — JSON `{"status": 400, "message": "..."}`.

    `400` майже завжди означає **неправильний reference_id**: тоді ми один раз
    пробуємо стандартний голос (`fallback_voice = True`) — щоб Лура говорила
    навіть із чужим або померлим ID голосу.
    """

    FORMATS = ("mp3", "wav", "opus")
    MODELS = ("s1", "s2-pro", "s2.1-pro", "s2.1-pro-free", "drama-3", "s3-pro")

    def __init__(self, key="", voice_id="", model="s2.1-pro-free",
                 base="https://api.fish.audio/v1/tts", fmt="mp3", lang=""):
        self.key = str(key or "").strip()
        self.voice_id = str(voice_id or "").strip()
        self.model = str(model or "s2.1-pro-free").strip()
        self.base = str(base or "https://api.fish.audio/v1/tts").strip()
        self.fmt = str(fmt or "mp3").strip().lower()
        self.lang = str(lang or "").strip().lower().replace("_", "-")
        self.fallback_voice = False        # True — довелось узяти стандартний голос

    def describe(self):
        voice = self.voice_id or "standard"
        return f"Fish Audio · {self.model} · {self.fmt} · {voice}"

    def headers(self):
        # Свій User-Agent: стандартний «Python-urllib» деякі шлюзи (Cloudflare) відсікають із 403
        h = {"Authorization": "Bearer " + self.key, "Content-Type": "application/json",
             "User-Agent": "Mozilla/5.0 (Lura)"}
        if self.model: h["model"] = self.model
        return h

    def payload(self, text, with_voice=True):
        p = {"text": text, "format": self.fmt}
        if with_voice and self.voice_id:
            p["reference_id"] = self.voice_id
        if self.lang and len(self.lang) <= 35 and re.fullmatch(r"[A-Za-z0-9_-]+", self.lang):
            p["language"] = self.lang
        return p

    # ── помилки сервера
    @staticmethod
    def _error_text(code, body):
        """Витягнути людське повідомлення з JSON-відповіді сервера."""
        msg = ""
        try:
            j = json.loads(body.decode("utf-8", "replace"))
            if isinstance(j, dict):
                msg = str(j.get("message") or j.get("detail") or j.get("error") or "")
        except Exception:
            pass
        if not msg:
            msg = body.decode("utf-8", "replace")[:300].strip()
        return f"Fish Audio: HTTP {code}" + (f" — {msg}" if msg else "")

    # ── запит
    def _request(self, payload, timeout=300):
        req = urllib.request.Request(self.base, data=json.dumps(payload).encode("utf-8"),
                                     headers=self.headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            body = b""
            try: body = exc.read()
            except Exception: pass
            raise FishError(self._error_text(exc.code, body), exc.code) from exc
        except FishError:
            raise
        except Exception as exc:
            raise FishError(f"Fish Audio: {exc}") from exc

    def synthesize(self, text, allow_default_voice=True):
        """Повертає байти аудіо або кидає FishError з текстом від сервера."""
        text = str(text or "").strip()
        if not text: return b""
        if not self.key: raise FishError("Fish Audio: no API key")
        if len(text) > 4000: text = text[:4000]
        # Спершу повний запит; якщо сервер відмовляє (400/422) — мінімальний, як у робочому
        # тестовому скрипті (text + reference_id + format), і лише потім стандартний голос.
        attempts = [self.payload(text, with_voice=True)]
        minimal = {"text": text, "format": self.fmt}
        if self.voice_id:
            minimal["reference_id"] = self.voice_id
        if minimal != attempts[0]:
            attempts.append(minimal)
        if allow_default_voice and self.voice_id:
            attempts.append({"text": text, "format": self.fmt})
        data, last = None, None
        for k, pl in enumerate(attempts):
            try:
                data = self._request(pl)
                if k == len(attempts) - 1 and allow_default_voice and self.voice_id and len(attempts) > 1 \
                        and "reference_id" not in pl:
                    self.fallback_voice = True
                break
            except FishError as exc:
                last = exc
                if exc.code not in (400, 404, 422):
                    raise
        if data is None:
            raise last or FishError("Fish Audio: no data")
        if not data:
            raise FishError("Fish Audio: empty response")
        if data[:1] == b"{":              # страховка: деякі розгортки віддають JSON із base64
            try: j = json.loads(data.decode("utf-8", "replace"))
            except Exception: j = None
            if isinstance(j, dict):
                aud = j.get("audio") or j.get("data")
                if aud:
                    try: return base64.b64decode(aud)
                    except Exception: pass
                err = j.get("message") or j.get("error")
                if err: raise FishError(f"Fish Audio: {err}", 400)
                raise FishError("Fish Audio: unexpected JSON response")
        return data

    # ── власні голоси: GET /model?self=true
    def models_url(self):
        m = re.match(r"^(https?://[^/]+)", self.base or "")
        root = m.group(1) if m else "https://api.fish.audio"
        return root + "/model?self=true&page_size=50"

    def list_models(self):
        """Список власних голосів: [(назва, id), ...]."""
        req = urllib.request.Request(self.models_url(), headers={"Authorization": "Bearer " + self.key})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            body = b""
            try: body = exc.read()
            except Exception: pass
            raise FishError(self._error_text(exc.code, body), exc.code) from exc
        except Exception as exc:
            raise FishError(f"Fish Audio: {exc}") from exc
        items = (j.get("items") if isinstance(j, dict) else None) or []
        out = []
        for it in items:
            if not isinstance(it, dict): continue
            mid = str(it.get("_id") or it.get("id") or "").strip()
            if not mid: continue
            title = it.get("title") or it.get("name") or ""
            if isinstance(title, dict):               # назва може бути словником мов
                title = title.get("en") or title.get("uk") or title.get("ru") or ""
            title = str(title or "").strip() or mid
            out.append((title, mid))
        return out


# ═══════════════════════════════════════════════════════ 5.5 відтворення звуку
def find_exe(name):
    """Шлях до програми в PATH (ffplay тощо) або ""."""
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not d: continue
        try:
            p = Path(d) / name
            if p.is_file(): return str(p)
        except OSError:
            pass
    return ""


def audio_backends():
    """Які рушії відтворення звуку доступні: ffplay / winsound / програма системи."""
    out = []
    if find_exe("ffplay"): out.append("ffplay")
    if sys.platform == "win32":
        try:
            import winsound  # noqa: F401
            out.append("winsound")
        except Exception:
            pass
    out.append("system")     # програма за замовчуванням у системі
    return out


_ACTIVE_PROC = None       # ffplay, якого треба зупинити (коли користувач починає друкувати)


def play_audio_file(path, blocking=False):
    """Відтворити звук без Qt. Повертає назву рушія або "" (не вийшло).

    ffplay грає у фоні (його можна зупинити), winsound — теж асинхронно, щоб
    не блокувати потік. Програма системи — останній варіант.
    """
    global _ACTIVE_PROC
    p = str(path)
    if not p or not Path(p).is_file(): return ""
    exe = find_exe("ffplay")
    if exe:
        try:
            _ACTIVE_PROC = subprocess.Popen([exe, "-nodisp", "-autoexit", "-loglevel", "error", p],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "ffplay"
        except Exception:
            pass
    if p.lower().endswith(".wav"):
        try:
            import winsound
            flags = winsound.SND_FILENAME | (0 if blocking else winsound.SND_ASYNC)
            winsound.PlaySound(p, flags)
            return "winsound"
        except Exception:
            pass
    try:
        if sys.platform == "win32":
            os.startfile(p)                                    # програма за замовчуванням
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["xdg-open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "system"
    except Exception:
        pass
    return ""


def stop_audio_file():
    """Зупинити запасне відтворення (ffplay / winsound)."""
    global _ACTIVE_PROC
    proc, _ACTIVE_PROC = _ACTIVE_PROC, None
    if proc is not None:
        for step in (lambda: proc.terminate(), lambda: proc.kill()):
            try: step()
            except Exception: pass
            try:
                proc.wait(timeout=1); break
            except Exception: pass
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)      # зупинити асинхронний wav
    except Exception:
        pass


# ═══════════════════════════════════════════════════════ 6. звук у WAV
def pcm_to_wav(pcm, sample_rate=SAMPLE_RATE) -> bytes:
    """float32 моно → WAV (16 біт PCM)."""
    try:
        import numpy as np
        data = (np.clip(np.asarray(pcm, dtype="float32"), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    except Exception:
        import array
        arr = array.array("h", (int(max(-1.0, min(1.0, float(v))) * 32767) for v in pcm))
        if sys.byteorder == "big":
            arr.byteswap()
        data = arr.tobytes()
    header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1,
                                                                                    sample_rate, sample_rate * 2, 2, 16) \
        + b"data" + struct.pack("<I", len(data))
    return header + data


# ═══════════════════════════════════════════════════════ 7. мікрофон
class Microphone:
    """Захоплення мікрофона: numpy+sounddevice, а за відсутності — Qt."""

    def __init__(self, sample_rate=SAMPLE_RATE, block=BLOCK):
        self.sample_rate = sample_rate
        self.block = block
        self.backend = ""
        self._sd = None
        self._stream = None
        self._qt = None

    def available(self) -> bool:
        try:
            import sounddevice  # noqa: F401
            return True
        except Exception:
            pass
        try:
            from PyQt6.QtMultimedia import QAudioInput  # noqa: F401
            return True
        except Exception:
            return False

    def start(self, on_block):
        """Починає захоплення; on_block(block_float32) викликається в іншому потоці."""
        try:
            import sounddevice as sd
            import numpy as np
            self._sd = sd
            def callback(indata, frames, t, status):
                try:
                    on_block(np.asarray(indata[:, 0], dtype="float32").copy())
                except Exception:
                    pass
            self._stream = sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="float32",
                                          blocksize=self.block, callback=callback)
            self._stream.start()
            self.backend = "sounddevice"
            return self.backend
        except Exception:
            pass
        return self._start_qt(on_block)

    def _start_qt(self, on_block):
        """Запасний шлях: QAudioSource (Qt6). Блоки забираємо з read_qt() із таймера."""
        try:
            from PyQt6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        except Exception as exc:
            raise RuntimeError("не вдалося відкрити мікрофон: встанови sounddevice або PyQt6-Multimedia") from exc
        fmt = QAudioFormat()
        fmt.setSampleRate(self.sample_rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        src = QAudioSource(QMediaDevices.defaultAudioInput(), fmt)
        io_dev = src.start()
        if io_dev is None:
            raise RuntimeError("не вдалося відкрити мікрофон (Qt)")
        self._qt = (src, io_dev, fmt)

        def read():
            try:
                data = bytes(io_dev.readAll())
            except Exception:
                return
            n = len(data) // 2
            if not n:
                return
            try:
                import numpy as np
                arr = np.frombuffer(data[:n * 2], dtype="<i2").astype("float32") / 32768.0
                for k in range(0, n, self.block):
                    on_block(arr[k:k + self.block].copy())
            except ImportError:
                shorts = struct.unpack("<%dh" % n, data[:n * 2])
                on_block([v / 32768.0 for v in shorts])
        self._qt_read = read
        return "qt"

    def read_qt(self):
        """Для Qt-шляху: викликати регулярно, щоб забирати блоки."""
        fn = getattr(self, "_qt_read", None)
        if fn:
            fn()

    def stop(self):
        try:
            if self._stream is not None:
                self._stream.stop(); self._stream.close()
        except Exception:
            pass
        self._stream = None
        try:
            if self._qt is not None:
                self._qt[0].stop()
        except Exception:
            pass
        self._qt = None


# ═══════════════════════════════════════════════════════ 8. розпізнавання голосу
class VoiceInput:
    """Весь сценарій: слухає → ловить фразу → розпізнає → віддає текст.

    Працює без Qt, щоб його можна було перевірити окремо (див. tests).
    """

    def __init__(self, transcriber=None, lang="uk", threshold=None,
                 partial_every=1.2, on_partial=None, on_final=None, on_error=None, oneshot=False):
        self.transcriber = transcriber
        self.lang = lang or "uk"
        self.partial_every = partial_every
        self.on_partial = on_partial
        self.on_final = on_final
        self.on_error = on_error
        self.oneshot = oneshot
        self._level = 0.0
        self.mic = Microphone()
        self.vad = VoiceActivity(threshold=threshold)
        self._lock = threading.RLock()
        self._recording = False
        self._last_partial = 0.0
        self._blocks = []
        self._calib = []
        self._level = 0.0
        self._phrase_id = 0      # номер поточної фрази — старі часткові відкидаємо

    # ── стан
    @property
    def recording(self):
        return self._recording

    def set_transcriber(self, transcriber):
        self.transcriber = transcriber

    def set_threshold(self, threshold):
        with self._lock:
            self.vad.threshold = threshold if threshold else None

    def start(self):
        """Починає слухати. Повертає текст помилки або ""."""
        with self._lock:
            if self._recording:
                return ""
            self.vad.reset()
            self._blocks = []
            self._calib = []
            self._last_partial = time.time()
            try:
                backend = self.mic.start(self._on_block)
            except Exception as exc:
                self._fail(str(exc))
                return str(exc)
            if not backend:
                self._fail("не вдалося відкрити мікрофон")
                return "не вдалося відкрити мікрофон"
            self._recording = True
            return ""

    def stop(self):
        """Зупиняє запис і повертає зібраний звук (float32) — його ще треба розпізнати."""
        with self._lock:
            if not self._recording:
                return []
            self._recording = False
            try:
                self.mic.stop()
            except Exception:
                pass
            audio = self.vad.audio()
            self.vad.reset()
            return audio

    def cancel(self):
        with self._lock:
            self._recording = False
            try:
                self.mic.stop()
            except Exception:
                pass
            self.vad.reset()

    @property
    def level(self):
        """Поточна гучність мікрофона (0..1) — для анімації кнопки."""
        return self._level

    def current_audio(self):
        """Звук, накопичений від початку фрази (для живого тексту)."""
        with self._lock:
            return list(self.vad.audio()) if self.vad.voiced else []

    def tick(self):
        """Викликається з таймера інтерфейсу: оновлює живий текст, повертає рівень.
        Саме розпізнавання йде в окремому потоці — інтерфейс не замикає."""
        if not self._recording:
            return self._level
        try: self.mic.read_qt()           # для запасного Qt-мікрофона: забрати накопичений звук
        except Exception: pass
        if time.time() - self._last_partial >= self.partial_every:
            audio = self.current_audio()
            if audio and len(audio) >= BLOCK * 4:   # хоч трохи звуку — інакше дурні запити до API
                self._last_partial = time.time()
                threading.Thread(target=self._partial_worker, args=(list(audio), self._phrase_id),
                                 daemon=True).start()
        return self._level

    def _partial_worker(self, audio, phrase_id=0):
        try:
            if self.transcriber is None:
                return
            text, _lang = self.transcriber.transcribe(audio, self.lang)
        except Exception as exc:
            # мовчки ковтати помилку не можна: користувач бачить «Слухаю…» і не розуміє, чому тихо
            if not getattr(self, "_partial_err", False):
                self._partial_err = True
                self._fail(str(exc))
            return
        if not text: return
        with self._lock:
            stale = phrase_id != self._phrase_id     # фраза вже завершилася — не чіпаємо фінальний текст
        if stale: return
        if self.on_partial:
            try:
                self.on_partial(text)
            except Exception:
                pass

    # ── внутрішнє
    def _fail(self, message):
        if self.on_error:
            try:
                self.on_error(message)
            except Exception:
                pass

    def _on_block(self, block):
        with self._lock:
            if not self._recording:
                return
            self._level = rms(block)
            event = self.vad.feed(block)          # поріг підбирається сам, якщо не заданий
        if event == "start":
            with self._lock:
                self._phrase_id += 1
            self._last_partial = time.time()
        elif event == "end":
            with self._lock:
                self._phrase_id += 1               # фраза закрита — старі часткові більше не потрібні
            audio = self.vad.audio()
            self.vad.reset()
            if self.oneshot:                    # одна фраза — мікрофон вимикаємо
                with self._lock:
                    self._recording = False
                    try:
                        self.mic.stop()
                    except Exception:
                        pass
            if audio:
                threading.Thread(target=self._transcribe, args=(audio,), daemon=True).start()

    def _transcribe(self, audio):
        if not audio:
            if self.on_final:
                self.on_final("")
            return
        try:
            if self.transcriber is None:
                raise RuntimeError("розпізнавання не налаштоване")
            text, _lang = self.transcriber.transcribe(audio, self.lang)
        except Exception as exc:
            self._fail(str(exc))
            return
        if self.on_final:
            try:
                self.on_final(text or "")
            except Exception:
                pass

    def calibrate_threshold(self, on_done=None, seconds=1.6):
        """Записує трохи тиші й підбирає поріг гучності. on_done(threshold) — результат."""
        def worker():
            mic = Microphone()
            blocks = []
            done = threading.Event()
            def on_block(b):
                blocks.append(b)
            try:
                mic.start(on_block)
            except Exception as exc:
                done.set()
                if on_done: on_done(None, str(exc))
                return
            t0 = time.time()
            while time.time() - t0 < seconds and not done.is_set():
                time.sleep(.05)
            try:
                mic.stop()
            except Exception:
                pass
            thr = VoiceActivity().calibrate(blocks)
            if on_done: on_done(thr, "")
        threading.Thread(target=worker, daemon=True).start()

    def partial_now(self, audio):
        """Живий текст: розпізнаємо те, що вже сказали (викликається з UI-таймера)."""
        if not audio:
            return ""
        now = time.time()
        if now - self._last_partial < self.partial_every:
            return ""
        self._last_partial = now
        try:
            if self.transcriber is None:
                return ""
            text, _lang = self.transcriber.transcribe(audio, self.lang)
        except Exception:
            return ""
        if text and self.on_partial:
            try:
                self.on_partial(text)
            except Exception:
                pass
        return text or ""
