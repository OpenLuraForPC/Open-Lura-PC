# Плагіни для Лури (API v2)

Плагін — це папка в `lura_skills/` із `manifest.json` і `main.py`. Лура завантажує його сама, а ти керуєш плагінами в
**Налаштування → Плагіни** (вимикач, дозволи, налаштування, кнопки, журнал, «Створити шаблон», «Встановити з ZIP»).

> ⚠️ Плагін працює з правами Лури і **не ізольований**. Перед першим запуском Лура показує, які дозволи він просить, і лише
> після твого «Дозволити» запускає його. Після будь-якої зміни файлів плагіна підтвердження просять знову.

## 1. Швидкий старт
Налаштування → Плагіни → **Створити шаблон** → відкриється папка з робочим прикладом. Зміни `main.py`, натисни **Оновити**.

```text
lura_skills/my-plugin/
  manifest.json      ← опис і дозволи
  main.py            ← функція register(api)
  (будь-які ваші файли, assets/, requirements…)
```

## 2. manifest.json
```json
{
  "id": "my-plugin",
  "name": {"uk": "Мій плагін", "ru": "Мой плагин", "en": "My plugin"},
  "description": {"uk": "Що робить", "ru": "Что делает", "en": "What it does"},
  "version": "1.0", "author": "Ти",
  "api_version": 2, "entrypoint": "main.py",
  "permissions": ["ui", "tools", "chat", "storage", "network", "events", "screen", "model", "files"]
}
```
Папка без `entrypoint` (.py) — це не плагін, а «промпт-скіл» (текстові інструкції для `/`-меню чату).

### Дозволи
| Дозвіл | Що відкриває |
|---|---|
| `ui` | панелі, налаштування, команди, дії, гарячі клавіші, ноди |
| `storage` | `api.data_dir()` — власна тека даних |
| `network` | `api.http_json`, `api.http_bytes` |
| `tools` | `api.add_tool` — інструменти для ШІ |
| `events` | `api.on(...)`, `api.every(...)` |
| `chat` | `api.say / ask / speak / show_image / show_file / notify / emotion` |
| `screen` | `api.screenshot()` |
| `model` | `api.complete()` — запит до моделі Лури |
| `files` | зарезервовано для доступу до файлів користувача |

Метод без оголошеного дозволу кидає `PermissionError` — плагін покаже помилку в картці.

## 3. Що можна зробити (`api`)

### Інструмент для ШІ — найпотужніше
Модель сама вирішує, коли його викликати. Лура НЕ пише код — вона заповнює аргументи.
```python
def register(api):
    def weather(city, days=1):
        data = api.http_json(f"https://wttr.in/{city}?format=j1")
        return f"{city}: {data['current_condition'][0]['temp_C']}°C"
    api.add_tool("weather", "Дізнатись погоду. Викликай, коли просять погоду.",
                 {"city": {"type": "string", "description": "місто"},
                  "days": {"type": "number", "description": "днів, типово 1"},
                  "_required": ["city"]}, weather)
```
Інструменти виконуються у **фоновому потоці**; віджетів не чіпайте — використовуйте `api.ui(fn)`.
Опис можна змінити пізніше: `api.update_tool_description(name, text)`.

### Налаштування плагіна (Налаштування → Плагіни → «Налаштування»)
```python
api.add_settings([
    {"key": "token", "type": "password", "label": {"uk": "Токен", "en": "Token"}},
    {"key": "mode", "type": "choice", "label": "Режим", "default": "a", "choices": [("a", "Режим A"), ("b", "Режим B")]},
    {"key": "loud", "type": "bool", "label": "Гучно", "default": False},
    {"key": "folder", "type": "path", "label": "Папка"},
    {"type": "button", "label": "Перевірити", "action": lambda: api.notify("ок")},
    {"type": "info", "label": "Просто текст-підказка"},
])
value = api.config.get("token")         # у будь-який момент
api.config.set("counter", 5)            # зберігається сама
api.config.on_change(lambda key, value: ...)
```
Типи: `bool · text · password · number · choice · path · button · info`. Потрібен свій вигляд — передай `factory(parent) -> QWidget`.

