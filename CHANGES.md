# Second batch of changes

* Chat: at least 30 px of empty space on the right at all times (both for Lura and for you); the mouse wheel scrolls the chat over any element; you can scroll freely while a reply is being generated.
* The web is now inside the calendar/chat panel (a button at the top of the panel), the field works like in nodes: one Lura dot, threads hanging down, nodes in different colors, moving the field, zooming, dragging nodes.
* Lura writes first — to start a conversation (she may say she missed you).
* Player in the wide window: the player and the playlist side by side.
* The look_at_screen tool is not given to a model without vision; she is told directly that she has no vision.
* Settings are not clipped in the small window.
* Voice: sentences are spoken as they are generated (streaming speech), not after the full reply.

# Changes in this session

* Lara → Lura everywhere; Nunito font (fonts/Nunito-Variable.ttf) and font size in the settings.
* Face: no ~20 fps cap at rest; face position computed from the layout; window↔floating transition without a square and black patches; window size checked after the calendar/player.
* Chat: photos don't disappear (the cause — chat rebuild after loading emoji), attachments are saved to ~/.lura/attachments and restored after a restart; no empty bubbles; photos "cover" in a frame; text selection, a copy button under a message, "copy the whole chat"; the chat doesn't pull you down while you're reading above, a "to bottom" button.
* Image generation: animated canvas → smooth transition into the photo, a status caption instead of the skill name.
* Cards with buttons in the chat (`ask_choice`), a "Buttons in chat" node, a request for "Agent" mode to create a file in "Chat" mode.
* Plugins: `mode` (auto/manual) and `command` in the manifest, mode selection in settings, the command highlighted with the emotion color; Telegram without a window — tools for Lura.
* Web: a button in the header, a window with categories, adding/deleting one record or all, export to JSON/Markdown.
* Hotkeys: combinations and rebinding. Music: multiple playlists, tools for Lura.

# Lura 3.0 — optimization, browser control, separate vision model

Three independent improvements in one build. **The app's look has not changed** — only the amount of work changed, plus two new capabilities were added.

---

## 1. Faster and lighter (same look)

| What | Before | After |
|---|---|---|
| Window timer frames at rest | 30/s | **6.7/s** (33/s in the active state — all transitions stay smooth) |
| Face glow | painted over the whole window | **only the glow rectangle** (84% fewer pixels per second) |
| Text layout in bubbles | HTML parsed every time | **cache** in the bubble |
| Line wrapping (`to_html`) | computed every time | **cache** of 1024 entries |
| Bubble style | `setStyleSheet` even when unchanged | **only when changed** |
| Chat painting | layout + scroll after every bubble | **one pass** for the whole chat |
| Settings page | restyled even when hidden | **only when visible** |
| "typing…" dots | 25 fps | 20 fps |

The key idea: the window timer is now **adaptive**. When Lura is thinking, transitioning or animating — 33 ms (as before). When everything is idle — 150 ms, and the window barely repaints at all. Dragging the window, changing the language, opening settings and all emotions stay at full speed.

The app's logic was not touched: the same layout, the same transitions, the same look.

---

## 2. Browser control (Chrome)

Lura drives Chrome through the **Chrome DevTools Protocol**. There are no new dependencies —
the WebSocket client (RFC 6455) is written on Python's standard library.

### Settings → "Browser" card
* **Chrome debugging port** (typically 9222)
* **Path to Chrome** (found automatically; can be set manually)
* **Chrome profile folder for Lura** — a separate profile, your working tabs stay untouched
* **Attach to an already running Chrome** — the "don't touch my Chrome" mode
* **Check Chrome** — an instant check button

If Chrome is not running, Lura launches it herself and waits for readiness.

### The `browser` tool (one tool — many actions)

| Action | What it does |
|---|---|
| `open` | open an address (no scheme → search) |
| `read` | read the page text |
| `click` | click by CSS selector **or** by visible text **or** by coordinates |
| `type` | type text into a field (by selector or into the focused one) |
| `press` | press a key or a combination (`enter`, `ctrl+a`, `tab`, `f5`…) |
| `scroll` | scroll the page |
| `find` | find text on the page — shows found elements and coordinates |
| `eval` | run JavaScript (returns the value) |
| `screenshot` | **a snapshot of the page** — Lura sees it exactly like a screen capture |
| `tabs` | list of tabs |
| `switch_tab` | switch to a tab |
| `new_tab` / `close_tab` | open / close a tab |
| `back` / `forward` / `reload` | page history |
| `console` | page console messages and errors |

