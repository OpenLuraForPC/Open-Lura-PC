"""Observe -> act -> observe desktop automation with a persistent stop control."""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from .google_gemini import DEFAULT_MODEL, generate_json
from .i18n import tr

SYSTEM_PROMPT = """You are operating the user's desktop. Inspect the screenshot, then return exactly one JSON object:
{"thought":"brief status","action":{"type":"click|double_click|move|type|press|scroll|wait|done","x":0,"y":0,"text":"","key":"","amount":0}}
Use screenshot pixel coordinates from its top-left. Choose one small action, then wait for a fresh screenshot. Never return code, shell commands, or multiple actions. Ask the user via action=done if a task needs a confirmation, a password, payment, deletion, or another irreversible change. Do not enter credentials that were not supplied in the task.

The app will resize the live display to at most 1280x720; map coordinates back to the original screen. A user correction overrides your next action. Write the thought field in the user's language."""

class DesktopDriver:
    def __init__(self):
        try:
            import pyautogui
            self.gui = pyautogui
            self.gui.FAILSAFE = True
            self.gui.PAUSE = 0.03
        except Exception as exc:
            raise RuntimeError("Install pyautogui to enable computer control") from exc

    def screenshot(self) -> tuple[bytes, float, float]:
        try:
            import mss
            from PIL import Image
            with mss.mss() as cap:
                monitor = cap.monitors[1]
                image = Image.frombytes("RGB", (monitor["width"], monitor["height"]), cap.grab(monitor).rgb)
        except ImportError:
            try:
                from PIL import ImageGrab
                image = ImageGrab.grab().convert("RGB")
            except Exception as exc:
                raise RuntimeError("Install mss and Pillow to capture the screen") from exc
        width, height = image.size
        factor = min(1.0, 1280 / width, 720 / height)
        if factor < 1.0:
            image = image.resize((round(width * factor), round(height * factor)))
        import io
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=68, optimize=False)
        return buffer.getvalue(), width / image.width, height / image.height

    def act(self, action: dict[str, Any], sx: float, sy: float) -> str:
        kind = str(action.get("type", ""))
        if kind == "click":
            self.gui.click(int(float(action["x"]) * sx), int(float(action["y"]) * sy))
        elif kind == "double_click":
            self.gui.doubleClick(int(float(action["x"]) * sx), int(float(action["y"]) * sy))
        elif kind == "move":
            self.gui.moveTo(int(float(action["x"]) * sx), int(float(action["y"]) * sy), duration=0.08)
        elif kind == "type":
            text = str(action.get("text", ""))[:3000]
            self.gui.write(text, interval=0.01)
        elif kind == "press":
            key = str(action.get("key", ""))
            allowed = {"enter", "esc", "tab", "space", "backspace", "delete", "up", "down", "left", "right", "home", "end", "pageup", "pagedown", "f5"}
            if key not in allowed:
                raise ValueError(f"Key is not enabled for this control session: {key}")
            self.gui.press(key)
        elif kind == "scroll":
            self.gui.moveTo(int(float(action.get("x", 0)) * sx), int(float(action.get("y", 0)) * sy))
            self.gui.scroll(max(-8, min(8, int(action.get("amount", 0)))))
        elif kind == "wait":
            time.sleep(max(0.2, min(5.0, float(action.get("amount", 1)))))
        elif kind == "done":
            return "done"
        else:
            raise ValueError(f"Unsupported desktop action: {kind}")
        return kind

class ComputerControlLoop(QThread):
    status = pyqtSignal(str)
    step = pyqtSignal(str, str)
    cursor = pyqtSignal(int, int)
    capture_requested = pyqtSignal(object)
    capture_finished = pyqtSignal(object)
    failed = pyqtSignal(str)
    finished_task = pyqtSignal(str)

    def __init__(self, task: str, model: str = DEFAULT_MODEL, max_steps: int = 30, language: str = "en", model_callback=None):
        super().__init__()
        self.task = task.strip()
        self.model = model.strip() or DEFAULT_MODEL
        self.max_steps = max(1, min(max_steps, 60))
        self.language = language
        self.model_callback = model_callback
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._lock = threading.Lock()
        self._correction = ""

    def stop(self) -> None:
        self._stop.set()

    def toggle_pause(self) -> bool:
        if self._paused.is_set():
            self._paused.clear()
            return False
        self._paused.set()
        return True

    def _wait_while_paused(self) -> bool:
        while self._paused.is_set() and not self._stop.is_set():
            time.sleep(0.1)
        return not self._stop.is_set()

    def _capture_screen(self,driver):
        request = {"ready": threading.Event()}
        self.capture_requested.emit(request)
        if not request["ready"].wait(12):
            raise TimeoutError("Screen capture did not complete")
        try:return driver.screenshot()
        finally:
            restored={"ready":threading.Event()};self.capture_finished.emit(restored)
            restored["ready"].wait(5)

    def correct(self, text: str) -> None:
        with self._lock:
            self._correction = text.strip()

    def _take_correction(self) -> str:
        with self._lock:
            value, self._correction = self._correction, ""
            return value

    def run(self) -> None:
        try:
            driver = DesktopDriver()
            conversation = f"Task: {self.task}\nStep limit: {self.max_steps}."
            self.status.emit(tr("reading", self.language))
            for index in range(self.max_steps):
                if not self._wait_while_paused():
                    self.finished_task.emit(tr("stopped", self.language))
                    return
                if self._stop.is_set():
                    self.finished_task.emit(tr("stopped", self.language))
                    return
                image, sx, sy = self._capture_screen(driver)
                if not self._wait_while_paused() or self._stop.is_set():
                    self.finished_task.emit(tr("stopped", self.language))
                    return
                correction = self._take_correction()
                prompt = SYSTEM_PROMPT + "\n\n" + conversation + ("\n\nUser correction: " + correction if correction else "")
                raw = self.model_callback(prompt, image, self.model) if self.model_callback else generate_json(prompt, image, self.model, "")
                if not self._wait_while_paused() or self._stop.is_set():
                    self.finished_task.emit(tr("stopped", self.language))
                    return
                raw = raw.strip()
                if raw.startswith("```"):
                    raw = raw.strip("`").removeprefix("json").strip()
                result = json.loads(raw)
                thought = str(result.get("thought", tr("working", self.language)))[:300]
                action = result.get("action", {})
                if not isinstance(action, dict):
                    raise ValueError("Gemini returned an invalid action")
                self.step.emit(thought, str(action.get("type", "?")))
                if action.get("type") == "done":
                    self.finished_task.emit(thought)
                    return
                driver.act(action, sx, sy)
                if action.get("type") in {"click", "double_click", "move", "scroll"}:
                    self.cursor.emit(int(float(action.get("x", 0)) * sx), int(float(action.get("y", 0)) * sy))
                conversation += f"\n\nStep {index + 1}: {thought}. Action={action.get('type')}. Inspect the new screenshot."
                self.status.emit(f"Step {index + 1}/{self.max_steps}: {thought}")
            self.finished_task.emit(tr("step_limit", self.language))
        except Exception as exc:
            try:
                import pyautogui
                if isinstance(exc,pyautogui.FailSafeException):
                    self.finished_task.emit(tr("stopped",self.language));return
            except Exception:pass
            self.failed.emit(f"{type(exc).__name__}: {exc}")
