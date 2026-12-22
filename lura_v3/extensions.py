"""Local, user-installed Python skills and UI contributions.

Python extensions are trusted code, not a sandbox. Lura asks before first use,
tracks the reviewed file hash, and exposes only a small host API as a convenience;
permission declarations are not an OS security boundary.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtWidgets import QWidget

from . import API_VERSION

APP_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = APP_ROOT / "lura_skills"
USER_DATA = Path.home() / ".lura" / "v3"
TRUST_FILE = USER_DATA / "trusted_skills.json"
ALLOWED_SLOTS = {"main", "left", "right", "window"}

def _safe_child(root: Path, value: str) -> Path:
    target = (root / value).resolve()
    if target != root.resolve() and root.resolve() not in target.parents:
        raise ValueError("Skill path escapes its directory")
    return target

def _fingerprint(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        digest.update(path.relative_to(folder).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()

@dataclass
class Panel:
    slot: str
    title: Any
    factory: Callable[[QWidget], QWidget]
    skill_id: str

@dataclass
class SkillInfo:
    skill_id: str
    name: Any
    description: Any = ""
    panels: list[Panel] = field(default_factory=list)
    actions: list[tuple[Any, Callable[[], None]]] = field(default_factory=list)
    error: str = ""

class SkillAPI:
    """Public host API passed to a skill's `register(api)` entry point."""
    def __init__(self, skill: SkillInfo, declared: set[str], language: str):
        self._skill = skill
        self._declared = declared
        self.language = language

    def _require(self, permission: str) -> None:
        if permission not in self._declared:
            raise PermissionError(f"Skill {self._skill.skill_id!r} did not declare {permission!r}")

    def add_panel(self, slot: str, title: str | dict[str, str], factory: Callable[[QWidget], QWidget]) -> None:
        self._require("ui")
        if slot not in ALLOWED_SLOTS or not callable(factory):
            raise ValueError("Panel slot must be main, left, right, or window")
        self._skill.panels.append(Panel(slot, title, factory, self._skill.skill_id))

    def add_action(self, title: str | dict[str, str], callback: Callable[[], None]) -> None:
        self._require("ui")
        if not callable(callback):
            raise ValueError("Action callback must be callable")
        self._skill.actions.append((title, callback))

    def data_dir(self) -> Path:
        self._require("storage")
        path = USER_DATA / "skills" / self._skill.skill_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def require(self, permission: str) -> None:
        """Check a declared host permission before using optional host features."""
        self._require(permission)

def localized(value: Any, language: str) -> str:
    if isinstance(value, dict):
        return str(value.get(language) or value.get("en") or next(iter(value.values()), ""))
    return str(value or "")

class SkillHost:
    def __init__(self, skills_dir: Path = SKILLS_DIR, approve: Callable[[str, str], bool] | None = None,
                 language: str = "en"):
        self.skills_dir = Path(skills_dir)
        self.approve = approve or (lambda _name, _detail: False)
        self.language = language
        self.skills: list[SkillInfo] = []
        self.errors: list[str] = []
        self.skills_dir.mkdir(parents=True, exist_ok=True)

    def _trusted(self) -> dict[str, str]:
        try:
            data = json.loads(TRUST_FILE.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_trusted(self, data: dict[str, str]) -> None:
        USER_DATA.mkdir(parents=True, exist_ok=True)
        tmp = TRUST_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(TRUST_FILE)

    def discover(self) -> list[SkillInfo]:
        self.skills, self.errors = [], []
        seen_ids: set[str] = set()
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        for manifest_path in sorted(self.skills_dir.glob("*/manifest.json")):
            folder = manifest_path.parent.resolve()
            try:
                manifest = json.loads(manifest_path.read_text("utf-8"))
                skill_id = str(manifest["id"])
                if not skill_id.replace("-", "").replace("_", "").isalnum():
                    raise ValueError("Skill id may contain only letters, numbers, - and _")
                if skill_id in seen_ids:
                    raise ValueError(f"Duplicate skill id: {skill_id}")
                seen_ids.add(skill_id)
                if int(manifest.get("api_version", 1)) > API_VERSION:
                    raise ValueError("This skill requires a newer Lura Skills API")
                entry = _safe_child(folder, str(manifest.get("entrypoint", "main.py")))
                if not entry.is_file() or entry.suffix != ".py":
                    raise ValueError("Entrypoint must be an existing Python file inside the skill folder")
                info = SkillInfo(skill_id, manifest.get("name", skill_id), manifest.get("description", ""))
                fingerprint = _fingerprint(folder)
                trust = self._trusted()
                if trust.get(skill_id) != fingerprint:
                    perms = ", ".join(map(str, manifest.get("permissions", []))) or "none declared"
                    detail = f"{manifest.get('name', skill_id)}\n\nPermissions: {perms}\n\n{manifest.get('description', '')}"
                    if not self.approve(info.name, detail):
                        self.skills.append(info)
                        continue
                    trust[skill_id] = fingerprint
                    self._write_trusted(trust)
                module_name = f"lura_skill_{skill_id.replace('-', '_')}_{fingerprint[:8]}"
                spec = importlib.util.spec_from_file_location(module_name, entry, submodule_search_locations=[str(folder)])
                if spec is None or spec.loader is None:
                    raise ValueError("Could not load skill entrypoint")
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
                register = getattr(module, "register", None)
                if not callable(register):
                    raise ValueError("Skill entrypoint must export register(api)")
                declared = set(map(str, manifest.get("permissions", [])))
                register(SkillAPI(info, declared, self.language))
                self.skills.append(info)
            except Exception as exc:
                message = f"{manifest_path.parent.name}: {type(exc).__name__}: {exc}"
                self.errors.append(message)
                self.skills.append(SkillInfo(manifest_path.parent.name, manifest_path.parent.name, error=message))
        return self.skills

    def install_zip(self, archive: Path) -> Path:
        """Install a skill archive safely under lura_skills/<skill-id>."""
        archive = Path(archive)
        with zipfile.ZipFile(archive) as zf:
            members = [Path(item.filename) for item in zf.infolist() if not item.is_dir()]
            if not members:
                raise ValueError("Archive is empty")
            roots = {member.parts[0] for member in members if member.parts}
            if len(roots) != 1:
                raise ValueError("ZIP must contain one top-level skill folder")
            root_name = next(iter(roots))
            if root_name in {"", ".", ".."}:
                raise ValueError("Invalid skill folder name")
            target = _safe_child(self.skills_dir, root_name)
            if target.exists():
                raise FileExistsError(f"Skill folder already exists: {target.name}. Back it up or rename it before reinstalling.")
            temp = _safe_child(self.skills_dir, f".{root_name}.installing")
            if temp.exists():
                shutil.rmtree(temp)
            temp.mkdir(parents=True)
            for item in zf.infolist():
                path = Path(item.filename)
                if not path.parts or path.parts[0] != root_name or any(part in {"..", ""} for part in path.parts):
                    raise ValueError("Unsafe path in skill ZIP")
                out = _safe_child(temp, str(Path(*path.parts[1:])))
                if item.is_dir():
                    out.mkdir(parents=True, exist_ok=True)
                else:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(zf.read(item))
            if not (temp / "manifest.json").is_file():
                shutil.rmtree(temp, ignore_errors=True)
                raise ValueError("Skill ZIP must include manifest.json at its root")
            temp.replace(target)
            return target
