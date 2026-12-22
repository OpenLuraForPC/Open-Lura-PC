#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
document_agent.py — агент документів Лури.

Відповідає за інструмент `document_agent` у lura.py:

    DocumentAgent(url, key, model, language=..., work_folder=...)
      .create(prompt)  -> dict   # створити документ / презентацію / таблицю
      .edit(source, instruction) -> dict   # відредагувати наявний файл

Що вміє:
  • визначити тип результату (docx / pptx / xlsx / pdf / md / html) за запитом;
  • зібрати реальні джерела з інтернету (DuckDuckGo → сторінки) і включити їх у документ;
  • підвантажити вільні зображення (Wikimedia Commons, CC0 / CC BY / public domain);
  • згенерувати структуру (план) → наповнити розділи окремими запитами
    (працює навіть на моделях з контекстом 8k);
  • зберегти результат як справжній Office-файл (перевіряється відкриттям);
  • відредагувати наявний docx / pptx / xlsx / текст, **не змінюючи оригінал**.

Жодних зовнішніх залежностей, крім python-docx / python-pptx / openpyxl / reportlab
(їх у Лури вже є; якщо немає — модуль працює як «документ у Markdown»).
"""
from __future__ import annotations

import html as htmlmod
import json
import re
import shutil
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lura_ai import (
    LLMClient, LLMError, backup_file, http_bytes, http_json, http_text, now_stamp,
    read_text_file, safe_filename, slugify, truncate, unique_path, validate_content, write_text_file,
)

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")

# ── розпізнавання типу результату ───────────────────────────────────────────
_TYPE_RULES: List[Tuple[str, str]] = [
    ("pptx", r"(презентац\w*|презентаци\w*|слайд\w*|pptx|powerpoint|presentation|slides?\b)"),
    ("xlsx", r"(таблиц\w*|таблиц\w*|excel|xlsx|spreadsheet|розрахунок|кошторис)"),
    ("pdf", r"(\bpdf\b)"),
    ("docx", r"(документ|звіт|report|доповід|стаття|лист| memorandum|docx|word)"),
    ("html", r"(html|веб-?сторінк\w*|лендинг)"),
    ("md", r"(markdown|\.md\b|нотатк\w*)"),
]


def detect_doc_type(prompt: str) -> str:
    """Визначає тип файлу за запитом (запасний варіант, якщо модель не вирішила)."""
    text = str(prompt or "").lower()
    for kind, pattern in _TYPE_RULES:
        if re.search(pattern, text, re.I):
            return kind
    return "docx"


# ── допоміжні функції для тексту ────────────────────────────────────────────
def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|head).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", raw)
    raw = htmlmod.unescape(re.sub(r"<[^>]+>", " ", raw))
    raw = re.sub(r"[ \t]+", " ", raw)
    return re.sub(r"\n\s*\n+", "\n", raw).strip()


def md_to_blocks(text: str) -> List[Dict[str, Any]]:
    """
    Розбирає Markdown у блоки документа:
    {"type": "h1|h2|h3|p|bullet|number|table|quote|code", "text": ..., "items": [...], "rows": [[...]]}
    """
    blocks: List[Dict[str, Any]] = []
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    buffer: List[str] = []

    def flush() -> None:
        if buffer:
            chunk = "\n".join(buffer).strip()
            if chunk:
                blocks.append({"type": "p", "text": chunk})
            buffer.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith("```"):
            flush()
            lang = stripped[3:].strip()
            code: List[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append({"type": "code", "text": "\n".join(code), "lang": lang})
            continue
        heading = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if heading:
            flush()
            blocks.append({"type": f"h{len(heading.group(1))}", "text": heading.group(2).strip()})
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            flush()
            rows: List[List[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not re.fullmatch(r"[\s:\-|]+", "|".join(cells)):
                    rows.append(cells)
                i += 1
            blocks.append({"type": "table", "rows": rows})
            continue
        if re.match(r"^([-*+]|\d+[.)])\s+", stripped):
            flush()
            items: List[str] = []
            while i < len(lines) and re.match(r"^([-*+]|\d+[.)])\s+", lines[i].strip()):
                items.append(re.sub(r"^([-*+]|\d+[.)])\s+", "", lines[i].strip()))
                i += 1
            blocks.append({"type": "bullet", "items": items})
            continue
        if stripped.startswith(">"):
            flush()
            quote: List[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip().lstrip(">").strip())
                i += 1
            blocks.append({"type": "quote", "text": " ".join(quote)})
            continue
        buffer.append(stripped)
        i += 1
    flush()
    return blocks


# ══════════════════════════════════════════════════════════════════════════════
#  Рендеринг
# ══════════════════════════════════════════════════════════════════════════════
def render_markdown(path: Path, title: str, blocks: Sequence[dict]) -> Path:
    lines = [f"# {title}", ""]
    for block in blocks:
        kind = block.get("type", "p")
        if kind in ("h1", "h2", "h3"):
            lines.append(f"{'#' * int(kind[1])} {block.get('text', '')}")
        elif kind == "bullet":
            lines.extend(f"- {item}" for item in block.get("items", []))
        elif kind == "number":
            lines.extend(f"{n}. {item}" for n, item in enumerate(block.get("items", []), 1))
        elif kind == "quote":
            lines.append(f"> {block.get('text', '')}")
        elif kind == "code":
            lines.extend([f"```{block.get('lang', '')}", str(block.get("text", "")), "```"])
        elif kind == "table":
            rows = block.get("rows") or []
            if rows:
                width = max(len(r) for r in rows)
                header = rows[0] + [""] * (width - len(rows[0]))
                lines.append("| " + " | ".join(header) + " |")
                lines.append("| " + " | ".join(["---"] * width) + " |")
                for row in rows[1:]:
                    lines.append("| " + " | ".join(list(row) + [""] * (width - len(row))) + " |")
        else:
            lines.append(str(block.get("text", "")))
        lines.append("")
    return write_text_file(path, "\n".join(lines).strip() + "\n")


def render_html(path: Path, title: str, blocks: Sequence[dict]) -> Path:
    body: List[str] = []
    for block in blocks:
        kind = block.get("type", "p")
        if kind in ("h1", "h2", "h3"):
            body.append(f"<h{kind[1]}>{htmlmod.escape(str(block.get('text', '')))}</h{kind[1]}>")
        elif kind == "bullet":
            body.append("<ul>" + "".join(f"<li>{htmlmod.escape(str(i))}</li>" for i in block.get("items", [])) + "</ul>")
        elif kind == "number":
            body.append("<ol>" + "".join(f"<li>{htmlmod.escape(str(i))}</li>" for i in block.get("items", [])) + "</ol>")
        elif kind == "quote":
            body.append(f"<blockquote>{htmlmod.escape(str(block.get('text', '')))}</blockquote>")
        elif kind == "code":
            body.append(f"<pre><code>{htmlmod.escape(str(block.get('text', '')))}</code></pre>")
        elif kind == "table":
            rows = block.get("rows") or []
            if rows:
                head = "".join(f"<th>{htmlmod.escape(str(c))}</th>" for c in rows[0])
                rest = "".join("<tr>" + "".join(f"<td>{htmlmod.escape(str(c))}</td>" for c in row) + "</tr>"
                               for row in rows[1:])
                body.append(f"<table><thead><tr>{head}</tr></thead><tbody>{rest}</tbody></table>")
        else:
            body.append(f"<p>{htmlmod.escape(str(block.get('text', '')))}</p>")
    doc = (f"<!DOCTYPE html>\n<html lang=\"uk\">\n<head>\n<meta charset=\"utf-8\">\n"
           f"<title>{htmlmod.escape(title)}</title>\n<style>\n"
           "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;max-width:860px;margin:40px auto;"
           "padding:0 22px;line-height:1.65;color:#1d2430;background:#fff}\n"
           "h1{font-size:30px;border-bottom:3px solid #d7688a;padding-bottom:10px}\n"
           "h2{font-size:23px;margin-top:32px;color:#2b3442}\n"
           "table{border-collapse:collapse;width:100%;margin:18px 0}\n"
           "th,td{border:1px solid #d8dee7;padding:8px 10px;text-align:left}\n"
           "th{background:#f2f5f9}\n"
           "blockquote{border-left:4px solid #d7688a;margin:16px 0;padding:6px 16px;color:#4a5568}\n"
           "pre{background:#f6f8fa;padding:14px;border-radius:8px;overflow:auto}\n"
           "</style>\n</head>\n<body>\n<h1>" + htmlmod.escape(title) + "</h1>\n"
           + "\n".join(body) + "\n</body>\n</html>\n")
    return write_text_file(path, doc)


def render_docx(path: Path, title: str, blocks: Sequence[dict], subtitle: str = "",
                images: Optional[Sequence[Path]] = None, meta: Optional[dict] = None) -> Path:
    """Справжній DOCX: стилі заголовків, списки, таблиці, зображення, колонтитул."""
    try:
        from docx import Document
        from docx.shared import Pt, Cm, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.enum.section import WD_SECTION
    except ImportError:
        return render_markdown(path.with_suffix(".md"), title, blocks)
    meta = meta or {}
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.0)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)

    accent = RGBColor(0x1F, 0x3A, 0x5F)
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title_p.add_run(title)
    run.font.size = Pt(26)
    run.font.bold = True
    run.font.color.rgb = accent
    if subtitle:
        sub_p = doc.add_paragraph()
        sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        srun = sub_p.add_run(subtitle)
        srun.font.size = Pt(12)
        srun.font.italic = True
        srun.font.color.rgb = RGBColor(0x60, 0x6A, 0x78)
    doc.add_paragraph()

    for block in blocks:
        kind = block.get("type", "p")
        if kind in ("h1", "h2", "h3"):
            level = int(kind[1])
            head = doc.add_heading(str(block.get("text", "")), level=level)
            for r in head.runs:
                r.font.color.rgb = accent
                r.font.name = "Calibri"
        elif kind == "bullet":
            for item in block.get("items", []):
                doc.add_paragraph(str(item), style="List Bullet")
        elif kind == "number":
            for item in block.get("items", []):
                doc.add_paragraph(str(item), style="List Number")
        elif kind == "quote":
            p = doc.add_paragraph()
            qrun = p.add_run(str(block.get("text", "")))
            qrun.font.italic = True
            qrun.font.size = Pt(12)
            qrun.font.color.rgb = RGBColor(0x44, 0x4E, 0x5C)
        elif kind == "code":
            p = doc.add_paragraph()
            crun = p.add_run(str(block.get("text", "")))
            crun.font.name = "Consolas"
            crun.font.size = Pt(9)
        elif kind == "table":
            rows = block.get("rows") or []
            if rows:
                width = max(len(r) for r in rows)
                table = doc.add_table(rows=len(rows), cols=width)
                table.style = "Light Grid Accent 1"
                for r_index, row in enumerate(rows):
                    for c_index in range(width):
                        value = str(row[c_index]) if c_index < len(row) else ""
                        cell = table.cell(r_index, c_index)
                        cell.text = value
                        if r_index == 0:
                            for pr in cell.paragraphs:
                                for rr in pr.runs:
                                    rr.font.bold = True
                doc.add_paragraph()
        elif kind == "image":
            img = Path(str(block.get("path", "")))
            if img.is_file():
                doc.add_picture(str(img), width=Cm(15.5))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                caption = str(block.get("caption") or "")
                if caption:
                    cp = doc.add_paragraph()
                    crun = cp.add_run(caption)
                    crun.font.size = Pt(9)
                    crun.font.italic = True
                    crun.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
                    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            doc.add_paragraph(str(block.get("text", "")))

    if images:
        for image in images:
            try:
                doc.add_picture(str(image), width=Cm(15.5))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            except Exception:
                continue

    footer = section.footer.paragraphs[0]
    footer.text = str(meta.get("footer") or "")
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in footer.runs:
        r.font.size = Pt(8)
        r.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
    doc.save(str(path))
    return path


def render_pdf(path: Path, title: str, blocks: Sequence[dict], subtitle: str = "",
               images: Optional[Sequence[Path]] = None) -> Path:
    """PDF через reportlab; якщо немає reportlab — DOCX замість PDF."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
    except ImportError:
        return render_docx(path.with_suffix(".docx"), title, blocks, subtitle, images)
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1x", parent=styles["Heading1"], fontSize=19, textColor=colors.HexColor("#1F3A5F"), spaceBefore=14)
    h2 = ParagraphStyle("H2x", parent=styles["Heading2"], fontSize=14, textColor=colors.HexColor("#2B3442"), spaceBefore=10)
    body = ParagraphStyle("Bodyx", parent=styles["BodyText"], fontSize=10.5, leading=15, spaceAfter=7)
    doc = SimpleDocTemplate(str(path), pagesize=A4, topMargin=1.9 * cm, bottomMargin=1.7 * cm,
                            leftMargin=2.1 * cm, rightMargin=1.9 * cm)
    story: List[Any] = [Paragraph(htmlmod.escape(title), styles["Title"])]
    if subtitle:
        story.append(Paragraph(htmlmod.escape(subtitle), styles["Italic"]))
    story.append(Spacer(1, 10))
    for block in blocks:
        kind = block.get("type", "p")
        text = htmlmod.escape(str(block.get("text", "")))
        if kind == "h1":
            story.append(Paragraph(text, h1))
        elif kind in ("h2", "h3"):
            story.append(Paragraph(text, h2))
        elif kind == "bullet":
            for item in block.get("items", []):
                story.append(Paragraph("• " + htmlmod.escape(str(item)), body))
        elif kind == "number":
            for n, item in enumerate(block.get("items", []), 1):
                story.append(Paragraph(f"{n}. " + htmlmod.escape(str(item)), body))
        elif kind == "quote":
            story.append(Paragraph("<i>" + text + "</i>", body))
        elif kind == "code":
            story.append(Paragraph(htmlmod.escape(str(block.get("text", ""))).replace("\n", "<br/>"),
                                   ParagraphStyle("code", parent=body, fontName="Courier", fontSize=8.5)))
        elif kind == "table":
            rows = block.get("rows") or []
            if rows:
                data = [[htmlmod.escape(str(c)) for c in row] for row in rows]
                table = Table(data, repeatRows=1)
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EDF4")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C4CDD9")),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                story.append(table)
                story.append(Spacer(1, 8))
        elif kind == "image":
            img = Path(str(block.get("path", "")))
            if img.is_file():
                try:
                    story.append(RLImage(str(img), width=14 * cm, height=8.5 * cm, kind="proportional"))
                    story.append(Spacer(1, 8))
                except Exception:
                    continue
        else:
            story.append(Paragraph(text, body))
    for image in images or []:
        try:
            story.append(RLImage(str(image), width=14 * cm, height=8.5 * cm, kind="proportional"))
            story.append(Spacer(1, 8))
        except Exception:
            continue
    doc.build(story)
    return path


