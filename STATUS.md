# Lura — done and remaining

## ✅ Done
**Recognition and voice**
- Fixed the root cause of "doesn't work": results from threads went through `QTimer.singleShot` (silently never fired) → `Bridge.post()`.
- API: Groq was sent `whisper-1` (hence "400: {") → correct endpoints/models, human-readable errors, a real probe request.
- Local Whisper: model from an ASCII path (Cyrillic broke `model.bin`), re-download of corrupted models, HF mirror, fallback to CPU.
- Calibration no longer eats the start of the phrase. Voice threshold — a slider with a live microphone level.
- Dictation = a new dim message that becomes normal and is sent. Lura's spoken audio is deleted after playback.
- Lips driven by real audio; laughing (text + "Laugh" node); Fish voice fixed (the ID field removed).
- Command recording in nodes: Enter finishes the recording.

**Window and interface**
- "Window" mode: no OS title bar, round custom buttons, first open — half the screen, panels slide over the chat with dimming (up to 700 px), the face hides under the panel.
- Settings — one page + a second "Plugins" page; nice slider; "Custom prompt for Lura" field.
- Hotkeys: "+ Add" (key → action), support for plugin actions.
- Chat: sticky scroll to the bottom (fixed "scrolls the wrong way" and "file not visible"), bubbles sized to the text, input field grows to 9 rows, a large pasted text becomes a file, the voice service line is hidden.
- The circle: microphone indicator, settings for the dot/sound; mini-player above the chat (no cover art) with a setting.
- Face: fixed "flying apart" (unstable physics with a large time step), repaint area limited; window resize ~2× faster.

**Modes and features**
- "Chat" / "Agent" (Markdown, code with highlighting and a "Copy" button; old messages keep their mode).
- Calculator (precise, safe, sympy when available) + instant expressions + node.
- "Look at the screen" by voice + a setting; if the model can't see images — a polite refusal instead of an error.
- Streaming/external players (media keys, YouTube Music, etc.).
- **Plugins API v2** right in Lura: AI tools, `/…` commands, nodes, events, schema-driven settings, windows, hotkeys, permissions and confirmations, ZIP install, template. Skills: image generation (API + ComfyUI, prompt in English for Comfy), Telegram (standalone). Docs: `SKILLS.md`, map: `ARCHITECTURE.md`.
- uk/en/ru translations for new strings.

**Added in this session**
- The `/`-skill picker redesigned: cards with a colored dot (letter or `icon` from the manifest), name, description and a `/id` badge, highlight on hover/selection, thin scrollbar, light and dark themes.
- Lura decides on her own to look at the screen: the `look_at_screen` tool now checks whether the model can see images (polite refusal), and there is a toggle "Lura decides herself when to look at the screen" (`screen_by_model`, uk/en/ru).
- Side panels for plugins: `api.add_panel("left"|"right", …)` — in "Window" mode they slide over the chat (like the menu and player); in floating mode they open as a separate window.
- Fixed a bug: `rgba()` crashed on 3-component theme colors → plugin windows ("Open: …") wouldn't open.
- Optimization: the bubble-size cache is invalidated by events (setText/font change) instead of recomputing a key on every Qt call; resize ≈14 → ≈10–12 ms/step (46 messages, offscreen).
- Refactoring (safe part): translation dictionaries moved to `lura_v3/ui_translations.py` (−350 lines in the monolith; 440 keys identical).
- Example prompt skill `lura_skills/translator` and a live test `tests/test_session_additions.py` (16 checks).
- To save tokens, a code graph was added under `graphify-out/` (`graphify query "…"`, `graphify update .` after changes).

## ⚠️ Not verified (only simulated/no screen)
Real Windows (window buttons, global hotkeys, 8.3 paths, media keys), real Whisper models, Fish/OpenAI/Groq keys, real ComfyUI and Telegram, a live microphone, performance on your PC.

## ❌ Not done / remaining
1. ~~The `/`-skill menu~~ — done.
2. **Refactoring of the monolithic `lura-1_1.py`** — only translations extracted (~9200 lines remain); `Lura`/`Tools`/`SettingsPage` depend on many globals, a full split is risky without tests on your system.
3. ~~left/right slots for plugin panels~~ — done (floating mode still gets a separate window).
4. ~~Self-directed screen viewing~~ — done.
5. One more pass over ALL windows on your screen (I checked settings in 3 languages, plugins, chat, overlays, agent); minor discrepancies with real fonts are possible.
6. Resize optimization: partial (≈10–12 ms/step). The rest — layout and painting of the bubbles themselves.
7. Old tests `tests/test_voice_app.py` (13 ❌) check the old implementation (`singleShot`, "seven sections") — outdated even before this session; they should be updated for `Bridge.post` and the current sections.