A separate `browser_start` tool launches or attaches to Chrome.

Clicks and typing are sent as **real mouse and keyboard events**
(`Input.dispatchMouseEvent` / `dispatchKeyEvent`), not `el.click()` — sites
behave exactly as with a live person.

While working, Lura views the screen through a page snapshot (`browser screenshot`)
and the old `look_at_screen` tool (the whole screen).

---

## 3. Vision model (👁)

### In settings
* In the model list, all models that can see are marked with **👁**.
* The "Model" card gained a separate row **"Vision model (sees images)"**.

### How it works

| Choice | What happens |
|---|---|
| Vision model = same as the main one (or "Same as main model") | **the request goes in one call** — the model simply looks at the image itself |
| A separate vision model, different from the main one | the vision model describes the image **in maximum detail**, the main model works with the ready description |
| The main model can't see images | Lura writes in the chat that you need to pick a model with 👁 or a separate vision model |

The list of models that can see — in `lura_v3/vision_models.py`: exact names
(`gpt-4o`, `gemini-*`, `claude-3/4-*`, `pixtral`, `qwen-vl`, `llama-3.2-vision`…)
and families by name. If the module is missing — a fallback list in the main file works.

The image description uses the same protocol as the regular chat (OpenAI-compatible,
Anthropic Messages, Google Gemini) — a separate request, with minimal extra code.

---

## Files

| File | What changed |
|---|---|
| `lura-1_1.py` | optimization, vision model, browser tool, "Browser" card in settings |
| `lura_v3/browser_control.py` | **new** — CDP client and its own WebSocket |
| `lura_v3/vision_models.py` | **new** — who can see images |
| `lura_v3/voice.py` | **new** — microphone, VAD, Whisper (with auto-download), API |
| `requirements-voice.txt` | **new** — optional packages for voice (numpy, sounddevice, faster-whisper) |
| `diag_startup.py` | **new** — step-by-step diagnostics for a crash at startup |
| `run_lura.cmd` | **new** — launch from the command line, the console stays open |
| `tests/test_qt_api.py` | **new** — static audit of the Qt API (catches missing methods) |
| `mic_icon_preview.png` | **new** — what the microphone button looks like |
| `tests/test_smooth_messages.py` | **new** — checks smooth appearance |
| `tests/test_guard_scope.py` | **new** — checks the Qt-event guard |
| all `tests/*.py` | now self-contained — run from any folder |
| `README.md`, `V3.0.md` | descriptions of the new capabilities |
| `lura_optimized.patch` | diff to the original Lura 3.0 (`patch -p1`) |
| `lura_voice.patch` | voice only — applies on top of the previous build |
| `build/` | scripts used to make the changes |
| `tests/` | checks (see below) |

## Checks

```
python3 build/check_names.py lura-1_1.py    # names: 0 new errors
python3 tests/test_browser.py               # 31 ✅ — WebSocket + CDP against a fake Chrome
python3 tests/test_vision.py                # 31 ✅ — vision model logic
python3 tests/test_integration.py           # 24 ✅ — the browser tool inside Lura
python3 tests/test_voice.py                 # 61 ✅ — the voice module (VAD, WAV, Whisper, FishTTS, insertion)
python3 tests/test_voice_flow.py            # 23 ✅ — scenario: microphone → text (continuous)
python3 tests/test_voice_app.py             # 99 ✅ — attaching voice, tabs, speech, layout
python3 tests/test_qt_api.py                # 11 ✅ — Qt API audit (no missing methods)
python3 tests/test_smooth_messages.py        # 18 ✅ — smooth message appearance
python3 tests/test_guard_scope.py           # 12 ✅ — the guard doesn't touch PyQt6 classes
python3 tests/perf_report.py                # load estimate

Total: 310 checks, all passing.
```

In an environment without PyQt6, the checks work on AST parsing and a fake Chrome
with a real WebSocket protocol — without launching Qt itself.

---

## 4. Voice input (talk to Lura)

A **microphone** button next to the chat input: press it — Lura listens, you speak,
the phrase ends with silence — Lura recognizes the speech and types the text into the field.
Like in ChatGPT. Lura does **not speak** in reply — speech output comes later.

Additional packages (optional, the app works without them):
```
pip install -r requirements-voice.txt     # numpy, sounddevice, faster-whisper
```

### Settings → "Voice" section

