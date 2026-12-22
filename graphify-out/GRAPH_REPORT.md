# Graph Report - work  (2026-12-13)

## Corpus Check
- 49 files · ~157,682 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 5 file(s) not represented in the graph (top: .spec 1, .ttf 1, .ico 1)

## Summary
- 2696 nodes · 5911 edges · 128 communities (65 shown, 63 thin omitted)
- Extraction: 95% EXTRACTED · 5% INFERRED · 0% AMBIGUOUS · INFERRED: 314 edges (avg confidence: 0.87)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Lura
- clamp
- .add_bubble
- BrowserController
- lura-1_1.py
- T
- lura_ai.py
- VoiceInput
- voice_commands.py
- studio.py
- safe_filename
- DocumentAgent
- Lura 3.0 — оптимізація, керування браузером, окрема модель зору
- .speak_reply
- .scroll_bottom
- LocalServer
- jsave
- PluginAPI
- calculator.py
- LuraStudio
- MusicPage
- api_provider
- Tg
- Bubble
- Dropdown
- PluginHost
- ._run_inner
- Face
- Tools
- SettingsPage
- AgentBubble
- ._refresh_playlist
- face.js
- lipsync.py
- TemplateRunner
- NodeEditor
- CodeAgent
- Lura 3.0
- document_agent.py
- LLMClient
- QWidget
- LocalWhisper
- WhisperModelManager
- .__init__
- log_api_error
- find_program_exe
- SkillAPI
- ._plugin_bridge
- SectionPills
- image-generation/manifest.json
- telegram-control/manifest.json
- CHANGES.md
- draw_icon
- MusicPage
- WebPanel
- ._remember_file
- WebBoard
- GraphView
- tr
- FishTTS
- lura_nodes.py
- .fill_service_ui
- PluginsPage
- PortItem
- image-generation/main.py
- PluginConfig
- 3. Що можна зробити (`api`)
- ComboBox
- MiniPlayer
- HotkeyCapture
- ComputerControlLoop
- openlura
- clamp
- ThresholdSlider
- ApiTranscriber
- .poke
- llm_stream
- hello_skill/manifest.json
- hotkeys.py
- localized
- FileCard
- .confirm
- 11. Голос: тільки API, живий текст у полі, як у ChatGPT
- MenuPanel
- worker
- translator/manifest.json
- to_html
- GenPlaceholder
- WhisperDownloader
- SystemMedia
- Input
- ResizeGrip
- vision_models.py
- Switch
- Segmented
- Scrim
- Overlay
- render_pptx
- wrap_plain_text
- CopyBtn
- DownBtn
- tr_err
- find_exe
- MockHandler
- stt_target
- .t_run_terminal
- .t_collect_report_sources
- SlashHighlighter
- site_url
- SkillRowDelegate
- DropHint
- parse_text_tool_calls
- lura_home_pointer
- safe_calculate
- ThemeSnapshot
- hello_skill/main.py
- google_schema
- lura_skills/README.md
- telegram-control/README.md
- SKILL.md
- NOTICE.md

## God Nodes (most connected - your core abstractions)
1. `Lura` - 333 edges
2. `T()` - 134 edges
3. `Tools` - 84 edges
4. `MusicPage` - 78 edges
5. `jsave()` - 61 edges
6. `SettingsPage` - 53 edges
7. `Face` - 49 edges
8. `tr()` - 47 edges
9. `Dropdown` - 42 edges
10. `BrowserController` - 40 edges

## Surprising Connections (you probably didn't know these)
- `Локальний Whisper (на базі твого скрипту)` --references--> `LocalWhisper`  [INFERRED]
  CHANGES.md → lura_v3/voice.py
- `Розпізнавання` --references--> `ApiTranscriber`  [INFERRED]
  CHANGES.md → lura_v3/voice.py
- `Розпізнавання (виправлено повністю)` --references--> `explain_stt_error()`  [INFERRED]
  CHANGES.md → lura_v3/voice.py
- `11. Голос: тільки API, живий текст у полі, як у ChatGPT` --references--> `WhisperModelManager`  [INFERRED]
  CHANGES.md → lura_v3/voice.py
- `11. Голос: тільки API, живий текст у полі, як у ChatGPT` --references--> `LocalWhisper`  [INFERRED]
  CHANGES.md → lura_v3/voice.py

## Import Cycles
- None detected.

## Communities (128 total, 63 thin omitted)

### Community 1 - "clamp"
Cohesion: 0.05
Nodes (14): clamp(), draw_eye(), draw_face(), Face, heart_path(), jload(), lerp(), load_cfg() (+6 more)

### Community 2 - ".add_bubble"
Cohesion: 0.05
Nodes (9): ChatImage, local_emotion(), pick(), done(), run_cmd(), go(), partial_plain(), split_tags() (+1 more)

