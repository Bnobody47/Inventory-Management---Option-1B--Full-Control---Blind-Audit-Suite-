import base64
import io
import json
import logging
from decimal import Decimal, ROUND_HALF_UP

import qrcode
from django.template.loader import render_to_string

from .models import GoodsReceipt, StockHandoff

logger = logging.getLogger("inventory.pdf")


def build_handoff_qr_payload(handoff: StockHandoff) -> str:
    """Canonical JSON payload encoded in both on-screen and PDF Gate Pass QR codes."""
    return json.dumps(
        {
            "type": "STOCK_HANDOFF",
            "handoff_id": str(handoff.id),
            "gin_number": handoff.gin_number,
            "token": handoff.verification_token,
        },
        separators=(",", ":"),
    )


def _generate_qr_png_bytes(data: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _html_to_pdf_weasyprint(html: str) -> bytes:
    from weasyprint import HTML

    return HTML(string=html).write_pdf()


def _compute_grn_context(receipt: GoodsReceipt) -> dict:
    lines = []
    subtotal_excl = Decimal("0.0000")
    vat_total = Decimal("0.0000")

    for line in receipt.items.select_related("item").all():
        line_sub = (line.base_qty * line.unit_cost_excl_vat).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        line_vat = (line_sub * line.vat_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal_excl += line_sub
        vat_total += line_vat
        lines.append(
            {
                "item": line.item,
                "entered_qty": line.entered_qty,
                "entered_uom": line.entered_uom,
                "base_qty": line.base_qty,
                "unit_cost_excl_vat": line.unit_cost_excl_vat,
                "vat_pct": (line.vat_rate * Decimal("100")).quantize(Decimal("0.01")),
                "subtotal_excl_vat": line_sub,
            }
        )

    grand_total = (subtotal_excl + vat_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "receipt": receipt,
        "lines": lines,
        "subtotal_excl_vat": subtotal_excl.quantize(Decimal("0.01")),
        "vat_total": vat_total.quantize(Decimal("0.01")),
        "grand_total_incl_vat": grand_total,
    }


def render_grn_html(receipt: GoodsReceipt) -> str:
    ctx = _compute_grn_context(receipt)
    return render_to_string("inventory/grn_pdf.html", ctx)


def render_gin_html(handoff: StockHandoff) -> str:
    qr_png = _generate_qr_png_bytes(build_handoff_qr_payload(handoff))
    qr_b64 = base64.b64encode(qr_png).decode("ascii")
    return render_to_string(
        "inventory/gin_pdf.html",
        {
            "handoff": handoff,
            "qr_data_uri": f"data:image/png;base64,{qr_b64}",
        },
    )


def _fallback_grn_reportlab(receipt: GoodsReceipt) -> bytes:
    """Deterministic ReportLab fallback when native WeasyPrint Pango/GTK libs are unavailable (e.g. Windows host)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    ctx = _compute_grn_context(receipt)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 25 * mm

    c.setFont("Helvetica-Bold", 15)
    c.drawString(20 * mm, y, "CONSTRUCTION WAREHOUSE CONTROL - GOODS RECEIVING NOTE")
    y -= 8 * mm
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(colors.HexColor("#0369a1"))
    c.drawString(20 * mm, y, f"Document: {receipt.grn_number}")
    c.setFillColor(colors.black)
    y -= 8 * mm

    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, y, f"Warehouse: {receipt.warehouse.code} - {receipt.warehouse.name}")
    c.drawString(115 * mm, y, f"Date (UTC): {receipt.received_at:%Y-%m-%d %H:%M}")
    y -= 6 * mm
    c.drawString(20 * mm, y, f"Supplier: {receipt.supplier_name}")
    c.drawString(115 * mm, y, f"Delivery Ref: {receipt.delivery_note_ref}")
    y -= 6 * mm
    c.drawString(20 * mm, y, f"Received By: {receipt.received_by.username} ({receipt.received_by.role})")
    y -= 10 * mm

    c.setFont("Helvetica-Bold", 9)
    c.drawString(20 * mm, y, "SKU")
    c.drawString(55 * mm, y, "Entered")
    c.drawString(90 * mm, y, "Base Qty")
    c.drawString(125 * mm, y, "Unit Cost")
    c.drawString(160 * mm, y, "Subtotal")
    y -= 3 * mm
    c.line(20 * mm, y, width - 20 * mm, y)
    y -= 5 * mm

    c.setFont("Helvetica", 9)
    for line in ctx["lines"]:
        c.drawString(20 * mm, y, line["item"].sku)
        c.drawString(55 * mm, y, f"{line['entered_qty']} {line['entered_uom']}")
        c.drawString(90 * mm, y, f"{line['base_qty']} {line['item'].base_uom}")
        c.drawString(125 * mm, y, str(line["unit_cost_excl_vat"]))
        c.drawString(160 * mm, y, str(line["subtotal_excl_vat"]))
        y -= 6 * mm

    y -= 6 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(125 * mm, y, f"Subtotal Excl VAT: {ctx['subtotal_excl_vat']}")
    y -= 5 * mm
    c.drawString(125 * mm, y, f"VAT Total: {ctx['vat_total']}")
    y -= 5 * mm
    c.drawString(125 * mm, y, f"Grand Total: {ctx['grand_total_incl_vat']}")
    y -= 20 * mm

    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y, f"ID: {receipt.id} | Generated from persisted DB record")
    c.showPage()
    c.save()
    return buf.getvalue()


def _fallback_gin_reportlab(handoff: StockHandoff) -> bytes:
    """Deterministic ReportLab fallback when native WeasyPrint Pango/GTK libs are unavailable (e.g. Windows host)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 25 * mm

    c.setFont("Helvetica-Bold", 15)
    c.drawString(20 * mm, y, "CONSTRUCTION WAREHOUSE CONTROL - GATE PASS / GIN")
    y -= 8 * mm
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(colors.HexColor("#b45309"))
    c.drawString(20 * mm, y, f"Document: {handoff.gin_number}   Status: {handoff.status}")
    c.setFillColor(colors.black)
    y -= 8 * mm

    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, y, f"Warehouse: {handoff.warehouse.code} - {handoff.warehouse.name}")
    y -= 6 * mm
    c.drawString(20 * mm, y, f"Storekeeper: {handoff.storekeeper.username}")
    c.drawString(100 * mm, y, f"Receiver: {handoff.receiver.username}")
    y -= 6 * mm
    c.drawString(20 * mm, y, f"Project: {handoff.project_code or '-'} | BOQ: {handoff.boq_line_code or '-'}")
    y -= 6 * mm
    c.drawString(20 * mm, y, f"SKU: {handoff.item.sku} ({handoff.item.name})")
    y -= 6 * mm
    c.drawString(
        20 * mm,
        y,
        f"Issued: {handoff.entered_qty} {handoff.entered_uom} ({handoff.issued_base_qty} {handoff.item.base_uom})",
    )
    y -= 10 * mm

    qr_bytes = _generate_qr_png_bytes(build_handoff_qr_payload(handoff))
    qr_img = ImageReader(io.BytesIO(qr_bytes))
    c.drawImage(qr_img, width - 58 * mm, height - 65 * mm, width=35 * mm, height=35 * mm)

    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y, f"Handoff ID: {handoff.id} | Persisted StockHandoff Gate Pass")
    c.showPage()
    c.save()
    return buf.getvalue()


def generate_grn_pdf(receipt: GoodsReceipt) -> bytes:
    html = render_grn_html(receipt)
    try:
        return _html_to_pdf_weasyprint(html)
    except (ImportError, OSError) as exc:
        logger.warning("WeasyPrint native dependencies unavailable (%s); using ReportLab fallback.", exc)
        return _fallback_grn_reportlab(receipt)


def generate_gin_pdf(handoff: StockHandoff) -> bytes:
    html = render_gin_html(handoff)
    try:
        return _html_to_pdf_weasyprint(html)
    except (ImportError, OSError) as exc:
        logger.warning("WeasyPrint native dependencies unavailable (%s); using ReportLab fallback.", exc)
        return _fallback_gin_reportlab(handoff)