| Setting | About |
|---|---|
| **Recognition** | `Whisper local` / `API` / `Off` |
| **Whisper model** | `tiny` · `base` · `small` · `medium` · `large-v3-turbo` · `large-v3`. Shows where the model lives; if missing — **downloads it herself**, with progress |
| **Model folder** | `~/.lura/whisper` by default |
| **Recognition language** | auto-detect / Ukrainian / Russian / English |
| **Voice threshold** | `0` — pick automatically from background noise; the **Calibrate** button records 1.6 s of silence and sets it |
| **API recognition** | OpenAI / Groq / Google Gemini / custom server · key · model (`whisper-1`) · server address |

The logic — like your `voice_whisper.py` script: a "pre-roll" buffer before the phrase
(the first word is not lost), end of phrase by silence, live text while speaking,
a Whisper hallucination filter, minimum of 8 voiced blocks (a knock or random noise
is not recognized).

`large-v3-turbo` — the same model you have; taken from
`deepdml/faster-whisper-large-v3-turbo-ct2` (1.6 GB). The rest — from `Systran/*`.
The `large-v3` model (3.1 GB) — from `Systran/faster-whisper-large-v3`.

On Windows, CUDA libraries from pip are supported (as in your script), the device
(`cuda`/`cpu`) and compute type are detected automatically, but can be set manually.

---

## 5. Settings sections

There are many settings now — they didn't fit the narrow window. Now at the top
there is a **"Section"** switcher: Model · Voice · Personality · Behavior · Look ·
Browser · Commands. Only the selected section is shown, so nothing overflows.

---

## 7. Fixed the startup crash (microphone)

