import csv
from io import BytesIO, StringIO

from django.http import HttpResponse
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _cell(v):
    # Neutralise spreadsheet formula injection in exported text.
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return "" if v is None else v


def to_csv(report, name):
    buf = StringIO()
    w = csv.writer(buf)
    w.writerow(report["columns"])
    for row in report["rows"]:
        w.writerow([_cell(c) for c in row])
    r = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    r["Content-Disposition"] = f'attachment; filename="{name}.csv"'
    return r


def to_xlsx(report, name):
    wb = Workbook()
    ws = wb.active
    ws.title = report["title"][:31]
    ws.append(report["columns"])
    for row in report["rows"]:
        ws.append([_cell(c) for c in row])
    buf = BytesIO()
    wb.save(buf)
    r = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    r["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    return r


def to_pdf(report, name):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title=report["title"])
    st = getSampleStyleSheet()
    data = [report["columns"]] + [[str(_cell(c)) for c in row] for row in report["rows"]]
    t = Table(data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ]
        )
    )
    doc.build([Paragraph(report["title"], st["Title"]), Spacer(1, 8), t])
    r = HttpResponse(buf.getvalue(), content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
    return r


EXPORTERS = {"csv": to_csv, "xlsx": to_xlsx, "pdf": to_pdf}