def render_xlsx(path: Path, sheets: Sequence[dict], title: str = "") -> Path:
    """XLSX: заголовки, заливка, автофільтр, закріплення, ширини, форматування чисел."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    header_fill = PatternFill("solid", fgColor="1F3A5F")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    title_font = Font(bold=True, size=14, color="1F3A5F")
    thin = Side(style="thin", color="D8DEE7")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    first = True
    for sheet in sheets:
        name = safe_filename(str(sheet.get("name") or "Sheet1"), default="Sheet1", default_ext="")
        name = (name[:31] or "Sheet1")
        ws = wb.create_sheet(title=name)
        headers = [str(h) for h in (sheet.get("headers") or [])]
        rows = sheet.get("rows") or []
        if title and first:
            ws.cell(row=1, column=1, value=str(title)).font = title_font
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, len(headers)))
            start = 3
        else:
            start = 1
        if headers:
            for c_index, header in enumerate(headers, 1):
                cell = ws.cell(row=start, column=c_index, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border
            for r_index, row in enumerate(rows, start + 1):
                for c_index in range(1, len(headers) + 1):
                    value = row[c_index - 1] if c_index - 1 < len(row) else None
                    cell = ws.cell(row=r_index, column=c_index, value=value)
                    cell.border = border
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
                    if r_index % 2 == 0:
                        cell.fill = PatternFill("solid", fgColor="F5F8FC")
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        cell.number_format = "#,##0.##" if isinstance(value, float) else "#,##0"
            ws.freeze_panes = ws.cell(row=start + 1, column=1)
            if headers:
                ws.auto_filter.ref = (f"A{start}:{get_column_letter(len(headers))}"
                                      f"{start + len(rows)}")
            for c_index, header in enumerate(headers, 1):
                longest = max([len(str(header))] + [len(str(r[c_index - 1])) for r in rows
                                                    if c_index - 1 < len(r) and r[c_index - 1] is not None] or [10])
                ws.column_dimensions[get_column_letter(c_index)].width = min(max(12, longest + 3), 60)
            ws.row_dimensions[start].height = 24
        first = False
    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")
    wb.save(str(path))
    return path


def render_pptx(path: Path, title: str, slides: Sequence[dict], subtitle: str = "",
                theme: Optional[dict] = None, images: Optional[Sequence[Path]] = None,
                meta: Optional[dict] = None) -> Path:
    """PPTX 16:9 з нормальним дизайном: титульний слайд, різні макети, нотатки."""
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

    theme = theme or {}
    bg = str(theme.get("background") or "#FFFFFF")
    fg = str(theme.get("text") or "#1B2430")
    accent = str(theme.get("accent") or "#D7688A")
    accent2 = str(theme.get("accent2") or "#3E7CB1")

    def rgb(value: str) -> RGBColor:
        value = str(value).lstrip("#")
        if len(value) == 3:
            value = "".join(ch * 2 for ch in value)
        try:
            return RGBColor(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
        except Exception:
            return RGBColor(0x1B, 0x24, 0x30)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    def add_slide():
        slide = prs.slides.add_slide(blank)
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = rgb(bg)
        return slide

    def textbox(slide, left, top, width, height, text, size=18, bold=False,
                color=None, align=PP_ALIGN.LEFT, italic=False, line_spacing=1.15):
        box = slide.shapes.add_textbox(left, top, width, height)
        frame = box.text_frame
        frame.word_wrap = True
        para = frame.paragraphs[0]
        para.alignment = align
        run = para.add_run()
        run.text = str(text)
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = rgb(color or fg)
        run.font.name = theme.get("font") or "Calibri"
        para.line_spacing = line_spacing
        return box

    def rect(slide, left, top, width, height, color):
        from pptx.enum.shapes import MSO_SHAPE
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb(color)
        shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    # ── титульний слайд
    slide = add_slide()
    rect(slide, Inches(0), Inches(0), Inches(13.333), Inches(0.28), accent)
    textbox(slide, Inches(0.9), Inches(2.1), Inches(11.5), Inches(1.6), title,
            size=40 if len(title) < 60 else 32, bold=True)
    rect(slide, Inches(0.9), Inches(3.75), Inches(2.1), Inches(0.09), accent)
    if subtitle:
        textbox(slide, Inches(0.9), Inches(4.05), Inches(11.0), Inches(1.0), subtitle,
                size=17, color=accent2)
    author = (meta or {}).get("author") or ""
    if author:
        textbox(slide, Inches(0.9), Inches(6.3), Inches(8.0), Inches(0.5), author, size=12,
                color="#7A8494")

    # ── контентні слайди
    image_pool = list(images or [])
    for item in slides:
        slide = add_slide()
        layout = str(item.get("layout") or "bullets").lower()
        slide_title = str(item.get("title") or "").strip()
        points = [str(p) for p in (item.get("points") or []) if str(p).strip()]
        notes = str(item.get("notes") or "").strip()

        if layout == "section":
            rect(slide, Inches(0), Inches(0), Inches(13.333), Inches(7.5), accent)
            textbox(slide, Inches(1.0), Inches(2.8), Inches(11.3), Inches(1.6), slide_title,
                    size=36, bold=True, color="#FFFFFF", align=PP_ALIGN.CENTER)
            if points:
                textbox(slide, Inches(1.0), Inches(4.5), Inches(11.3), Inches(1.0),
                        points[0], size=16, color="#F3E7EC", align=PP_ALIGN.CENTER)
        elif layout == "image" and image_pool:
            picture = slide.shapes.add_picture(str(image_pool.pop(0)), Inches(6.9), Inches(1.35),
                                               width=Inches(5.9))
            textbox(slide, Inches(0.85), Inches(1.3), Inches(5.7), Inches(1.0), slide_title,
                    size=27, bold=True)
            rect(slide, Inches(0.85), Inches(2.28), Inches(1.5), Inches(0.07), accent)
            body = "\n".join(f"• {p}" for p in points) or "—"
            textbox(slide, Inches(0.85), Inches(2.6), Inches(5.7), Inches(4.0), body, size=16)
        else:
            textbox(slide, Inches(0.85), Inches(0.62), Inches(11.6), Inches(0.95), slide_title,
                    size=27, bold=True)
            rect(slide, Inches(0.85), Inches(1.55), Inches(1.5), Inches(0.07), accent)
            table = item.get("table")
            chart = item.get("chart")
            columns = item.get("columns")
            if table and isinstance(table, dict):
                headers = [str(h) for h in (table.get("headers") or [])]
                rows = table.get("rows") or []
                n_rows = len(rows) + 1
                n_cols = max([len(headers)] + [len(r) for r in rows] or [1])
                shape = slide.shapes.add_table(n_rows, n_cols, Inches(0.85), Inches(1.95),
                                               Inches(11.6), Inches(0.5 * n_rows))
                tbl = shape.table
                for c_index in range(n_cols):
                    tbl.columns[c_index].width = Emu(int(Inches(11.6) / n_cols))
                for c_index, header in enumerate(headers):
                    cell = tbl.cell(0, c_index)
                    cell.text = header
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = rgb(accent)
                    for para in cell.text_frame.paragraphs:
                        for run in para.runs:
                            run.font.bold = True
                            run.font.size = Pt(13)
                            run.font.color.rgb = rgb("#FFFFFF")
                for r_index, row in enumerate(rows, 1):
                    for c_index in range(n_cols):
                        value = str(row[c_index]) if c_index < len(row) else ""
                        cell = tbl.cell(r_index, c_index)
                        cell.text = value
                        for para in cell.text_frame.paragraphs:
                            for run in para.runs:
                                run.font.size = Pt(12)
            elif chart and isinstance(chart, dict):
                categories = [str(c) for c in (chart.get("categories") or [])]
                values = []
                for value in (chart.get("values") or []):
                    try:
                        values.append(float(str(value).replace(",", ".").replace("%", "")))
                    except Exception:
                        values.append(0.0)
                if categories and values:
                    from pptx.chart.data import CategoryChartData
                    from pptx.enum.chart import XL_CHART_TYPE
                    data = CategoryChartData()
                    data.categories = categories
                    data.add_series(str(chart.get("name") or "Значення"), values)
                    frame = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.85),
                                                   Inches(1.95), Inches(11.6), Inches(4.6), data)
                    chart_obj = frame.chart
                    chart_obj.has_legend = False
                    try:
                        series = chart_obj.series[0]
                        series.format.fill.solid()
                        series.format.fill.fore_color.rgb = rgb(accent)
                    except Exception:
                        pass
            elif columns and len(columns) >= 2:
                col_w = 11.6 / len(columns)
                for c_index, column in enumerate(columns[:3]):
                    items = column.get("items") if isinstance(column, dict) else column
                    items = [str(i) for i in (items or [])]
                    textbox(slide, Inches(0.85 + c_index * col_w), Inches(1.95),
                            Inches(col_w - 0.35), Inches(0.6),
                            str(column.get("title", "") if isinstance(column, dict) else ""),
                            size=17, bold=True, color=accent2)
                    textbox(slide, Inches(0.85 + c_index * col_w), Inches(2.55),
                            Inches(col_w - 0.35), Inches(3.9),
                            "\n".join(f"• {i}" for i in items), size=15)
            else:
                size = 20 if len(points) <= 4 else (17 if len(points) <= 7 else 15)
                textbox(slide, Inches(0.95), Inches(1.95), Inches(11.3), Inches(4.8),
                        "\n".join(f"• {p}" for p in points) or "—", size=size, line_spacing=1.25)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes

    prs.save(str(path))
    return path


# ══════════════════════════════════════════════════════════════════════════════
#  Агент
# ══════════════════════════════════════════════════════════════════════════════
class DocumentAgent:
    """
    Створює та редагує документи.

    Сумісність із lura.py:
        DocumentAgent(url, key, model, language="uk", work_folder="...")
    """

    def __init__(self, url: str = "", key: str = "", model: str = "",
                 language: str = "uk", work_folder: Optional[str] = None,
                 output_dir: Optional[str] = None, kind: str = "openai",
                 timeout: int = 300, research: bool = True, use_images: bool = True,
                 client: Optional[LLMClient] = None, logger=None, chunk_chars: int = 6000):
        self.language = language or "uk"
        self.chunk_chars = int(chunk_chars or 6000)
        self.rich = True            # нотатки доповідача тощо (для локальних моделей main вимикає)
        self.work_folder = Path(work_folder or (Path.home() / ".lura" / "workspace" / "agent"))
        self.output_dir = Path(output_dir) if output_dir else self.work_folder.parent
        self.work_folder.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.research_enabled = bool(research)
        self.use_images = bool(use_images)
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

    # ── головний вхід ───────────────────────────────────────────────────────
    def create(self, prompt: str, filename: str = "", doc_type: str = "",
               sources: Optional[Sequence[dict]] = None,
               use_images: Optional[bool] = None) -> Dict[str, Any]:
        prompt = str(prompt or "").strip()
        if not prompt:
            return {"status": "ERROR", "error": "Порожній запит"}
        try:
            plan = self._plan(prompt, doc_type)
            self._outline_text = "; ".join(str(x.get("heading", "")) for x in (plan.get("sections") or []) if isinstance(x, dict)) if isinstance(plan, dict) else ""
            # Якщо тип задано явно (виклик з інструмента) — він головніший за план моделі.
            kind = str(doc_type or "").lower().strip()
            if kind not in ("docx", "pptx", "xlsx", "pdf", "md", "html"):
                kind = str(plan.get("doc_type") or "").lower().strip()
            if kind not in ("docx", "pptx", "xlsx", "pdf", "md", "html"):
                kind = detect_doc_type(prompt)
            title = str(plan.get("title") or plan.get("name") or "Документ").strip()
            subtitle = str(plan.get("subtitle") or "").strip()
            summary = str(plan.get("summary") or "").strip()

            collected = list(sources or [])
            if not collected and self.research_enabled:
                collected = self._research(prompt, plan.get("research_queries") or [])
            images: List[Path] = []
            if (use_images if use_images is not None else self.use_images) and kind in ("docx", "pptx", "pdf"):
                images = self._images(title, plan.get("image_query") or title)

            if kind == "pptx":
                result = self._build_presentation(prompt, plan, title, subtitle, images, collected)
            elif kind == "xlsx":
                result = self._build_spreadsheet(prompt, plan, title, collected)
            elif kind == "pdf":
                result = self._build_document(prompt, plan, title, subtitle, images, collected, "pdf")
            elif kind == "md":
                result = self._build_document(prompt, plan, title, subtitle, images, collected, "md")
            elif kind == "html":
                result = self._build_document(prompt, plan, title, subtitle, images, collected, "html")
            else:
                result = self._build_document(prompt, plan, title, subtitle, images, collected, "docx")

            out_path = result.get("path")
            if filename and out_path:
                wanted = unique_path(self.output_dir, safe_filename(filename, default="document"))
                try:
                    shutil.move(str(out_path), str(wanted))
                    result["path"] = str(wanted)
                    out_path = wanted
                except Exception:
                    pass
            result.update({
                "status": "SUCCESS",
                "action": "created",
                "type": kind,
                "title": title,
                "summary": summary or result.get("summary", ""),
                "sources": [{"url": s.get("url", ""), "title": s.get("title", "")} for s in collected],
                "images": [str(p) for p in images],
            })
            return result
        except LLMError as ex:
            return {"status": "ERROR", "error": str(ex)}
        except Exception as ex:  # noqa: BLE001
            return {"status": "ERROR", "error": f"{type(ex).__name__}: {ex}"}

    # ── планування ─────────────────────────────────────────────────────────
    def _plan(self, prompt: str, doc_type: str = "") -> Dict[str, Any]:
        system = (
            "Ти — професійний аналітик і редактор. Ти плануєш документ, презентацію чи таблицю. "
            "Відповідай ТІЛЬКИ JSON без пояснень. Мова текстів — " + self._lang() + "."
        )
        user = (
            "Склади план результату за завданням. Обери тип файлу: docx, pptx, xlsx, pdf, md або html.\n"
            'Формат JSON: {"doc_type": "docx|pptx|xlsx|pdf|md|html",'
            ' "title": "назва", "subtitle": "підзаголовок або короткий опис",'
            ' "summary": "1-2 речення про зміст",'
            ' "audience": "для кого",'
            ' "sections": [{"heading": "заголовок розділу", "points": ["теза", "теза"]}],'
            ' "slides": [{"title": "заголовок слайда", "points": ["пункт"], "notes": "нотатки",'
            ' "layout": "bullets|columns|section|image|table|chart"}],'
            ' "sheets": [{"name": "назва аркуша", "headers": ["колонка"], "rows": [["значення"]]}],'
            ' "research_queries": ["пошуковий запит"], "image_query": "англійський опис зображення"}\n'
            "Вимоги до якості: структура має розкривати тему послідовно (вступ → основна частина → висновки/дії); "
            "кожен розділ — окрема думка без повторів; 4-6 конкретних тез на розділ (факти, приклади, причини й наслідки, терміни); "
            "для слайдів — різні layout (не лише bullets), короткі пункти до 14 слів і обов'язкові нотатки доповідача (2-3 речення). "
            "Якщо користувач вказав кількість слайдів/сторінок/розділів/слів — дотримуйся її точно.\n"
            f"Кількість розділів: 4-8. Кількість слайдів: 8-12 (титульний, зміст за потреби, основні, підсумок). Аркушів: 1-3.\n"
            + (f"Тип файлу, який потрібен: {doc_type}\n" if doc_type else "")
            + "Завдання:\n" + prompt
        )
        data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                     hint='{"doc_type": str, "title": str, "subtitle": str, '
                                          '"summary": str, "sections": [{"heading": str, "points": [str]}], '
                                          '"slides": [{"title": str, "points": [str]}], '
                                          '"sheets": [{"name": str, "headers": [str], "rows": [[str]]}]}')
        return data if isinstance(data, dict) else {}

    # ── документ ───────────────────────────────────────────────────────────
    def _build_document(self, prompt: str, plan: Dict[str, Any], title: str, subtitle: str,
                        images: List[Path], sources: List[dict], kind: str) -> Dict[str, Any]:
        sections = plan.get("sections") or []
        blocks: List[dict] = []
        if not isinstance(sections, list):
            sections = []
        sections = [s for s in sections if isinstance(s, dict)][:12]

        digest = self._sources_digest(sources)
        for index, section in enumerate(sections, 1):
            heading = str(section.get("heading") or f"Розділ {index}").strip()
            points = [str(p) for p in (section.get("points") or []) if str(p).strip()]
            content = self._write_section(heading, points, prompt, title, digest, index)
            level = "h2"
            blocks.append({"type": level, "text": heading})
            if content:
                blocks.append({"type": "p", "text": content})
            if points:
                blocks.append({"type": "bullet", "items": points})
        if not blocks:
            blocks.append({"type": "p", "text": str(plan.get("summary") or prompt)})
        if sources:
            blocks.append({"type": "h2", "text": "Джерела"})
            for source in sources[:12]:
                label = f"{source.get('title') or source.get('url', '')} — {source.get('url', '')}".strip(" —")
                blocks.append({"type": "bullet", "items": [label]})

        base = safe_filename(title, default="document")
        if kind == "pdf":
            path = unique_path(self.output_dir, Path(base).stem + ".pdf")
            render_pdf(path, title, blocks, subtitle, images)
        elif kind == "html":
            path = unique_path(self.output_dir, Path(base).stem + ".html")
            render_html(path, title, blocks)
        elif kind == "md":
            path = unique_path(self.output_dir, Path(base).stem + ".md")
            render_markdown(path, title, blocks)
        else:
            path = unique_path(self.output_dir, Path(base).stem + ".docx")
            render_docx(path, title, blocks, subtitle, images,
                        meta={"footer": f"{title} · {self._lang()}"})
        return {"path": str(path), "file": file_info(path), "sections": len(sections),
                "words": sum(len(str(b.get("text", "")) + " ".join(b.get("items", []))) for b in blocks)}

    def _write_section(self, heading: str, points: List[str], prompt: str, title: str,
                       digest: str, index: int) -> str:
        system = ("Ти — професійний автор і редактор. Пиши конкретно, по суті, живою грамотною мовою, без води, канцеляризмів і вигаданих фактів. "
                  "Кожен абзац має нову думку: пояснення, приклад, порівняння, причина й наслідок. "
                  "Якщо є джерела — спирайся на них і не вигадуй цифри. "
                  f"Мова тексту — {self._lang()}.")
        user = (
            f"Документ: «{title}». Розділ {index}: «{heading}».\n"
            f"Завдання користувача: {truncate(prompt, 1200)}\n"
            + (f"Тезиси розділу: {'; '.join(points)}\n" if points else "")
            + (f"Матеріали з джерел (використовуй факти звідси):\n{truncate(digest, 4000)}\n" if digest else "")
            + (f"Інші розділи документа (не повторюй їх): {truncate(getattr(self, '_outline_text', ''), 500)}\n" if getattr(self, "_outline_text", "") else "")
            + "Напиши текст розділу: 3-5 змістовних абзаців (близько 200-400 слів), абзаци розділяй порожнім рядком. "
              "Почни одразу з суті — без заголовка, без фраз на кшталт «У цьому розділі», без маркованих списків і без підсумкової води."
        )
        try:
            return self.client.chat([{"role": "user", "content": user}], system=system,
                                    temperature=0.5).strip()
        except LLMError as ex:
            self._log(f"[document_agent] розділ «{heading}» не згенеровано: {ex}")
            return ""

    # ── презентація ────────────────────────────────────────────────────────
    def _build_presentation(self, prompt: str, plan: Dict[str, Any], title: str,
                            subtitle: str, images: List[Path],
                            sources: List[dict]) -> Dict[str, Any]:
        slides = plan.get("slides") or []
        if not isinstance(slides, list):
            slides = []
        slides = [s for s in slides if isinstance(s, dict)][:16]
        if not slides:
            slides = self._slides_fallback(prompt, title)
        digest = self._sources_digest(sources)
        finished: List[dict] = []
        for index, slide in enumerate(slides, 1):
            slide_title = str(slide.get("title") or "").strip() or f"Слайд {index}"
            points = [str(p) for p in (slide.get("points") or []) if str(p).strip()]
            notes = str(slide.get("notes") or "").strip()
            layout = str(slide.get("layout") or "bullets")
            if len(points) <= 2 and layout in ("bullets", "columns"):
                extra = self._slide_points(slide_title, prompt, title, digest)
                points = points + [p for p in extra if p not in points]
            if not notes and getattr(self, "rich", True) and points:        # нотатки доповідача (для локальних моделей вимкнено — довго)
                notes = self._slide_notes(slide_title, points, prompt, title)
            finished.append({"title": slide_title, "points": points[:7], "notes": notes,
                             "layout": layout, "table": slide.get("table"),
                             "chart": slide.get("chart"), "columns": slide.get("columns")})
        if sources and not any(s.get("notes") for s in finished):
            finished[0]["notes"] = (finished[0].get("notes", "") +
                                    "\nДжерела: " + ", ".join(s.get("url", "") for s in sources[:8])).strip()
        theme = plan.get("theme") if isinstance(plan.get("theme"), dict) else {}
        path = unique_path(self.output_dir, Path(safe_filename(title, default="presentation")).stem + ".pptx")
        render_pptx(path, title, finished, subtitle, theme, images, meta={"author": plan.get("author", "")})
        return {"path": str(path), "file": file_info(path), "slides": len(finished)}

    def _slide_points(self, slide_title: str, prompt: str, title: str, digest: str) -> List[str]:
        system = (f"Ти — аналітик, який готує слайди. Мова — {self._lang()}. "
                  "Поверни тільки короткі пункти, один на рядок, без нумерації й маркерів.")
        user = (f"Презентація: «{title}». Слайд: «{slide_title}».\n"
                 f"Завдання: {truncate(prompt, 800)}\n"
                 + (f"Матеріали: {truncate(digest, 2500)}\n" if digest else "")
                 + "Дай 4-5 конкретних пунктів для цього слайда: кожен до 14 слів — факт, приклад чи цифра, без загальників і води.")
        try:
            text = self.client.chat([{"role": "user", "content": user}], system=system,
                                    temperature=0.5)
            return [line.strip(" -–—•\t") for line in text.splitlines() if line.strip()][:5]
        except LLMError:
            return []

    def _slide_notes(self, slide_title: str, points: List[str], prompt: str, title: str) -> str:
        system = (f"Ти — досвідчений доповідач. Мова — {self._lang()}. Пиши лише текст нотаток без вступів і заголовків.")
        user = (f"Презентація: «{title}». Слайд: «{slide_title}». Пункти: {'; '.join(points)}\n"
                f"Завдання: {truncate(prompt, 500)}\nНапиши нотатки доповідача: 2-3 природні речення, що пояснюють слайд і додають приклад.")
        try:
            return self.client.chat([{"role": "user", "content": user}], system=system, temperature=0.6).strip()[:900]
        except LLMError:
            return ""

    def _slides_fallback(self, prompt: str, title: str) -> List[dict]:
        system = (f"Ти — аналітик, який готує презентацію. Мова — {self._lang()}. "
                  "Відповідай ТІЛЬКИ JSON.")
        user = (f"Презентація: «{title}». Завдання: {truncate(prompt, 1500)}\n"
                'Формат JSON: {"slides": [{"title": "...", "points": ["...", "..."]}]} — 8 слайдів: титульний, основні, підсумок.')
        try:
            data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                         hint='{"slides": [{"title": str, "points": [str]}]}')
            slides = data.get("slides") if isinstance(data, dict) else None
            if isinstance(slides, list):
                return [s for s in slides if isinstance(s, dict)][:16]
        except LLMError:
            pass
        return [{"title": title, "points": [truncate(prompt, 200)]}]

    # ── таблиця ────────────────────────────────────────────────────────────
    def _build_spreadsheet(self, prompt: str, plan: Dict[str, Any], title: str,
                           sources: List[dict]) -> Dict[str, Any]:
        sheets = plan.get("sheets") or []
        if not isinstance(sheets, list):
            sheets = []
        sheets = [s for s in sheets if isinstance(s, dict)][:4]
        if not sheets:
            sheets = self._sheets_fallback(prompt, title)
        digest = self._sources_digest(sources)
        for sheet in sheets:
            if not sheet.get("rows"):
                filled = self._sheet_rows(prompt, title, sheet, digest)
                if filled:
                    sheet["rows"] = filled
        path = unique_path(self.output_dir, Path(safe_filename(title, default="table")).stem + ".xlsx")
        render_xlsx(path, sheets, title)
        return {"path": str(path), "file": file_info(path), "sheets": len(sheets)}

    def _sheets_fallback(self, prompt: str, title: str) -> List[dict]:
        system = (f"Ти — аналітик, який готує таблицю. Мова — {self._lang()}. Відповідай ТІЛЬКИ JSON.")
        user = (f"Таблиця: «{title}». Завдання: {truncate(prompt, 1200)}\n"
                'Формат JSON: {"sheets": [{"name": "Аркуш1", "headers": ["Колонка1"], "rows": [["значення"]]}]}')
        try:
            data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                         hint='{"sheets": [{"name": str, "headers": [str], "rows": [[str]]}]}')
            sheets = data.get("sheets") if isinstance(data, dict) else None
            if isinstance(sheets, list):
                return [s for s in sheets if isinstance(s, dict)][:4]
        except LLMError:
            pass
        return [{"name": "Sheet1", "headers": ["Показник", "Значення"], "rows": []}]

    def _sheet_rows(self, prompt: str, title: str, sheet: Dict[str, Any],
                    digest: str) -> List[List[str]]:
        headers = [str(h) for h in (sheet.get("headers") or [])]
        if not headers:
            return []
        system = (f"Ти — аналітик, який заповнює таблицю даними. Мова — {self._lang()}. "
                  "Відповідай ТІЛЬКИ JSON.")
        user = (f"Таблиця: «{title}», аркуш «{sheet.get('name', 'Sheet1')}». Завдання: {truncate(prompt, 1000)}\n"
                + (f"Матеріали: {truncate(digest, 2500)}\n" if digest else "")
                + f"Колонки: {', '.join(headers)}\n"
                f'Формат JSON: {{"rows": [["значення", "..."], ...]}} — 5-12 рядків. Без вигаданих фактів.')
        try:
            data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                         hint='{"rows": [[str]]}')
            rows = data.get("rows") if isinstance(data, dict) else None
            if isinstance(rows, list):
                cleaned = [[str(c) for c in row] for row in rows if isinstance(row, list)]
                return cleaned[:60]
        except LLMError:
            return []
        return []

    # ── дослідження (джерела) ──────────────────────────────────────────────
    def _research(self, topic: str, queries: Sequence[str]) -> List[dict]:
        terms = [str(topic)] + [str(q) for q in queries][:4]
        found: List[dict] = []
        seen: set = set()
        for term in terms[:4]:
            if len(found) >= 5:
                break
            try:
                import urllib.request
                data = urllib.parse.urlencode({"q": term}).encode()
                req = urllib.request.Request("https://html.duckduckgo.com/html/", data=data,
                                             headers={"User-Agent": "Mozilla/5.0 (Lura)"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    html = resp.read().decode("utf-8", "replace")
            except Exception as ex:
                self._log(f"[document_agent] пошук не вдався: {ex}")
                break
            items = re.findall(
                r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                html, re.S)
            for href, title, snippet in items[:6]:
                href = htmlmod.unescape(href)
                query = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                url = query["uddg"][0] if "uddg" in query else href
                if url in seen or not url.startswith("http"):
                    continue
                seen.add(url)
                text = ""
                try:
                    page = http_text(url, timeout=15, max_bytes=700_000)
                    text = html_to_text(page)[:4000]
                except Exception:
                    text = ""
                found.append({
                    "url": url,
                    "title": htmlmod.unescape(re.sub(r"<.*?>", "", title)).strip(),
                    "snippet": htmlmod.unescape(re.sub(r"<.*?>", "", snippet)).strip()[:400],
                    "text": text,
                })
                if len(found) >= 5:
                    break
        return found

    @staticmethod
    def _sources_digest(sources: Sequence[dict]) -> str:
        if not sources:
            return ""
        parts = []
        for source in sources:
            body = source.get("text") or source.get("snippet") or ""
            parts.append(f"### {source.get('title') or source.get('url')}\n{source.get('url', '')}\n{truncate(body, 1200)}")
        return "\n\n".join(parts)

    # ── зображення (Wikimedia Commons) ──────────────────────────────────────
    def _images(self, query: str, limit: int = 2) -> List[Path]:
        if not query:
            return []
        try:
            params = {
                "action": "query", "format": "json", "generator": "search",
                "gsrsearch": str(query), "gsrnamespace": 6, "gsrlimit": 4,
                "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1400,
            }
            data = http_json("https://commons.wikimedia.org/w/api.php?" +
                             urllib.parse.urlencode(params), None, timeout=25)
        except Exception as ex:
            self._log(f"[document_agent] зображення: {ex}")
            return []
        target = self.work_folder / "images"
        target.mkdir(parents=True, exist_ok=True)
        saved: List[Path] = []
        pages = (data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            if len(saved) >= limit:
                break
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            license_name = self._clean(meta.get("LicenseShortName", {}).get("value", ""))
            low = license_name.lower()
            if not ("cc0" in low or "cc by" in low or "public domain" in low) or "nc" in low:
                continue
            url = info.get("thumburl") or info.get("url")
            if not url:
                continue
            try:
                data_bytes = http_bytes(url, timeout=30, max_bytes=15_000_000)
                if not data_bytes:
                    continue
                suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
                if suffix not in IMAGE_EXT:
                    suffix = ".jpg"
                path = target / f"image_{int(time.time())}_{len(saved)}{suffix}"
                path.write_bytes(data_bytes)
                saved.append(path)
            except Exception:
                continue
        return saved

    @staticmethod
    def _clean(value: Any) -> str:
        return htmlmod.unescape(re.sub(r"<[^>]+>", "", str(value))).strip()

    # ── редагування ────────────────────────────────────────────────────────
    def edit(self, source: str, instruction: str, filename: str = "") -> Dict[str, Any]:
        """Редагує наявний файл, створюючи НОВИЙ (оригінал не чіпається)."""
        src = Path(str(source or "").strip().strip('"')).expanduser()
        if not src.is_file():
            return {"status": "ERROR", "error": f"Файл не знайдено: {src}"}
        instruction = str(instruction or "").strip()
        if not instruction:
            return {"status": "ERROR", "error": "Порожня інструкція редагування"}
        ext = src.suffix.lower()
        try:
            if ext == ".docx":
                return self._edit_docx(src, instruction, filename)
            if ext == ".pptx":
                return self._edit_pptx(src, instruction, filename)
            if ext == ".xlsx":
                return self._edit_xlsx(src, instruction, filename)
            if ext in (".pdf", ".doc", ".xls", ".ppt", ".zip", ".png", ".jpg", ".jpeg", ".gif"):
                return {"status": "ERROR",
                        "error": f"Формат {ext} не можна редагувати напряму. Збережи його як "
                                 ".docx/.xlsx/.pptx або попроси мене створити новий файл на його основі."}
            return self._edit_text(src, instruction, filename)       # будь-який текстовий/кодовий файл
        except LLMError as ex:
            return {"status": "ERROR", "error": str(ex)}
        except Exception as ex:  # noqa: BLE001
            return {"status": "ERROR", "error": f"{type(ex).__name__}: {ex}"}

    # ── форматування-безпечні помічники ────────────────────────────────────
    @staticmethod
    def _set_para_text(paragraph: Any, new: str) -> None:
        """Міняє текст абзацу, зберігаючи форматування першого фрагмента (жирний, шрифт, колір, розмір)."""
        runs = list(paragraph.runs)
        if not runs:
            paragraph.text = new
            return
        carrier = next((r for r in runs if r.text), runs[0])
        carrier.text = new
        for run in runs:
            if run is not carrier:
                run.text = ""

    @staticmethod
    def _walk_shapes(shapes: Any):
        """Усі фігури слайда, включно з групами."""
        for shape in shapes:
            yield shape
            if getattr(shape, "shape_type", None) == 6 or hasattr(shape, "shapes"):   # 6 = GROUP
                try:
                    yield from DocumentAgent._walk_shapes(shape.shapes)
                except Exception:
                    pass

    def _budget(self) -> int:
        """Скільки символів тексту безпечно віддати моделі за один запит."""
        return max(1500, int(getattr(self, "chunk_chars", 6000) or 6000))

    def _text_mapping(self, blocks: List[str], instruction: str, filetype: str) -> Dict[str, str]:
        """
        Модель отримує блоки ПОРЦІЯМИ й повністю (без обрізання — раніше довгі абзаци різалися до 300
        символів, і заміна стирала решту тексту). Якщо порція не вдалася — повторюємо дрібніше.
        Якщо не вдалося нічого — кидаємо LLMError із реальною причиною.
        """
        system = ("Ти — точний редактор файлів. Відповідай ТІЛЬКИ JSON-об'єктом, "
                  "де ключ — індекс блоку (рядок), значення — ПОВНИЙ новий текст цього блоку. "
                  "Повертай ВЕСЬ блок, а не уривок. Змінюй усі блоки, яких стосується інструкція "
                  "(переклад — усі блоки), решту не включай. Не змінюй цифри, імена файлів, URL і коди, "
                  "якщо інструкція цього не вимагає.")
        budget = self._budget()
        groups: List[List[int]] = []
        cur: List[int] = []
        size = 0
        for i, b in enumerate(blocks):
            if cur and size + len(b) > budget:
                groups.append(cur)
                cur, size = [], 0
            cur.append(i)
            size += len(b) + 12
        if cur:
            groups.append(cur)

        out: Dict[str, str] = {}
        errors: List[str] = []

        def run(indices: List[int], depth: int = 0) -> None:
            listing = "\n".join(f"[{i}] {blocks[i]}" for i in indices)
            user = (f"Тип файлу: {filetype}. Інструкція: {instruction}\n\n"
                    f"Блоки файлу:\n(кожен блок починається з [індекс])\n{listing}\n\n"
                    'Відповідай JSON: {"0": "новий повний текст", "3": "новий повний текст"}')
            try:
                data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                             hint='{"0": "новий текст блоку"}', retries=2)
            except LLMError as ex:
                if len(indices) > 1 and depth < 3:        # порція завелика — ділимо навпіл
                    mid = len(indices) // 2
                    run(indices[:mid], depth + 1)
                    run(indices[mid:], depth + 1)
                else:
                    errors.append(str(ex))
                return
            for key, value in data.items():
                try:
                    index = int(str(key).strip().strip("[]"))
                except Exception:
                    continue
                if index in indices and isinstance(value, str) and value.strip():
                    out[str(index)] = value

        for group in groups:
            run(group)
        if not out and errors:
            raise LLMError("Модель не змогла опрацювати файл: " + errors[0][:300])
        return out

    def _apply_mapping(self, blocks: List[str], mapping: Dict[str, str], setter) -> int:
        changed = 0
        for index, text in enumerate(blocks):
            new = mapping.get(str(index))
            if new is None or new == text:
                continue
            setter(index, new)
            changed += 1
        return changed

    # — DOCX —
    def _edit_docx(self, src: Path, instruction: str, filename: str) -> Dict[str, Any]:
        try:
            import docx
        except ImportError:
            return {"status": "ERROR", "error": "Немає python-docx (pip install python-docx)"}
        doc = docx.Document(str(src))
        paragraphs: List[Any] = []
        seen: set = set()

        def add_par(par: Any) -> None:
            if id(par._p) in seen:
                return
            seen.add(id(par._p))
            if par.text.strip():
                paragraphs.append(par)

        def add_table(table: Any) -> None:
            for row in table.rows:
                for cell in row.cells:
                    for par in cell.paragraphs:
                        add_par(par)
                    for inner in cell.tables:
                        add_table(inner)

        for par in doc.paragraphs:
            add_par(par)
        for table in doc.tables:
            add_table(table)
        for section in doc.sections:                      # колонтитули
            for part in (section.header, section.footer):
                try:
                    for par in part.paragraphs:
                        add_par(par)
                    for table in part.tables:
                        add_table(table)
                except Exception:
                    pass
        blocks = [par.text for par in paragraphs]
        if not blocks:
            return {"status": "ERROR", "error": "Документ порожній — редагувати нічого"}
        mapping = self._text_mapping(blocks, instruction, "DOCX")
        changed = self._apply_mapping(blocks, mapping, lambda i, new: self._set_para_text(paragraphs[i], new))
        if not changed:
            return {"status": "ERROR", "error": "Жоден текстовий блок не змінено — модель не внесла правок"}
        out = unique_path(self.output_dir, filename or f"{src.stem}_edited.docx")
        doc.save(str(out))
        return {"status": "SUCCESS", "action": "edited", "type": "docx", "path": str(out),
                "file": file_info(out), "blocks_changed": changed}

    # — PPTX —
    def _edit_pptx(self, src: Path, instruction: str, filename: str) -> Dict[str, Any]:
        from pptx import Presentation
        prs = Presentation(str(src))
        paragraphs: List[Any] = []

        def add_frame(frame: Any) -> None:
            for par in frame.paragraphs:
                if "".join(r.text for r in par.runs).strip() or par.text.strip():
                    paragraphs.append(par)

        for slide in prs.slides:
            for shape in self._walk_shapes(slide.shapes):
                if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                    add_frame(shape.text_frame)
                if getattr(shape, "has_table", False) and shape.has_table:       # таблиці на слайдах
                    for row in shape.table.rows:
                        for cell in row.cells:
                            add_frame(cell.text_frame)
            try:                                                                  # нотатки доповідача
                if slide.has_notes_slide:
                    add_frame(slide.notes_slide.notes_text_frame)
            except Exception:
                pass
        blocks = [("".join(r.text for r in par.runs) or par.text) for par in paragraphs]
        if not blocks:
            return {"status": "ERROR", "error": "Презентація порожня — редагувати нічого"}
        mapping = self._text_mapping(blocks, instruction, "PPTX")
        changed = self._apply_mapping(blocks, mapping, lambda i, new: self._set_para_text(paragraphs[i], new))
        if not changed:
            return {"status": "ERROR", "error": "Жоден текстовий блок не змінено — модель не внесла правок"}
        out = unique_path(self.output_dir, filename or f"{src.stem}_edited.pptx")
        prs.save(str(out))
        return {"status": "SUCCESS", "action": "edited", "type": "pptx", "path": str(out),
                "file": file_info(out), "blocks_changed": changed}

    # — XLSX —
    def _edit_xlsx(self, src: Path, instruction: str, filename: str) -> Dict[str, Any]:
        from openpyxl import load_workbook
        wb = load_workbook(str(src))
        cells: List[Any] = []
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    # формули (=SUM(...)) не чіпаємо — тільки справжній текст
                    if isinstance(cell.value, str) and cell.value.strip() and not cell.value.startswith("="):
                        cells.append(cell)
        if not cells:
            return {"status": "ERROR", "error": "Таблиця порожня — редагувати нічого"}
        blocks = [c.value for c in cells]
        mapping = self._text_mapping(blocks, instruction, "XLSX")

        def setter(i: int, new: str) -> None:
            cells[i].value = new

        changed = self._apply_mapping(blocks, mapping, setter)
        if not changed:
            return {"status": "ERROR", "error": "Жодна клітинка не змінена — модель не внесла правок"}
        out = unique_path(self.output_dir, filename or f"{src.stem}_edited.xlsx")
        wb.save(str(out))
        return {"status": "SUCCESS", "action": "edited", "type": "xlsx", "path": str(out),
                "file": file_info(out), "cells_changed": changed}

    # — текст і код —
    def _edit_text(self, src: Path, instruction: str, filename: str) -> Dict[str, Any]:
        old = read_text_file(src)
        if not old.strip():
            return {"status": "ERROR", "error": "Файл порожній — редагувати нічого"}
        budget = self._budget() * 3
        if len(old) <= budget:
            system = ("Ти — точний редактор файлів. Поверни ПОВНИЙ оновлений вміст файлу. "
                      "Збережи все, що не треба змінювати. Без пояснень і без markdown-обгорток.")
            user = (f"Файл: {src.name}. Інструкція: {instruction}\n"
                    f"Поточний вміст:\n{old}\n\nПоверни повний оновлений вміст файлу.")
            new = self.client.chat_code([{"role": "user", "content": user}], system=system,
                                        language=src.suffix.lstrip("."))
            if not new.strip():
                return {"status": "ERROR", "error": "Модель повернула порожній файл"}
            # захист від «скорочень»: модель часто повертає уривок замість усього файлу
            if len(old) > 1500 and len(new) < len(old) * 0.4 and not re.search(
                    r"видал|прибер|скороти|стисни|коротк|delete|remove|shorten|summar", instruction, re.I):
                new = self._edit_text_patches(old, instruction, src)
                if new is None:
                    return {"status": "ERROR", "error": "Модель повернула лише уривок файлу — зміни не застосовано, оригінал цілий"}
        else:
            new = self._edit_text_patches(old, instruction, src)
            if new is None:
                return {"status": "ERROR", "error": "Не вдалося застосувати правки до великого файлу"}
        if new.strip() == old.strip():
            return {"status": "ERROR", "error": "Текст не змінився"}
        ok, message = validate_content(src.suffix, new)
        if not ok:
            return {"status": "ERROR", "error": f"Після правок файл не проходить перевірку ({message}) — оригінал цілий"}
        out = unique_path(self.output_dir, filename or f"{src.stem}_edited{src.suffix}")
        write_text_file(out, new)
        return {"status": "SUCCESS", "action": "edited", "type": src.suffix.lstrip("."),
                "path": str(out), "file": file_info(out), "bytes_changed": len(new) - len(old)}

    def _edit_text_patches(self, old: str, instruction: str, src: Path) -> Optional[str]:
        """Великі файли: модель повертає не весь файл, а точні пари «знайти → замінити» для кожної порції."""
        system = ("Ти — точний редактор файлів. Відповідай ТІЛЬКИ JSON: "
                  '{"edits": [{"find": "точний фрагмент із порції", "replace": "новий фрагмент"}]}. '
                  "find має дослівно (з пробілами й відступами) зустрічатися в порції. "
                  "Якщо в порції нічого змінювати — поверни {\"edits\": []}.")
        size = self._budget() * 2
        lines = old.split("\n")
        parts: List[str] = []
        buf: List[str] = []
        total = 0
        for line in lines:
            if buf and total + len(line) > size:
                parts.append("\n".join(buf))
                buf, total = [], 0
            buf.append(line)
            total += len(line) + 1
        if buf:
            parts.append("\n".join(buf))
        result_parts: List[str] = []
        applied = 0
        for n, part in enumerate(parts, 1):
            user = (f"Файл: {src.name}, порція {n}/{len(parts)}. Інструкція: {instruction}\n\n"
                    f"Порція:\n{part}")
            try:
                data = self.client.chat_json([{"role": "user", "content": user}], system=system,
                                             hint='{"edits": [{"find": str, "replace": str}]}', retries=2)
            except LLMError:
                result_parts.append(part)
                continue
            for edit in (data.get("edits") or []):
                if not isinstance(edit, dict):
                    continue
                find, rep = str(edit.get("find") or ""), edit.get("replace")
                if find and isinstance(rep, str) and part.count(find) >= 1 and find != rep:
                    part = part.replace(find, rep, 1) if part.count(find) == 1 else part.replace(find, rep)
                    applied += 1
            result_parts.append(part)
        return "\n".join(result_parts) if applied else None


def file_info(path: Path) -> Dict[str, Any]:
    path = Path(path)
    try:
        size = path.stat().st_size
    except Exception:
        size = 0
    return {"path": str(path), "name": path.name, "bytes": size}