The cause of the crash with code **0xC0000409** was in the code, not Qt: the microphone
icon used `QPainterPath.addArc(...)` — PyQt6 has no such method
(there's `arcTo` / `arcMoveTo`). An exception in `paintEvent` in PyQt6 calls `abort()`,
so the process died without a message, and the IDE showed only the exit code.

* The icon was redrawn correctly: capsule, stand arc, leg, base
  (`mic_icon_preview.png` — how it looks).
* **`_guard_qt_events()`** — all `paintEvent` and other Qt events are wrapped:
  an error in painting is now printed to the console, but **does not kill Lura**.
* **`tests/test_qt_api.py`** — a static audit of `QPainterPath` /
  `QPainter` calls against the list of methods from the Qt 6 documentation.
  Such an audit catches missing methods before launch.

---

## 8. Startup crash diagnostics (Windows)

If Lura crashes immediately with code **0xC0000409** (-1073740791) — it's not an error
in Lura's code, but Qt's inability to find the platform plugin `qwindows.dll`
(most often: a partially installed PyQt6, a stale
`QT_QPA_PLATFORM_PLUGIN_PATH`, or a missing Visual C++ Redistributable).

Now:

* **`diag_startup.py`** — step-by-step check: Python, PyQt6, Qt DLLs,
  the platform plugin, environment variables, a minimal Qt launch, importing and
  creating the Lura window, voice packages. At the end — a verdict and exact
  commands to fix it.
* **`run_lura.cmd`** — launches Lura from the command line (the console doesn't close
  on an error, you see the full output).
* **Pre-launch check inside Lura herself** (`_qt_preflight()`) — if
  `qwindows.dll` is missing, Lura says so in plain words
  ("install PyQt6") instead of the cryptic 0xC0000409.
  It also repairs a broken `QT_QPA_PLATFORM_PLUGIN_PATH` and registers `PyQt6/Qt6/bin`
  for DLL lookup.

Quick move in PowerShell:

```
cd D:\lura_beda
.\.venv\Scripts\python.exe diag_startup.py
```

---

## 9. Smooth message appearance

Both your message and Lura's reply no longer appear instantly —
they fade in over 240 ms (OutCubic curve, like the theme transition).

* The animation only touches opacity — chat layout, bubble heights and
  positions don't change, so scrolling doesn't jump.
* The effect is removed right after the animation: afterwards the message is painted
  as usual — with no extra cost.
* Files and photos attached to a message fade in together with the text.
* The typing dots also appear smoothly (200 ms).
* When opening an old chat there's no animation — otherwise the whole history would flash.

---

## 10. Fixed the Qt-event guard

The guard (see section 7) wrapped `paintEvent` in **PyQt6's own classes** —
`QLabel`, `QWidget` and other classes imported into the module also live in `globals()`.
Because of that Qt crashed with `TypeError: 'sip.methoddescriptor' object is not callable`
and again 0xC0000409.

Now the guard:

* wraps **only classes defined in Lura herself** (checks `__module__`);
* doesn't touch `sip` descriptors (checks `types.FunctionType`);
* is wrapped in `try/except` — even if the guard itself fails, Lura
  still launches.

Added `tests/test_guard_scope.py` — checks that a "foreign" Qt class is not modified,
while a Lura class is protected.

---

## 11. Voice: API only, live text in the field, like ChatGPT

**Local Whisper is gone** — it was the one causing the error. Removed
`LocalWhisper`, `WhisperModelManager`, the model catalog, downloads from
HuggingFace, CUDA-DLL hacks. Only the API remains: OpenAI-compatible
(`/audio/transcriptions`) or Google Gemini.

### Looks like ChatGPT

* Press the microphone — **the text appears in the input field live**, not in
  a separate bar.
* The microphone does **not turn itself off** after a phrase: keep talking — Lura keeps listening.
  To stop — press the microphone again.
* **You can type in parallel.** Handwritten text is never overwritten: Lura
  replaces only her own recognized fragment (`merge_spoken` / `shift_span`).
* Live text arrives about every 1.2 s — a separate API request, in a worker
  thread, the interface never freezes.

### A hint in the prompt

If a message was spoken by voice, the request to the model gains
a line: "The user spoke this aloud — it is verbatim what they said".
This line is not visible in the chat.

### Language

Three languages — Ukrainian, Russian, English. There is no separate recognition
language selector anymore: the one chosen in the app settings is used
(`App language`). The language is passed to the server (`language`), and Gemini
gets the prompt in the corresponding language.

### Settings → Voice

Removed: Whisper model, model folder, model download, language selection.
Remaining: `API / Off`, language hint, voice threshold + "Calibrate",
service / key / model / server address.

Old configs migrate: `voice_engine: local` → `api`, keys
`voice_whisper_*` and `voice_lang` are removed on load.

---

## 12. Voice: local Whisper is back + compact settings

### Local Whisper (based on your script)

* `LocalWhisper` is back in the module — matching your `voice_whisper.py` exactly:
  CUDA libraries from pip are picked up automatically, `beam_size=5`,
  `vad_filter` with a 500 ms pause, `condition_on_previous_text=False`,
  `no_speech_threshold=0.6`, hallucination filter.
* Device and compute type are detected automatically (`cuda/float16` or `cpu/int8`),
  but can also be set manually.
* The model (`tiny` … `large-v3`) **downloads itself** on first recognition —
  faster-whisper does it into the HuggingFace cache. Nothing needs manual enabling.
* The model is prepared in the background so the first word isn't delayed.
* If `faster-whisper` is not installed — a clear error in settings and
  in the status, not a crash.

### "Listening" — in the status line

The "Listening…" panel was removed. Now it's in the status line at the bottom of the chat:

```
✦ Listening… · Whisper large-v3-turbo
```

i.e. you see both the state and **which engine is running**. There's also a
"Currently in use" row in the settings.

### Settings no longer sprawl

* Cards no longer stretch to the full height of the section (`Maximum` policy),
  free space collects at the bottom.
* The **Calibrate** button is no longer clipped — its width is now flexible.
* The voice threshold moved to its own row (it didn't fit in one row in a narrow window).
* The language name is shown natively ("Русский", not "Russian").

---

## 13. Lura speaks out loud (Fish Audio) + tabs + real listening

### Spoken replies

A new block in the "Voice" section — **Speak replies aloud**:

* **Fish Audio key** (`sk-fish-…`) — yours, in the settings;
* **Voice (ID)** — `a1bbf3357f924f1694502d87e06af66b`;
* **Model** — `s2.1-pro-free`;
* **Server address** — `https://api.fish.audio/v1/tts`.

When enabled — Lura speaks her replies out loud. Synthesis runs in a separate
thread, playback — via Qt Multimedia (`QMediaPlayer`), or `ffplay` if unavailable.
If the user starts typing, the speech is interrupted.

### Settings sections — tabs

Instead of the "Section" dropdown — **tabs** at the top (Model, Voice,
Personality, Behavior, Look, Browser, Commands). Only the open tab is shown;
names are translated along with the app language.

### "Listening" — but actually listening now

The main reason Lura "listened" but recognized nothing: **the threshold was
calibrated from the first 1.5 seconds of sound**. If you were already talking —
speech got into the measurement, the threshold came out too high, and afterwards
nothing was audible.

Now calibration takes the **quietest 60% of blocks** and never raises the threshold
above 0.06 — speech no longer "eats" its own threshold.

Three more fixes so you can see what's happening:

* a partial recognition error is no longer **silently lost** — it's shown
  immediately ("faster-whisper is not installed" etc.);
* if the microphone is completely silent, the status line shows "microphone is
  silent — check the device";
* the microphone button **glows** while recording (brighter with louder
  sound) and no longer switches to another icon.

### Auto-download of the Whisper model

If the model isn't there yet — Lura **downloads it herself** (progress in the
status line) into `~/.lura/whisper/<model>/`. A copy from the HuggingFace cache
is picked up too.

### The microphone button in chat

If recognition is **disabled** in settings — there's no microphone button in the chat,
and the input field gets wider (it takes the space).

---

## 14. Settings no longer clipped + the Fish Audio key is visible

* **Scrolling enabled**: the settings vertical scrollbar was
  disabled (`ScrollBarAlwaysOff`), so tab content was simply **clipped** —
  especially tabs taller than the window. Now the scrollbar appears when needed.
* **Height follows the current section**: a tab no longer reserves space for
  the tallest page (there was empty space), it's measured for the open one.
* **All tabs visible**: no scroll arrows, slightly smaller font — seven
  sections fit into 370 px.
* **The Fish Audio key is always visible**: the speech block was hidden while
  speech was off — so there was nowhere to enter the key. Now the block (key, voice,
  model, server) is **always in place**, and the "Speech recognition" block
  got its own label.

---

## 15. Lura finally speaks out loud + settings are readable

This round is about three things the user saw as breakage: **Lura doesn't speak**,
**there's no speech toggle in settings**, **the settings sections are clipped to
"G..."**, and **half of the strings stayed Ukrainian only**.

### 15.1 Why there was no sound (and what was done)

| Cause | What was done |
|---|---|
| `PyQt6-Multimedia` not installed → `QMediaPlayer` = None → it fell back to `ffplay`, which is also missing → **silence with no error** | `PyQt6-Multimedia` added to `requirements.txt`; playback goes through a chain of **Qt Multimedia → ffplay → the system player → winsound**; if nothing worked — Lura says why |
| API errors were **swallowed silently** (`except Exception: return`) | a speech error is now visible in the status line and in the "Voice" card, and is written to `~/.lura/logs/voice.log` |
| Fish Audio: not all models accept the `model` header | both APIs supported: `model` (a name like `s2.1-pro-free`) and `model-id` (UUID) |
| The server response may be JSON with base64 instead of binary audio | both response variants are parsed |
| The audio format was hard-coded to `mp3` | **MP3 / WAV / OGG** format selection added |
| Code in the reply was also read aloud | `speakable_text()` cuts out code blocks, links and trims to 1500 characters |

### 15.2 The "should she synthesize voice" toggle

At the top of the **"Voice"** card — a **"Speak replies aloud"** switch (same style
as "Launch server automatically"). Next to it — a **"Test voice"** button:
it synthesizes a test phrase and plays it, so you can see whether the key, model
and playback work.

### 15.3 Settings sections are no longer "G..."

Seven tabs in a 370 px window were squeezed by Qt into "G...", "Char...",
"Behav...". Now the section is chosen from a **list** (the name reads in full) +
`‹` `›` arrows for the neighbouring section. The content is the same.

### 15.4 Self-check: microphone and engine

* **"Test microphone"** — records 2 seconds and reports which device
  opened, the loudest level and whether the microphone is silent.
* **"Test engine"** — for Whisper: whether `faster-whisper` is installed, whether
  the model is present, which device and compute type, whether the model is loading.
  For API — service, key, model.
* An engine problem is duplicated right under "Currently in use".

### 15.5 Translations

All new strings are translated into **en** and **ru** (keys are in Ukrainian, so in
Ukrainian everything works as before). Verified by a script: **no** interface string
with Cyrillic is left without a translation. Also fixed button tooltips that were
hard-coded in Ukrainian without `T()`.

### 15.6 Found bug

The **"Calibrate"** button (volume threshold) **didn't work at all**: the result
handler referenced a variable `done` that existed only inside another
function — clicking raised `NameError`. Now calibration really runs.

---

## 15.7 Checks

`358` automated checks (10 suites) — all passing:

```
browser 31 · guard 12 · integration 24 · qt_api 11 · smooth 18
vision 31 · voice 61 · voice_app 100 · voice_flow 23 · voice_tts 47
```

---

## 16. Fish Audio: HTTP 400 — fixed

The error from your screenshot: `Failed to speak: Fish Audio: HTTP 400 {"mess…`.

**Cause.** By default there was someone else's voice ID
(`a1bbf3357f924f1694502d87e06af66b`). The Fish Audio documentation says it
directly: `400` = "Bad `reference_id` / parameters", and `reference_id`
is **optional** — without it the server uses the default voice. So a request with
an invalid voice ID failed, and Lura also showed the raw JSON instead of the text.

**What was done**

| | |
|---|---|
| Default voice | **empty** — the standard Fish Audio voice, works out of the box |
| Auto-fallback | if the server still returns `400` — Lura tries the standard voice once and says: "Voice not found — used the standard one" |
| Error text | the JSON `{"status":…, "message":…}` is parsed — the **full text** is shown, not raw JSON |
| Hints per code | `401` → check the key; `402` → out of credits, take `s2.1-pro-free`; `429` → wait; `400` → check the voice |
| **Your voice list** | the **"Refresh voices"** button — `GET /model?self=true` shows your voices on fish.audio; pick one — the ID is filled in automatically. If your voice isn't in the list — Lura keeps the standard one and says so |
| Formats | Fish Audio supports `mp3`, `wav`, `opus` — `ogg` removed (the server doesn't know it) |
| Language | `language` (uk/ru/en) is sent in the request — numbers and dates are pronounced more correctly |
| Model | the `model` header from the documentation list: `s2.1-pro-free` (free), `s2.1-pro`, `s2-pro`, `s3-pro`, `drama-3` |

**Checks:** 370 automated (10 suites) — all passing.

---

## 17. Full audio output audit — 9 bugs found and fixed

Audited the whole sound path: `speak_reply` → Fish Audio → file → playback →
stop, plus the message notification sound.

### Critical

1. **Qt calls from a worker thread.** `tts_error` and `tts_fallback_voice` updated
   widgets (`flash_status`, `settings.tts_hint.setText`) directly from the synthesis thread.
   Qt requires the main thread — this could **crash** on an error. Now everything goes
   through `QTimer.singleShot(0, …)`.
2. **`errorOccurred` — broken subscription.** The Qt signal has **two** arguments, but
   the lambda took one → `TypeError` on a playback error. Plus the path was "closed over"
   at player creation → on an error the **old** file played. Now it's a method
   `_on_player_error` that takes the current path.

### Important

3. **The fallback player never stopped.** `stop_voice_audio` only silenced the Qt player.
   If sound played through `ffplay`/the system player, Lura **kept talking**
   when the user was already typing. Now the `ffplay` process is stored and killed,
   `winsound` plays asynchronously (`SND_ASYNC`), and stopping is `SND_PURGE`.
4. **Race for one file.** All replies wrote to `lura_voice.mp3`: two
   simultaneous speech syntheses → the player could read a **truncated** file. Now
   a unique name (`lura_voice_<milliseconds>.mp3`), and old files (last 10)
   are cleaned up.

### Small but important for the experience

5. **The second reply was lost.** Cancellation used a generation counter — it
   cancelled the **next** reply too if the previous one had already started. Replaced with
   a token: only what was interrupted is cancelled (`_play_voice` stops the previous
   recording with `cancel_pending=False`).
6. **The log grew forever** — now trimmed to 200 KB.
7. **Message notification**: if the "ding" file failed to load — a system beep
   instead of silence.
8. **`test_tts`** also writes a unique file and shows the error code.
9. **Hints in settings** show which speech engine is actually working.

**Checks:** 407 automated (11 suites) — all passing.

---

# Voice: fixes + voice commands + new nodes

## Fixed
* **Voice wasn't recognized / spoken in Lura, though the test scripts worked.**
  Results from worker threads (recognized text, ready mp3, errors) reached the
  interface via `QTimer.singleShot(0, …)` from a Python thread — there's no Qt event
  loop there, so the call silently never fired. Now `Bridge.post()` (a Qt signal) — works from any thread.
* `LocalWhisper` passed raw WAV bytes to faster-whisper (unsupported type) — now a numpy array.
* Speech wasn't invoked in "Templates" mode, in streaming replies and on greeting.
* Playback: first `ffplay` (as in the working `syntez.py`), then Qt; Qt volume = 100%.
* Fish Audio: a custom User-Agent (urllib gets 403 from gateways), fallback requests (minimal, as in the test).
* Fallback Qt microphone: `QAudioInput` doesn't record in Qt6 — replaced with `QAudioSource` + polling.
* Noise calibration ate the start of the first word; the second dictation phrase overwrote the first.
* In `lambda` after `except` the variable `exc` was already deleted — the speech error wasn't shown.

## New
* `lura_v3/voice_commands.py` — simple voice commands (DTW, no AI) from your transcribe.py / add_words.py:
  command recording in a window, a background listener, mute while Lura speaks.
* Nodes: **Voice command** (trigger + "Record commands…" button), **Listen for commands on/off**,
  **Speak aloud** (Fish Audio, custom voice by ID), **Custom sound** (user's audio file),
  **Music** (play/pause/next/back/stop/volume/add/open).
* The "Say" node got an "Speak aloud" checkbox.
* `SKILLS.md` — how to program skills.
* For commands: `pip install -r requirements-voice.txt` (librosa, scipy, numba).

---

# Voice, lips, laughter, settings, hotkeys

## Voice-to-lip sync
* Previously the mouth moved with the TEXT as soon as the bubble appeared — long before the sound. Now `lura_v3/lipsync.py`
  takes the loudness envelope from the ready audio (ffmpeg/wav) and at playback start sends the mouth level
  to the face (`window.luraMouth`, ~30 times/s). The mouth opens exactly as wide as the voice is loud.
* When speech is off or failed — the mouth, as before, moves with the text.
* `face.js`: new `face.mouth(level)`; `face-widget.html`: `window.luraMouth`.

## Laughter
* "ахаха", "хахаха", 😂🤣, lol → a clear "ha-ha-ha!" for speech; if the model marked the emotion laugh/giggle —
  laughter is added at the beginning. A "Laugh out loud" toggle in "Voice".
* The "Laugh" node (ha-ha / hee-hee / to tears) — with voice or just the face.

## Fish Audio voice
* The "Voice (ID)" field, the voice list and "Refresh voices" removed. The voice is fixed in code (`FISH_VOICE_ID`).
  Speech only needs the key. Same for the "Custom voice" field in the "Speak aloud" node.

## Settings
* The cause of "sprawling": the "Voice" tab had a minimum width of 358 px and stretched all sections; two long
  button captions stood in one row; cards with `Maximum` clipped the height of wrapped captions.
  Fixed: the stack no longer forces the width, buttons are one under another, height is computed with line wrapping,
  `Segmented` captions adapt to the width.
* Section selection — pills that wrap onto multiple rows (instead of a list with arrows).
* New "Hotkeys" section: every action and every on/off toggle from settings (sarcasm, insults,
  see screen, write first, sound, speech, laughter…) + theme, player, music, settings, minimize,
  new chat, microphone, mute, laugh. There's a global hotkeys toggle (Windows only,
  `RegisterHotKey`); without it keys work when the Lura window is active. A duplicate combination is moved.

## Recognition
* Noise calibration is now 0.6 s (was 1.5 s) and does NOT discard sound: if you talk right away, the first words come back
  into the phrase. Previously they were lost.
* `ApiTranscriber` sends a custom User-Agent (urllib gets 403 from Cloudflare gateways).
* The nonexistent package `PyQt6-Multimedia` was removed from `requirements.txt` (QtMultimedia is part of `PyQt6`) —
  because of it nothing would install.

---

# Recognition, window mode, one settings page, performance, Telegram, streaming

## Recognition (fully fixed)
* **API "400: {":** any service was sent `whisper-1`, and Groq has no such model. Now OpenAI/Groq have their own
  address and allowed model (`stt_target`); a "custom" server — as you specified.
* API errors are read in human language (`explain_stt_error`), and the full text goes to the chat, not the clipped status line.
  "Test engine" now makes a real probe request to the service.
* **Local Whisper:** `LocalWhisper` didn't use the model Lura downloaded but looked in the HuggingFace cache, where
  Windows can't open files in a path with Cyrillic ("Unable to open file model.bin"). Now: its own folder, a path without
  Cyrillic (short 8.3 or `C:\ProgramData\Lura\whisper`), a check of the `model.bin` size, re-downloading of a corrupted
  model, the `hf-mirror.com` mirror, automatic fallback to CPU on a CUDA failure.
* Audio shorter than 0.3 s is not sent (services answer 400).

## Other
* **"Look → Window mode"**: "Floating" (as before) or "Window" — a regular framed OS window without the circle;
  the menu/calendar and the player open ON TOP of the chat in the same window. Can be toggled from the context menu and by hotkey.
* **Settings — one page**, no tabs; all sections run one after another.
* **Performance:** the face renders at ~20 fps at rest instead of 60 (was ~45 window repaints/s, now ~20);
  a hidden/minimized window freezes Chromium.
* **Telegram skill** (`lura_skills/telegram-control`): developer API (api_id/api_hash, Telethon).
* **Streaming** in the player (the ♫ button): controlling the player already playing on the PC (media keys; "what's playing" — Windows via winsdk,
  Linux via playerctl, macOS Spotify/Music) and opening YouTube Music / Spotify / Apple Music / SoundCloud / Deezer / YouTube.
  The "Music" node and hotkeys got the corresponding actions.

---

# Face, window, agent, voice, calculator

## The face "lags and runs away" (from your video)
* Cause: my own frame-rate cap at rest produced a large `dt` step in the spring physics of the face — it became
  unstable, details "flew apart" and the face disappeared. Now a long interval is split into steps ≤ 1/60 s (stable).
* The face area no longer stretches to the full width of a big window (FPS 7–10 was precisely because of the huge repaint
  area) — the width is limited, the face is the same.

## Regular window
* Without the OS title bar: minimize/maximize/close buttons drawn from scratch (`CaptionButtons`), dragging
  by the header and resizing by the edges — system ones (`startSystemMove/Resize`, with snapping), double-click on the header — fullscreen.
* First open — half the screen centered; afterwards size and position are remembered.
* The player and calendar slide OVER the chat, and the main screen dims (clicking the dim closes it).
* The input field grows with the text up to 9 rows and no longer clips the text (the height margin was 18 px instead of ~28 px);
  in a window it grows inside instead of stretching the window.
* The cloud/local toggle doesn't stretch across the whole window (max 228 px).

## "Chat" and "Agent" modes
* The second slider in the header appears in the big window (also: Behavior → "Chat mode", context menu, hotkey).
* Agent: expanded replies (larger `max_tokens`, special rules in the prompt), Markdown — headings, lists, tables,
  code blocks with the language name, highlighting and a "Copy" button (`lura_v3/agent_view.py`).
* Messages written in agent mode stay that way after switching back to "Chat" (the `agent`
  flag is stored in the chat history and never goes into the model request).

## Voice → message
* Dictation no longer types into the input field: a NEW message appears, dim while you talk (updates live);
  when you finish — it smoothly becomes normal and is sent to Lura (`voice_autosend`, on by default).

## Calculator
* The `calculator` tool (`lura_v3/calculator.py`): big numbers without limits, fractions, percentages ("15% of 2400", "100 − 15%"),
  functions, factorization, primes, combinatorics, statistics; with `sympy` — equations, derivatives, integrals, limits, matrices.
  The expression passes a white-list check via `ast` (no eval of arbitrary code). The agent system prompt requires using it.
* If you just write an expression in chat ("12345678901234567890*98765432109876543210"), Lura computes it instantly, without the model.
* A "Calculate" node for templates.

---

# Plugins, chat, window, voice (big batch)

* **Plugins (API v2)** right in Lura: AI tools, chat commands, nodes, events, schema-driven settings, windows, hotkeys,
  permissions and confirmations, enable/disable, ZIP install, template. Docs — `SKILLS.md`. Previously Python plugins
  only worked in the separate Lura Studio.
* **Settings split**: "Regular" and "Plugins".
* Plugins: **Image generation** (API and ComfyUI; for ComfyUI the prompt is in English, uk/ru is auto-translated),
  **Telegram** (standalone, doesn't connect at startup).
* The "Custom prompt for Lura" field (Personality) — added to the system prompt.
* Agent mode: nicer selections, a proper "Copy" button with an icon, card sized to the text.
* Chat: scrolling "sticks" to the bottom (previously new messages and files stayed below the visible area); the voice service line
  isn't shown in the bubble; a large pasted text becomes a file; Lura's spoken audio is deleted after playback.
* Window: round window buttons in the style of the rest, a fixed cloud/local slider, panels over the chat up to 700 px,
  the face hides under the panel, the circle shows a microphone indicator; settings: the dot, the microphone, the mini-player.
* Mini-player above the chat (no cover art) with a setting.
* Voice threshold — a slider with a live microphone level. Hotkeys — "+ Add" (key → action).
* Command recording in nodes: Enter finishes the recording. "Look at the screen" by voice + setting; without image support — a polite refusal.
* Performance: bubble-size cache (window resize ~2× faster), sliders. Translations — 3 languages.