### Community 3 - "BrowserController"
Cohesion: 0.06
Nodes (5): BrowserController, ChromeError, PageSession, WebSocketClient, WebSocketError

### Community 4 - "lura-1_1.py"
Cohesion: 0.04
Nodes (28): agent_theme(), _as_list(), _cell(), detect_user_emotion(), font_files(), get_prompts(), _get_search_folders(), _load_agent() (+20 more)

### Community 6 - "lura_ai.py"
Cohesion: 0.08
Nodes (15): backup_file(), _balanced_slice(), extract_json(), file_info(), lang_rule(), now_stamp(), strip_code_fences(), syntax_check() (+7 more)

### Community 7 - "VoiceInput"
Cohesion: 0.06
Nodes (6): worker(), Microphone, rms(), VoiceActivity, VoiceInput, worker()

### Community 8 - "voice_commands.py"
Cohesion: 0.06
Nodes (26): add_length_bounds(), boundaries(), cmn(), CommandStore, _core(), distance(), _dtw_py(), features() (+18 more)

### Community 9 - "studio.py"
Cohesion: 0.07
Nodes (11): fix_cmd(), line(), step(), _fingerprint(), localized(), check_connection(), GeminiError, generate_json() (+3 more)

### Community 10 - "safe_filename"
Cohesion: 0.10
Nodes (5): AIFileEngine, _get(), main(), UltimateAIAgent, safe_filename()

### Community 11 - "DocumentAgent"
Cohesion: 0.12
Nodes (7): DocumentAgent, add_par(), add_table(), run(), file_info(), truncate(), unique_path()

### Community 12 - "Lura 3.0 — оптимізація, керування браузером, окрема модель зору"
Cohesion: 0.04
Nodes (43): 10. Виправлення запобіжника Qt-подій, 12. Голос: локальний Whisper повернуто + компактні налаштування, 13. Лура говорить вголос (Fish Audio) + вкладки + справжнє слухання, 14. Налаштування більше не обрізаються + ключ Fish Audio видно, 15.1 Чому не було звуку (і що зроблено), 15.2 Кнопка «чи вона синтезувати голос», 15.3 Розділи налаштувань більше не «Г...», 15.4 Самоперевірка: мікрофон і рушій (+35 more)

### Community 13 - ".speak_reply"
Cohesion: 0.07
Nodes (7): laugh_prepare(), fail(), worker(), worker(), played(), worker(), speakable_text()

### Community 15 - "LocalServer"
Cohesion: 0.07
Nodes (10): Винесено з монолітного lura-1_1.py, Структура Лури, Bridge, _ChatFilter, EmoSig, LocalServer, Lura — що зроблено і що лишилось, ✅ Зроблено (+2 more)

### Community 16 - "jsave"
Cohesion: 0.07
Nodes (3): jsave(), P(), pick()

### Community 18 - "calculator.py"
Cohesion: 0.11
Nodes (25): CalcError, calculate(), _dec(), _div(), _divisors(), _Eval, _fact(), _factor() (+17 more)

### Community 19 - "LuraStudio"
Cohesion: 0.09
Nodes (5): _button(), ComputerPage, GooglePage, LuraStudio, SkillPage

### Community 21 - "api_provider"
Cohesion: 0.10
Nodes (19): anthropic_generate(), anthropic_request_data(), api_provider(), build_image_message(), describe_image_via(), endpoint(), fetch_models(), google_generate() (+11 more)

### Community 22 - "Tg"
Cohesion: 0.10
Nodes (15): register(), act(), run(), work(), on_new(), safe(), tg(), Tg (+7 more)

### Community 23 - "Bubble"
Cohesion: 0.09
Nodes (9): Bubble, Toast, write_presentation(), bg(), paint(), rgb(), text(), work() (+1 more)

### Community 25 - "PluginHost"
Cohesion: 0.14
Nodes (3): fingerprint(), PluginHost, PluginInfo

### Community 26 - "._run_inner"
Cohesion: 0.08
Nodes (12): fit_tools(), log_model_call(), msg_has_image(), _msg_tokens(), presentation_fallback(), presentation_request(), tool_done_text(), tool_label() (+4 more)

### Community 27 - "Face"
Cohesion: 0.14
Nodes (3): el(), Face, rand()

### Community 30 - "AgentBubble"
Cohesion: 0.09
Nodes (8): agent_html(), AgentBubble, CodeBlock, back(), _Highlighter, _icon(), split_md(), _t()

### Community 32 - "face.js"
Cohesion: 0.07
Nodes (24): AMBIENT, C, CARET, CHEV, CLIPS, CROSS, DIAMOND, EMOTIONS (+16 more)

### Community 33 - "lipsync.py"
Cohesion: 0.10
Nodes (8): _message_text(), retrieve_chat_context(), _tokens(), decode_pcm(), envelope(), LipSync, _pcm_from_wav(), text_envelope()

