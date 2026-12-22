#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
code_agent.py — кодовий агент Лури.

Відповідає за інструмент `code_project` у lura.py:

    CodeAgent(url, key, model, language=..., projects_folder=...)
      .create(prompt, project_name="AI_Project", export=True) -> dict

Як це працює (стійко до маленьких локальних моделей):

    1. ПЛАН      — модель віддає JSON-манифест: які файли створити і навіщо.
    2. ВМІСТ    — кожен файл генерується окремим запитом (чистий код, без JSON),
                   тож лапки/переноси рядків не псують відповідь.
    3. ПЕРЕВІРКА — кожен файл перевіряється (AST для Python, JSON.parse,
                   node --check для JS тощо).
    4. ПОЛЯГНЯ  — якщо є помилка, модель отримує текст помилки й пише
                   виправлену версію. До 2 спроб.
    5. ЕКСПОРТ  — проєкт складається у ZIP (експорт = готовий архів для користувача).

Редагування (`edit`): якщо проєкт уже існує — агент читає його файли,
просить модель визначити, які файли треба змінити, і перезаписує їх
**повним** новим вмістом (не патчем), зберігаючи резервну копію.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lura_ai import (
    LLMClient, LLMError, backup_file, now_stamp, read_text_file, safe_filename,
    slugify, syntax_check, truncate, unique_path, validate_content, write_text_file,
)

MAX_FILES = 12
MAX_FILE_CHARS = 120_000          # межа на один згенерований файл
MAX_CONTEXT_CHARS = 24_000        # скільки вмісту проєкту показуємо моделі


