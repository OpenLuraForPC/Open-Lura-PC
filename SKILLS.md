# Plugins for Lura (API v2)

A plugin is a folder in `lura_skills/` with `manifest.json` and `main.py`. Lura loads it automatically, and you manage plugins in
**Settings → Plugins** (toggle, permissions, settings, buttons, log, "Create template", "Install from ZIP").

> ⚠️ A plugin runs with Lura's privileges and is **not sandboxed**. Before the first run, Lura shows which permissions the plugin
> requests and only starts it after you click "Allow". After any change to the plugin's files, confirmation is asked again.

## 1. Quick start
Settings → Plugins → **Create template** → a folder with a working example opens. Edit `main.py`, press **Reload**.

```text
lura_skills/my-plugin/
  manifest.json      ← description and permissions
  main.py            ← the register(api) function
  (any files of yours, assets/, requirements…)
```

## 2. manifest.json
```json
{
  "id": "my-plugin",
  "name": {"uk": "My plugin", "ru": "My plugin", "en": "My plugin"},
  "description": {"uk": "What it does", "ru": "What it does", "en": "What it does"},
  "version": "1.0", "author": "You",
  "api_version": 2, "entrypoint": "main.py",
  "permissions": ["ui", "tools", "chat", "storage", "network", "events", "screen", "model", "files"]
}
```
A folder without an `entrypoint` (.py) is not a plugin but a "prompt skill" (text instructions for the chat `/`-menu).

### Permissions
| Permission | What it unlocks |
|---|---|
| `ui` | panels, settings, commands, actions, hotkeys, nodes |
| `storage` | `api.data_dir()` — its own data folder |
| `network` | `api.http_json`, `api.http_bytes` |
| `tools` | `api.add_tool` — tools for the AI |
| `events` | `api.on(...)`, `api.every(...)` |
| `chat` | `api.say / ask / speak / show_image / show_file / notify / emotion` |
| `screen` | `api.screenshot()` |
| `model` | `api.complete()` — request to Lura's model |
| `files` | reserved for access to the user's files |

Calling a method without the declared permission raises `PermissionError` — the plugin shows the error in its card.

## 3. What you can do (`api`)

### A tool for the AI — the most powerful option
The model decides on its own when to call it. Lura does NOT write code — she fills in the arguments.
```python
def register(api):
    def weather(city, days=1):
        data = api.http_json(f"https://wttr.in/{city}?format=j1")
        return f"{city}: {data['current_condition'][0]['temp_C']}°C"
    api.add_tool("weather", "Get the weather. Call it when the user asks for the weather.",
                 {"city": {"type": "string", "description": "city"},
                  "days": {"type": "number", "description": "days, default 1"},
                  "_required": ["city"]}, weather)
```
Tools run in a **background thread**; don't touch widgets — use `api.ui(fn)`.
The description can be changed later: `api.update_tool_description(name, text)`.

### Plugin settings (Settings → Plugins → "Settings")
```python
api.add_settings([
    {"key": "token", "type": "password", "label": {"uk": "Token", "en": "Token"}},
    {"key": "mode", "type": "choice", "label": "Mode", "default": "a", "choices": [("a", "Mode A"), ("b", "Mode B")]},
    {"key": "loud", "type": "bool", "label": "Loud", "default": False},
    {"key": "folder", "type": "path", "label": "Folder"},
    {"type": "button", "label": "Check", "action": lambda: api.notify("ok")},
    {"type": "info", "label": "Just a hint text"},
])
value = api.config.get("token")         # at any moment
api.config.set("counter", 5)            # persisted automatically
api.config.on_change(lambda key, value: ...)
```
Types: `bool · text · password · number · choice · path · button · info`. Need a custom look — pass `factory(parent) -> QWidget`.

### Windows, actions, commands, hotkeys, nodes
```python
api.add_panel("window", "My plugin", lambda parent: MyWidget(parent))      # PyQt6 widget in its own window
api.add_panel("right", "My plugin", lambda parent: MyWidget(parent))    # side panel over the chat ("left" — on the left);
                                                                       # in "Window" mode. In floating mode it opens as a separate window
api.add_action("Do something", callback)                                     # button in the plugin card + in the hotkey list
api.add_command("roll", lambda args: f"Rolled {random.randint(1, 6)}", "dice")   # /roll in chat, without the model
api.add_hotkey_action("go", "My action", callback)                             # appears in "+ Add hotkey"
api.add_node("double", {"en": "Double"}, [{"key": "n", "kind": "number", "default": 2, "label": "n"}],
             lambda ctx, data: {"result": data["n"] * 2})                    # node for templates; the returned dict goes to variables
```

### Events (`events`)
`api.on("message", fn(text))` · `"reply"(text)` · `"startup"` · `"shutdown"` · `"emotion"(name)` · `"theme"(name)`;
`api.every(60, fn)` — every 60 s. Everything runs in the GUI thread.

### Chat and Lura (`chat`, `screen`, `model`)
`api.say(text, voice=False)` · `api.ask(text)` (as the user) · `api.speak(text)` · `api.show_image(path, caption)` ·
`api.show_file(path)` · `api.notify(text)` · `api.emotion("happy", 3)` · `api.screenshot()` → path · `api.complete(prompt, system)` → text (blocking; from a tool/thread).

### Network, data
`api.http_json(url, data=None, headers=None)` · `api.http_bytes(url)` · `api.data_dir()` · `api.language` · `api.t({"uk": "…", "en": "…"})` · `api.log(...)` (log in the card).

### Lifecycle
`register(api)` is called on enable; optional `unregister()` — on disable/reload (all tools, nodes, timers are removed automatically).

## 4. Examples in this repository
* `lura_skills/image-generation` — Lura draws pictures herself: API (OpenAI-compatible) or ComfyUI; for ComfyUI the prompt is in English.
* `lura_skills/telegram-control` — controlling a Telegram account (Telethon); does not connect at Lura's startup.

## 5. Tips
* Long operations — in `threading.Thread`; return to the GUI via `api.ui(...)`.
* Don't store secrets in code — use `api.add_settings` + `api.config`.
* Install from ZIP: an archive with ONE root folder containing `manifest.json`.
* Make all texts dictionaries `{"uk","ru","en"}`.

## Plugin mode: automatic or on command

In `manifest.json` the author specifies how the plugin's tools (`api.add_tool`) work:

```json
{
  "mode": "auto",
  "command": "image",
  "command_help": {"uk": "/image опис картинки", "en": "/image picture description"}
}
```

* `mode`: `"auto"` — the tools are available to Lura immediately and always; `"manual"` — only when the user invokes the plugin with a chat command (for one turn).
* `command` — the invocation command without `/`. The user types `/image a cat on the moon`; the command is highlighted with Lura's emotion color and appears in the suggestions after `/`.
* `command_help` — a hint on how to invoke (a string or `{uk, ru, en}`); shown in the plugin's settings.
* The user can change the mode in **Settings → Plugins → plugin card → "Tool mode"**. Their choice takes priority over the author's `mode`; the author's recommendation is shown next to it.
* If the plugin also has an `add_command` with the same name, that command takes precedence (no model involved).
