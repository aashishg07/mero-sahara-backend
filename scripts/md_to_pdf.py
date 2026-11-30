"""Minimal Markdown -> PDF (headings, paragraphs, lists, tables, code, quotes) with reportlab.

    python scripts/md_to_pdf.py in.md out.pdf "Title"

Uses DejaVu fonts so arrows/check marks render. Not a full Markdown engine: it covers
what our docs use.
"""

import re
import sys
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

FD = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("DV", FD + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DV-B", FD + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DV-M", FD + "DejaVuSansMono.ttf"))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DV-B", italic="DV", boldItalic="DV-B")

ss = getSampleStyleSheet()
BODY = ParagraphStyle("b", parent=ss["Normal"], fontName="DV", fontSize=9, leading=13, alignment=TA_LEFT, spaceAfter=4)
H = {n: ParagraphStyle(f"h{n}", parent=BODY, fontName="DV-B", fontSize=s, leading=s + 4, spaceBefore=10, spaceAfter=5,
                       textColor=colors.HexColor("#14365d")) for n, s in {1: 20, 2: 14, 3: 11.5, 4: 10}.items()}
CODE = ParagraphStyle("c", fontName="DV-M", fontSize=7.2, leading=9.2, backColor=colors.HexColor("#f4f6f8"),
                      borderPadding=5, spaceBefore=3, spaceAfter=6)
QUOTE = ParagraphStyle("q", parent=BODY, leftIndent=10, textColor=colors.HexColor("#444"), backColor=colors.HexColor("#fff7e6"), borderPadding=4)
CELL = ParagraphStyle("t", parent=BODY, fontSize=7.8, leading=10, spaceAfter=0)


def inline(t: str) -> str:
    t = escape(t)
    t = re.sub(r"`([^`]+)`", r'<font name="DV-M" size="8" color="#9a2b2b">\1</font>', t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"\*([^*\s][^*]*)\*", r"<i>\1</i>", t)
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", t)


def build(md: str, title: str):
    out, lines, i = [], md.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            buf = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i][:118])
                i += 1
            out.append(Preformatted("\n".join(buf), CODE))
        elif re.match(r"^#{1,4} ", ln):
            n = len(ln.split(" ")[0])
            if n == 2 and out:
                out.append(Spacer(1, 4))
            out.append(Paragraph(inline(ln[n + 1 :]), H[n]))
        elif ln.strip() == "---":
            out.append(HRFlowable(width="100%", color=colors.lightgrey, spaceBefore=4, spaceAfter=4))
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.match(r"^\|[\s:\-|]+\|$", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            i -= 1
            n = max(len(r) for r in rows)
            data = [[Paragraph(inline(c), CELL) for c in r + [""] * (n - len(r))] for r in rows]
            t = Table(data, colWidths=[(A4[0] - 30 * mm) / n] * n, repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")), ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            out += [t, Spacer(1, 6)]
        elif re.match(r"^\s*([-*]|\d+\.) ", ln):
            ind = len(ln) - len(ln.lstrip())
            bullet = "•" if ln.lstrip()[0] in "-*" else ln.lstrip().split(" ")[0]
            text = re.sub(r"^\s*([-*]|\d+\.) ", "", ln)
            out.append(Paragraph(inline(text), ParagraphStyle("li", parent=BODY, leftIndent=12 + ind * 2, bulletIndent=2 + ind * 2, spaceAfter=1.5), bulletText=bullet))
        elif ln.startswith(">"):
            out.append(Paragraph(inline(ln.lstrip("> ")), QUOTE))
        elif ln.strip():
            para = [ln]
            while i + 1 < len(lines) and lines[i + 1].strip() and not re.match(r"^(#|```|\||>|\s*([-*]|\d+\.) |---)", lines[i + 1]):
                i += 1
                para.append(lines[i])
            out.append(Paragraph(inline(" ".join(para)), BODY))
        i += 1
    return out


def main(src, dst, title):
    story = [Spacer(1, 40 * mm), Paragraph(title, ParagraphStyle("T", parent=H[1], fontSize=26, leading=32)),
             Paragraph("Backend contract: docs/FRONTEND_INTEGRATION.md · Starter code: starter/", BODY), PageBreak()]
    story += build(open(src, encoding="utf-8").read(), title)

    def footer(c, d):
        c.setFont("DV", 7)
        c.setFillColor(colors.grey)
        c.drawString(15 * mm, 8 * mm, title)
        c.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Page {d.page}")

    SimpleDocTemplate(dst, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                      title=title).build(story, onFirstPage=lambda c, d: None, onLaterPages=footer)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
