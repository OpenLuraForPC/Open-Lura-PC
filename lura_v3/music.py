from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QTimer, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QPushButton, QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget,
    QGraphicsOpacityEffect, QComboBox, QInputDialog, QMessageBox,
)

USER_DATA = Path.home() / ".lura" / "v3"
SUPPORTED_AUDIO = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus"}
ARCHIVE_API = "https://archive.org"

from .i18n import tr

_PL = {   # підписи плейлистів (uk · ru · en)
    "main": ("Основний", "Основной", "Main"), "new": ("Новий плейлист", "Новый плейлист", "New playlist"),
    "name": ("Назва плейлиста:", "Название плейлиста:", "Playlist name:"), "rename": ("Перейменувати", "Переименовать", "Rename"),
    "delete": ("Видалити плейлист", "Удалить плейлист", "Delete playlist"), "delq": ("Видалити плейлист «{n}»? Самі файли лишаться.", "Удалить плейлист «{n}»? Сами файлы останутся.", "Delete playlist “{n}”? The files stay."),
    "copy": ("Додати до плейлиста", "Добавить в плейлист", "Add to playlist"), "move": ("Перемістити до плейлиста", "Переместить в плейлист", "Move to playlist"),
    "last": ("Це єдиний плейлист — його не можна видалити.", "Это единственный плейлист — его нельзя удалить.", "This is the only playlist — it cannot be deleted."),
    "none": ("Плейлиста з такою назвою немає: ", "Плейлиста с таким названием нет: ", "No playlist with this name: "),
    "empty": ("Плейлист порожній.", "Плейлист пуст.", "The playlist is empty."), "exists": ("Такий плейлист уже є.", "Такой плейлист уже есть.", "That playlist already exists."),
}
def _pt(key, lang): 
    i = {"uk": 0, "ru": 1}.get(str(lang)[:2], 2); return _PL[key][i]

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
except Exception:
    QAudioOutput = QMediaPlayer = None


class _Signals(QObject):
    search_done = pyqtSignal(int, list, str)
    search_update = pyqtSignal(int, list, int, int)
    image_done = pyqtSignal(str, bytes)
    download_done = pyqtSignal(dict, str, str)
    artwork_done = pyqtSignal(str, str)
    system_info = pyqtSignal(dict)


