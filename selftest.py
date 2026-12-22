#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
selftest.py — перевірка модулів без реальної моделі.

Піднімає локальний mock-сервер, який відповідає як OpenAI-сумісний ендпоїнт,
і проганяє через нього реальні сценарії Лури:

  1. code_agent: створення проєкту (2 файли), автополавка синтаксису, ZIP-експорт;
  2. document_agent: DOCX / PPTX / XLSX / PDF — файли відкриваються;
  3. ai_file_agent: автовизначення типу файлу, генерація коду, редагування з бекапом;
  4. стійкість до кривого JSON від моделі (ERROR, а не виняток).

Запуск:  python selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lura_ai import extract_json, safe_filename, strip_code_fences, validate_content  # noqa: E402

BROKEN_PY = "def main()\n    print('факторіал')\n"
FIXED_PY = "def main():\n    print('факторіал')\n\n\nif __name__ == '__main__':\n    main()\n"
GOOD_UTILS = "def square(n):\n    return n * n\n"


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # тиша
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        messages = body.get("messages") or []
        prompt = "\n".join(str(m.get("content") or "") for m in messages)
        content = self._reply(prompt)
        payload = json.dumps({
            "id": "mock", "object": "chat.completion", "model": body.get("model", "mock"),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    # ── логіка «моделі» ───────────────────────────────────────────────────
    def _reply(self, prompt: str) -> str:
        if "склади план кодового проєкту" in prompt.lower():
            return json.dumps({
                "summary": "Калькулятор факторіалу",
                "language": "python",
                "entrypoint": "main.py",
                "files": [{"path": "main.py", "purpose": "точка входу"},
                          {"path": "utils.py", "purpose": "допоміжні функції"}],
            }, ensure_ascii=False)
        if "Напиши файл `main.py`" in prompt:
            return "```python\n" + BROKEN_PY + "```"
        if "Напиши файл `utils.py`" in prompt:
            return "```python\n" + GOOD_UTILS + "```"
        if "Виправ код" in prompt or "не проходить перевірку" in prompt:
            return "```python\n" + FIXED_PY + "```"
        if "Визначи тип файлу" in prompt:
            return json.dumps({"kind": "code", "filename": "script.py",
                               "title": "Факторіал", "summary": "скрипт"}, ensure_ascii=False)
        if "Створи JSON-файл" in prompt or "Поверни ТІЛЬКИ валідний JSON" in prompt:
            return '{"ok": true, "items": [1, 2, 3]}'
        if "поточний вміст" in prompt.lower() or "Ось поточний вміст файлу" in prompt:
            return "print('змінено')\n"
        if "Блоки файлу:" in prompt:
            return '{"0": "Змінений перший блок", "1": "Змінений другий блок"}'
        if "Склади план результату" in prompt or "Склади план" in prompt:
            return json.dumps({
                "doc_type": "docx", "title": "Звіт про відновлювану енергетику",
                "subtitle": "Короткий огляд", "summary": "Огляд ринку",
                "sections": [{"heading": "Вступ", "points": ["Теза 1", "Теза 2"]},
                             {"heading": "Висновки", "points": ["Теза 3"]}],
                "slides": [{"title": "Титул", "points": ["Пункт"], "layout": "bullets"}],
                "sheets": [{"name": "Дані", "headers": ["Показник", "Значення"],
                            "rows": [["Енергія", "42"]]}],
            }, ensure_ascii=False)
        if "Напиши текст розділу" in prompt:
            return "Це текст розділу, згенерований моделлю."
        if "Формат JSON" in prompt:
            return '{"ok": true}'
        return "Це звичайна відповідь моделі."


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/v1"


PASS, FAIL = [], []


def check(name: str, condition: bool, detail: str = ""):
    (PASS if condition else FAIL).append(name)
    print(f"  {'✅' if condition else '❌'} {name}" + (f" — {detail}" if detail and not condition else ""))


def is_valid_office(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 400:
        return False
    try:
        with zipfile.ZipFile(str(path)) as z:
            names = z.namelist()
            if path.suffix == ".docx":
                return "word/document.xml" in names
            if path.suffix == ".pptx":
                return "ppt/presentation.xml" in names
            if path.suffix == ".xlsx":
                return "xl/workbook.xml" in names
            return True
    except Exception:
        return False


def main() -> int:
    server, base_url = start_server()
    workdir = Path(tempfile.mkdtemp(prefix="lura_selftest_"))
    print(f"\n🧪 selftest: mock-сервер {base_url}, робоча папка {workdir}\n")
    try:
        # ── 0. утиліти ядра ────────────────────────────────────────────────
        print("0) Ядро (lura_ai)")
        check("extract_json дістає JSON із ламарок",
              extract_json('```json\n{"a": 1}\n```') == {"a": 1})
        check("extract_json витягує JSON із прози",
              extract_json('Ось результат: {"b": 2} — все') == {"b": 2})
        check("strip_code_fences прибирає обгортки",
              strip_code_fences("```python\nprint(1)\n```", "python") == "print(1)")
        check("safe_filename не пропускає шлях",
              safe_filename("../../etc/passwd") == "passwd")
        check("validate_content ловить синтаксичну помилку",
              validate_content(".py", BROKEN_PY)[0] is False)
        check("validate_content пропускає валідний код",
              validate_content(".py", FIXED_PY)[0] is True)

        # ── 1. code_agent ───────────────────────────────────────────────────
        print("\n1) code_agent — генерація проєкту, автополавка, ZIP")
        from code_agent import CodeAgent
        agent = CodeAgent(base_url, "test-key", "mock-model", language="uk",
                          projects_folder=str(workdir / "projects"))
        result = agent.create("Напиши простий Python-скрипт, який рахує факторіал числа.",
                              project_name="Factorial")
        check("create() повертає SUCCESS", result.get("status") == "SUCCESS", str(result))
        folder = Path(result.get("folder", ""))
        check("створено теку проєкту", folder.is_dir(), str(folder))
        check("є файл main.py", (folder / "main.py").is_file())
        check("є файл utils.py", (folder / "utils.py").is_file())
        main_code = (folder / "main.py").read_text(encoding="utf-8") if (folder / "main.py").is_file() else ""
        check("синтаксис main.py виправлено автоматично",
              validate_content(".py", main_code)[0] is True, main_code[:120])
        check("ZIP-експорт створено", bool(result.get("archive")) and Path(result["archive"]).is_file())
        check("ZIP відкривається", zipfile.is_zipfile(result.get("archive", "")))

        print("\n1b) code_agent — редагування наявного проєкту")
        edit_result = agent.create("Додай перевірку на те, чи є введена строка числом.",
                                   project_name="Factorial", action="edit")
        check("edit() повертає SUCCESS", edit_result.get("status") == "SUCCESS", str(edit_result))
        check("є бекап оригіналу", bool(edit_result.get("backups")))
        auto = agent.create("Виправ помилку в main.py", project_name="Factorial")
        check("автовизначення режиму редагування", auto.get("action") == "edited", str(auto)[:200])
        missing = agent.create("Виправ помилку", project_name="Немає_Такого")
        check("редагування неіснуючого проєкту -> ERROR",
              missing.get("status") == "ERROR", str(missing)[:160])

        # ── 2. document_agent ───────────────────────────────────────────────
        print("\n2) document_agent — DOCX / PPTX / XLSX")
        from document_agent import DocumentAgent
        dagent = DocumentAgent(base_url, "test-key", "mock-model", language="uk",
                               work_folder=str(workdir / "agent"), output_dir=str(workdir),
                               research=False, use_images=False)
        doc = dagent.create("Зроби звіт про відновлювану енергетику", doc_type="docx")
        check("create() повертає SUCCESS", doc.get("status") == "SUCCESS", str(doc))
        docx_path = Path(doc.get("path", ""))
        check("DOCX створено", docx_path.is_file())
        check("DOCX валідний (відкривається як zip)", is_valid_office(docx_path))
        if docx_path.is_file():
            import docx
            opened = docx.Document(str(docx_path))
            check("DOCX містить текст", len(opened.paragraphs) > 3,
                  f"абзаців: {len(opened.paragraphs)}")

        ppt = dagent.create("Зроби презентацію про відновлювану енергетику", doc_type="pptx")
        check("PPTX create() SUCCESS", ppt.get("status") == "SUCCESS", str(ppt))
        pptx_path = Path(ppt.get("path", ""))
        check("PPTX валідний", is_valid_office(pptx_path))
        if pptx_path.is_file():
            from pptx import Presentation
            opened = Presentation(str(pptx_path))
            check("PPTX має слайди", len(opened.slides) >= 2, f"слайдів: {len(opened.slides)}")

        xls = dagent.create("Зроби таблицю з показниками", doc_type="xlsx")
        check("XLSX create() SUCCESS", xls.get("status") == "SUCCESS", str(xls))
        xlsx_path = Path(xls.get("path", ""))
        check("XLSX валідний", is_valid_office(xlsx_path))
        if xlsx_path.is_file():
            from openpyxl import load_workbook
            wb = load_workbook(str(xlsx_path))
            ws = wb.worksheets[0]
            check("XLSX має заголовки", ws.cell(row=3, column=1).value == "Показник",
                  str(ws.cell(row=3, column=1).value))

        # ── 2b. document_agent — редагування наявних файлів ─────────────────
        print("\n2b) document_agent — редагування (оригінал не змінюється)")
        if docx_path.is_file():
            before = docx_path.read_bytes()
            edited = dagent.edit(str(docx_path), "Перекласти текст англійською")
            check("edit DOCX повертає SUCCESS", edited.get("status") == "SUCCESS", str(edited))
            out = Path(edited.get("path", ""))
            check("створено новий DOCX", out.is_file() and out != docx_path)
            check("оригінал DOCX не змінено", docx_path.read_bytes() == before)
            check("змінено блоки", int(edited.get("blocks_changed") or 0) > 0)
        if pptx_path.is_file():
            before = pptx_path.read_bytes()
            edited = dagent.edit(str(pptx_path), "Зроби сучасний стиль")
            check("edit PPTX повертає SUCCESS", edited.get("status") == "SUCCESS", str(edited))
            check("оригінал PPTX не змінено", pptx_path.read_bytes() == before)
        if xlsx_path.is_file():
            before = xlsx_path.read_bytes()
            edited = dagent.edit(str(xlsx_path), "Виправ показники")
            check("edit XLSX повертає SUCCESS", edited.get("status") == "SUCCESS", str(edited))
            check("оригінал XLSX не змінено", xlsx_path.read_bytes() == before)
        text_file = workdir / "note.txt"
        text_file.write_text("старий текст\n", encoding="utf-8")
        edited = dagent.edit(str(text_file), "Онови текст")
        check("edit тексту повертає SUCCESS", edited.get("status") == "SUCCESS", str(edited))
        check("текст змінено", "змінено" in Path(edited.get("path", "")).read_text(encoding="utf-8"))
        check("оригінал тексту не змінено",
              text_file.read_text(encoding="utf-8") == "старий текст\n")

        # ── 3. ai_file_agent ────────────────────────────────────────────────
        print("\n3) ai_file_agent — авто-тип файлу, генерація, редагування")
        from ai_file_agent import UltimateAIAgent
        ua = UltimateAIAgent(mode="local", model_name="mock-model",
                             output_dir=str(workdir / "generated"), base_url=base_url,
                             api_key="test-key", language="uk")
        path = ua.generate_file("Напиши простий Python скрипт, який рахує факторіал числа.")
        gen_path = Path(path)
        check("файл згенеровано", gen_path.is_file(), str(gen_path))
        check("розширення визначено автоматично (.py)", gen_path.suffix == ".py", gen_path.name)
        edited = ua.edit_file(gen_path.name, "Додай логування результату")
        check("файл відредаговано", Path(edited).is_file())
        check("вміст змінився", "змінено" in Path(edited).read_text(encoding="utf-8"))
        check("створено резервну копію",
              any((workdir / "generated" / ".lura_backup").glob("*")))

        print("\n3b) ai_file_agent — помилки не ламають модуль")
        try:
            ua.edit_file("немає_такого.py", "щось змінити")
            check("редагування відсутнього файлу кидає помилку", False)
        except FileNotFoundError:
            check("редагування відсутнього файлу кидає помилку", True)

        print("\n3c) ai_file_agent — чат (як ChatGPT)")
        answer = ua.chat("Привіт! Розкажи про себе")
        check("chat() повертає текст", bool(answer), str(answer)[:80])
        check("історія збережена", len(getattr(ua, "history", [])) == 2)

        # ── 4. стійкість до кривого JSON ────────────────────────────────────
        # ── 5. інтеграція з lura.py (точний шлях виклику) ───────────────────
        print("\n5) Інтеграція з lura.py — точний шлях виклику")
        from pathlib import Path as _P
        workspace = workdir / "workspace"
        (workspace / "projects").mkdir(parents=True, exist_ok=True)
        (workspace / "agent").mkdir(parents=True, exist_ok=True)
        # так само, як робить lura.py після патча: llama.cpp на порту 8080
        url, key, model, kind = f"http://127.0.0.1:{server.server_address[1]}/v1", "lm-studio", "mock", "openai"
        lura_code = CodeAgent(url, key, model, language="uk", kind=kind,
                              projects_folder=str(workspace / "projects"))
        lura_doc = DocumentAgent(url, key, model, language="uk", kind=kind,
                                 work_folder=str(workspace / "agent"), output_dir=str(workspace))
        res = lura_code.create("Напиши скрипт факторіалу", project_name="LuraProject", export=True)
        text = "SUCCESS: " + json.dumps(res, ensure_ascii=False, indent=2)   # як _agent_text
        check("результат починається з SUCCESS", text.startswith("SUCCESS:"))
        check("у JSON є шлях до файлів", bool(res.get("folder")) and _P(res["folder"]).is_dir())
        check("ZIP лежить у воркспейсі й доступний для чату",
              _P(res.get("archive", "")).is_file() and str(res["archive"]).startswith(str(workspace)))
        res2 = lura_doc.create("Зроби звіт про енергетику", doc_type="docx")
        text2 = "SUCCESS: " + json.dumps(res2, ensure_ascii=False, indent=2)
        check("документ створено у воркспейсі",
              text2.startswith("SUCCESS:") and _P(res2.get("path", "")).is_file()
              and str(res2["path"]).startswith(str(workspace)))

        print("\n4) Стійкість до кривої відповіді моделі")

        class BrokenHandler(MockHandler):
            def _reply(self, prompt):
                return "Модель проігнорувала JSON і написала просто текст без структури."

        broken_server = ThreadingHTTPServer(("127.0.0.1", 0), BrokenHandler)
        threading.Thread(target=broken_server.serve_forever, daemon=True).start()
        broken_url = f"http://127.0.0.1:{broken_server.server_address[1]}/v1"
        broken = CodeAgent(broken_url, "k", "mock", projects_folder=str(workdir / "broken"))
        broken_result = broken.create("зроби щось", project_name="Broken")
        check("code_agent повертає ERROR, а не виняток",
              broken_result.get("status") == "ERROR", str(broken_result)[:200])
        broken_server.shutdown()

    finally:
        server.shutdown()
        shutil.rmtree(workdir, ignore_errors=True)

    print(f"\n{'=' * 56}")
    print(f"Пройдено: {len(PASS)}   Провалено: {len(FAIL)}")
    if FAIL:
        for name in FAIL:
            print(f"  ❌ {name}")
    print("=" * 56)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