### Community 34 - "TemplateRunner"
Cohesion: 0.15
Nodes (4): clamp_(), num_text(), TemplateRunner, pick()

### Community 35 - "NodeEditor"
Cohesion: 0.14
Nodes (6): default_data(), example_template(), L(), new_id(), NodeEditor, to_num()

### Community 37 - "Lura 3.0"
Cohesion: 0.08
Nodes (24): Google Gemini, Lura 3.0, Власні скіли, Голосовий ввід (промовлятися з Лурою), Запуск, Керування браузером Chrome, Лура говорить вголос (Fish Audio), Модель зору (👁) (+16 more)

### Community 38 - "document_agent.py"
Cohesion: 0.13
Nodes (12): _looks_like_code(), _slug(), detect_doc_type(), html_to_text(), md_to_blocks(), render_docx(), render_html(), render_markdown() (+4 more)

### Community 39 - "LLMClient"
Cohesion: 0.12
Nodes (6): client_from_config(), http_bytes(), http_json(), http_text(), LLMClient, LLMError

### Community 40 - "QWidget"
Cohesion: 0.08
Nodes (7): ChatPage, EdgeGrip, Fade, OrbPreview, plugin_qss(), PluginWindow, Typing

### Community 41 - "LocalWhisper"
Cohesion: 0.12
Nodes (4): _fix_cuda_dll_paths(), LocalWhisper, worker(), to_float32()

### Community 42 - "WhisperModelManager"
Cohesion: 0.14
Nodes (4): ascii_models_dir(), ascii_path(), prog(), WhisperModelManager

### Community 43 - ".__init__"
Cohesion: 0.11
Nodes (4): _ElidedLabel, IconButton, _Signals, _TrackRow

### Community 44 - "log_api_error"
Cohesion: 0.12
Nodes (4): dropped_files(), localized_error(), log_api_error(), template_allowed()

### Community 45 - "find_program_exe"
Cohesion: 0.11
Nodes (9): best_hit(), drive_roots(), find_program_exe(), find_sc(), list_sc(), norm(), program_roots(), scan_for_exe() (+1 more)

### Community 46 - "SkillAPI"
Cohesion: 0.14
Nodes (5): Panel, _safe_child(), SkillAPI, SkillHost, SkillInfo

### Community 47 - "._plugin_bridge"
Cohesion: 0.10
Nodes (8): go(), media(), say(), go(), screenshot(), go(), once(), go()

### Community 49 - "image-generation/manifest.json"
Cohesion: 0.10
Nodes (19): api_version, command, command_help, en, ru, uk, description, en (+11 more)

### Community 50 - "telegram-control/manifest.json"
Cohesion: 0.10
Nodes (19): api_version, command, command_help, en, ru, uk, description, en (+11 more)

### Community 51 - "CHANGES.md"
Cohesion: 0.11
Nodes (18): Виправлено, Голос Fish Audio, Голос: виправлення + голосові команди + нові ноди, Голос, губи, сміх, налаштування, гарячі клавіші, Голос → повідомлення, Друга партія змін, Звичайне вікно, Зміни цієї сесії (+10 more)

### Community 52 - "draw_icon"
Cohesion: 0.11
Nodes (5): AttachBar, draw_icon(), MemoryWeb, _poly(), qcol()

### Community 54 - "WebPanel"
Cohesion: 0.18
Nodes (5): web_add_note(), web_delete(), web_entries(), web_markdown(), WebPanel

### Community 58 - "tr"
Cohesion: 0.16
Nodes (4): _lang(), tr(), work(), CorrectionBar

### Community 60 - "lura_nodes.py"
Cohesion: 0.14
Nodes (5): F(), _loc3(), register_plugin_node(), safe_eval(), ev()

### Community 63 - "PortItem"
Cohesion: 0.17
Nodes (4): node_def(), node_outputs(), NodeItem, PortItem

### Community 64 - "image-generation/main.py"
Cohesion: 0.22
Nodes (12): default_workflow(), fill_placeholders(), register(), comfy_ckpt(), comfy_url(), desc(), gen_api(), gen_comfy() (+4 more)

### Community 66 - "3. Що можна зробити (`api`)"
Cohesion: 0.12
Nodes (15): 1. Швидкий старт, 2. manifest.json, 3. Що можна зробити (`api`), 4. Приклади в цьому репозиторії, 5. Поради, Вікна, дії, команди, клавіші, ноди, Дозволи, Життєвий цикл (+7 more)

### Community 71 - "openlura"
Cohesion: 0.13
Nodes (14): API, openlura, Быстрый старт, Взгляд и взаимодействие, Кастомизация, Лип-синк, Лицензия, Низкий уровень (+6 more)

