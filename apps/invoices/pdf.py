"""PDF invoices and payment receipts (reportlab, generated on demand)."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.services.models import PlatformConfig


def _table(rows, widths, header=True):
    t = Table(rows, colWidths=widths)
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.grey),
        ]
    t.setStyle(TableStyle(style))
    return t


def invoice_pdf(invoice) -> bytes:
    cfg = PlatformConfig.get()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {invoice.invoice_number}",
    )
    st = getSampleStyleSheet()
    cur = invoice.currency
    story = [
        Paragraph("Mero Sahara", st["Title"]),
        Paragraph(f"<b>Invoice {invoice.invoice_number}</b>", st["Heading2"]),
        Paragraph(
            f"Issued: {invoice.issued_at:%Y-%m-%d} &nbsp;&nbsp; Due: {invoice.due_at:%Y-%m-%d} &nbsp;&nbsp; Status: {invoice.get_status_display()}",
            st["Normal"],
        ),
        Spacer(1, 6),
        Paragraph(f"Billed to: {invoice.customer.account.full_name}", st["Normal"]),
        Paragraph(f"Service for: {invoice.parent.full_name}", st["Normal"]),
        Paragraph(f"Task #{invoice.task_id} — {invoice.task.service.name}", st["Normal"]),
        Spacer(1, 10),
    ]
    rows = [["Description", "Qty", "Unit price", "Amount"]]
    for li in invoice.line_items.all():
        rows.append(
            [
                Paragraph(li.description, st["Normal"]),
                f"{li.quantity}",
                f"{li.unit_price:,.2f}",
                f"{li.amount:,.2f}",
            ]
        )
    story.append(_table(rows, [90 * mm, 20 * mm, 30 * mm, 30 * mm]))
    story.append(Spacer(1, 8))
    totals = [["Service", f"{invoice.service_amount:,.2f}"]]
    if invoice.additional_amount:
        totals.append(["Additional charges", f"{invoice.additional_amount:,.2f}"])
    totals.append(["Approved expenses", f"{invoice.expense_amount:,.2f}"])
    if invoice.tax_amount:
        totals.append(
            [f"{cfg.tax_label} ({invoice.tax_rate_percent}%)", f"{invoice.tax_amount:,.2f}"]
        )
    totals += [
        [f"TOTAL ({cur})", f"{invoice.total_amount:,.2f}"],
        ["Paid", f"{invoice.amount_paid:,.2f}"],
        ["Balance due", f"{invoice.balance_due:,.2f}"],
    ]
    story.append(_table(totals, [140 * mm, 30 * mm], header=False))
    doc.build(story)
    return buf.getvalue()


def receipt_pdf(payment) -> bytes:
    buf = BytesIO()
    inv = payment.invoice
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"Receipt {payment.pk}")
    st = getSampleStyleSheet()
    rows = [
        ["Receipt no.", f"R-{payment.pk:08d}"],
        ["Invoice", inv.invoice_number],
        ["Paid by", payment.customer.account.full_name],
        ["Method", f"{payment.provider} / {payment.payment_method}"],
        ["Reference", payment.provider_transaction_id or payment.provider_reference],
        ["Paid at", f"{payment.paid_at:%Y-%m-%d %H:%M} UTC" if payment.paid_at else "-"],
        ["Amount", f"{inv.currency} {payment.amount:,.2f}"],
    ]
    doc.build(
        [
            Paragraph("Mero Sahara — Payment receipt", st["Title"]),
            Spacer(1, 10),
            _table(rows, [50 * mm, 110 * mm], header=False),
        ]
    )
    return buf.getvalue()