class IconButton(QPushButton):
    """Small vector icon button; all symbols are drawn here, never font glyphs."""
    def __init__(self, icon: str, callback, parent=None, size=42, accent=False):
        super().__init__(parent)
        self.icon_name = icon
        self.accent = accent
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.clicked.connect(callback)
        self.setStyleSheet("QPushButton{background:transparent;border:0;border-radius:21px} QPushButton:hover{background:rgba(255,255,255,32)}")

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        c = QColor("#ffffff")
        if self.accent:
            c = QColor(getattr(self, "accent_color", getattr(self.parent(), "accent_color", "#1ed760")))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(c); p.drawEllipse(r.adjusted(2, 2, -2, -2))
            c = QColor("#151515")
        p.setPen(QPen(c, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(c)
        cx, cy = r.center().x(), r.center().y()
        name = self.icon_name
        if name == "play":
            path = QPainterPath(); path.moveTo(cx-5,cy-8); path.lineTo(cx+8,cy); path.lineTo(cx-5,cy+8); path.closeSubpath(); p.drawPath(path)
        elif name == "preview":
            path = QPainterPath(); path.moveTo(cx-7,cy-8); path.lineTo(cx+2,cy); path.lineTo(cx-7,cy+8); path.closeSubpath(); p.drawPath(path)
            p.setBrush(Qt.BrushStyle.NoBrush)
            wave = QPainterPath(); wave.moveTo(cx+3,cy-6); wave.quadTo(cx+9,cy,cx+3,cy+6); p.drawPath(wave)
            wave = QPainterPath(); wave.moveTo(cx+6,cy-9); wave.quadTo(cx+14,cy,cx+6,cy+9); p.drawPath(wave)
        elif name == "pause":
            p.drawRoundedRect(cx-7,cy-8,4,16,1,1); p.drawRoundedRect(cx+3,cy-8,4,16,1,1)
        elif name in ("next", "previous"):
            direction = 1 if name == "next" else -1
            x = cx - 2 * direction
            path = QPainterPath(); path.moveTo(x-5*direction,cy-8); path.lineTo(x+5*direction,cy); path.lineTo(x-5*direction,cy+8); path.closeSubpath(); p.drawPath(path)
            p.drawLine(cx+7*direction,cy-9,cx+7*direction,cy+9)
        elif name == "search":
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(cx-8,cy-8,13,13); p.drawLine(cx+3,cy+3,cx+9,cy+9)
        elif name == "playlist":
            for y in (-7,0,7):
                p.drawLine(cx-8,cy+y,cx+5,cy+y)
            path=QPainterPath(); path.moveTo(cx+5,cy+3); path.lineTo(cx+10,cy+6); path.lineTo(cx+5,cy+9); path.closeSubpath(); p.drawPath(path)
        elif name == "add":
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(cx-9,cy-9,18,18); p.drawLine(cx-5,cy,cx+5,cy); p.drawLine(cx,cy-5,cx,cy+5)
        elif name == "remove":
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawLine(cx-7,cy-5,cx+7,cy-5); p.drawLine(cx-5,cy-5,cx-4,cy+7); p.drawLine(cx+5,cy-5,cx+4,cy+7); p.drawLine(cx-4,cy+7,cx+4,cy+7); p.drawLine(cx-2,cy-8,cx+2,cy-8)
        elif name == "back":
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawLine(cx+7,cy,cx-7,cy); p.drawLine(cx-7,cy,cx,cy-7); p.drawLine(cx-7,cy,cx,cy+7)
        elif name == "close":
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawLine(cx-6,cy-6,cx+6,cy+6); p.drawLine(cx+6,cy-6,cx-6,cy+6)
        p.end()


class _ElidedLabel(QLabel):
    """Keep long track metadata on one line without widening the list."""
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full_text = str(text)
        self.setWordWrap(False)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(self._full_text)
        self._update_elision()

    def setFullText(self, text):
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self._update_elision()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elision()

    def _update_elision(self):
        self.setText(QFontMetrics(self.font()).elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, max(0, self.contentsRect().width())))


class _TrackRow(QWidget):
    remove_requested = pyqtSignal()
    preview_requested = pyqtSignal()

    def __init__(self, title, artist, image, parent=None, removable=False, previewable=False):
        super().__init__(parent)
        self.setMinimumHeight(54)
        row = QHBoxLayout(self); row.setContentsMargins(5, 4, 4, 4); row.setSpacing(9)
        self.cover = QLabel(); self.cover.setFixedSize(44,44); self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if image:
            pix = QPixmap(); pix.loadFromData(image)
            if not pix.isNull(): self.cover.setPixmap(pix.scaled(44,44,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation))
        self.cover.setStyleSheet("background:rgba(255,255,255,22);border-radius:7px")
        text = QVBoxLayout(); self.name = _ElidedLabel(title); self.name.setStyleSheet("font-weight:650;background:transparent")
        self.artist = _ElidedLabel(artist); self.artist.setStyleSheet("font-size:11px;opacity:.8;background:transparent")
        text.addWidget(self.name); text.addWidget(self.artist)
        row.addWidget(self.cover); row.addLayout(text,1)
        if previewable:
            self.preview = IconButton("preview", self.preview_requested.emit, self, size=34)
            row.addWidget(self.preview)
        self.action = IconButton("remove" if removable else "add", self.remove_requested.emit, self, size=34)
        row.addWidget(self.action)


class MusicPage(QWidget):
    """Spotify-inspired music surface with registration-free open-audio search."""
    def __init__(self, owner, app=None):
        super().__init__(owner)
        self.setObjectName("LuraMusicPage")
        self.owner, self.app = owner, app
        self.playlist_path = USER_DATA / "playlist.json"
        self.cover_dir = USER_DATA / "covers"
        self.music_dir = USER_DATA / "music"
        self.player = QMediaPlayer(self) if QMediaPlayer else None
        self.audio = QAudioOutput(self) if QAudioOutput else None
        if self.player and self.audio: self.player.setAudioOutput(self.audio)
        self.preview_player = QMediaPlayer(self) if QMediaPlayer else None
        self.preview_audio = QAudioOutput(self) if QAudioOutput else None
        if self.preview_player and self.preview_audio: self.preview_player.setAudioOutput(self.preview_audio)
        self._preview_index = -1; self._resume_main_after_preview = False
        self.preview_timer = QTimer(self); self.preview_timer.setSingleShot(True); self.preview_timer.setInterval(30_000)
        self.preview_timer.timeout.connect(self._finish_preview)
        if self.preview_player:
            self.preview_player.playbackStateChanged.connect(self._preview_state_changed)
            self.preview_player.positionChanged.connect(self._preview_position_changed)
        self.tracks = []; self.index = -1; self._seeking = False
        self.results = []; self._search_generation = 0; self._last_requested_query = ""
        # Keep worker signal carriers independent of the widget's C++ lifetime.
        # Daemon workers may finish after the window closes; parenting this QObject
        # to the page makes their final emit raise "wrapped C/C++ object deleted".
        self.signals = _Signals()
        self.signals.search_done.connect(self._search_done)
        self.signals.search_update.connect(self._search_update)
        self.signals.image_done.connect(self._image_done)
        self.signals.download_done.connect(self._download_done)
        self.signals.artwork_done.connect(self._artwork_done)
        self.signals.system_info.connect(self._system_info)
        self._artwork_requests = set(); self._image_requests = set()

        outer = QVBoxLayout(self); outer.setContentsMargins(14,8,14,12); outer.setSpacing(7)
        header = QHBoxLayout(); self.heading = QLabel(); self.heading.setStyleSheet("font-size:17px;font-weight:700;background:transparent")
        self.local_add = IconButton("add", self.add_tracks, size=38)
        self.search_button = IconButton("search", lambda: self.show_page("search"), size=38)
        self.playlists_button = IconButton("playlist", lambda: self.show_page("playlist"), size=38)
        self.stream_button = QPushButton("♫"); self.stream_button.setCursor(Qt.CursorShape.PointingHandCursor); self.stream_button.setFixedSize(38, 38)
        self.stream_button.setStyleSheet("QPushButton{background:rgba(255,255,255,22);border-radius:19px;font-size:16px;font-weight:700}QPushButton:hover{background:rgba(255,255,255,40)}")
        self.stream_button.clicked.connect(lambda: self.show_page("stream"))
        header.addWidget(self.heading,1); header.addWidget(self.stream_button); header.addWidget(self.local_add); header.addWidget(self.search_button); header.addWidget(self.playlists_button); outer.addLayout(header)

        self.pages = QStackedWidget(); self.body_row = QHBoxLayout(); self.body_row.setSpacing(14); self.body_row.addWidget(self.pages,1)
        self.side_host = QWidget(); self.side_lay = QVBoxLayout(self.side_host); self.side_lay.setContentsMargins(0,4,0,4); self.side_host.hide(); self.body_row.addWidget(self.side_host,1)
        self._wide = False; outer.addLayout(self.body_row,1)
        self.now_page = QWidget(); now = QVBoxLayout(self.now_page); now.setContentsMargins(0,4,0,4); now.setSpacing(7)
        self.art = QLabel(); self.art.setAlignment(Qt.AlignmentFlag.AlignCenter); self.art.setMinimumHeight(140); self.art.setMaximumHeight(290)
        self.art.setStyleSheet("background:rgba(255,255,255,14);border-radius:17px")
        now.addWidget(self.art,5)
        info = QHBoxLayout(); labels=QVBoxLayout()
        self.title=_ElidedLabel(); self.title.setStyleSheet("font-size:18px;font-weight:750;background:transparent")
        self.artist=_ElidedLabel(); self.artist.setStyleSheet("font-size:13px;background:transparent")
        labels.addWidget(self.title); labels.addWidget(self.artist); info.addLayout(labels,1); now.addLayout(info)
        self.seek=QSlider(Qt.Orientation.Horizontal); self.seek.setRange(0,0); self.seek.sliderPressed.connect(lambda:setattr(self,"_seeking",True)); self.seek.sliderReleased.connect(self._finish_seek); now.addWidget(self.seek)
        times=QHBoxLayout(); self.elapsed=QLabel("0:00"); self.duration=QLabel("0:00")
        for label in (self.elapsed,self.duration): label.setStyleSheet("font-size:11px;background:transparent")
        times.addWidget(self.elapsed); times.addStretch(1); times.addWidget(self.duration); now.addLayout(times)
        controls=QHBoxLayout(); controls.setSpacing(15)
        self.prev_button=IconButton("previous",self.previous,size=48); self.play_button=IconButton("play",self.play_or_pause,size=60,accent=True); self.next_button=IconButton("next",self.next,size=48)
        controls.addStretch(1); controls.addWidget(self.prev_button); controls.addWidget(self.play_button); controls.addWidget(self.next_button); controls.addStretch(1); now.addLayout(controls)
        self.pages.addWidget(self.now_page)

        self.playlist_page=QWidget(); pl=QVBoxLayout(self.playlist_page); pl.setContentsMargins(0,0,0,0); pl.setSpacing(8)
        plhead=QHBoxLayout(); self.playlist_back=IconButton("back",lambda:self.show_page("now"),size=36); self.playlist_label=QLabel(); self.playlist_label.setStyleSheet("font-size:17px;font-weight:700;background:transparent"); plhead.addWidget(self.playlist_back); plhead.addWidget(self.playlist_label,1); pl.addLayout(plhead)
        plbar=QHBoxLayout(); plbar.setSpacing(5); self.pl_combo=QComboBox(); self.pl_combo.setMinimumHeight(32); self.pl_combo.currentIndexChanged.connect(self._ui_pick_playlist); plbar.addWidget(self.pl_combo,1)
        for glyph,tip,fn in (("+","new",self._ui_new_playlist),("✎","rename",self._ui_rename_playlist),("🗑","delete",self._ui_delete_playlist)):
            bt=QPushButton(glyph); bt.setFixedSize(34,32); bt.setToolTip(_pt(tip,owner.language)); bt.setCursor(Qt.CursorShape.PointingHandCursor); bt.clicked.connect(fn); plbar.addWidget(bt)
        pl.addLayout(plbar)
        self.list=QListWidget(); self.list.setSpacing(2); self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.list.setStyleSheet("QListWidget{background:rgba(0,0,0,16);border:0;border-radius:12px} QListWidget::item{border-radius:9px} QListWidget::item:selected{background:rgba(255,255,255,32)}")
        self.list.itemClicked.connect(lambda item:self.play_index(self.list.row(item))); pl.addWidget(self.list,1)
        self.pages.addWidget(self.playlist_page)

        self.search_page=QWidget(); sr=QVBoxLayout(self.search_page); sr.setContentsMargins(0,0,0,0); sr.setSpacing(7)
        search_head=QHBoxLayout(); self.search_back=IconButton("back",lambda:self.show_page("now"),size=36); self.query=QLineEdit(); self.query.setPlaceholderText(tr("music_search_hint",owner.language)); self.query.returnPressed.connect(self.search_catalog)
        self._search_debounce=QTimer(self); self._search_debounce.setSingleShot(True); self._search_debounce.setInterval(360); self._search_debounce.timeout.connect(self.search_catalog)
        self.query.textChanged.connect(self.on_search_text_changed)
        self.search_go=IconButton("search",self.search_catalog,size=36); search_head.addWidget(self.search_back); search_head.addWidget(self.query,1); search_head.addWidget(self.search_go); sr.addLayout(search_head)
        self.api_hint=QLabel(tr("music_api_hint",owner.language)); self.api_hint.setWordWrap(True); self.api_hint.setStyleSheet("font-size:11px;background:transparent"); sr.addWidget(self.api_hint)
        self.search_results=QListWidget(); self.search_results.setSpacing(2); self.search_results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.search_results.setStyleSheet("QListWidget{background:rgba(0,0,0,16);border:0;border-radius:12px} QListWidget::item{border-radius:9px} QListWidget::item:selected{background:rgba(255,255,255,32)}"); sr.addWidget(self.search_results,1)
        self.pages.addWidget(self.search_page)
        self._build_stream_page()
        self._page_effects = {}
        for page in (self.now_page, self.playlist_page, self.search_page, self.stream_page):
            effect = QGraphicsOpacityEffect(page); effect.setOpacity(1.0); page.setGraphicsEffect(effect)
            self._page_effects[page] = effect
        self._page_anim = None
        self._paint_placeholder()
        if self.player:
            self.player.mediaStatusChanged.connect(self.on_media_status); self.player.playbackStateChanged.connect(self.update_play_button)
            self.player.positionChanged.connect(self.update_position); self.player.durationChanged.connect(self.update_duration)
        self.retranslate(); self.load_playlist(); self.show_page("now")

    def retranslate(self):
        lang=self.owner.language; self.heading.setText(tr("music",lang)); self.playlist_label.setText(tr("music_playlist",lang))
        if hasattr(self, "stream_page"): self._retranslate_stream()
        self.query.setPlaceholderText(tr("music_search_hint",lang))
        self.api_hint.setText(tr("music_api_hint",lang))
        if self.index<0 or self.index>=len(self.tracks):
            self.title.setText(tr("music_empty_title",lang)); self.artist.setText(tr("music_empty_subtitle",lang))
        self._refresh_playlist()

    def set_palette(self,accent,bg0,bg1,fg,fg2):
        accent=QColor(accent).name(); bg0=QColor(*bg0).name() if isinstance(bg0,(tuple,list)) else QColor(bg0).name(); bg1=QColor(*bg1).name() if isinstance(bg1,(tuple,list)) else QColor(bg1).name()
        self.accent_color=accent
        dark = QColor(bg0).lightness() < 40
        surface = "#000000" if dark else f"qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {bg0},stop:1 {bg1})"
        button_surface = "rgba(224,100,160,58)" if dark else "rgba(255,255,255,20)"
        selected_surface = "rgba(224,100,160,78)" if dark else "rgba(255,255,255,34)"
        icon_hover = "rgba(224,100,160,68)" if dark else "rgba(255,255,255,32)"
        self.setStyleSheet(f"""
          QWidget#LuraMusicPage{{color:{fg};background:{surface};}}
          QLabel{{background:transparent}} QLineEdit{{color:{fg};background:rgba(0,0,0,24);border:1px solid {accent};border-radius:13px;padding:8px}}
          QPushButton{{color:{fg};background:{button_surface};border:1px solid {accent};border-radius:12px;padding:6px}}
          QSlider::groove:horizontal{{height:4px;background:rgba(255,255,255,90);border-radius:2px}} QSlider::sub-page:horizontal{{background:{accent};border-radius:2px}} QSlider::handle:horizontal{{width:12px;margin:-5px 0;border-radius:6px;background:white}}
          QListWidget::item{{padding:4px}} QListWidget::item:selected{{background:{selected_surface}}}
        """)
        for button in self.findChildren(IconButton):
            button.accent_color = accent
            button.setStyleSheet(f"QPushButton{{background:transparent;border:0}} QPushButton:hover{{background:{icon_hover}}}")
            button.update()
        self.update()

    # ── стрімінг і плеєри, які вже є на ПК
    def _build_stream_page(self):
        from lura_v3 import media_control as MC
        self.MC = MC; self.sysmedia = MC.SystemMedia()
        self.stream_page = QWidget(); st = QVBoxLayout(self.stream_page); st.setContentsMargins(0, 0, 0, 0); st.setSpacing(9)
        head = QHBoxLayout(); back = IconButton("back", lambda: self.show_page("now"), size=36)
        self.stream_title = QLabel(); self.stream_title.setStyleSheet("font-size:17px;font-weight:700;background:transparent")
        head.addWidget(back); head.addWidget(self.stream_title, 1); st.addLayout(head)
        self.stream_query = QLineEdit(); self.stream_query.returnPressed.connect(lambda: self._open_service("youtube_music"))
        st.addWidget(self.stream_query)
        grid = QVBoxLayout(); self._svc_buttons = []; row = None
        for i, (key, (title, _s, _h)) in enumerate(MC.SERVICES.items()):
            if i % 2 == 0: row = QHBoxLayout(); grid.addLayout(row)
            b = QPushButton(title); b.setCursor(Qt.CursorShape.PointingHandCursor); b.setMinimumHeight(36)
            b.setStyleSheet("QPushButton{background:rgba(255,255,255,20);border-radius:12px;font-weight:650}QPushButton:hover{background:rgba(255,255,255,40)}")
            b.clicked.connect(lambda _=False, k=key: self._open_service(k)); row.addWidget(b); self._svc_buttons.append(b)
        st.addLayout(grid)
        self.sys_card = QWidget(); self.sys_card.setStyleSheet("background:rgba(255,255,255,14);border-radius:16px")
        sc = QVBoxLayout(self.sys_card); sc.setContentsMargins(14, 12, 14, 12); sc.setSpacing(6)
        self.sys_head = QLabel(); self.sys_head.setStyleSheet("font-size:12px;background:transparent"); sc.addWidget(self.sys_head)
        self.sys_title = _ElidedLabel(); self.sys_title.setStyleSheet("font-size:16px;font-weight:750;background:transparent"); sc.addWidget(self.sys_title)
        self.sys_artist = _ElidedLabel(); self.sys_artist.setStyleSheet("font-size:13px;background:transparent"); sc.addWidget(self.sys_artist)
        ctr = QHBoxLayout(); ctr.setSpacing(14); ctr.addStretch(1)
        for icon, act, size, acc in (("previous", "prev", 44, False), ("play", "play_pause", 54, True), ("next", "next", 44, False)):
            ctr.addWidget(IconButton(icon, lambda a=act: self._sys_key(a), size=size, accent=acc))
        ctr.addStretch(1); sc.addLayout(ctr); st.addWidget(self.sys_card)
        self.sys_hint = QLabel(); self.sys_hint.setWordWrap(True); self.sys_hint.setStyleSheet("font-size:11px;background:transparent"); st.addWidget(self.sys_hint)
        st.addStretch(1)
        self._sys_timer = QTimer(self); self._sys_timer.setInterval(2000); self._sys_timer.timeout.connect(self._refresh_system)
        self._sys_info = None
        self.pages.addWidget(self.stream_page)
        self._retranslate_stream()
    def _retranslate_stream(self):
        L = {"uk": ("Стрімінг", "Знайти пісню або виконавця…", "Зараз грає на ПК", "Нічого не грає — запусти пісню у YouTube Music, Spotify чи іншому плеєрі.",
                    "Лура керує плеєром, що вже відкритий на комп'ютері (медіа-клавіші), і відкриває сервіси за твоїм запитом."),
             "ru": ("Стриминг", "Найти песню или исполнителя…", "Сейчас играет на ПК", "Ничего не играет — запусти песню в YouTube Music, Spotify или другом плеере.",
                    "Лура управляет плеером, уже открытым на компьютере (медиа-клавиши), и открывает сервисы по твоему запросу."),
             "en": ("Streaming", "Find a song or artist…", "Now playing on this PC", "Nothing is playing — start a song in YouTube Music, Spotify or another player.",
                    "Lura controls the player already open on your computer (media keys) and opens streaming services for your query.")}
        t = L.get(self.owner.language, L["en"])
        self.stream_title.setText(t[0]); self.stream_query.setPlaceholderText(t[1]); self.sys_head.setText(t[2]); self._sys_idle = t[3]; self.sys_hint.setText(t[4])
        self.stream_button.setToolTip(t[0])
        self._paint_system()
    def _open_service(self, key):
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(self.MC.service_url(key, self.stream_query.text())))
    def _sys_key(self, action):
        self.sysmedia.key(action); QTimer.singleShot(700, self._refresh_system)
    def _refresh_system(self):
        import threading as _t
        def work():
            info = self.sysmedia.now_playing()
            self.signals.system_info.emit(info or {})
        _t.Thread(target=work, daemon=True).start()
    def _system_info(self, info):
        self._sys_info = info or None; self._paint_system()
    def _paint_system(self):
        i = getattr(self, "_sys_info", None)
        if i: self.sys_title.setText(i.get("title") or "—"); self.sys_artist.setText(" · ".join(x for x in (i.get("artist"), i.get("app")) if x))
        else: self.sys_title.setText("—"); self.sys_artist.setText(getattr(self, "_sys_idle", ""))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self._set_wide(self.width()>=640)
    def _set_wide(self,on):
        """Широка панель (звичайне вікно на весь екран): плеєр і плейлист — поруч, видно все одразу."""
        if on==self._wide or not hasattr(self,"playlist_page"): return
        self._wide=on
        if on:
            if self.pages.currentWidget() is self.playlist_page: self.pages.setCurrentWidget(self.now_page)
            self.pages.removeWidget(self.playlist_page); self.side_lay.addWidget(self.playlist_page)
            self.playlist_page.show(); self.side_host.show(); self.playlist_back.hide()
            eff=self._page_effects.get(self.playlist_page)
            if eff is not None: eff.setOpacity(1.0)
        else:
            self.side_lay.removeWidget(self.playlist_page); self.pages.addWidget(self.playlist_page); self.side_host.hide(); self.playlist_back.show()
    def show_page(self,name):
        if name=="playlist" and self._wide: return
        target={"now":self.now_page,"playlist":self.playlist_page,"search":self.search_page,"stream":self.stream_page}[name]
        self._sys_timer.start() if name == "stream" else self._sys_timer.stop()
        if name == "stream": self._refresh_system()
        if self.pages.currentWidget() is target:
            return
        if self._page_anim and self._page_anim.state()==QPropertyAnimation.State.Running:
            self._page_anim.stop()
            for effect in self._page_effects.values(): effect.setOpacity(1.0)
        effect=self._page_effects[target]; effect.setOpacity(0.0)
        self.pages.setCurrentWidget(target)
        self._page_anim=QPropertyAnimation(effect,b"opacity",self)
        self._page_anim.setDuration(260); self._page_anim.setStartValue(0.0); self._page_anim.setEndValue(1.0)
        self._page_anim.setEasingCurve(QEasingCurve.Type.OutCubic); self._page_anim.start()
        if name=="playlist": self._refresh_playlist()

    # ── кілька плейлистів: self.playlists = [{id,name,tracks}], self.tracks — треки АКТИВНОГО (той самий список-об'єкт)
    @property
    def lists_path(self): return USER_DATA / "playlists.json"
    def _active(self):
        return next((l for l in self.playlists if l["id"] == self.active_id), self.playlists[0])
    def _save_playlist(self):
        USER_DATA.mkdir(parents=True,exist_ok=True)
        data={"active":self.active_id,"lists":self.playlists}
        self.lists_path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")

    def load_playlist(self):
        def clean(rows): return [r for r in rows if isinstance(r,dict) and Path(r.get("path","")).is_file()]
        self.playlists=[]; self.active_id=""
        try:
            data=json.loads(self.lists_path.read_text("utf-8"))
            for l in data.get("lists",[]):
                if isinstance(l,dict): self.playlists.append({"id":str(l.get("id") or "pl"+str(len(self.playlists)+1)),"name":str(l.get("name") or _pt("new",self.owner.language)),"tracks":clean(l.get("tracks",[]))})
            self.active_id=str(data.get("active") or "")
        except Exception: pass
        if not self.playlists:             # перший запуск після оновлення: старий одинарний плейлист стає «Основним»
            try: old=clean(json.loads(self.playlist_path.read_text("utf-8")))
            except Exception: old=[]
            self.playlists=[{"id":"main","name":_pt("main",self.owner.language),"tracks":old}]; self.active_id="main"
        if not any(l["id"]==self.active_id for l in self.playlists): self.active_id=self.playlists[0]["id"]
        self.tracks=self._active()["tracks"]
        self._refresh_playlist_combo(); self._refresh_playlist()
        if self.tracks:
            self._show_track(0)
            for row in self.tracks:
                if not row.get("cover"): self._request_local_art(row)

    def find_playlist(self,query):
        q=str(query or "").strip().casefold()
        if not q: return None
        return (next((l for l in self.playlists if l["id"].casefold()==q or l["name"].casefold()==q),None)
                or next((l for l in self.playlists if q in l["name"].casefold()),None))

    def create_playlist(self,name):
        name=str(name or "").strip() or _pt("new",self.owner.language)
        if self.find_playlist(name) and self.find_playlist(name)["name"].casefold()==name.casefold(): return self.find_playlist(name)
        pl={"id":"pl"+hashlib.sha1((name+str(len(self.playlists))+str(id(self))).encode()).hexdigest()[:8],"name":name,"tracks":[]}
        self.playlists.append(pl); self._save_playlist(); self._refresh_playlist_combo(); return pl

    def switch_playlist(self,pl,keep_playing=True):
        if pl is None or pl["id"]==self.active_id: return
        self.active_id=pl["id"]; self.tracks=pl["tracks"]; self.index=-1
        if self.player and not keep_playing: self.player.stop()
        self._save_playlist(); self._refresh_playlist_combo(); self._refresh_playlist()
        if self.tracks: self._show_track(0)
        else: self.title.setText(tr("music_empty_title",self.owner.language)); self.artist.setText(tr("music_empty_subtitle",self.owner.language)); self._paint_placeholder()

    def rename_playlist(self,pl,name):
        name=str(name or "").strip()
        if pl and name: pl["name"]=name; self._save_playlist(); self._refresh_playlist_combo()

    def delete_playlist(self,pl):
        if pl is None or len(self.playlists)<=1: return False
        was=pl["id"]==self.active_id; self.playlists=[l for l in self.playlists if l["id"]!=pl["id"]]
        if was: self.active_id=""; self.switch_playlist(self.playlists[0],keep_playing=False)
        self._save_playlist(); self._refresh_playlist_combo(); return True

    def describe_playlists(self):
        return "\n".join(f"{'▶ ' if l['id']==self.active_id else '• '}{l['name']} ({len(l['tracks'])})" for l in self.playlists)

    def _refresh_playlist_combo(self):
        if not hasattr(self,"pl_combo"): return
        self.pl_combo.blockSignals(True); self.pl_combo.clear()
        for l in self.playlists: self.pl_combo.addItem(f"{l['name']}  ({len(l['tracks'])})",l["id"])
        self.pl_combo.setCurrentIndex(max(0,self.pl_combo.findData(self.active_id))); self.pl_combo.blockSignals(False)

    def _ui_new_playlist(self):
        name,ok=QInputDialog.getText(self,_pt("new",self.owner.language),_pt("name",self.owner.language))
        if ok and name.strip(): self.switch_playlist(self.create_playlist(name))
    def _ui_rename_playlist(self):
        pl=self._active(); name,ok=QInputDialog.getText(self,_pt("rename",self.owner.language),_pt("name",self.owner.language),text=pl["name"])
        if ok and name.strip(): self.rename_playlist(pl,name)
    def _ui_delete_playlist(self):
        pl=self._active()
        if len(self.playlists)<=1: QMessageBox.information(self,"Lura",_pt("last",self.owner.language)); return
        if QMessageBox.question(self,"Lura",_pt("delq",self.owner.language).format(n=pl["name"]))==QMessageBox.StandardButton.Yes: self.delete_playlist(pl)
    def _ui_pick_playlist(self,i):
        if 0<=i<len(self.playlists): self.switch_playlist(next((l for l in self.playlists if l["id"]==self.pl_combo.itemData(i)),None))

    def _transfer_track(self,index,pl,move=False):
        if not 0<=index<len(self.tracks) or pl is None or pl["id"]==self.active_id: return
        row=dict(self.tracks[index])
        if not any(Path(r["path"]).resolve()==Path(row["path"]).resolve() for r in pl["tracks"]): pl["tracks"].append(row)
        if move: self.remove_track(row["path"])
        else: self._save_playlist(); self._refresh_playlist_combo()

    def _image_bytes(self,path):
        try: return Path(path).read_bytes() if path and Path(path).is_file() else b""
        except Exception: return b""

    def _refresh_playlist(self):
        if not hasattr(self,"list"): return
        self.list.clear()
        for i,row in enumerate(self.tracks):
            item=QListWidgetItem(); item.setData(Qt.ItemDataRole.UserRole,row.get("path"))
            widget=_TrackRow(row.get("title") or Path(row["path"]).stem,row.get("artist") or Path(row["path"]).parent.name,self._image_bytes(row.get("cover")),removable=True)
            item.setSizeHint(widget.sizeHint())
            self.list.addItem(item)
            widget.remove_requested.connect(lambda _=False,p=row.get("path"):self.remove_track(p))
            self.list.setItemWidget(item,widget)
            self._bind_playlist_context_menu(widget,i)

    def _bind_playlist_context_menu(self,widget,index):
        # Item widgets cover the QListWidget viewport, so bind the context
        # menu to the row and its visible children to catch right-clicks
        # anywhere on a song row.
        for target in (widget,*widget.findChildren(QWidget)):
            target.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            target.customContextMenuRequested.connect(
                lambda point,n=index,w=target:self._playlist_context_menu(n,w.mapToGlobal(point)))

    def _playlist_context_menu(self,index,global_pos):
        if not 0<=index<len(self.tracks):return
        menu=QMenu(self)
        set_cover=menu.addAction(tr("music_choose_cover",self.owner.language))
        embedded=menu.addAction(tr("music_use_embedded_cover",self.owner.language))
        menu.addSeparator()
        others=[l for l in self.playlists if l["id"]!=self.active_id]; copy_acts={}; move_acts={}
        if others:
            cm=menu.addMenu(_pt("copy",self.owner.language)); mm=menu.addMenu(_pt("move",self.owner.language))
            for l in others: copy_acts[cm.addAction(l["name"])]=l; move_acts[mm.addAction(l["name"])]=l
            menu.addSeparator()
        remove=menu.addAction(tr("remove",self.owner.language))
        selected=menu.exec(global_pos)
        if selected in copy_acts: self._transfer_track(index,copy_acts[selected]); return
        if selected in move_acts: self._transfer_track(index,move_acts[selected],move=True); return
        if selected==set_cover:self._choose_track_cover(index)
        elif selected==embedded:self._reset_track_cover(index)
        elif selected==remove:self.remove_track(self.tracks[index]["path"])

    def _choose_track_cover(self,index):
        if not 0<=index<len(self.tracks):return
        image_path,_=QFileDialog.getOpenFileName(
            self,tr("music_choose_cover",self.owner.language),"",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if not image_path:return
        image=QImage(image_path)
        if image.isNull():return
        row=self.tracks[index]
        self.cover_dir.mkdir(parents=True,exist_ok=True)
        target=self.cover_dir/(hashlib.sha256(row["path"].encode()).hexdigest()+"-custom.png")
        if not image.save(str(target),"PNG"):return
        row["cover"]=str(target);self._save_playlist();self._refresh_playlist()
        if self.index==index:self._show_track(index)

    def _reset_track_cover(self,index):
        if not 0<=index<len(self.tracks):return
        row=self.tracks[index];row["cover"]="";self._save_playlist();self._refresh_playlist()
        if self.index==index:self._show_track(index)
        else:self._request_local_art(row)

    def _placeholder(self):
        pix=QPixmap(400,400); pix.fill(Qt.GlobalColor.transparent); p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g=QLinearGradient(0,0,400,400); g.setColorAt(0,QColor(255,255,255,45)); g.setColorAt(1,QColor(0,0,0,35)); p.setBrush(g); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(0,0,400,400,34,34)
        p.setPen(QPen(QColor(255,255,255,180),8)); p.drawEllipse(115,115,170,170); p.drawEllipse(155,155,90,90); p.end(); return pix

    def _paint_placeholder(self): self.art.setPixmap(self._placeholder().scaled(270,270,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation))

    def _show_track(self,index):
        if not 0<=index<len(self.tracks): return
        self.index=index; row=self.tracks[index]
        self.title.setText(row.get("title") or Path(row["path"]).stem); self.artist.setText(row.get("artist") or Path(row["path"]).parent.name)
        pix=QPixmap(row.get("cover","")) if row.get("cover") else QPixmap()
        if pix.isNull(): self._paint_placeholder(); self._request_local_art(row)
        else: self.art.setPixmap(pix.scaled(270,270,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation))

    def _request_local_art(self,row):
        path=row["path"]
        if path in self._artwork_requests:return
        self._artwork_requests.add(path)
        def work():
            result=""; title=""; artist=""
            try:
                from mutagen import File as AudioFile
                audio=AudioFile(path,easy=False)
                if audio:
                    tags=getattr(audio,"tags",None)
                    def tag_text(*keys):
                        if not tags:return ""
                        for key in keys:
                            value=tags.get(key)
                            if value is None:continue
                            value=getattr(value,"text",value)
                            if isinstance(value,(list,tuple)):value=value[0] if value else ""
                            value=str(value).strip()
                            if value:return value
                        return ""
                    title=tag_text("TIT2","©nam","title")
                    artist=tag_text("TPE1","©ART","artist")
                    # Embedded art is represented differently by ID3, MP4,
                    # FLAC and Ogg containers. Collect candidates from both
                    # container picture lists and tag values, then validate
                    # the bytes before storing them as a normalized PNG.
                    candidates=list(getattr(audio,"pictures",[]) or [])
                    if tags:
                        for tag in tags.values():
                            candidates.extend(tag if isinstance(tag,(list,tuple)) else [tag])
                    for candidate in candidates:
                        data=getattr(candidate,"data",None)
                        if data is None and isinstance(candidate,(bytes,bytearray,memoryview)):
                            data=bytes(candidate)
                        if not data:continue
                        image=QImage.fromData(bytes(data))
                        if image.isNull():continue
                        self.cover_dir.mkdir(parents=True,exist_ok=True)
                        target=self.cover_dir/(hashlib.sha256(path.encode()).hexdigest()+".png")
                        if image.save(str(target),"PNG"):result=str(target);break
            except Exception: pass
            # Downloads from browsers often have no embedded image or tags.
            # Infer an artist/title pair from common "Artist - Title" names.
            stem=Path(path).stem
            cleaned=re.sub(r"\s*[\[(].*?(?:official|lyrics|video|audio|visualizer|4k|hd).*?[\])]","",stem,flags=re.I)
            cleaned=re.sub(r"^\s*\d{1,3}[ ._-]+","",cleaned).replace("_"," ").strip(" .-_")
            if not title:
                if " - " in cleaned:
                    parsed_artist,parsed_title=cleaned.split(" - ",1)
                    artist=artist or parsed_artist.strip(); title=parsed_title.strip()
                else:title=cleaned
            row["title"]=title or row.get("title") or stem
            row["artist"]=artist or row.get("artist","")
            if not result:
                try:
                    # Search MusicBrainz using the parsed tags/name, then get
                    # the release's front cover from Cover Art Archive.
                    def lucene_quote(value):return '"'+str(value).replace("\\","\\\\").replace('"','\\"')+'"'
                    terms=[]
                    if title:terms.append("releasegroup:"+lucene_quote(title))
                    if artist:terms.append("artist:"+lucene_quote(artist))
                    mb_query=" AND ".join(terms) if terms else lucene_quote(cleaned)
                    mb_url="https://musicbrainz.org/ws/2/release-group/?"+urllib.parse.urlencode({"query":mb_query,"fmt":"json","limit":5})
                    mb_req=urllib.request.Request(mb_url,headers={"User-Agent":"Lura/3.0 (music artwork lookup)"})
                    with urllib.request.urlopen(mb_req,timeout=7) as r: groups=json.loads(r.read().decode()).get("release-groups",[])
                    match=next((item for item in groups if int(item.get("score",0))>=75),None)
                    if match:
                        cover_url="https://coverartarchive.org/release-group/"+urllib.parse.quote(match["id"],safe="")+"/front-500"
                        req=urllib.request.Request(cover_url,headers={"User-Agent":"Lura/3.0 (music artwork lookup)"})
                        with urllib.request.urlopen(req,timeout=8) as r:data=r.read()
                        image=QImage.fromData(data)
                        if not image.isNull():
                            self.cover_dir.mkdir(parents=True,exist_ok=True); target=self.cover_dir/(hashlib.sha256(path.encode()).hexdigest()+".png")
                            if image.save(str(target),"PNG"):result=str(target)
                except Exception:pass
            if not result:
                try:
                    # Broader store lookup is a fallback when the community
                    # archive has no image for the matching release group.
                    query_text=" ".join(x for x in (artist,title) if x) or cleaned
                    query=urllib.parse.urlencode({"term":query_text,"entity":"song","limit":10})
                    req=urllib.request.Request("https://itunes.apple.com/search?"+query,headers={"User-Agent":"Lura/3.0"})
                    with urllib.request.urlopen(req,timeout=5) as r: found=json.loads(r.read().decode()).get("results",[])
                    def words(value):return set(re.findall(r"\w+",str(value).casefold()))
                    wanted=words(" ".join(x for x in (artist,title) if x))
                    match=max((item for item in found if item.get("artworkUrl100")),
                              key=lambda item:len(wanted & words(" ".join(str(item.get(k,"")) for k in ("trackName","artistName","collectionName")))),default=None)
                    if match:
                        url=match["artworkUrl100"].replace("100x100bb","600x600bb")
                        with urllib.request.urlopen(url,timeout=7) as r: data=r.read()
                        image=QImage.fromData(data)
                        if not image.isNull():
                            self.cover_dir.mkdir(parents=True,exist_ok=True); target=self.cover_dir/(hashlib.sha256(path.encode()).hexdigest()+".png")
                            if image.save(str(target),"PNG"):result=str(target)
                        if not title:row["title"]=match.get("trackName",row.get("title",""))
                        if not artist:row["artist"]=match.get("artistName",row.get("artist",""))
                except Exception: pass
            self.signals.artwork_done.emit(path,result)
        threading.Thread(target=work,daemon=True).start()

    def _artwork_done(self,path,cover):
        self._artwork_requests.discard(path); row=next((r for r in self.tracks if r["path"]==path),None)
        # A lookup that started before the user chose a custom picture must
        # never replace their explicit selection when its worker completes.
        if row and cover and not str(row.get("cover","")).endswith("-custom.png"):
            row["cover"]=cover; self._save_playlist(); self._refresh_playlist()
            if self.index>=0 and self.tracks[self.index]["path"]==path: self._show_track(self.index)

    def add_tracks(self):
        paths,_=QFileDialog.getOpenFileNames(self,tr("add_music",self.owner.language),"","Audio (*.mp3 *.wav *.ogg *.flac *.m4a *.aac *.opus)")
        if paths:self.add_paths("\n".join(paths))

    def add_paths(self,paths,cover_path="",playlist=""):
        if str(playlist or "").strip():                      # «додай у плейлист X» — якщо такого немає, створюємо
            target=self.find_playlist(playlist) or self.create_playlist(playlist); self.switch_playlist(target)
        added=[];updated=False
        cover_source=Path(str(cover_path or "").strip().strip('"').strip("'")).expanduser() if cover_path else None
        cover_image=QImage(str(cover_source)) if cover_source and cover_source.is_file() else QImage()
        for raw in str(paths or "").splitlines():
            p=Path(raw.strip().strip('"').strip("'")).expanduser()
            if p.is_file() and p.suffix.casefold() in SUPPORTED_AUDIO:
                p=p.resolve();existing=next((r for r in self.tracks if Path(r["path"]).resolve()==p),None)
                if existing:
                    if cover_image.isNull():continue
                    row=existing
                else:
                    row={"path":str(p),"title":p.stem,"artist":"","cover":""};self.tracks.append(row)
                cover=""
                if not cover_image.isNull():
                    self.cover_dir.mkdir(parents=True,exist_ok=True)
                    target=self.cover_dir/(hashlib.sha256(str(p).encode()).hexdigest()+"-custom.png")
                    if cover_image.save(str(target),"PNG"):
                        cover=str(target)
                        if existing:updated=True
                row["cover"]=cover or row.get("cover","")
                if not existing:added.append(p.name)
        if added or updated:
            self._save_playlist(); self._refresh_playlist(); self._refresh_playlist_combo()
            if self.index<0:self._show_track(0)
            for row in self.tracks:
                if not row.get("cover"):self._request_local_art(row)
        if added:return "Added: "+", ".join(added)
        return "Cover updated." if updated else "No new audio files were added."

    def remove_track(self,path):
        i=next((i for i,r in enumerate(self.tracks) if r.get("path")==path),-1)
        if i<0:return
        if self.player and i==self.index:self.player.stop()
        self.tracks.pop(i); self.index=-1 if not self.tracks else min(i,len(self.tracks)-1); self._save_playlist(); self._refresh_playlist(); self._refresh_playlist_combo()
        if self.index>=0:self._show_track(self.index)

    def _read_json_url(self,url):
        request=urllib.request.Request(url,headers={"User-Agent":"Lura Music/3.0"})
        with urllib.request.urlopen(request,timeout=18) as response:return json.loads(response.read().decode("utf-8"))

    def search_catalog(self):
        query=self.query.text().strip()
        if not query:return
        self._search_debounce.stop()
        generation=self._search_generation
        if query.casefold()==self._last_requested_query.casefold():return
        self._last_requested_query=query
        self.search_results.clear(); self.api_hint.setText(tr("music_searching",self.owner.language)); self.search_go.setEnabled(False)
        def work():
            try:
                words=re.findall(r"[\w]+",query,flags=re.UNICODE)
                if not words:
                    self.signals.search_done.emit(generation,[],"");return
                # Search title, artist, tags, and descriptions. OR between each
                # token and field makes partial and broad queries useful too.
                words=words[:16]
                fields=("title","creator","subject","description")
                # Match complete indexed terms; do not turn each typed prefix
                # into a wildcard query that returns every title starting alike.
                clauses=" OR ".join(f'{field}:"{word}"' for word in words for field in fields)
                expression=f"mediatype:audio AND ({clauses})"
                rows=[]; seen=set(); page=1; page_size=100; result_limit=120
                with ThreadPoolExecutor(max_workers=8) as pool:
                    while page<=5 and len(rows)<result_limit:
                        params=[("q",expression),("fl[]","identifier"),("fl[]","title"),("fl[]","creator"),("fl[]","licenseurl"),
                                ("rows",str(page_size)),("page",str(page)),("output","json")]
                        data=self._read_json_url(ARCHIVE_API+"/advancedsearch.php?"+urllib.parse.urlencode(params))
                        docs=data.get("response",{}).get("docs",[])
                        if not docs:break
                        futures=[pool.submit(self._resolve_archive_item,doc) for doc in docs]
                        processed=0; batch=[]
                        for future in as_completed(futures):
                            processed+=1
                            item=future.result()
                            if item and item["id"] not in seen:
                                seen.add(item["id"]); rows.append(item); batch.append(item)
                            if len(batch)>=4 or processed%8==0:
                                self.signals.search_update.emit(generation,batch,processed,len(docs));batch=[]
                            if len(rows)>=result_limit:
                                for pending in futures:
                                    if not pending.done():pending.cancel()
                                break
                        if batch:self.signals.search_update.emit(generation,batch,processed,len(docs))
                        if len(docs)<page_size:break
                        page+=1
                self.signals.search_done.emit(generation,rows,"")
            except Exception as exc:self.signals.search_done.emit(generation,[],str(exc))
        threading.Thread(target=work,daemon=True).start()

    def on_search_text_changed(self,query):
        self._search_generation+=1
        self._last_requested_query=""
        self._search_debounce.stop()
        self._stop_preview(resume_main=True)
        if not query.strip():
            self.search_results.clear()
            self.api_hint.setText(tr("music_api_hint",self.owner.language))
            self.search_go.setEnabled(True)
            return
        self.api_hint.setText(tr("music_searching",self.owner.language))
        # Wait for a short typing pause, then search even a single typed letter.
        self._search_debounce.start()

    def _resolve_archive_item(self,doc):
        """Return a public, openly licensed audio file and its artwork."""
        identifier=str(doc.get("identifier") or "")
        if not identifier:return None
        try:
            record=self._read_json_url(ARCHIVE_API+"/metadata/"+urllib.parse.quote(identifier,safe=""))
            metadata=record.get("metadata") or {}
            license_url=metadata.get("licenseurl") or doc.get("licenseurl") or ""
            if isinstance(license_url,list):license_url=" ".join(map(str,license_url))
            license_text=str(license_url).casefold()
            if not ("creativecommons.org/licenses/" in license_text or "creativecommons.org/publicdomain/" in license_text):return None
            files=record.get("files") or []
            candidates=[]
            for entry in files:
                name=str(entry.get("name") or "")
                suffix=Path(name).suffix.casefold()
                if suffix not in SUPPORTED_AUDIO or name.startswith("__") or entry.get("private"):continue
                try:
                    size=int(entry.get("size") or 0)
                    if size > 160 * 1024 * 1024: continue
                except (TypeError, ValueError): pass
                priority={".mp3":0,".ogg":1,".flac":2,".wav":3,".m4a":4,".aac":5,".opus":6}.get(suffix,9)
                candidates.append((priority,name))
            if not candidates:return None
            filename=min(candidates)[1]
            creator=metadata.get("creator") or doc.get("creator") or ""
            title=metadata.get("title") or doc.get("title") or identifier
            if isinstance(creator,list):creator=", ".join(map(str,creator))
            if isinstance(title,list):title=str(title[0]) if title else identifier
            return {"id":identifier,"name":str(title),"artist_name":str(creator),"licenseurl":str(license_url),
                    "filename":filename,"download_url":ARCHIVE_API+"/download/"+urllib.parse.quote(identifier,safe="")+"/"+urllib.parse.quote(filename,safe="/"),
                    "image":ARCHIVE_API+"/services/img/"+urllib.parse.quote(identifier,safe="")}
        except Exception:
            return None

    def _search_done(self,generation,rows,error):
        if generation!=self._search_generation:return
        self.search_go.setEnabled(True); self.search_results.clear(); self.results=[]
        if error:self.api_hint.setText(tr("music_api_error",self.owner.language)+" "+error[:170]);return
        self.api_hint.setText(tr("music_results",self.owner.language).replace("{count}",str(len(rows))))
        self._append_catalog_rows(rows)

    def _search_update(self,generation,rows,processed,total):
        if generation!=self._search_generation:return
        self._append_catalog_rows(rows)
        self.api_hint.setText(tr("music_search_progress",self.owner.language).replace("{count}",str(len(self.results))))

    def _append_catalog_rows(self,rows):
        known={row.get("id") for row in self.results}
        for row in rows:
            if row.get("id") in known:continue
            known.add(row.get("id"));i=len(self.results);self.results.append(row)
            item=QListWidgetItem(); item.setData(Qt.ItemDataRole.UserRole,i)
            can_download=bool(row.get("download_url"))
            card=_TrackRow(row.get("name","—"),row.get("artist_name",""),b"",previewable=True)
            item.setSizeHint(card.sizeHint()); self.search_results.addItem(item)
            card.action.setEnabled(can_download); card.action.setToolTip(tr("music_download",self.owner.language) if can_download else tr("music_download_unavailable",self.owner.language))
            card.remove_requested.connect(lambda _=False,n=i:self.download_result(n))
            card.preview.setToolTip(tr("music_preview",self.owner.language))
            card.preview_requested.connect(lambda _=False,n=i:self.play_preview(n))
            self.search_results.setItemWidget(item,card)
            if row.get("image"):self._request_catalog_image(i,row["image"])

    def _request_catalog_image(self,index,url):
        if index in self._image_requests:return
        self._image_requests.add(index)
        def work():
            try:
                with urllib.request.urlopen(url,timeout=12) as r:data=r.read()
            except Exception:data=b""
            self.signals.image_done.emit(str(index),data)
        threading.Thread(target=work,daemon=True).start()

    def _image_done(self,index,data):
        n=int(index); self._image_requests.discard(n)
        if n>=len(self.results) or not data:return
        item=self.search_results.item(n); card=self.search_results.itemWidget(item)
        if card:card.cover.setPixmap(QPixmap.fromImage(QImage.fromData(data)).scaled(44,44,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation))
        self.results[n]["_cover_bytes"]=data

    def download_result(self,index):
        if not 0<=index<len(self.results):return
        track=self.results[index]
        if not track.get("download_url"):return
        card=self.search_results.itemWidget(self.search_results.item(index))
        if card:card.action.setEnabled(False)
        self.api_hint.setText(tr("music_downloading",self.owner.language))
        def work():
            path=""; error=""
            try:
                self.music_dir.mkdir(parents=True,exist_ok=True)
                safe="".join(c for c in (track.get("artist_name","")+" - "+track.get("name","track")) if c.isalnum() or c in " -_()")[:120].strip() or str(track.get("id"))
                ext=Path(track.get("filename","")).suffix.lower() or ".mp3"; target=self.music_dir/(safe+ext); n=2
                while target.exists():target=self.music_dir/f"{safe} ({n}){ext}";n+=1
                request=urllib.request.Request(track["download_url"],headers={"User-Agent":"Lura Music/3.0"})
                with urllib.request.urlopen(request,timeout=45) as response:target.write_bytes(response.read())
                if target.stat().st_size<1024:raise RuntimeError("Downloaded audio file is incomplete")
                path=str(target)
                cover=""
                image=track.get("_cover_bytes",b"")
                if not image and track.get("image"):
                    try:
                        with urllib.request.urlopen(track["image"],timeout=12) as response:image=response.read()
                    except Exception: image=b""
                if image:
                    self.cover_dir.mkdir(parents=True,exist_ok=True); cp=self.cover_dir/("archive-"+str(track.get("id"))+".jpg");cp.write_bytes(image);cover=str(cp)
                    track["_cover_bytes"]=image
                    track["_cover_path"]=cover
            except Exception as exc:error=str(exc)
            self.signals.download_done.emit(track,path,error)
        threading.Thread(target=work,daemon=True).start()

    def _download_done(self,track,path,error):
        if error:self.api_hint.setText(tr("music_download_error",self.owner.language)+" "+error[:150]);return
        if not path:return
        self.tracks.append({"path":path,"title":track.get("name",Path(path).stem),"artist":track.get("artist_name",""),"cover":track.get("_cover_path",""),"license":track.get("licenseurl","")})
        # Persist the catalog's cover alongside the downloaded file, even if the
        # image was still loading when the download button was pressed.
        image=track.get("_cover_bytes",b"")
        if not self.tracks[-1]["cover"] and image:
            self.cover_dir.mkdir(parents=True,exist_ok=True); cover=self.cover_dir/("archive-"+str(track.get("id"))+".jpg");cover.write_bytes(image);self.tracks[-1]["cover"]=str(cover)
        self._save_playlist();self._refresh_playlist();self.api_hint.setText(tr("music_download_added",self.owner.language).replace("{title}",track.get("name","")))
        if self.index<0:self._show_track(0)

    def play_preview(self,index):
        if not self.preview_player or not 0<=index<len(self.results):return
        if self._preview_index==index and self.preview_player.isPlaying():
            self._stop_preview(resume_main=True);return
        self._stop_preview(resume_main=False)
        self._resume_main_after_preview=bool(self.player and self.player.isPlaying())
        if self._resume_main_after_preview:self.player.pause()
        row=self.results[index]; self._preview_index=index
        self.preview_player.setSource(QUrl(row["download_url"]))
        self.preview_player.play()
        self.api_hint.setText(tr("music_preview_playing",self.owner.language).replace("{title}",row.get("name","")))

    def _preview_state_changed(self,state):
        if not QMediaPlayer:return
        if state==QMediaPlayer.PlaybackState.PlayingState:
            self.preview_timer.start(30_000)
        elif state==QMediaPlayer.PlaybackState.StoppedState and self._preview_index>=0:
            self._finish_preview()

    def _preview_position_changed(self,position):
        if position>=30_000 and self._preview_index>=0:
            self._finish_preview()

    def _finish_preview(self):
        self._stop_preview(resume_main=True)

    def _stop_preview(self,resume_main=False):
        self.preview_timer.stop()
        should_resume=bool(resume_main and self._resume_main_after_preview)
        self._preview_index=-1; self._resume_main_after_preview=False
        if self.preview_player and self.preview_player.playbackState()!=QMediaPlayer.PlaybackState.StoppedState:
            self.preview_player.stop()
        if should_resume and self.player:
            self.player.play()

    def play_matching(self,query="",playlist=""):
        if str(playlist or "").strip():
            target=self.find_playlist(playlist)
            if target is None: return _pt("none",self.owner.language)+str(playlist)+"\n"+self.describe_playlists()
            self.switch_playlist(target)
        elif str(query or "").strip() and not any(str(query).casefold().strip() in r.get("title","").casefold() or str(query).casefold().strip() in r.get("artist","").casefold() for r in self.tracks):
            for l in self.playlists:                          # у активному треку немає — шукаємо в інших плейлистах
                if any(str(query).casefold().strip() in r.get("title","").casefold() or str(query).casefold().strip() in r.get("artist","").casefold() for r in l["tracks"]): self.switch_playlist(l); break
        if not self.tracks:return _pt("empty",self.owner.language)
        q=query.casefold().strip(); ids=[i for i,r in enumerate(self.tracks) if not q or q in r.get("title","").casefold() or q in r.get("artist","").casefold()]
        if not ids:return f"No playlist track matches {query!r}."
        self.play_index(ids[0]);return "Playing "+self.tracks[ids[0]].get("title","")

    def play_index(self,index):
        if not self.player or not 0<=index<len(self.tracks):return
        self._stop_preview(resume_main=False)
        self._show_track(index);self.list.setCurrentRow(index);self.player.setSource(QUrl.fromLocalFile(self.tracks[index]["path"]));self.player.play();self.show_page("now")

    def play_or_pause(self):
        if not self.player:return
        if self.player.isPlaying():self.player.pause()
        elif self.index>=0:self.player.play()
        elif self.tracks:self.play_index(0)

    def update_play_button(self,state):
        playing=bool(QMediaPlayer and state==QMediaPlayer.PlaybackState.PlayingState)
        self.play_button.icon_name="pause" if playing else "play";self.play_button.update()

    def previous(self):
        if self.tracks:self.play_index((self.index-1)%len(self.tracks))

    def next(self):
        if self.tracks:self.play_index((self.index+1)%len(self.tracks))

    def pause(self):
        if self.player and self.player.isPlaying():self.player.pause()
        if self.preview_player and self.preview_player.isPlaying():self.preview_player.pause()

    def stop(self):
        if self.player:self.player.stop()
        self._stop_preview(resume_main=False)

    def _finish_seek(self):
        self._seeking=False
        if self.player:self.player.setPosition(self.seek.value())

    def update_position(self,value):
        if not self._seeking:self.seek.setValue(value)
        self.elapsed.setText(self._time(value))

    def update_duration(self,value):
        self.seek.setRange(0,value);self.duration.setText(self._time(value))

    @staticmethod
    def _time(ms):
        seconds=max(0,int(ms//1000));return f"{seconds//60}:{seconds%60:02d}"

    def on_media_status(self,status):
        if QMediaPlayer and status==QMediaPlayer.MediaStatus.EndOfMedia:self.next()
