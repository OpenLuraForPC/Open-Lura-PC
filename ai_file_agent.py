#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ai_file_agent.py — універсальний фасад для генерації та редагування файлів.

Це «мозок» модуля, який спочатку був у Лурі: клас `UltimateAIAgent`.
Він збережено в тому самому вигляді, але переписано так, щоб:

  • генерував БУДЬ-ЯКИЙ файл — як ChatGPT: формат визначає сам ШІ
    (`file_type="auto"`), а не тільки чотири зашиті типи;
  • працював без пакета `openai` (тільки стандартна бібліотека) і без `pydantic`;
  • не ламав бинарні файли під час редагування;
  • перевіряв згенерований код і сам просив модель виправити помилки;
  • не перезаписував файли без резервної копії;
  • вміст працював однаково з Ollama, llama.cpp, LM Studio, OpenRouter, OpenAI тощо.

Використання:

    from ai_file_agent import UltimateAIAgent

    agent = UltimateAIAgent(mode="local", model_name="llama3")       # Ollama
    agent = UltimateAIAgent(mode="api", api_key="sk-…")              # OpenRouter/OpenAI
    agent = UltimateAIAgent(base_url="http://127.0.0.1:8080/v1",    # llama.cpp
                            api_key="lm-studio", model_name="local-model")

    path = agent.generate_file("Напиши Python-скрипт, що рахує факторіал")
    path = agent.generate_file("Зроби презентацію про відновлювану енергетику")
    path = agent.edit_file("script.py", "Додай перевірку вводу та логування")
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from lura_ai import (
    LLMClient, LLMError, backup_file, extract_json, read_text_file, safe_filename,
    truncate, unique_path, validate_content, write_text_file,
)

# Імпортуємо рендерери з document_agent, щоб не дублювати логіку Office-файлів.
try:
    from document_agent import render_docx, render_pptx, render_xlsx, render_pdf, render_markdown, render_html
except Exception:  # pragma: no cover — document_agent не обов'язковий для коду
    render_docx = render_pptx = render_xlsx = render_pdf = render_markdown = render_html = None  # type: ignore

TEXT_KINDS = {"txt", "md", "code", "csv", "json", "html", "yaml", "yml", "xml", "sql", "sh",
              "py", "js", "ts", "css", "toml", "ini", "conf", "log", "env", "gitignore"}

DOC_KINDS = {"docx", "pptx", "xlsx", "pdf", "md", "html"}