### Community 72 - "clamp"
Cohesion: 0.28
Nodes (7): birth(), clamp(), f1(), lerp(), smooth(), smoothClosed(), smoothOpen()

### Community 75 - "ApiTranscriber"
Cohesion: 0.20
Nodes (3): ApiTranscriber, explain_stt_error(), pcm_to_wav()

### Community 77 - "llm_stream"
Cohesion: 0.17
Nodes (6): detect_loop(), llm_stream(), LoopStop, StopGen, ToolsUnsupported, trim_loop()

### Community 78 - "hello_skill/manifest.json"
Cohesion: 0.15
Nodes (12): api_version, description, en, ru, uk, entrypoint, id, name (+4 more)

### Community 79 - "hotkeys.py"
Cohesion: 0.18
Nodes (3): GlobalHotkeys, to_win(), translations()

### Community 81 - "FileCard"
Cohesion: 0.17
Nodes (6): file_preview_lines(), FileCard, fmt_size(), launch(), workspace_files_text(), _workspace_scan()

### Community 83 - "11. Голос: тільки API, живий текст у полі, як у ChatGPT"
Cohesion: 0.18
Nodes (7): 11. Голос: тільки API, живий текст у полі, як у ChatGPT, Вигляд як у ChatGPT, Мова, Налаштування → Голос, Підказка в промті, merge_spoken(), shift_span()

### Community 85 - "worker"
Cohesion: 0.22
Nodes (3): worker(), voice_log(), voice_models_dir()

### Community 86 - "translator/manifest.json"
Cohesion: 0.18
Nodes (10): description, en, ru, uk, icon, id, name, en (+2 more)

### Community 87 - "to_html"
Cohesion: 0.29
Nodes (8): 1. Швидше й легше (вигляд той самий), emoji_key(), emoji_path(), fetch_emoji(), prefetch_emoji(), to_html(), to_html_cached(), rep()

### Community 94 - "vision_models.py"
Cohesion: 0.28
Nodes (4): is_vision_model(), mark(), _norm(), unmark()

### Community 99 - "render_pptx"
Cohesion: 0.53
Nodes (5): render_pptx(), add_slide(), rect(), rgb(), textbox()

### Community 100 - "wrap_plain_text"
Cohesion: 0.33
Nodes (3): _balance_markers(), _fit_prefix(), wrap_plain_text()

### Community 103 - "tr_err"
Cohesion: 0.33
Nodes (3): friendly_error(), humanize_tool_text(), tr_err()

### Community 105 - "find_exe"
Cohesion: 0.33
Nodes (3): audio_backends(), find_exe(), play_audio_file()

### Community 107 - "stt_target"
Cohesion: 0.40
Nodes (4): Розпізнавання (виправлено повністю), Розпізнавання, режим вікна, одна сторінка налаштувань, швидкодія, Telegram, стрімінг, Інше, stt_target()

## Knowledge Gaps
- **63 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Lura` connect `Lura` to `clamp`, `.add_bubble`, `lura-1_1.py`, `T`, `VoiceInput`, `voice_commands.py`, `.speak_reply`, `.scroll_bottom`, `LocalServer`, `jsave`, `MusicPage`, `api_provider`, `lipsync.py`, `QWidget`, `LocalWhisper`, `WhisperModelManager`, `.__init__`, `log_api_error`, `._plugin_bridge`, `FishTTS`, `ApiTranscriber`, `11. Голос: тільки API, живий текст у полі, як у ChatGPT`, `worker`, `SystemMedia`, `.stop_voice`?**
  _High betweenness centrality (0.268) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `Lura` (e.g. with `Винесено з монолітного lura-1_1.py` and `LipSync`) actually correct?**
  _`Lura` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Should `Lura` be split into smaller, more focused modules?**
  _Cohesion score 0.03932584269662921 - nodes in this community are weakly interconnected._
- **Why does `Tools` connect `Tools` to `clamp`, `BrowserController`, `lura-1_1.py`, `._browser_ctl`, `.t_run_terminal`, `find_program_exe`, `log_api_error`, `LocalServer`, `site_url`, `.t_collect_report_sources`, `.confirm`, `._plugin_bridge`, `api_provider`, `._remember_file`, `.t_download_web_images`, `safe_calculate`, `WebPanel`, `._sync_agents`?**
  _High betweenness centrality (0.061) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `T()` (e.g. with `Винесено з монолітного lura-1_1.py` and `15.5 Переклади`) actually correct?**
  _`T()` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Should `clamp` be split into smaller, more focused modules?**
  _Cohesion score 0.0484593837535014 - nodes in this community are weakly interconnected._
- **Why does `BrowserController` connect `BrowserController` to `Tools`, `lura-1_1.py`, `SettingsPage`, `lura_ai.py`?**
  _High betweenness centrality (0.041) - this node is a cross-community bridge._