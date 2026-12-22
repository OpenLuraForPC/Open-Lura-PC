"""Режим «Агент»: повідомлення як у ChatGPT/Claude — заголовки, списки, таблиці й блоки коду
з назвою мови, підсвіткою та кнопкою «Копіювати».

AgentBubble — окрема картка в чаті. Кожне повідомлення, написане в режимі агента, лишається таким і після
перемикання назад на «Спілкування» (прапорець agent зберігається в історії чату).
"""
from __future__ import annotations

import html as htmlmod
import re

from PyQt6.QtCore import QRegularExpression, Qt, QTimer
from PyQt6.QtCore import QPointF, QRectF, QSize
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QSyntaxHighlighter, QTextCharFormat, QTextDocument
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

_THEME = lambda: {"name": "dark", "fg": "#ffffff", "acc": "#ff5fa8"}      # підміняється з програми (set_theme_provider)
_FONT = None
_LANG = lambda: "uk"

TXT = {
    "uk": ("Копіювати", "Скопійовано", "код"),
    "ru": ("Копировать", "Скопировано", "код"),
    "en": ("Copy", "Copied", "code"),
}


def configure(theme_provider, font_factory, lang_provider):
    global _THEME, _FONT, _LANG
    _THEME, _FONT, _LANG = theme_provider, font_factory, lang_provider


def _t():
    return TXT.get(_LANG(), TXT["en"])


# ───────────────────────── розбір markdown на блоки
FENCE = re.compile(r"^[ \t]*```[ \t]*([\w+#.\-]*)[^\n]*\n(.*?)(?:^[ \t]*```[ \t]*$|\Z)", re.S | re.M)


def split_md(text: str):
    """[('text', str)] / [('code', lang, code)]. Незакритий блок (під час стрімінгу) вважається кодом."""
    out, pos = [], 0
    text = str(text or "").replace("\r\n", "\n")
    for m in FENCE.finditer(text):
        before = text[pos:m.start()]
        if before.strip():
            out.append(("text", before.strip("\n")))
        out.append(("code", (m.group(1) or "").lower(), m.group(2).rstrip("\n")))
        pos = m.end()
    rest = text[pos:]
    if rest.strip():
        out.append(("text", rest.strip("\n")))
    return out or [("text", "")]