# ══════════════════════════════════════════════════════════════════════════════
#  Файловий рушій (запис)
# ══════════════════════════════════════════════════════════════════════════════
class AIFileEngine:
    """Пише файли на диск. Безпечний: нічого не перезаписує мовчки."""

    def __init__(self, output_dir: str = "./generated_files"):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def _get_path(self, filename: str) -> str:
        return os.path.join(self.output_dir, filename)

    # ── базове ──────────────────────────────────────────────────────────────
    def save_generic_file(self, filename: str, content: str) -> str:
        """Текстовий файл. Якщо файл існує — створюється копія з міткою часу."""
        clean = safe_filename(filename, default="file.txt")
        path = Path(self._get_path(clean))
        if path.exists():
            path = unique_path(Path(self.output_dir), clean)
        write_text_file(path, content)
        return str(path)

    def overwrite_file(self, filename: str, content: str, backup: bool = True) -> str:
        """Перезапис із резервною копією (використовується під час редагування)."""
        path = Path(self._get_path(safe_filename(filename, default="file.txt")))
        if backup and path.is_file():
            backup_file(path, Path(self.output_dir) / ".lura_backup")
        write_text_file(path, content)
        return str(path)

    # ── Excel ───────────────────────────────────────────────────────────────
    def save_excel(self, data: Any, filename: str = "report.xlsx") -> str:
        """
        data: об'єкт з полями sheet_name/columns/rows (як раніше) або словник
              {"sheet_name":…, "columns":[…], "rows":[[…]]}.
        """
        sheet_name = _get(data, "sheet_name", "Sheet1") or "Sheet1"
        columns = _get(data, "columns", []) or []
        rows = _get(data, "rows", []) or []
        rows = [list(r) if isinstance(r, (list, tuple)) else [r] for r in rows]
        path = Path(self._get_path(safe_filename(filename, default="report.xlsx")))
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            wb = Workbook()
            ws = wb.active
            ws.title = str(sheet_name)[:31]
            if columns:
                ws.append(list(columns))
                for cell in ws[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="1F3A5F")
            for row in rows:
                ws.append(list(row))
            for index in range(1, (len(columns) or max((len(r) for r in rows), default=0)) + 1):
                letter = get_column_letter(index)
                longest = len(str(columns[index - 1])) if columns and index <= len(columns) else 10
                for row in rows:
                    if index - 1 < len(row) and row[index - 1] is not None:
                        longest = max(longest, len(str(row[index - 1])))
                ws.column_dimensions[letter].width = min(max(longest + 3, 12), 60)
            ws.freeze_panes = "A2" if columns else None
            wb.save(str(path))
        except Exception:
            # запасний шлях — CSV-сумісний дамп
            path = path.with_suffix(".csv")
            lines = [",".join(str(c) for c in columns)] if columns else []
            lines += [",".join(str(c) for c in row) for row in rows]
            write_text_file(path, "\n".join(lines))
        return str(path)

    # ── Word ────────────────────────────────────────────────────────────────
    def save_docx(self, data: Any, filename: str = "document.docx") -> str:
        """data: об'єкт із title/blocks або словник {"title":…, "blocks":[{"type","text"}]}."""
        title = str(_get(data, "title", "Документ") or "Документ")
        blocks = _get(data, "blocks", []) or []
        path = Path(self._get_path(safe_filename(filename, default="document.docx")))
        norm = []
        for block in blocks:
            if not isinstance(block, dict):
                norm.append({"type": "p", "text": str(block)})
                continue
            kind = str(block.get("type") or "paragraph").lower()
            text = str(block.get("text") or "")
            if kind in ("heading", "h1"):
                norm.append({"type": "h1", "text": text})
            elif kind in ("h2", "heading2"):
                norm.append({"type": "h2", "text": text})
            elif kind in ("h3", "heading3"):
                norm.append({"type": "h3", "text": text})
            elif kind in ("bullet", "list"):
                norm.append({"type": "bullet", "items": text.splitlines() or [text]})
            else:
                norm.append({"type": "p", "text": text})
        if render_docx is not None:
            render_docx(path, title, norm)
        else:
            from docx import Document
            from docx.shared import Pt, RGBColor
            doc = Document()
            run = doc.add_paragraph().add_run(title)
            run.font.size = Pt(24)
            run.font.bold = True
            run.font.color.rgb = RGBColor(0, 51, 102)
            for block in norm:
                if block["type"] == "h1":
                    doc.add_heading(block["text"], level=1)
                elif block["type"] in ("h2", "h3"):
                    doc.add_heading(block["text"], level=2)
                elif block["type"] == "bullet":
                    for item in block["items"]:
                        doc.add_paragraph(item, style="List Bullet")
                else:
                    doc.add_paragraph(block["text"])
            doc.save(str(path))
        return str(path)

    # ── PowerPoint ──────────────────────────────────────────────────────────
    def save_pptx(self, data: Any, filename: str = "presentation.pptx") -> str:
        """data: об'єкт із title/slides або словник {"title":…, "slides":[{"title","content"}]}."""
        title = str(_get(data, "title", "Презентація") or "Презентація")
        slides = _get(data, "slides", []) or []
        norm = []
        for item in slides:
            if not isinstance(item, dict):
                norm.append({"title": "", "points": [str(item)]})
                continue
            content = item.get("content")
            points = item.get("points")
            if points is None:
                points = [line.strip("-* ").strip() for line in str(content or "").splitlines() if line.strip()]
            norm.append({"title": str(item.get("title") or ""),
                         "points": [str(p) for p in points],
                         "notes": str(item.get("notes") or "")})
        path = Path(self._get_path(safe_filename(filename, default="presentation.pptx")))
        if render_pptx is not None:
            render_pptx(path, title, norm)
        else:
            from pptx import Presentation
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[0])
            slide.shapes.title.text = title
            slide.placeholders[1].text = "Згенеровано AI-агентом"
            for item in norm:
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                slide.shapes.title.text = item["title"]
                slide.placeholders[1].text = "\n".join(item["points"])
            prs.save(str(path))
        return str(path)

    # ── читання ────────────────────────────────────────────────────────────
    def read_file(self, filename: str) -> str:
        path = Path(self._get_path(safe_filename(filename, default="file.txt")))
        if not path.exists():
            raise FileNotFoundError(f"Файл {filename} не знайдено у директорії {self.output_dir}")
        if path.suffix.lower() in (".docx", ".pptx", ".xlsx", ".pdf", ".zip"):
            raise IsADirectoryError(
                f"{path.name} — бінарний формат. Для редагування використай DocumentAgent.edit()")
        return read_text_file(path)

    def list_files(self) -> List[Dict[str, Any]]:
        folder = Path(self.output_dir)
        out = []
        for path in sorted(folder.glob("*")):
            if path.is_file():
                out.append({"name": path.name, "bytes": path.stat().st_size})
        return out


