"""Lura 3.0 Studio window: skill panels, Gemini, music and computer control."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt, QUrl, QRect, QPropertyAnimation, QEasingCurve, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QDockWidget, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPushButton, QSlider, QStackedWidget, QTabWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

from .computer_control import ComputerControlLoop
from .extensions import SKILLS_DIR, USER_DATA, SkillHost, localized
from .google_gemini import DEFAULT_MODEL, GeminiError, check_connection, get_key, save_key
from .i18n import tr

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
except Exception:
    QAudioOutput = QMediaPlayer = None

def _button(text: str, callback, parent=None) -> QPushButton:
    button = QPushButton(text, parent)
    button.clicked.connect(callback)
    return button

class Overlay(QWidget):
    """Visual frame and virtual pointer for control mode; input passes through."""
    def __init__(self, language: str = "en"):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.language = language
        self.mascot = QLabel(self)
        self.mascot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mascot.setText("☾")
        self.mascot.setStyleSheet("font-size:54px;color:white;background:transparent")
        self.morph = QPropertyAnimation(self.mascot, b"geometry", self)
        self.morph.setDuration(850)
        self.morph.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.pointer = None
        screen = QApplication.primaryScreen()
        self.setGeometry(screen.geometry())
    def set_pointer(self, x: int, y: int) -> None:
        self.pointer = (x, y)
        self.update()
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#87f7c2"), 3))
        p.drawRoundedRect(self.rect().adjusted(5, 5, -5, -5), 20, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 22, 30, 205))
        p.drawRoundedRect(self.width() // 2 - 78, 12, 156, 54, 26, 26)
        p.setPen(QColor("#ffffff"))
        p.drawText(self.width() // 2 - 78, 12, 156, 54, Qt.AlignmentFlag.AlignCenter, tr("overlay_title", self.language))
        if self.pointer:
            x, y = self.pointer
            p.setPen(QPen(QColor("#ffcf63"), 3))
            p.setBrush(QColor(255, 207, 99, 80))
            p.drawEllipse(x - 13, y - 13, 26, 26)
            p.drawLine(x - 20, y, x + 20, y)
            p.drawLine(x, y - 20, x, y + 20)
        p.end()

    def set_language(self, language: str):
        self.language = language
        self.update()

    def start_morph(self, snapshot=None):
        screen = QApplication.primaryScreen()
        desktop = screen.geometry()
        source = QRect(desktop.center().x() - 38, desktop.center().y() - 38, 76, 76)
        if snapshot:
            pixmap, screen_rect = snapshot
            if not pixmap.isNull():
                self.mascot.setPixmap(pixmap.scaled(100, 100, Qt.AspectRatioMode.KeepAspectRatio,
                                                    Qt.TransformationMode.SmoothTransformation))
                source = QRect(self.mapFromGlobal(screen_rect.topLeft()), screen_rect.size())
        target = QRect(self.width() // 2 - 36, 14, 72, 72)
        self.mascot.setGeometry(source)
        self.mascot.show()
        self.morph.stop()
        self.morph.setStartValue(source)
        self.morph.setEndValue(target)
        self.morph.start()

class SkillPage(QWidget):
    def __init__(self, owner: "LuraStudio"):
        super().__init__(owner)
        self.owner = owner
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(20, 18, 20, 18)
        self.tabs = QTabWidget()
        root_layout.addWidget(self.tabs, 1)
        self.empty = QLabel(tr("empty", owner.language))
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        root_layout.addWidget(self.empty)
    def refresh(self):
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            widget.deleteLater()
        self.owner.clear_docks()
        skills = self.owner.host.discover()
        self.owner.skill_errors = []
        self.owner.actions_menu.clear()
        count = 0
        for skill in skills:
            if skill.error:
                continue
            for panel in skill.panels:
                title = localized(panel.title, self.owner.language)
                try:
                    widget = panel.factory(self)
                    if not isinstance(widget, QWidget):
                        raise TypeError("Panel factory must return a QWidget")
                    if panel.slot == "main":
                        self.tabs.addTab(widget, title)
                        count += 1
                    elif panel.slot in {"left", "right"}:
                        self.owner.add_dock(panel.slot, title, widget)
                    else:
                        self.owner.add_window_skill(title, widget)
                        count += 1
                except Exception as exc:
                    self.owner.skill_errors.append(f"{skill.skill_id}: {exc}")
            for title, callback in skill.actions:
                action = self.owner.actions_menu.addAction(localized(title, self.owner.language))
                action.triggered.connect(callback)
        self.tabs.setVisible(count > 0)
        self.empty.setVisible(count == 0)
        self.owner._skills_loaded = True
        problems = self.owner.host.errors + self.owner.skill_errors
        if problems:
            self.empty.setText(tr("empty", self.owner.language) + "\n\n" + "\n".join(problems))
        elif not skills:
            self.empty.setText(tr("no_skills", self.owner.language))
        else:
            self.empty.setText(tr("empty", self.owner.language))

class MusicPage(QWidget):
    def __init__(self, owner: "LuraStudio"):
        super().__init__(owner)
        self.owner = owner
        self.playlist_path = USER_DATA / "playlist.json"
        self.player = QMediaPlayer(self) if QMediaPlayer else None
        self.audio = QAudioOutput(self) if QAudioOutput else None
        if self.player and self.audio:
            self.player.setAudioOutput(self.audio)
        self.tracks: list[dict[str, str]] = []
        self.index = -1
        self.setStyleSheet("QListWidget{border:0;background:transparent} QListWidget::item{padding:10px;border-radius:10px}")
        root = QVBoxLayout(self)
        self.now = QLabel(tr("music", owner.language))
        self.now.setStyleSheet("font-size:22px;font-weight:700")
        root.addWidget(self.now)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.itemDoubleClicked.connect(lambda _item: self.play_index(self.list.currentRow()))
        self.list.model().rowsMoved.connect(lambda *_args: self.sync_order())
        root.addWidget(self.list, 1)
        controls = QVBoxLayout()
        add_row = QHBoxLayout()
        self.buttons = [
            _button("＋  " + tr("add_music", owner.language), self.add_tracks),
            _button("◀", self.previous),
            _button("▶  " + tr("play", owner.language), self.play_or_pause),
            _button("▶|", self.next),
            _button("■  " + tr("stop", owner.language), self.stop),
            _button("▧  " + tr("cover", owner.language), self.set_cover),
            _button("−", self.remove_track),
        ]
        add_row.addWidget(self.buttons[0], 1)
        controls.addLayout(add_row)
        transport = QHBoxLayout()
        for button in self.buttons[1:5]: transport.addWidget(button, 1)
        controls.addLayout(transport)
        extras = QHBoxLayout()
        extras.addWidget(self.buttons[5], 1)
        extras.addWidget(self.buttons[6])
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(70)
        self.volume.valueChanged.connect(lambda value: self.audio.setVolume(value / 100) if self.audio else None)
        extras.addWidget(self.volume, 1)
        controls.addLayout(extras)
        root.addLayout(controls)
        if self.audio:
            self.audio.setVolume(0.7)
        if self.player:
            self.player.mediaStatusChanged.connect(self.on_media_status)
            self.player.playbackStateChanged.connect(self.update_play_button)
        self.load_playlist()

    def load_playlist(self):
        try:
            data = json.loads(self.playlist_path.read_text("utf-8"))
            self.tracks = [item for item in data if isinstance(item, dict) and Path(item.get("path", "")).is_file()]
        except Exception:
            self.tracks = []
        self.refresh()

    def retranslate(self):
        self.now.setText(tr("music", self.owner.language))
        self.buttons[0].setText("＋  " + tr("add_music", self.owner.language))
        self.buttons[4].setText("■  " + tr("stop", self.owner.language))
        self.buttons[5].setText("▧  " + tr("cover", self.owner.language))
        self.update_play_button(self.player.playbackState() if self.player else None)

    def save_playlist(self):
        USER_DATA.mkdir(parents=True, exist_ok=True)
        self.playlist_path.write_text(json.dumps(self.tracks, ensure_ascii=False, indent=2), encoding="utf-8")

    def sync_order(self):
        by_path = {item["path"]: item for item in self.tracks}
        self.tracks = [by_path[self.list.item(i).data(Qt.ItemDataRole.UserRole)]
                       for i in range(self.list.count())
                       if self.list.item(i).data(Qt.ItemDataRole.UserRole) in by_path]
        self.save_playlist()

    def refresh(self):
        self.list.clear()
        for track in self.tracks:
            item = QListWidgetItem()
            cover = Path(track.get("cover", ""))
            icon = QPixmap(str(cover)) if cover.is_file() else QPixmap()
            if not icon.isNull():
                item.setIcon(__import__("PyQt6.QtGui", fromlist=["QIcon"]).QIcon(icon.scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)))
            title = track.get("title") or Path(track["path"]).stem
            item.setText(f"  {title}\n  {Path(track['path']).parent.name}")
            item.setData(Qt.ItemDataRole.UserRole, track["path"])
            self.list.addItem(item)
        self.save_playlist()

    def add_tracks(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("add_music", self.owner.language), "", "Audio (*.mp3 *.wav *.ogg *.flac *.m4a *.aac *.opus);;All files (*)")
        for value in paths:
            path = Path(value)
            if not any(row["path"] == str(path) for row in self.tracks):
                self.tracks.append({"path": str(path), "title": path.stem, "cover": ""})
        self.refresh()

    def remove_track(self):
        row = self.list.currentRow()
        if row < 0:
            return
        if self.index == row and self.player:
            self.player.stop()
        self.tracks.pop(row)
        self.index = -1
        self.refresh()

    def set_cover(self):
        row = self.list.currentRow()
        if row < 0:
            return
        cover, _ = QFileDialog.getOpenFileName(self, tr("cover", self.owner.language), "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if cover:
            self.tracks[row]["cover"] = cover
            self.refresh()

    def play_matching(self, query: str = ""):
        if not self.player:
            return "PyQt6 Multimedia is not installed."
        query = query.casefold().strip()
        if not self.tracks:
            return "The playlist is empty."
        matches = [i for i, row in enumerate(self.tracks)
                   if not query or query in row.get("title", "").casefold() or query in Path(row["path"]).name.casefold()]
        if not matches:
            return f"No playlist track matches {query!r}."
        self.play_index(matches[0])
        return f"Playing {self.tracks[matches[0]].get('title', Path(self.tracks[matches[0]]['path']).stem)}"

    def play_index(self, index: int):
        if not self.player or not (0 <= index < len(self.tracks)):
            if not self.player:
                QMessageBox.information(self, tr("music", self.owner.language), "Install PyQt6 Multimedia to play audio.")
            return
        self.index = index
        self.list.setCurrentRow(index)
        path = self.tracks[index]["path"]
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()
        self.now.setText(self.tracks[index].get("title", Path(path).stem))

    def play_or_pause(self):
        if not self.player:
            self.play_index(0)
        elif self.player.isPlaying():
            self.player.pause()
        elif self.index >= 0:
            self.player.play()
        else:
            self.play_index(max(0, self.list.currentRow()))

    def pause(self):
        if self.player and self.player.isPlaying():
            self.player.pause()

    def stop(self):
        if self.player:
            self.player.stop()

    def update_play_button(self, state):
        playing = bool(QMediaPlayer and state == QMediaPlayer.PlaybackState.PlayingState)
        self.buttons[2].setText("⏸  " + tr("pause", self.owner.language) if playing else "▶  " + tr("play", self.owner.language))

    def previous(self):
        if self.tracks:
            self.play_index((self.index - 1) % len(self.tracks))

    def next(self):
        if self.tracks:
            self.play_index((self.index + 1) % len(self.tracks))

    def on_media_status(self, status):
        if QMediaPlayer and status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.next()

class GooglePage(QWidget):
    def __init__(self, owner: "LuraStudio"):
        super().__init__(owner)
        self.owner = owner
        root = QVBoxLayout(self)
        self.title = QLabel(tr("google", owner.language))
        self.title.setStyleSheet("font-size:22px;font-weight:700")
        root.addWidget(self.title)
        self.help = QLabel(tr("key_help", owner.language))
        self.help.setWordWrap(True)
        self.help.setTextFormat(Qt.TextFormat.RichText)
        self.help.setOpenExternalLinks(True)
        self.help.setText(tr("key_help", owner.language) +
                          f'<br><a href="https://aistudio.google.com/app/apikey">{tr("open_google", owner.language)}</a>')
        root.addWidget(self.help)
        form = QFormLayout()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("AIza…")
        self.key.setText("" if get_key() else "")
        self.model = QLineEdit(owner.model_name)
        self.key_label = QLabel(tr("api_key", owner.language))
        self.model_label = QLabel(tr("model", owner.language))
        form.addRow(self.key_label, self.key)
        form.addRow(self.model_label, self.model)
        root.addLayout(form)
        row = QHBoxLayout()
        self.buttons = [_button(tr("save_key", owner.language), self.save), _button(tr("check", owner.language), self.check)]
        for button in self.buttons: row.addWidget(button)
        root.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        root.addStretch(1)

    def save(self):
        try:
            save_key(self.key.text())
            self.key.clear()
            self.owner.model_name = self.model.text().strip() or DEFAULT_MODEL
            self.owner.save_model()
            self.status.setText(tr("key_saved", self.owner.language))
        except GeminiError as exc:
            self.status.setText(str(exc))

    def check(self):
        try:
            models = check_connection(self.key.text() or None)
            self.owner.model_name = self.model.text().strip() or DEFAULT_MODEL
            self.owner.save_model()
            self.status.setText(tr("connected", self.owner.language) + "\n" + tr("model_count", self.owner.language).format(count=len(models)))
        except GeminiError as exc:
            self.status.setText(tr("not_connected", self.owner.language) + f" {exc}")

    def retranslate(self):
        self.title.setText(tr("google", self.owner.language))
        self.help.setText(tr("key_help", self.owner.language) +
                           f'<br><a href="https://aistudio.google.com/app/apikey">{tr("open_google", self.owner.language)}</a>')
        self.key_label.setText(tr("api_key", self.owner.language))
        self.model_label.setText(tr("model", self.owner.language))
        self.buttons[0].setText(tr("save_key", self.owner.language))
        self.buttons[1].setText(tr("check", self.owner.language))

class CorrectionBar(QWidget):
    """Small interactive correction field floating above the transparent overlay."""
    submitted = pyqtSignal(str)

    def __init__(self, language: str):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.language = language
        self.setStyleSheet("QWidget{background:#151c27;color:#edf3f8;border:1px solid #87f7c2;border-radius:13px} QLineEdit{background:#202938;border:0;padding:11px;color:white} QPushButton{background:#87f7c2;color:#102019;border:0;padding:9px 14px;border-radius:9px}")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        self.input = QLineEdit(self)
        self.input.setPlaceholderText(tr("correction", language))
        self.input.returnPressed.connect(self.submit)
        self.button = QPushButton(self)
        self.button.clicked.connect(self.submit)
        row.addWidget(self.input, 1)
        row.addWidget(self.button)
        self.retranslate(language)
        screen = QApplication.primaryScreen().availableGeometry()
        self.setGeometry(screen.center().x() - 255, screen.bottom() - 74, 510, 58)

    def submit(self):
        text = self.input.text().strip()
        if text:
            self.submitted.emit(text)
            self.input.clear()

    def retranslate(self, language: str):
        self.language = language
        self.input.setPlaceholderText(tr("correction", language))
        self.button.setText(tr("send", language))

class ComputerPage(QWidget):
    def __init__(self, owner: "LuraStudio"):
        super().__init__(owner)
        self.owner = owner
        self.loop: ComputerControlLoop | None = None
        self.correction_bar: CorrectionBar | None = None
        root = QVBoxLayout(self)
        self.title = QLabel(tr("computer", owner.language))
        self.title.setStyleSheet("font-size:22px;font-weight:700")
        root.addWidget(self.title)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        root.addWidget(self.notice)
        self.task = QTextEdit()
        self.task.setPlaceholderText(tr("computer_hint", owner.language))
        self.task.setFixedHeight(86)
        root.addWidget(self.task)
        self.start_button = _button(tr("start", owner.language), self.start)
        self.stop_button = _button(tr("safe_stop", owner.language), self.stop)
        self.stop_button.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.start_button)
        row.addWidget(self.stop_button)
        root.addLayout(row)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        root.addWidget(self.log, 1)
        correction = QHBoxLayout()
        self.correction = QLineEdit()
        self.correction.setPlaceholderText(tr("correction", owner.language))
        correction.addWidget(self.correction, 1)
        self.correction_button = _button(tr("send", owner.language), self.send_correction)
        correction.addWidget(self.correction_button)
        root.addLayout(correction)
        self.retranslate()

    def start(self):
        task = self.task.toPlainText().strip()
        if not task:
            return
        if not self.owner.model_callback and not get_key():
            QMessageBox.information(self, tr("google", self.owner.language), tr("no_provider", self.owner.language))
            return
        if self.loop and self.loop.isRunning():
            return
        if not self.owner.model_callback:
            self.owner.model_name = self.owner.google_page.model.text().strip() or DEFAULT_MODEL
            self.owner.save_model()
        self.owner.show_overlay()
        if not getattr(self, "chat_mode", False):
            self.correction_bar = CorrectionBar(self.owner.language)
            self.correction_bar.submitted.connect(self.queue_correction)
            self.correction_bar.show()
        self.log.clear()
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.loop = ComputerControlLoop(task, self.owner.model_name, language=self.owner.language,
                                        model_callback=getattr(self.owner, "model_callback", None))

    def start_task(self, task: str, from_chat: bool = False):
        self.chat_mode = from_chat
        self.task.setPlainText(task)
        self.start()
        self.loop.status.connect(self.log.append)
        self.loop.step.connect(self.on_step)
        self.loop.cursor.connect(self.owner.set_overlay_pointer)
        self.loop.failed.connect(self.on_failed)
        self.loop.finished_task.connect(self.on_finished)
        self.loop.finished.connect(self.cleanup)
        self.loop.start()

    def on_step(self, thought: str, action: str):
        self.log.append(f"{thought} · {action}")
        if self.owner.overlay and self.loop:
            # The overlay cursor is an illustrative pointer; system input remains shared.
            self.owner.overlay.update()

    def send_correction(self):
        if self.loop and self.loop.isRunning():
            self.queue_correction(self.correction.text())
            self.correction.clear()

    def queue_correction(self, text: str):
        if self.loop and self.loop.isRunning() and text.strip():
            self.loop.correct(text)
            self.log.append(tr("correction_queued", self.owner.language))

    def stop(self):
        if self.loop:
            self.loop.stop()
        self.owner.hide_overlay()
        if self.correction_bar: self.correction_bar.hide()

    def on_failed(self, message: str):
        self.log.append(tr("error_label", self.owner.language) + " " + message)
        self.owner.hide_overlay()
        if self.correction_bar: self.correction_bar.hide()

    def on_finished(self, message: str):
        self.log.append(message)
        self.owner.hide_overlay()
        if self.correction_bar: self.correction_bar.hide()

    def cleanup(self):
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        if getattr(self.owner, "_close_after_loop", False):
            self.owner._close_after_loop = False
            QTimer.singleShot(0, self.owner.close)

    def retranslate(self):
        self.title.setText(tr("computer", self.owner.language))
        self.notice.setText(tr("consent", self.owner.language) + "\n\n" + tr("screenshare_note", self.owner.language))
        self.task.setPlaceholderText(tr("computer_hint", self.owner.language))
        self.start_button.setText(tr("start", self.owner.language))
        self.stop_button.setText(tr("safe_stop", self.owner.language))
        self.correction.setPlaceholderText(tr("correction", self.owner.language))
        self.correction_button.setText(tr("send", self.owner.language))
        if self.correction_bar: self.correction_bar.retranslate(self.owner.language)

class LuraStudio(QMainWindow):
    def __init__(self, language: str = "en", parent=None, face_snapshot=None, load_skills: bool = True):
        super().__init__(parent)
        self.language = language if language in {"uk", "ru", "en"} else "en"
        self.model_name = DEFAULT_MODEL
        try:
            self.model_name = json.loads((USER_DATA / "config.json").read_text("utf-8")).get("model", DEFAULT_MODEL)
        except Exception:
            pass
        self.face_snapshot = face_snapshot
        self.overlay: Overlay | None = None
        self.skill_errors: list[str] = []
        self._skills_loaded = False
        self.docks: list[QDockWidget] = []
        self.window_skills: list[QWidget] = []
        self.setWindowTitle(tr("studio", self.language))
        self.resize(1120, 760)
        self.setMinimumSize(850, 560)
        self.setStyleSheet("""
            QMainWindow,QWidget{background:#11151d;color:#e8edf5;font:14px 'Segoe UI'}
            QPushButton{background:#202938;border:1px solid #354255;border-radius:11px;padding:9px 14px}
            QPushButton:hover{background:#2c394b} QLineEdit,QTextEdit{background:#171e29;border:1px solid #354255;border-radius:10px;padding:9px}
            QDockWidget::title{background:#1b2330;padding:8px} QTabWidget::pane{border:1px solid #293443;border-radius:10px}
        """)
        center = QWidget(self)
        outer = QHBoxLayout(center)
        outer.setContentsMargins(10, 10, 10, 10)
        self.nav = QListWidget()
        self.nav.setFixedWidth(200)
        self.nav.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.pages = QStackedWidget()
        outer.addWidget(self.nav)
        outer.addWidget(self.pages, 1)
        self.setCentralWidget(center)
        self.host = SkillHost(approve=self.approve_skill, language=self.language)
        self.skill_page = SkillPage(self)
        self.music_page = MusicPage(self)
        self.google_page = GooglePage(self)
        self.computer_page = ComputerPage(self)
        for key, page in (("skills", self.skill_page), ("music", self.music_page), ("google", self.google_page)):
            item = QListWidgetItem(tr(key, self.language))
            item.setData(Qt.ItemDataRole.UserRole, page)
            self.nav.addItem(item)
            self.pages.addWidget(page)
        self.nav.setCurrentRow(0)
        self._add_menu()
        self.nav.currentRowChanged.connect(self.select_page)
        if load_skills:
            self.skill_page.refresh()

    def _add_menu(self):
        menu = self.menuBar()
        skill_menu = menu.addMenu(tr("skills", self.language))
        skill_menu.addAction(tr("refresh", self.language), self.skill_page.refresh)
        skill_menu.addAction(tr("install", self.language), self.install_skill)
        self.actions_menu = skill_menu.addMenu(tr("skill_actions", self.language))
        self.view_menu = skill_menu.addMenu(tr("left", self.language) + " / " + tr("right", self.language))

    def select_page(self, index: int):
        self.pages.setCurrentIndex(index)
        if index == 0 and not self._skills_loaded:
            self.skill_page.refresh()

    def set_language(self, language: str):
        if language not in {"uk", "ru", "en"}:
            return
        self.language = language
        self.host.language = language
        self.setWindowTitle(tr("studio", language))
        for row, key in enumerate(("skills", "music", "google")):
            self.nav.item(row).setText(tr(key, language))
        self.skill_page.empty.setText(tr("empty", language))
        self.music_page.retranslate()
        self.google_page.retranslate()
        self.computer_page.retranslate()
        if self.overlay: self.overlay.set_language(language)
        self.menuBar().clear()
        self._add_menu()
        if self._skills_loaded:
            self.skill_page.refresh()

    def approve_skill(self, name: str, detail: str) -> bool:
        answer = QMessageBox.question(self, str(name), tr("skill_trust", self.language) + "\n\n" + detail,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def save_model(self):
        USER_DATA.mkdir(parents=True, exist_ok=True)
        (USER_DATA / "config.json").write_text(json.dumps({"model": self.model_name}, indent=2), encoding="utf-8")

    def install_skill(self):
        archive, _ = QFileDialog.getOpenFileName(self, tr("install", self.language), "", "ZIP archives (*.zip)")
        if not archive:
            return
        try:
            self.host.install_zip(Path(archive))
            self.skill_page.refresh()
        except Exception as exc:
            QMessageBox.warning(self, tr("skills", self.language), str(exc))

    def clear_docks(self):
        if hasattr(self, "view_menu"):
            self.view_menu.clear()
        for dock in self.docks:
            self.removeDockWidget(dock)
            dock.deleteLater()
        self.docks.clear()

    def add_dock(self, slot: str, title: str, widget: QWidget):
        dock = QDockWidget(title, self)
        dock.setWidget(widget)
        area = Qt.DockWidgetArea.LeftDockWidgetArea if slot == "left" else Qt.DockWidgetArea.RightDockWidgetArea
        self.addDockWidget(area, dock)
        dock.hide()
        self.docks.append(dock)
        self.view_menu.addAction(dock.toggleViewAction())

    def add_window_skill(self, title: str, widget: QWidget):
        wrapper = QWidget(self.skill_page)
        layout = QVBoxLayout(wrapper)
        layout.addWidget(QLabel(title + "\n" + tr("open_window_note", self.language)))
        layout.addWidget(_button(title, lambda: self._open_skill_window(title, widget)))
        layout.addStretch(1)
        self.skill_page.tabs.addTab(wrapper, title)

    def _open_skill_window(self, title: str, widget: QWidget):
        widget.setParent(None)
        widget.setWindowTitle(title)
        widget.setWindowFlag(Qt.WindowType.Window, True)
        widget.resize(850, 620)
        self.window_skills.append(widget)
        widget.show()

    def show_overlay(self):
        if self.overlay is None:
            self.overlay = Overlay(self.language)
        self.overlay.setGeometry(QApplication.primaryScreen().geometry())
        self.overlay.show()
        self.overlay.raise_()
        self.overlay.start_morph(self.face_snapshot() if self.face_snapshot else None)

    def set_overlay_pointer(self, x: int, y: int):
        if self.overlay:
            geometry = self.overlay.geometry()
            self.overlay.set_pointer(x - geometry.x(), y - geometry.y())

    def hide_overlay(self):
        if self.overlay:
            self.overlay.hide()

    def closeEvent(self, event):
        if self.computer_page.loop and self.computer_page.loop.isRunning():
            self.computer_page.loop.stop()
            self._close_after_loop = True
            self.hide_overlay()
            if self.computer_page.correction_bar: self.computer_page.correction_bar.hide()
            self.computer_page.log.append(tr("stopped", self.language))
            event.ignore()
            return
        self.hide_overlay()
        event.accept()