class CodeAgent:
    """
    Створює та редагує кодові проєкти.

    Сумісність із lura.py:
        CodeAgent(url, key, model, language="uk", projects_folder="...")
    """

    def __init__(self, url: str = "", key: str = "", model: str = "",
                 language: str = "uk", projects_folder: Optional[str] = None,
                 work_folder: Optional[str] = None, kind: str = "openai",
                 timeout: int = 240, client: Optional[LLMClient] = None,
                 logger=None):
        self.language = language or "uk"
        self.projects_folder = Path(projects_folder or (Path.home() / ".lura" / "workspace" / "projects"))
        self.work_folder = Path(work_folder or (self.projects_folder.parent / "agent"))
        self.projects_folder.mkdir(parents=True, exist_ok=True)
        self.work_folder.mkdir(parents=True, exist_ok=True)
        self.client = client or LLMClient(url=url, key=key, model=model, kind=kind,
                                          language=self.language, timeout=timeout, logger=logger)

    # ── службове ────────────────────────────────────────────────────────────
    def _log(self, message: str) -> None:
        if self.client.logger:
            try:
                self.client.logger(message)
            except Exception:
                pass

    def _lang(self) -> str:
        return {"uk": "українською", "ru": "російською", "en": "англійською"}.get(
            str(self.language).lower(), "українською")

    def project_path(self, project_name: str) -> Path:
        return self.projects_folder / slugify(project_name or "AI_Project", "AI_Project")

    # ── головний вхід ───────────────────────────────────────────────────────
    def create(self, prompt: str, project_name: str = "AI_Project", export: bool = True,
               task: str = "", files: Optional[Sequence[str]] = None,
               action: str = "") -> Dict[str, Any]:
        """
        Створює новий проєкт або редагує наявний.

        action: "" (авто) | "create" | "edit"
        """
        prompt = str(prompt or "").strip()
        if not prompt:
            return {"status": "ERROR", "error": "Порожній запит"}
        name = slugify(project_name or "AI_Project", "AI_Project")
        target = self.project_path(name)
        exists = target.is_dir() and any(target.iterdir())

        if not action:
            looks_edit = self._looks_like_edit(prompt)
            if looks_edit and not exists:
                return {"status": "ERROR",
                        "error": f"Проєкт «{name}» не знайдено у {self.projects_folder}. "
                                 "Створи його або вкажи правильну назву проєкту."}
            action = "edit" if (exists and looks_edit) else "create"
        if action == "edit" and not exists:
            return {"status": "ERROR",
                    "error": f"Проєкт «{name}» не знайдено у {self.projects_folder} — редагувати немає чого."}

        try:
            if action == "edit":
                return self.edit(name, prompt)
            return self._create_project(prompt, name, target, export=bool(export),
                                        required_files=list(files or []))
        except LLMError as ex:
            return {"status": "ERROR", "error": str(ex)}
        except Exception as ex:  # noqa: BLE001 — агент має повертати помилку, а не падати
            return {"status": "ERROR", "error": f"{type(ex).__name__}: {ex}"}

    @staticmethod
    def _looks_like_edit(prompt: str) -> bool:
        """
        Чи просить користувач виправити/доповнити наявний код, а не створити новий.

        Маркери навмисно конкретні: «обробник помилок» — це створення,
        а «виправ помилку в main.py» — це редагування.
        """
        text = str(prompt or "").lower()
        markers = ("виправ", "виправте", "виправити", "не працює", "не робот", "не запускається",
                   "злама", "працює не так", "додай", "додати до", "перепиши", "онови",
                   "покращ", "видали", "помилка в", "помилку в", "помилка у",
                   " bug", "fix the", "fix ", "doesn't work", "does not work", "error in",
                   "refactor", "add to ", "update the", "rewrite")
        return any(marker in text for marker in markers)

    # ── створення ───────────────────────────────────────────────────────────
    def _create_project(self, prompt: str, name: str, target: Path, export: bool,
                        required_files: List[str]) -> Dict[str, Any]:
        manifest = self._plan(prompt, required_files)
        plan_files = manifest.get("files") or []
        if not isinstance(plan_files, list):
            plan_files = []
        plan_files = [f for f in plan_files if isinstance(f, dict)][:MAX_FILES]

        if not plan_files:
            notes = str(manifest.get("summary") or manifest.get("notes") or "").strip()
            return {"status": "SUCCESS", "action": "created", "project": name,
                    "folder": str(target), "files": [], "archive": "",
                    "summary": notes or "Немає файлів для створення.",
                    "validation": {"checked": 0, "failed": 0}}

        target.mkdir(parents=True, exist_ok=True)
        results, checked, failed = [], 0, 0
        for item in plan_files:
            rel = safe_filename(str(item.get("path") or ""), default="file.txt")
            purpose = str(item.get("purpose") or "").strip()
            content = self._write_file_content(rel, purpose, prompt, manifest)
            if content is None:
                failed += 1
                results.append({"path": rel, "ok": False, "bytes": 0,
                                "error": "модель не повернула вміст файлу"})
                continue
            path = target / rel
            ok, message = validate_content(path.suffix, content)
            attempts = 0
            while not ok and attempts < 2:
                attempts += 1
                content = self._repair_file(rel, purpose, content, message, prompt)
                if content is None:
                    break
                ok, message = validate_content(path.suffix, content)
            write_text_file(path, content)
            checked += 1
            if not ok:
                failed += 1
            results.append({"path": rel, "ok": ok, "bytes": len(content.encode("utf-8")),
                            "check": message})

        archive = ""
        if export:
            archive = self._export_zip(name, target)

        summary = str(manifest.get("summary") or "").strip()
        entry = str(manifest.get("entrypoint") or "").strip()
        return {
            "status": "SUCCESS",
            "action": "created",
            "project": name,
            "folder": str(target),
            "files": results,
            "archive": archive,
            "summary": summary,
            "entrypoint": entry,
            "language": str(manifest.get("language") or ""),
            "validation": {"checked": checked, "failed": failed},
        }

    # ── планування ─────────────────────────────────────────────────────────
    def _plan(self, prompt: str, required_files: List[str]) -> Dict[str, Any]:
        system = (
            "Ти — досвідчений архітектор програмного забезпечення. "
            "Ти складаєш точний план файлового проєкту. "
            "Відповідай ТІЛЬКИ JSON без пояснень. Мова коментарів у коді — " + self._lang() + "."
        )
        user = (
            "Склади план кодового проєкту за завданням нижче.\n"
            "Поверни JSON у форматі:\n"
            '{"summary": "короткий опис проєкту, 1-2 речення",'
            ' "language": "python|javascript|... (мова основного коду)",'
            ' "entrypoint": "головний файл, напр. main.py",'
            ' "files": [{"path": "відносний шлях файлу", "purpose": "що в ньому"}]}\n'
            f"Кількість файлів: від 1 до {MAX_FILES}. Кожен файл має бути самодостатнім і робочим.\n"
            + (f"Обов'язкові файли, які точно потрібні: {', '.join(required_files)}\n" if required_files else "")
            + "Завдання:\n" + prompt
        )
        data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                     hint='{"summary": str, "language": str, "entrypoint": str, "files": [{"path": str, "purpose": str}]}')
        if not isinstance(data, dict):
            data = {}
        files = data.get("files")
        if isinstance(files, dict):
            data["files"] = [{"path": k, "purpose": str(v)} for k, v in files.items()]
        return data

    # ── вміст одного файлу ─────────────────────────────────────────────────
    def _write_file_content(self, rel: str, purpose: str, prompt: str,
                            manifest: Dict[str, Any]) -> Optional[str]:
        lang_hint = self._language_hint(rel)
        system = (
            "Ти — професійний розробник. Пиши ПОВНИЙ робочий файл: без скорочень, "
            "без коментарів «...тут реалізація...», без псевдокоду. "
            "Код має бути готовий до запуску одразу. "
            "Не додавай пояснень поза кодом. Мова коментарів — " + self._lang() + "."
        )
        user = (
            f"Напиши файл `{rel}` для кодового проєкту.\n"
            f"Призначення файлу: {purpose or 'основна логіка проєкту'}\n"
            f"Контекст проєкту: {truncate(manifest.get('summary') or prompt, 1200)}\n"
            f"Мова програмування: {lang_hint}\n"
            "Поверни ТІЛЬКО код файлу. Без markdown-обгорток, без пояснень."
        )
        try:
            return self.client.chat_code([{"role": "user", "content": user}], system=system,
                                         language=lang_hint)
        except LLMError as ex:
            self._log(f"[code_agent] не вдалося згенерувати {rel}: {ex}")
            return None

    def _repair_file(self, rel: str, purpose: str, content: str, error: str,
                     prompt: str) -> Optional[str]:
        lang_hint = self._language_hint(rel)
        system = (
            "Ти — професійний розробник, який виправляє код. "
            "Поверни ТІЛЬКО виправлений повний файл без пояснень і без markdown-обгорток."
        )
        user = (
            f"Файл `{rel}` не проходить перевірку: {error}\n"
            f"Призначення: {purpose or 'логіка проєкту'}\n"
            "Ось поточний вміст файлу:\n" + truncate(content, 20000) +
            "\n\nВиправ код так, щоб він був синтаксично коректним і повністю робочим. Поверни повний файл."
        )
        try:
            return self.client.chat_code([{"role": "user", "content": user}], system=system,
                                         language=lang_hint)
        except LLMError:
            return None

    @staticmethod
    def _language_hint(rel: str) -> str:
        ext = Path(rel).suffix.lower().lstrip(".")
        return {"py": "python", "js": "javascript", "mjs": "javascript", "cjs": "javascript",
                "ts": "typescript", "tsx": "typescript", "jsx": "javascript",
                "html": "html", "htm": "html", "css": "css", "json": "json",
                "md": "markdown", "sh": "bash", "yml": "yaml", "yaml": "yaml",
                "c": "c", "cpp": "cpp", "cs": "csharp", "go": "go", "rs": "rust",
                "java": "java", "php": "php", "rb": "ruby", "sql": "sql"}.get(ext, ext)

    # ── редагування ────────────────────────────────────────────────────────
    def edit(self, project_name: str, prompt: str) -> Dict[str, Any]:
        name = slugify(project_name or "AI_Project", "AI_Project")
        target = self.project_path(name)
        if not target.is_dir():
            return {"status": "ERROR", "error": f"Проєкт «{name}» не знайдено у {self.projects_folder}"}
        source_files = self._read_project_files(target)
        if not source_files:
            return {"status": "ERROR", "error": f"У проєкті «{name}» немає файлів для редагування"}

        plan = self._plan_edit(prompt, source_files)
        wanted = plan.get("files") or []
        if isinstance(wanted, dict):
            wanted = list(wanted.keys())
        wanted = [str(x) for x in wanted if str(x).strip()]
        if not wanted:
            wanted = [p for p, _ in source_files][:4]
        # захист від виходу за межі проєкту
        safe_wanted = []
        for item in wanted:
            clean = safe_filename(item, default="")
            if clean and clean in dict(source_files):
                safe_wanted.append(clean)
        if not safe_wanted:
            return {"status": "ERROR",
                    "error": "Модель не вказала жодного файлу проєкту для зміни."}

        changed, backups = [], []
        for rel in safe_wanted[:MAX_FILES]:
            old = dict(source_files)[rel]
            new = self._rewrite_file(rel, old, prompt, plan)
            if new is None or not new.strip():
                continue
            ok, message = validate_content(Path(rel).suffix, new)
            attempts = 0
            while not ok and attempts < 2:
                attempts += 1
                new = self._repair_file(rel, "оновлений файл", new, message, prompt)
                if new is None:
                    break
                ok, message = validate_content(Path(rel).suffix, new)
            path = target / rel
            backup = backup_file(path, target / ".lura_backup")
            if backup:
                backups.append(str(backup))
            write_text_file(path, new)
            changed.append({"path": rel, "ok": ok, "bytes": len(new.encode("utf-8")),
                            "check": message,
                            "diff": self._diff(old, new)})

        if not changed:
            return {"status": "ERROR",
                    "error": "Жоден файл не змінено — перевір інструкцію редагування."}
        return {"status": "SUCCESS", "action": "edited", "project": name,
                "folder": str(target), "files": changed, "backups": backups,
                "summary": str(plan.get("summary") or "").strip()}

    def _plan_edit(self, prompt: str, source_files: List[Tuple[str, str]]) -> Dict[str, Any]:
        system = ("Ти — досвідчений розробник, який вносить зміни в наявний код. "
                  "Відповідай ТІЛЬКИ JSON без пояснень.")
        listing = "\n".join(f"- {rel} ({len(text)} символів)" for rel, text in source_files)
        user = (
            "Ось файли проєкту:\n" + listing + "\n\n"
            "Завдання редагування:\n" + prompt + "\n\n"
            "Визначи, які файли треба змінити, щоб виконати завдання.\n"
            'Формат JSON: {"summary": "що саме треба зробити", "files": ["шлях/файлу.py", ...]}'
        )
        try:
            data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                         hint='{"summary": str, "files": [str]}')
        except LLMError:
            return {"summary": "", "files": []}
        return data if isinstance(data, dict) else {}

    def _rewrite_file(self, rel: str, old: str, prompt: str, plan: Dict[str, Any]) -> Optional[str]:
        lang_hint = self._language_hint(rel)
        system = ("Ти — професійний розробник. Тобі дають файл і завдання. "
                  "Поверни ПОВНИЙ оновлений вміст файлу: зміни лише те, що потрібно, "
                  "збережи решту без змін. Без markdown-обгорток і без пояснень.")
        user = (
            f"Файл `{rel}`. Завдання: {prompt}\n"
            f"План змін: {truncate(str(plan.get('summary') or ''), 800)}\n"
            "Поточний вміст файлу:\n" + truncate(old, 40000) +
            "\n\nПоверни повний оновлений вміст файлу."
        )
        try:
            return self.client.chat_code([{"role": "user", "content": user}], system=system,
                                         language=lang_hint)
        except LLMError as ex:
            self._log(f"[code_agent] не вдалося переписати {rel}: {ex}")
            return None

    # ── читання проєкту ────────────────────────────────────────────────────
    def _read_project_files(self, target: Path) -> List[Tuple[str, str]]:
        skip = {".zip", ".pyc", ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".docx", ".pptx",
                ".xlsx", ".exe", ".dll", ".so", ".bin", ".ttf", ".woff", ".woff2"}
        out, budget = [], MAX_CONTEXT_CHARS
        for path in sorted(target.rglob("*")):
            if not path.is_file() or path.suffix.lower() in skip:
                continue
            if any(part in (".lura_backup", "__pycache__", ".git", "node_modules", "venv", ".venv")
                   for part in path.parts):
                continue
            try:
                text = read_text_file(path)
            except Exception:
                continue
            if not text.strip():
                continue
            rel = str(path.relative_to(target)).replace("\\", "/")
            if len(text) > budget:
                text = text[:budget]
            budget -= len(text)
            out.append((rel, text))
            if budget <= 0:
                break
        return out

    # ── експорт ────────────────────────────────────────────────────────────
    def _export_zip(self, name: str, target: Path) -> str:
        try:
            archive = unique_path(self.projects_folder, f"{name}.zip")
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
                for path in sorted(target.rglob("*")):
                    if path.is_file() and ".lura_backup" not in path.parts:
                        zf.write(path, Path(name) / path.relative_to(target))
            return str(archive)
        except Exception as ex:
            self._log(f"[code_agent] не вдалося створити архів: {ex}")
            return ""

    @staticmethod
    def _diff(old: str, new: str) -> str:
        import difflib
        diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(),
                                         lineterm="", n=0))[2:]
        return "\n".join(diff[:40])

    # ── допоміжний API ─────────────────────────────────────────────────────
    def list_projects(self) -> List[Dict[str, Any]]:
        out = []
        if not self.projects_folder.is_dir():
            return out
        for folder in sorted(self.projects_folder.iterdir()):
            if not folder.is_dir():
                continue
            files = [p for p in folder.rglob("*") if p.is_file()]
            out.append({"project": folder.name, "folder": str(folder),
                        "files": len(files),
                        "bytes": sum(p.stat().st_size for p in files)})
        return out

    def read_project(self, project_name: str) -> Dict[str, Any]:
        target = self.project_path(project_name)
        if not target.is_dir():
            return {"status": "ERROR", "error": f"Проєкт «{project_name}» не знайдено"}
        files = [{"path": rel, "bytes": len(text.encode("utf-8"))}
                 for rel, text in self._read_project_files(target)]
        return {"status": "SUCCESS", "project": target.name, "folder": str(target), "files": files}