def _get(obj: Any, key: str, default: Any = None) -> Any:
    """Читає поле з об'єкта або словника."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ══════════════════════════════════════════════════════════════════════════════
#  Агент
# ══════════════════════════════════════════════════════════════════════════════
class UltimateAIAgent:
    """
    Генерація та редагування файлів через ШІ.

    mode:
        "local" — локальний OpenAI-сумісний сервер (Ollama за замовчуванням)
        "api"   — хмарний OpenAI-сумісний API (OpenAI / OpenRouter / тощо)
    base_url — перекриває адресу сервера (llama.cpp, LM Studio, vLLM, OpenRouter…).
    """

    def __init__(self, mode: str = "local", api_key: Optional[str] = None,
                 model_name: str = "llama3", output_dir: str = "./generated_files",
                 base_url: Optional[str] = None, language: str = "uk",
                 temperature: float = 0.3, timeout: int = 240, kind: str = "openai",
                 client: Optional[LLMClient] = None):
        self.mode = (mode or "local").lower()
        self.model_name = model_name
        self.language = language
        self.engine = AIFileEngine(output_dir)
        self.output_dir = Path(output_dir)

        if client is not None:
            self.client = client
        else:
            if base_url:
                url = base_url
                key = api_key or "lm-studio"
            elif self.mode == "api":
                url = os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
                key = api_key or os.getenv("OPENAI_API_KEY") or ""
                if not key:
                    raise ValueError("Для режиму 'api' потрібен api_key (або змінна OPENAI_API_KEY)")
            else:
                url = os.getenv("OLLAMA_HOST", "http://localhost:11434/v1")
                key = api_key or "ollama"
            self.client = LLMClient(url=url, key=key, model=model_name, kind=kind,
                                    language=language, timeout=timeout, temperature=temperature)

    # ── внутрішнє ───────────────────────────────────────────────────────────
    def _lang(self) -> str:
        return {"uk": "українською", "ru": "російською", "en": "англійською"}.get(
            str(self.language).lower(), "українською")

    def _system(self, extra: str = "") -> str:
        return ("Ти — професійний софт-інженер, програміст та бізнес-аналітик. "
                "Пиши чистий, якісний, робочий код та змістовий текст без зайвих розмов. "
                f"Мова текстів — {self._lang()}. " + extra)

    # ── генерація ──────────────────────────────────────────────────────────
    def generate_file(self, user_request: str,
                      file_type: str = "auto") -> str:
        """
        Створює новий файл за текстовим запитом.

        file_type="auto" — формат і назву визначає сам ШІ (як у ChatGPT:
        «зроби презентацію» → .pptx, «порахуй у таблиці» → .xlsx, «напиши скрипт» → .py).
        Також приймаються: code, excel/xlsx, docx, pptx, pdf, md, html, csv, json, txt.
        """
        request = str(user_request or "").strip()
        if not request:
            raise ValueError("Порожній запит")
        kind = str(file_type or "auto").lower().strip()
        if kind in ("auto", "", "any", "*"):
            kind = self._detect_kind(request)
        if kind in ("code", "excel", "word", "powerpoint", "presentation", "document", "spreadsheet"):
            kind = {"code": "code", "excel": "xlsx", "word": "docx", "document": "docx",
                    "powerpoint": "pptx", "presentation": "pptx", "spreadsheet": "xlsx"}[kind]
        if kind == "code":
            return self._generate_code(request)
        if kind == "xlsx":
            return self._generate_xlsx(request)
        if kind == "pptx":
            return self._generate_pptx(request)
        if kind == "docx":
            return self._generate_docx(request)
        if kind == "pdf":
            return self._generate_pdf(request)
        return self._generate_text(request, kind)

    def _detect_kind(self, request: str) -> str:
        """Питає у моделі, який файл створити (як ChatGPT: формат ← з запиту)."""
        system = self._system("Ти визначаєш тип файлу, який потрібно створити.")
        user = ("Запит користувача:\n" + request + "\n\n"
                "Визнач тип файлу та бажану назву.\n"
                'Формат JSON: {"kind": "code|xlsx|pptx|docx|pdf|md|html|txt|csv|json",'
                ' "filename": "назва_файлу з розширенням", "title": "заголовок документа",'
                ' "summary": "що буде всередині"}\n'
                "Правила: програма/скрипт/код → code; таблиця/рахунок/статистика → xlsx; "
                "презентація/слайди → pptx; звіт/документ/лист → docx; PDF — лише якщо "
                "пользователь явно просить pdf; решта — txt/md/html/csv/json за змістом.")
        try:
            data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                         hint='{"kind": str, "filename": str, "title": str, "summary": str}',
                                         retries=1)
        except LLMError:
            data = {}
        kind = str(data.get("kind") or "").lower().strip()
        if kind not in DOC_KINDS and kind not in TEXT_KINDS:
            kind = "code" if _looks_like_code(request) else "txt"
        self._pending = data if isinstance(data, dict) else {}
        return kind

    def _filename_for(self, request: str, kind: str, default: str) -> str:
        pending = getattr(self, "_pending", {}) or {}
        name = str(pending.get("filename") or "").strip()
        if not name:
            title = str(pending.get("title") or "").strip()
            name = _slug(title) if title else ""
        if not name:
            name = _slug(request[:60]) or default
        if not Path(name).suffix:
            ext = {"code": ".py", "xlsx": ".xlsx", "pptx": ".pptx", "docx": ".docx",
                   "pdf": ".pdf", "md": ".md", "html": ".html"}.get(kind, ".txt")
            name += ext
        return safe_filename(name, default=default)

    # — код —
    def _generate_code(self, request: str) -> str:
        filename = self._filename_for(request, "code", "script.py")
        language = Path(filename).suffix.lstrip(".") or "python"
        system = self._system(
            "Ти пишеш ПОВНИЙ робочий файл: без скорочень, без псевдокоду, без коментарів "
            "«...тут реалізація...». Код має запускатися одразу. "
            "Повертай ТІЛЬКО код, без markdown-обгорток і без пояснень.")
        user = (f"Напиши файл {filename}.\n\nЗавдання:\n{request}\n\n"
                f"Мова програмування: {language}. Поверни тільки код файлу.")
        content = self.client.chat_code([{"role": "user", "content": user}], system=system,
                                        language=language)
        content, ok, message = self._repair_code(filename, content, language, request)
        path = self.engine.save_generic_file(filename, content)
        if not ok:
            print(f"[AI] ⚠️ Файл {path} створено, але перевірка не пройдена: {message}")
        else:
            print(f"[AI] ✅ {path} — {message}")
        return path

    def _repair_code(self, filename: str, content: str, language: str, request: str) -> tuple:
        ok, message = validate_content(Path(filename).suffix, content)
        attempts = 0
        while not ok and attempts < 2:
            attempts += 1
            system = self._system("Поверни ТІЛЬНО виправлений повний файл без пояснень.")
            user = (f"Файл {filename} не проходить перевірку: {message}\n\n"
                    f"Завдання:\n{request}\n\nПоточний вміст:\n{truncate(content, 20000)}\n\n"
                    "Виправ код. Поверни повний файл.")
            try:
                fixed = self.client.chat_code([{"role": "user", "content": user}], system=system,
                                              language=language)
            except LLMError:
                break
            if not fixed.strip():
                break
            content = fixed
            ok, message = validate_content(Path(filename).suffix, content)
        return content, ok, message

    # — текст/код довільного типу —
    def _generate_text(self, request: str, kind: str) -> str:
        filename = self._filename_for(request, kind, "notes.txt")
        ext = Path(filename).suffix.lower().lstrip(".")
        system = self._system("Поверни ТІЛЬКО вміст файлу без пояснень і без markdown-обгорток.")
        if ext == "json":
            system = self._system("Поверни ТІЛЬКО валідний JSON без пояснень і без обгорток ```.")
            user = f"Створи JSON-файл за завданням:\n{request}"
            raw = self.client.chat([{"role": "user", "content": user}], system=system, json_mode=True)
            content = raw.strip()
            try:
                json.loads(content)
            except Exception:
                try:
                    content = json.dumps(extract_json(content), ensure_ascii=False, indent=2)
                except Exception:
                    content = raw.strip()   # збережемо як є — краще текст, ніж порожній файл
        elif ext in ("csv",):
            system = self._system("Поверни ТІЛЬКО CSV-текст: перший рядок — заголовки.")
            content = self.client.chat([{"role": "user", "content": f"Створи CSV за завданням:\n{request}"}],
                                       system=system).strip()
        elif ext == "md":
            content = self.client.chat([{"role": "user", "content": f"Напиши Markdown-документ:\n{request}"}],
                                       system=system).strip()
        else:
            content = self.client.chat([{"role": "user", "content": f"Створи файл {filename}:\n{request}"}],
                                       system=system).strip()
        path = self.engine.save_generic_file(filename, content)
        print(f"[AI] ✅ {path}")
        return path

    # — DOCX —
    def _generate_docx(self, request: str) -> str:
        filename = self._filename_for(request, "docx", "document.docx")
        system = self._system("Поверни ТІЛЬКИ JSON.")
        user = ("Створи документ Word за завданням:\n" + request + "\n\n"
                'Формат JSON: {"title": "...", "subtitle": "...", '
                '"blocks": [{"type": "h1|h2|h3|p|bullet|number|table", "text": "...", '
                '"items": ["..."], "rows": [["..."]]}]}')
        data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                     hint='{"title": str, "subtitle": str, "blocks": [{"type": str, "text": str}]}',
                                     retries=2)
        blocks = data.get("blocks") or []
        title = str(data.get("title") or Path(filename).stem)
        path = self.engine.save_docx({"title": title, "blocks": blocks}, filename)
        print(f"[AI] ✅ {path}")
        return path

    # — PPTX —
    def _generate_pptx(self, request: str) -> str:
        filename = self._filename_for(request, "pptx", "presentation.pptx")
        system = self._system("Поверни ТІЛЬКИ JSON.")
        user = ("Створи презентацію за завданням:\n" + request + "\n\n"
                'Формат JSON: {"title": "...", "subtitle": "...", '
                '"slides": [{"title": "...", "points": ["..."], "notes": "..."}]}')
        data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                     hint='{"title": str, "slides": [{"title": str, "points": [str]}]}',
                                     retries=2)
        slides = []
        for item in (data.get("slides") or []):
            if not isinstance(item, dict):
                continue
            points = item.get("points") or []
            if isinstance(points, str):
                points = [p.strip() for p in points.splitlines() if p.strip()]
            slides.append({"title": str(item.get("title") or ""),
                           "points": [str(p) for p in points],
                           "notes": str(item.get("notes") or "")})
        path = self.engine.save_pptx({"title": str(data.get("title") or Path(filename).stem),
                                      "slides": slides}, filename)
        print(f"[AI] ✅ {path} — {len(slides)} слайдів")
        return path

    # — XLSX —
    def _generate_xlsx(self, request: str) -> str:
        filename = self._filename_for(request, "xlsx", "report.xlsx")
        system = self._system("Поверни ТІЛЬКИ JSON.")
        user = ("Створи таблицю Excel за завданням:\n" + request + "\n\n"
                'Формат JSON: {"sheet_name": "...", "columns": ["..."], '
                '"rows": [["значення", "..."]]}')
        data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                     hint='{"sheet_name": str, "columns": [str], "rows": [[str]]}',
                                     retries=2)
        path = self.engine.save_excel(data, filename)
        print(f"[AI] ✅ {path}")
        return path

    # — PDF —
    def _generate_pdf(self, request: str) -> str:
        filename = self._filename_for(request, "pdf", "document.pdf")
        if render_pdf is None:
            return self._generate_docx(request)
        system = self._system("Поверни ТІЛЬКО JSON.")
        user = ("Створи PDF-документ за завданням:\n" + request + "\n\n"
                'Формат JSON: {"title": "...", "subtitle": "...", '
                '"blocks": [{"type": "h1|h2|p|bullet|number|table", "text": "...", "items": [...], "rows": [[...]]}]}')
        data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                     hint='{"title": str, "blocks": [{"type": str, "text": str}]}',
                                     retries=2)
        blocks = data.get("blocks") or []
        path = Path(self.engine._get_path(safe_filename(filename, default="document.pdf")))
        render_pdf(path, str(data.get("title") or path.stem), blocks, str(data.get("subtitle") or ""))
        print(f"[AI] ✅ {path}")
        return str(path)

    # ── редагування ────────────────────────────────────────────────────────
    def edit_file(self, filename: str, modification_request: str) -> str:
        """
        Редагує наявний текстовий/кодовий файл за інструкцією.

        Правила:
          • бінарні формати (.docx/.pptx/.xlsx/.pdf) — НЕ читаються як текст,
            щоб не псувати файл (для них є DocumentAgent.edit());
          • перед перезаписом створюється резервна копія;
          • якщо модель не внесла змін — файл не перезаписується.
        """
        path = Path(self.engine._get_path(safe_filename(filename, default="file.txt")))
        if not path.exists():
            raise FileNotFoundError(f"Файл {filename} не знайдено у директорії {self.output_dir}")
        if path.suffix.lower() in (".docx", ".pptx", ".xlsx", ".pdf", ".zip", ".png", ".jpg"):
            raise ValueError(
                f"{path.name} — бінарний формат, його не можна редагувати як текст. "
                "Скористайся DocumentAgent.edit(source, instruction).")
        current = read_text_file(path)
        if len(current) > 40000:
            # раніше вміст мовчки обрізався до 40000 символів і результатом перезаписувався ВЕСЬ файл — втрата даних
            raise ValueError(f"{path.name} завеликий ({len(current)} символів) для повного переписування. "
                             "Використай DocumentAgent.edit(): він правками по частинах не губить решту файлу.")
        language = path.suffix.lstrip(".") or "text"
        system = self._system(
            "Ти експерт з редагування коду та документів. Користувач просить змінити файл. "
            "Поверни ВИКЛЮЧНО оновлений повний вміст файлу (код або текст) без пояснень "
            "і без markdown-обгорток.")
        user = (f"Ось поточний вміст файлу '{path.name}':\n\n"
                f"```\n{truncate(current, 40000)}\n```\n\n"
                f"Завдання щодо редагування: {modification_request}\n\n"
                "Поверни повністю оновлений код/текст цього файлу з урахуванням правок.")
        new_content = self.client.chat_code([{"role": "user", "content": user}], system=system,
                                            language=language)
        new_content = (new_content or "").strip()
        if not new_content:
            raise RuntimeError("Модель повернула порожній файл — зміни не внесено")
        if new_content.strip() == current.strip():
            raise RuntimeError("Модель не внесла жодних змін — файл не змінено")
        if len(current) > 1500 and len(new_content) < len(current) * 0.4:
            raise RuntimeError("Модель повернула лише уривок файлу — зміни не застосовано, оригінал цілий")
        result = self.engine.overwrite_file(path.name, new_content)
        print(f"[AI] ✏️ {result}")
        return result

    # ── чат (як ChatGPT) ───────────────────────────────────────────────────
    def chat(self, message: str, history: Optional[List[dict]] = None,
             system: str = "") -> str:
        """
        Звичайний діалог із моделлю (як ChatGPT), зі збереженням історії у змінній.

        history: список {"role": "user"/"assistant", "content": "..."}.
        """
        messages = list(history or [])
        messages.append({"role": "user", "content": str(message)})
        answer = self.client.chat(messages, system=system or self._system(), temperature=0.7)
        messages.append({"role": "assistant", "content": answer})
        self.history = messages
        return answer


def _looks_like_code(request: str) -> bool:
    text = str(request or "").lower()
    markers = ("скрипт", "програм", "код", "python", "javascript", "функц", " алгоритм",
               "напиши код", "реалізуй", "class ", "def ", "скрипт на")
    return any(marker in text for marker in markers)


def _slug(text: str) -> str:
    import re
    value = re.sub(r"[^\w\s-]", "", str(text or ""), flags=re.U).strip()
    value = re.sub(r"[\s_-]+", "_", value)
    return value[:60]


# ══════════════════════════════════════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════════════════════════════════════
def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Генерація та редагування файлів через ШІ (Lura)")
    parser.add_argument("request", nargs="*", help="запит (без лапок — всі слова зберуться)")
    parser.add_argument("--mode", default="local", choices=["local", "api"])
    parser.add_argument("--base-url", default="", help="адреса OpenAI-сумісного сервера")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--model", default="llama3")
    parser.add_argument("--type", default="auto", help="auto | code | xlsx | pptx | docx | pdf | md | txt")
    parser.add_argument("--out", default="./generated_files")
    parser.add_argument("--lang", default="uk")
    parser.add_argument("--edit", default="", help="файл для редагування")
    args = parser.parse_args(list(argv) if argv is not None else None)

    request = " ".join(args.request).strip()
    if not request:
        parser.error("Вкажи запит текстом")
    try:
        agent = UltimateAIAgent(mode=args.mode, api_key=args.api_key or None,
                                model_name=args.model, output_dir=args.out,
                                base_url=args.base_url or None, language=args.lang)
    except Exception as ex:
        print(f"Помилка ініціалізації: {ex}")
        return 1
    try:
        if args.edit:
            print(agent.edit_file(args.edit, request))
        else:
            print(agent.generate_file(request, args.type))
        return 0
    except Exception as ex:
        print(f"Помилка: {type(ex).__name__}: {ex}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