### Вікна, дії, команди, клавіші, ноди
```python
api.add_panel("window", "Мій плагін", lambda parent: MyWidget(parent))      # PyQt6-віджет у власному вікні
api.add_panel("right", "Мій плагін", lambda parent: MyWidget(parent))    # панель збоку поверх чату ("left" — зліва);
                                                                       # у режимі «Вікно». В плаваючому режимі відкривається окремим вікном
api.add_action("Зробити щось", callback)                                     # кнопка в картці плагіна + у списку гарячих клавіш
api.add_command("roll", lambda args: f"Випало {random.randint(1, 6)}", "кубик")   # /roll у чаті, без моделі
api.add_hotkey_action("go", "Моя дія", callback)                             # з'явиться у «+ Додати гарячу клавішу»
api.add_node("double", {"uk": "Подвоїти"}, [{"key": "n", "kind": "number", "default": 2, "label": "n"}],
             lambda ctx, data: {"result": data["n"] * 2})                    # нода для шаблонів; повернений dict йде в змінні
```

### Події (`events`)
`api.on("message", fn(text))` · `"reply"(text)` · `"startup"` · `"shutdown"` · `"emotion"(name)` · `"theme"(name)`;
`api.every(60, fn)` — кожні 60 с. Усе — у GUI-потоці.

### Чат і Лура (`chat`, `screen`, `model`)
`api.say(text, voice=False)` · `api.ask(text)` (від імені користувача) · `api.speak(text)` · `api.show_image(path, caption)` ·
`api.show_file(path)` · `api.notify(text)` · `api.emotion("happy", 3)` · `api.screenshot()` → шлях · `api.complete(prompt, system)` → текст (блокує; з інструмента/потоку).

### Мережа, дані
`api.http_json(url, data=None, headers=None)` · `api.http_bytes(url)` · `api.data_dir()` · `api.language` · `api.t({"uk": "…", "en": "…"})` · `api.log(...)` (журнал у картці).

### Життєвий цикл
`register(api)` викликається при вмиканні; необов'язкова `unregister()` — при вимиканні/оновленні (всі інструменти, ноди, таймери знімаються автоматично).

## 4. Приклади в цьому репозиторії
* `lura_skills/image-generation` — Лура сама малює: API (OpenAI-сумісне) або ComfyUI; для ComfyUI промт англійською.
* `lura_skills/telegram-control` — керування акаунтом Telegram (Telethon); не підключається при старті Лури.

## 5. Поради
* Довгі дії — у `threading.Thread`; у GUI повертайтесь через `api.ui(...)`.
* Не зберігайте секрети в коді — `api.add_settings` + `api.config`.
* Установка з ZIP: архів із ОДНІЄЮ кореневою текою, у ній `manifest.json`.
* Усі тексти робіть словниками `{"uk","ru","en"}`.

## Режим плагіна: автоматичний чи за командою

У `manifest.json` автор вказує, як працюють інструменти плагіна (`api.add_tool`):

```json
{
  "mode": "auto",
  "command": "image",
  "command_help": {"uk": "/image опис картинки", "en": "/image picture description"}
}
```

* `mode`: `"auto"` — інструменти доступні Лурі одразу й завжди; `"manual"` — лише коли користувач викличе плагін командою в чаті (на один хід).
* `command` — команда виклику без `/`. Користувач пише `/image кіт на місяці`; команда підсвічується кольором емоції Лури, з'являється в підказках після `/`.
* `command_help` — підказка, як викликати (рядок або `{uk, ru, en}`); показується в налаштуваннях плагіна.
* Користувач може змінити режим у **Налаштування → Плагіни → картка плагіна → «Режим інструментів»**. Його вибір має пріоритет над `mode` автора; поруч показано, що радив автор.
* Якщо в плагіна є і `add_command` з тією самою назвою, спрацьовує саме ця команда (без моделі).
