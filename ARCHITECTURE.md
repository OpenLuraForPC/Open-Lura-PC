# Lura Architecture

```
lura-1_1.py            main window, chat, settings, orchestration (monolithic "glue")
lura_nodes.py          node editor and template executor (+ node registry from plugins)
openlura-engine/       the face (SVG/JS in Chromium); face.js — physics and animation
lura_v3/
  voice.py             voice: VAD, Whisper/API recognition, Fish Audio, error explanations
  voice_commands.py    simple commands (DTW) + recording window
  lipsync.py           lips driven by the envelope of real audio
  agent_view.py        "Agent" mode: Markdown, code blocks, "Copy" button
  calculator.py        precise safe calculator (+ sympy)
  hotkeys.py           hotkeys (in-window and global on Windows)
  media_control.py     control of external players, streaming services
  music.py             Lura's own player
  plugins.py           PLUGINS (API v2): host, permissions, tools, commands, nodes, events
  extensions.py, studio.py   separate Lura Studio application (API v1)
lura_skills/           plugins (Python) and "prompt skills" (texts for the /-menu)
```
Rules: a new self-contained feature goes into its own module in `lura_v3/` (without depending on `lura-1_1.py`);
user-facing extensions are plugins, not core edits; GUI from threads — only via `Bridge.post()`.

## Extracted from the monolithic lura-1_1.py
- `lura_v3/ui_translations.py` — interface translation dictionaries (`TRANSLATIONS`, `TRANSLATIONS_LATE`); only `T()` remains in `lura-1_1.py`. Add new strings there.
- The full split of `Lura`/`Tools`/`SettingsPage` is left for later: they rely on dozens of global names (`TH`, `LANG`, `cfg`).
