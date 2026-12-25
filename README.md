# Lura 3.0

A build based on Lura 2.0 featuring UI tweaks, a built-in music player, in-chat skills, and search across past conversations. The main window code lives in `lura-1_1.py`, while helper modules are in `lura_v3/`.

## Getting Started

1. Install Python 3.10 or newer.
2. From this folder, run `python -m pip install -r requirements-v3.txt`.
3. Run `python lura3.py`.
4. Right-click to open the music player menu. Provider settings, including Google Gemini, are available via the gear icon.

## Google Gemini

In Lura's settings, open the API services list and select Google Gemini.
Create a key in [Google AI Studio](https://aistudio.google.com/app/apikey),
paste it into the service key field, and pick a model from the list. The key is
stored in the system credential store; it can also be passed via
`GEMINI_API_KEY` or `GOOGLE_API_KEY`. The same key is available to Lura's existing
Gemini provider. The default model is `gemini-3.8-flash`.

## Custom Skills

Place a skill folder inside `lura_skills/`. It should contain `SKILL.md`, `instructions.md`, or `README.md`; optionally, a `manifest.json` with `id`, `name`, and `description`. Type `/` in the chat box, filter the list by name, use the arrow keys and Enter, or click an item. Paperclip → **Select skill** opens the same list; after selection, the slash stays in the box ahead of your prompt. Only the selected skill's instructions are injected into context. See `lura_skills/examples/hello_skill/` for an example.

## Music and Computer Control

The player opens on the right with the same width and height as the left panel. Buttons are vector-drawn, colors sync with Lura's emotion, and transitions between player, playlist, and search are smooth. Add local audio files with the `+` button; cover art is fetched automatically. Search uses open Internet Archive APIs with no API key or registration required. Only Creative Commons or Public Domain audio can be added to the list; cover art is attached automatically. From chat, Lura can inspect the local playlist, play, pause, and skip tracks.

PC control starts only after an explicit command in chat, such as "start controlling the PC and open…". The current model takes a screenshot, picks one action, Lura executes it, and looks at the screen again. Follow-up chat messages steer execution; "stop controlling the PC" ends the loop. For a cloud model, the screen is sent to its API.
Music opens by right-clicking Lura's window; track covers are shown in the playlist. The current driver controls the shared system mouse and keyboard; an independent virtual input device is not implemented yet. Details and boundaries are documented in [V3.0.md](V3.0.md).

## Searching Past Conversations

The model only receives the recent portion of the active chat. When an older agreement or detail is needed, it calls `search_chat_history`: a local message graph retrieves a few relevant snippets and linked replies. The full history is not attached to every request.

## Chrome Browser Control

Lura can control the browser almost end-to-end via the Chrome DevTools Protocol
(no new dependencies: the WebSocket client is written using the standard library).

Settings now include a **Browser** card: debugging port, path to Chrome,
a separate profile folder (your working tabs won't be affected), and a
**Check Chrome** button. If Chrome isn't running, Lura will launch it.

The `browser` tool supports:
`open` (navigate to a URL) · `read` (read page text) · `click` (by CSS selector
or visible text) · `type` (enter text into a field) · `press` (key or shortcut) ·
`scroll` · `find` (locate text and return coordinates) · `eval` (run JavaScript) ·
`screenshot` (page capture — Lura sees it just like a screen shot) ·
`tabs` · `switch_tab` · `new_tab` · `close_tab` · `back` · `forward` · `reload` · `console`.

Clicks and typing are real mouse and keyboard events, so sites behave
as if with a human. A separate `browser_start` launches or attaches to Chrome.

## Vision Model (👁)

The **Model** card has a dedicated **Vision model (sees images)** row.

* In the model list, vision-capable models are marked with **👁** so you can
  tell at a glance that the model can inspect images directly.
* If you pick a **separate vision model** different from the primary one, Lura
  first asks it to describe the image in maximum detail, and the primary model
  works from that description.
* If you pick **the same model** (or leave it as "Same as primary model"), the
  request goes in **a single pass** — the model simply looks at the image.

If your selected primary model cannot see images, Lura will flag this in chat.

## Faster and Lighter

The appearance hasn't changed — only the workload:

* the window redraws less often when nothing is moving (6–7 fps instead of 30);
* the face glow is rendered only where it exists, not across the entire window;
* bubble text, line wrapping, and styles are cached — long chats open instantly;
* the chat renders all at once rather than one bubble at a time;
* the hidden settings page isn't redrawn when emotions change.

## Voice Input (Talking with Lura)

Next to the input box is a **microphone** button. Click it — Lura listens, you
speak, and **text appears live in the input box**, just like in ChatGPT. The mic
only turns off when you click it a second time. While speaking, you can type at
the same time: Lura won't overwrite your text, and will append recognized
speech alongside it.

When the mic is active, **the button glows** (brighter for louder audio), and
the status bar at the bottom of the chat shows:

```
✦ Listening… · Whisper large-v3-turbo
```

If the mic is silent (wrong device or no permission), Lura will print
"microphone is silent — check device" so you aren't left waiting on nothing.

To enable this:

```
pip install -r requirements-voice.txt
```

This installs `numpy`, `sounddevice` (microphone), and `faster-whisper` (local
speech recognition). For an NVIDIA GPU on Windows, also install (as in your
script):

```
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

### Settings → "Voice" Section

| | |
|---|---|
| **Currently in use** | which engine is active right now |
| **Read responses aloud** | master toggle: Lura speaks replies out loud (Fish Audio) |
| **Test voice** | synthesizes a sample phrase and plays it — makes it clear where things break |
| **Test microphone** | 2 s recording: shows whether audio is heard and which device opened |
| **Test engine** | checks faster-whisper / API: model, device, key |
| **Fish Audio key** | `sk-fish-…` — your Fish Audio API key (TTS won't work without it) |
| **Speech recognition** | `Whisper local` / `API` / `Disabled` |
| **Whisper model** | `tiny` · `base` · `small` · `medium` · `large-v3-turbo` · `large-v3`. If missing, **Lura downloads it automatically**, with progress shown in the status bar |
| **Models folder** | custom directory with an already-downloaded model (optional) |
| **Device** | auto / GPU (CUDA) / CPU |
| **Compute type** | auto / float16 / int8 / int8_float16 |
| **Recognition language** | inherited from app settings: Ukrainian / Russian / English |
| **Voice threshold** | `0` — auto-calibrate from background noise; **Calibrate** records 1.6 s of silence and sets the threshold automatically |
| **Recognition service** (API mode) | OpenAI / Groq / Google Gemini / custom server, key, model, URL |

If you **disable speech recognition**, the microphone button in chat disappears
and the input box becomes wider.

### Lura Speaks Out Loud (Fish Audio)

In the same section, there is a text-to-speech block:

* **Read responses aloud** — toggle at the top of the card (off by default);
* **Fish Audio key** — your key (`sk-fish-…`);
* **Voice (ID)** — **empty field = default Fish Audio voice** (works out of the
  box). For your own voices, click **Refresh voices** — Lura fetches your voices
  from fish.audio (`GET /model?self=true`) and lists them;
* **Model** — `s2.1-pro-free` (free), `s2.1-pro`, `s2-pro`, `s3-pro`, `drama-3`;
* **Server URL** — `https://api.fish.audio/v1/tts`;
* **Audio format** — `MP3` / `WAV` / `Opus`;
* **Test voice** — button: synthesizes "Привіт! Це Лура…" and plays it.

If the server returns an error, Lura shows the **full text** of Fish Audio's
response (the server returns `{"status": 400, "message": "…"}`) and suggests
next steps:

| Code | Meaning | What to do |
|---|---|---|
| `400` | invalid `reference_id` or parameters | leave **Voice (ID)** blank to use the default voice (Lura will try this automatically) |
| `401` | invalid key | check your key in settings |
| `402` | out of credits | choose the free `s2.1-pro-free` model |
| `429` | rate limit exceeded | wait a bit |

When TTS is enabled, Lura speaks replies (skipping code blocks and links).
Playback falls back along a chain: **Qt Multimedia → ffplay → system player →
winsound**. To make sure the first path is available, add to
`requirements.txt`:

```
pip install --upgrade PyQt6   # QtMultimedia is included in PyQt6; there is no separate PyQt6-Multimedia package
```

If something goes wrong, Lura **displays the error** in the status bar and on
the **Voice** card (no silent failures), and all errors are logged to
`~/.lura/logs/voice.log`, which you can attach when troubleshooting.

**How to stop:** start typing in chat — Lura stops talking (and any in-flight
synthesis is canceled). Old voice files in Lura's folder are cleaned up
automatically, keeping the last 10. The error log is capped as well (up to 200 KB).

## Settings Sections

There are many settings, so the top uses a **section picker**: Model, Voice,
Personality, Behavior, Appearance, Browser, Commands. Section names stay fully
readable (`‹` and `›` step between adjacent ones) — in a narrow 370 px window,
tabs used to truncate to "V...", "Per...", so they were replaced with a picker.
Only the active section is shown. If content overflows the window, a vertical
scrollbar appears so nothing gets clipped.