def agent_html(text: str) -> str:
    """Підмножина markdown → HTML, який розуміє QLabel."""
    th = _THEME()
    dim = "#9aa0aa" if th.get("name") == "dark" else "#6b7280"
    line_col = "rgba(127,127,127,.55)"
    acc = th.get("acc", "#ff5fa8")
    q = QColor(acc)
    chip_bg = f"rgba({q.red()},{q.green()},{q.blue()},.18)"          # «виділене» слово — м'яка плашка кольору акценту
    chip_fg = q.lighter(135).name() if th.get("name") == "dark" else q.darker(125).name()
    strong = th.get("fg", "#ffffff")
    lines = htmlmod.escape(str(text or ""), quote=False).split("\n")
    out, i = [], 0

    def inline(s):
        s = re.sub(r"`([^`\n]+)`", rf'<span style="background-color:{chip_bg};color:{chip_fg};font-family:Cascadia Mono,Consolas,Menlo,monospace">&thinsp;\1&thinsp;</span>', s)
        s = re.sub(r"\*\*(.+?)\*\*", rf'<b style="color:{strong}">\1</b>', s)
        s = re.sub(r"__(.+?)__", rf'<b style="color:{strong}">\1</b>', s)
        s = re.sub(r"(?<![\*\w])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\*\w])", r"<i>\1</i>", s)
        s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s)
        s = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", rf'<a href="\2" style="color:{acc}">\1</a>', s)
        s = re.sub(r'(?<!["=>])(https?://[^\s<)]+)', rf'<a href="\1" style="color:{acc}">\1</a>', s)
        return s

    while i < len(lines):
        ln = lines[i]
        st = ln.strip()
        if not st:
            out.append('<div style="margin:0;font-size:6px">&nbsp;</div>')
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", st)
        if m:
            lvl = len(m.group(1))
            size = {1: 22, 2: 19, 3: 17}.get(lvl, 15)
            col = chip_fg if lvl <= 2 else strong
            out.append(f'<div style="margin-top:6px"><span style="font-size:{size}px;font-weight:700;color:{col}">{inline(m.group(2))}</span></div>')
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", st):
            out.append(f'<hr style="color:{line_col}">')
            i += 1
            continue
        if st.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", lines[i + 1]) and "-" in lines[i + 1]:
            rows = [st]
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append(lines[j].strip())
                j += 1
            cells = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
            html_rows = []
            for k, r in enumerate(rows):
                tag = "th" if k == 0 else "td"
                tds = "".join(f'<{tag} style="padding:4px 8px">{inline(c)}</{tag}>' for c in cells(r))
                html_rows.append(f"<tr>{tds}</tr>")
            out.append(f'<table border="1" cellspacing="0" cellpadding="3" style="border-color:{line_col}">{"".join(html_rows)}</table>')
            i = j
            continue
        m = re.match(r"^(\s*)([-*+])\s+(.*)$", ln)
        if m:
            pad = "&nbsp;" * (2 * (len(m.group(1)) // 2))
            out.append(f'{pad}<span style="color:{chip_fg}">•</span>&nbsp;{inline(m.group(3))}<br>')
            i += 1
            continue
        m = re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", ln)
        if m:
            pad = "&nbsp;" * (2 * (len(m.group(1)) // 2))
            out.append(f'{pad}<b style="color:{chip_fg}">{m.group(2)}.</b>&nbsp;{inline(m.group(3))}<br>')
            i += 1
            continue
        if st.startswith("&gt;"):
            out.append(f'<span style="color:{chip_fg}">▍</span><span style="color:{dim}">&nbsp;{inline(st[4:].strip())}</span><br>')
            i += 1
            continue
        out.append(inline(ln) + "<br>")
        i += 1
    h = "".join(out)
    return re.sub(r"(<br>)+$", "", h)


# ───────────────────────── підсвітка коду
KEYWORDS = (
    "and as assert async await break case catch class const continue def default del do elif else enum except export extends "
    "false finally fn for from func function go if implements import in interface is lambda let match mod namespace new nil none "
    "not null or package pass private protected pub public raise return self static struct super switch this throw true try type "
    "typeof use var void while with yield select insert update delete create table where join group order by limit values set "
    "int float double bool string char byte long short unsigned echo fi then done"
).split()


class _Highlighter(QSyntaxHighlighter):
    def __init__(self, doc, lang):
        super().__init__(doc)
        dark = _THEME().get("name") == "dark"
        c = dict(kw="#c792ea", st="#c3e88d", cm="#7f8c9a", nu="#f78c6c", fn="#82aaff") if dark else \
            dict(kw="#7b3fb2", st="#2e7d32", cm="#6b7785", nu="#c65d1e", fn="#1f5fbf")

        def fmt(col, bold=False, italic=False):
            f = QTextCharFormat()
            f.setForeground(QColor(col))
            if bold:
                f.setFontWeight(QFont.Weight.Bold)
            f.setFontItalic(italic)
            return f
        hashc = lang in ("py", "python", "sh", "bash", "shell", "zsh", "yaml", "yml", "toml", "ruby", "rb", "r", "ini", "")
        self.rules = [
            (QRegularExpression(r"\b[A-Za-z_]\w*(?=\()"), fmt(c["fn"])),
            (QRegularExpression(r"\b\d+(\.\d+)?\b"), fmt(c["nu"])),
            (QRegularExpression(r"\b(" + "|".join(KEYWORDS) + r")\b", QRegularExpression.PatternOption.CaseInsensitiveOption if lang == "sql" else QRegularExpression.PatternOption.NoPatternOption), fmt(c["kw"], True)),
            (QRegularExpression(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|`[^`]*`'), fmt(c["st"])),
        ]
        if hashc:
            self.rules.append((QRegularExpression(r"#[^\n]*"), fmt(c["cm"], italic=True)))
        if lang not in ("py", "python", "sh", "bash", "yaml", "yml"):
            self.rules.append((QRegularExpression(r"//[^\n]*"), fmt(c["cm"], italic=True)))
        if lang in ("sql", "lua", "hs"):
            self.rules.append((QRegularExpression(r"--[^\n]*"), fmt(c["cm"], italic=True)))

    def highlightBlock(self, text):
        for rx, f in self.rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), f)


def _icon(kind, color, size=16):
    """Іконка копіювання / галочки, намальована кодом (без зовнішніх файлів)."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    pen = QPen(QColor(color), 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "check":
        p.drawPolyline([QPointF(3.5, 8.5), QPointF(6.8, 11.8), QPointF(12.6, 4.8)])
    else:
        p.drawRoundedRect(QRectF(5.2, 5.2, 7.6, 8.4), 1.8, 1.8)
        p.drawPolyline([QPointF(3.4, 10.4), QPointF(3.4, 3.8), QPointF(3.4, 2.8), QPointF(4.4, 2.8), QPointF(9.6, 2.8)])
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class CodeBlock(QFrame):
    """Блок коду: мова зліва, «Копіювати» справа, під ними — код із підсвіткою."""

    def __init__(self, lang="", code=""):
        super().__init__()
        self.setObjectName("codeblock")
        self.lang = lang
        self.code = code
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QWidget()
        head.setObjectName("codehead")
        h = QHBoxLayout(head)
        h.setContentsMargins(12, 4, 6, 4)
        self.lang_label = QLabel(lang or _t()[2])
        self.btn = QPushButton(_t()[0])
        self.btn.setObjectName("copybtn")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setIconSize(QSize(15, 15))
        self.btn.setFixedHeight(26)
        self.btn.clicked.connect(self.copy)
        h.addWidget(self.lang_label)
        h.addStretch(1)
        h.addWidget(self.btn)
        v.addWidget(head)
        self.edit = QPlainTextEdit()
        self.edit.setReadOnly(True)
        self.edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.edit.setFrameShape(QFrame.Shape.NoFrame)
        self.edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        f = QFont()
        f.setFamilies(["Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono", "monospace"])
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setPointSizeF(10.5)
        self.edit.setFont(f)
        v.addWidget(self.edit)
        self.restyle()
        self.set_code(lang, code)

    def restyle(self):
        th = _THEME()
        dark = th.get("name") == "dark"
        bg = "rgba(0,0,0,.42)" if dark else "rgba(0,0,0,.06)"
        hb = "rgba(255,255,255,.08)" if dark else "rgba(0,0,0,.07)"
        fg = th.get("fg", "#ffffff")
        acc = th.get("acc", "#ff5fa8")
        dim = "#9aa0aa" if dark else "#6b7280"
        self._fg_icon = fg
        self.btn.setIcon(_icon("copy", fg))
        self.setStyleSheet(
            f"QFrame#codeblock{{background:{bg};border:1px solid rgba(127,127,127,.30);border-radius:12px}}"
            f"QWidget#codehead{{background:{hb};border-top-left-radius:11px;border-top-right-radius:11px;border:none}}"
            f"QLabel{{color:{dim};background:transparent;border:none;font-size:11px;font-weight:600}}"
            f"QPushButton#copybtn{{color:{fg};background:rgba(127,127,127,.12);border:1px solid rgba(127,127,127,.38);padding:0 11px 0 8px;font-size:11px;font-weight:650;border-radius:13px}}"
            f"QPushButton#copybtn:hover{{background:{acc};border-color:{acc};color:#ffffff}}"
            f"QPushButton#copybtn:pressed{{background:{acc};opacity:.8}}"
            f"QPlainTextEdit{{color:{fg};background:transparent;border:none;padding:8px 10px;selection-background-color:{acc};selection-color:#ffffff}}"
            f"QScrollBar:vertical{{width:8px;background:transparent;margin:2px}}QScrollBar::handle:vertical{{background:rgba(127,127,127,.45);border-radius:4px;min-height:24px}}"
            f"QScrollBar:horizontal{{height:8px;background:transparent;margin:2px}}QScrollBar::handle:horizontal{{background:rgba(127,127,127,.45);border-radius:4px;min-width:24px}}"
            f"QScrollBar::add-line,QScrollBar::sub-line{{width:0;height:0}}QScrollBar::add-page,QScrollBar::sub-page{{background:transparent}}")

    def set_code(self, lang, code):
        self.code = code
        if lang != self.lang or not hasattr(self, "_hl"):
            self.lang = lang
            self.lang_label.setText(lang or _t()[2])
            self._hl = _Highlighter(self.edit.document(), lang)
        if self.edit.toPlainText() != code:
            self.edit.setPlainText(code)
        lines = max(1, code.count("\n") + 1)
        lh = self.edit.fontMetrics().lineSpacing()
        self.edit.setFixedHeight(int(min(lines, 24) * lh + 32))

    def copy(self):
        QApplication.clipboard().setText(self.code)
        self.btn.setText(_t()[1])
        self.btn.setIcon(_icon("check", "#ffffff"))
        self.btn.setStyleSheet("QPushButton#copybtn{background:#2e9e5b;border-color:#2e9e5b;color:#ffffff}")
        def back():
            self.btn.setText(_t()[0])
            self.btn.setIcon(_icon("copy", getattr(self, "_fg_icon", "#ffffff")))
            self.btn.setStyleSheet("")
        QTimer.singleShot(1500, back)


class AgentBubble(QFrame):
    """Повідомлення Лури в режимі агента: блоки тексту й коду в одній картці."""

    def __init__(self):
        super().__init__()
        self.role = "lura"
        self.big = False
        self.raw_text = ""
        self.row = None
        self.is_agent = True
        self.setObjectName("agentbub")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 10, 14, 10)
        self.lay.setSpacing(8)
        self.parts = []          # [(kind, widget)]
        self.restyle()

    def restyle(self):
        th = _THEME()
        bg = th.get("bub", "rgba(255,255,255,24)")
        border = th.get("border", "rgba(255,255,255,70)")
        self.setStyleSheet(f"QFrame#agentbub{{background:{bg};border:1px solid {border};border-radius:17px}}")
        self._fg = th.get("fg", "#ffffff")
        for kind, w in self.parts:
            if kind == "code":
                w.restyle()
            else:
                w.setStyleSheet(f"color:{self._fg};background:transparent;border:none")

    def fit(self, avail):
        """Ширина картки облягає вміст: короткий текст — вузька бульбашка, код/таблиці — ширша (до avail)."""
        avail = max(160, int(avail))
        inner = avail - 30
        ideal = 0.0
        has_code = False
        for kind, w in self.parts:
            if kind == "code":
                has_code = True
                fm = w.edit.fontMetrics()
                longest = max((len(l.expandtabs(4)) for l in (w.code or " ").split("\n")), default=10)
                ideal = max(ideal, min(inner, fm.horizontalAdvance("M") * longest + 44))
            else:
                doc = QTextDocument()
                doc.setDefaultFont(w.font())
                doc.setHtml(getattr(w, "_h", ""))
                doc.setTextWidth(inner)
                ideal = max(ideal, doc.idealWidth())
        w_px = int(min(avail, max(220 if has_code else 64, ideal + 30 + 6)))
        if self.width() != w_px or self.maximumWidth() != w_px:
            self.setFixedWidth(w_px)

    def _new_text(self):
        lab = QLabel()
        f = QFont()
        f.setPixelSize(14)
        lab.setFont(f)
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setWordWrap(True)
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        lab.setOpenExternalLinks(True)
        lab.setStyleSheet(f"color:{getattr(self, '_fg', '#fff')};background:transparent;border:none")
        sp = lab.sizePolicy()
        sp.setHeightForWidth(True)
        lab.setSizePolicy(sp)
        pal = lab.palette()
        pal.setColor(pal.ColorRole.Highlight, QColor(_THEME().get("acc", "#ff5fa8")))
        pal.setColor(pal.ColorRole.HighlightedText, QColor("#ffffff"))
        lab.setPalette(pal)
        return lab

    def set_markdown(self, text):
        self.raw_text = str(text or "")
        blocks = split_md(self.raw_text)
        for i, blk in enumerate(blocks):
            kind = blk[0]
            if i < len(self.parts) and self.parts[i][0] == kind:
                w = self.parts[i][1]
            else:
                while len(self.parts) > i:                      # тип блока змінився — перебудовуємо хвіст
                    _k, old = self.parts.pop()
                    self.lay.removeWidget(old)
                    old.deleteLater()
                w = CodeBlock() if kind == "code" else self._new_text()
                self.lay.addWidget(w)
                self.parts.append((kind, w))
            if kind == "code":
                if w.code != blk[2] or w.lang != blk[1]:
                    w.set_code(blk[1], blk[2])
            else:
                h = agent_html(blk[1])
                if getattr(w, "_h", None) != h:
                    w._h = h
                    w.setText(h)
        while len(self.parts) > len(blocks):
            _k, old = self.parts.pop()
            self.lay.removeWidget(old)
            old.deleteLater()
        self.updateGeometry()
