"""DOC: shopping_list#export"""
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import re
import unicodedata
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from .grocery_rules import AISLES, OTHER


FONTS = Path(__file__).parent / 'static' / 'vendor'
pdfmetrics.registerFont(TTFont('Nunito', str(FONTS / 'nunito-0.ttf')))
pdfmetrics.registerFont(TTFont('NunitoBold', str(FONTS / 'nunito-2.ttf')))

PAGE_WIDTH, PAGE_HEIGHT = letter
MARGIN, GUTTER = 40, 30
COLUMN_WIDTH = (PAGE_WIDTH - 2 * MARGIN - GUTTER) / 2
TOP = PAGE_HEIGHT - 94
AVAILABLE = TOP - 46
HEADING, GAP, INDENT = 36, 6, 19
INK = colors.HexColor('#232B28')
GREEN = colors.HexColor('#295342')
MUTED = colors.HexColor('#505D57')
RULE = colors.HexColor('#A6B8AD')
ITEM = ParagraphStyle('Item', fontName='Nunito', fontSize=11.5, leading=15, textColor=INK)
COMPACT = ParagraphStyle('Compact', parent=ITEM, fontSize=8.5, leading=11)
CJK = re.compile(r'[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]+')
SYMBOLS = re.compile(r'[\u2600-\u27bf\U0001f300-\U0001faff]+')
FRACTION = re.compile(r'[\u2150-\u215e]')


@lru_cache(maxsize=2)
def _font(name, filename, fallback):
    windows_dir = os.environ.get('SystemRoot')
    if windows_dir and (font := Path(windows_dir) / 'Fonts' / filename).is_file():
        pdfmetrics.registerFont(TTFont(name, str(font)))
        return name
    if fallback != 'Nunito':
        pdfmetrics.registerFont(UnicodeCIDFont(fallback))
    return fallback


def printable_text(text):
    # Nunito lacks some kitchen fractions and the nonbreaking hyphen.
    text = text.replace('\u2011', '-').replace('\ufe0f', '')
    text = FRACTION.sub(lambda m: ' ' + unicodedata.normalize('NFKC', m[0]).replace('⁄', '/'), text)
    text = escape(''.join(c if c.isprintable() else ' ' for c in text).strip())
    if CJK.search(text):
        font = _font('ShoppingCJK', 'malgun.ttf', 'HYSMyeongJo-Medium')
        text = CJK.sub(rf'<font name="{font}">\g<0></font>', text)
    if SYMBOLS.search(text):
        font = _font('ShoppingSymbols', 'seguiemj.ttf', 'Nunito')
        text = SYMBOLS.sub(rf'<font name="{font}">\g<0></font>', text)
    return text or '(blank item)'


def _sections(items):
    groups = defaultdict(list)
    for item in items:
        text = printable_text(item.content)
        row = Paragraph(text, ITEM)
        row.wrap(COLUMN_WIDTH - INDENT, AVAILABLE)
        if row.height + HEADING + GAP > AVAILABLE:
            row = Paragraph(text, COMPACT)
            row.wrap(COLUMN_WIDTH - INDENT, AVAILABLE)
        groups[item.category if item.category in AISLES else OTHER].append(row)
    return [(aisle, groups[aisle]) for aisle in AISLES if aisle in groups]


def _columns(sections):
    # Balance a single sheet at an aisle boundary whenever possible.
    heights = [HEADING + sum(row.height + GAP for row in rows) for _, rows in sections]
    total = sum(heights)
    if len(sections) > 1 and total <= 2 * AVAILABLE:
        cut = min(range(1, len(sections)), key=lambda i: abs(total - 2 * sum(heights[:i])))
        if max(sum(heights[:cut]), sum(heights[cut:])) <= AVAILABLE:
            return [sections[:cut], sections[cut:]]

    # Keep each checkbox with its entire label. Repeat the aisle after every break.
    columns = [[]]
    remaining = AVAILABLE
    for aisle, rows in sections:
        for index, row in enumerate(rows):
            height = row.height + GAP
            if height + (HEADING if index == 0 else 0) > remaining:
                columns.append([])
                remaining = AVAILABLE
            column = columns[-1]
            if not column or index == 0:
                column.append((aisle, []))
                remaining -= HEADING
            column[-1][1].append(row)
            remaining -= height
    return columns


def _page_header(canvas, today, count, aisles):
    right = PAGE_WIDTH - MARGIN
    canvas.setFillColor(INK)
    canvas.setFont('NunitoBold', 26)
    canvas.drawString(MARGIN, PAGE_HEIGHT - 61, 'Shopping List')
    canvas.setFont('NunitoBold', 11)
    canvas.drawRightString(right, PAGE_HEIGHT - 46, f'{today:%A, %B} {today.day}, {today.year}')
    canvas.setFillColor(MUTED)
    canvas.setFont('Nunito', 10.5)
    summary = f'{count} item{"s" if count != 1 else ""}  ·  {aisles} aisle{"s" if aisles != 1 else ""}'
    canvas.drawRightString(right, PAGE_HEIGHT - 62, summary)
    canvas.setStrokeColor(GREEN)
    canvas.setLineWidth(1.5)
    canvas.line(MARGIN, TOP + 18, right, TOP + 18)


def _draw_column(canvas, left, sections):
    y = TOP
    for aisle, rows in sections:
        canvas.setFillColor(GREEN)
        canvas.setFont('NunitoBold', 14)
        canvas.drawString(left, y - 12, aisle)
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(.65)
        canvas.line(left + canvas.stringWidth(aisle, 'NunitoBold', 14) + 9, y - 8, left + COLUMN_WIDTH, y - 8)
        y -= HEADING - 10
        canvas.setStrokeColor(MUTED)
        canvas.setLineWidth(.9)
        for row in rows:
            canvas.roundRect(left + 1, y - 12, 10, 10, 1.5)
            y -= row.height
            row.drawOn(canvas, left + INDENT, y)
            y -= GAP
        y -= 10


def shopping_pdf(items, today):
    sections = _sections(items)
    columns = _columns(sections)
    pages = (len(columns) + 1) // 2
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=letter)
    canvas.setTitle('Shopping List')
    canvas.setAuthor('Den')
    for page in range(pages):
        _page_header(canvas, today, len(items), len(sections))
        for index, column in enumerate(columns[page * 2:page * 2 + 2]):
            _draw_column(canvas, MARGIN + index * (COLUMN_WIDTH + GUTTER), column)
        canvas.setFillColor(MUTED)
        canvas.setFont('Nunito', 9)
        canvas.drawRightString(PAGE_WIDTH - MARGIN, 30, f'Page {page + 1} of {pages}')
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()
