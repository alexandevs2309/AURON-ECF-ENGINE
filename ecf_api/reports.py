"""
Generación de reportes: PDF, Excel (XLSX), CSV.

Reportes disponibles:
- Facturas emitidas (por estado, por período)
- Estados de documentos
- Errores de DGII
- Certificados (estado, vencimientos)
- Actividad fiscal (resumen mensual)
"""
import csv
import io
import logging
from datetime import timedelta

from django.db.models import Count, Sum, Avg, F, Q
from django.http import HttpResponse
from django.utils import timezone

from ecf_data.models import (
    DocumentoECF, CertificadoDigital, EstadoDocumento, EstadoCertificado,
)

logger = logging.getLogger(__name__)


def generate_documents_csv(tenant_id, filters=None):
    """Generate CSV of documents for a tenant."""
    qs = DocumentoECF.objects.filter(tenant_id=tenant_id).select_related("tenant")
    qs = _apply_filters(qs, filters)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="documentos_{timezone.now().strftime("%Y%m%d")}.csv"'
    )

    # BOM for Excel compatibility
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow([
        "eNCF", "Tipo", "Estado", "TrackID", "Fecha Emisión",
        "Creado", "Firmado", "Enviado", "Aceptado", "Rechazado", "RNC",
    ])

    for doc in qs:
        writer.writerow([
            doc.encf,
            doc.get_tipo_documento_display(),
            doc.get_estado_display(),
            doc.track_id,
            doc.fecha_emision,
            doc.creado_en.strftime("%Y-%m-%d %H:%M") if doc.creado_en else "",
            doc.firmado_en.strftime("%Y-%m-%d %H:%M") if doc.firmado_en else "",
            doc.enviado_en.strftime("%Y-%m-%d %H:%M") if doc.enviado_en else "",
            doc.aceptado_en.strftime("%Y-%m-%d %H:%M") if doc.aceptado_en else "",
            doc.rechazado_en.strftime("%Y-%m-%d %H:%M") if doc.rechazado_en else "",
            doc.tenant.rnc,
        ])

    return response


def generate_documents_xlsx(tenant_id, filters=None):
    """Generate Excel of documents for a tenant."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except ImportError:
        return HttpResponse("openpyxl not installed", status=500)

    qs = DocumentoECF.objects.filter(tenant_id=tenant_id).select_related("tenant")
    qs = _apply_filters(qs, filters)

    wb = Workbook()
    ws = wb.active
    ws.title = "Documentos e-CF"

    # Header style
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )

    headers = [
        "eNCF", "Tipo", "Estado", "TrackID", "Fecha Emisión",
        "Creado", "Firmado", "Enviado", "Aceptado", "Rechazado", "RNC",
    ]

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border

    # Status colors
    status_fills = {
        "aceptado": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
        "rechazado": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
        "enviado": PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid"),
        "observado": PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid"),
        "anulado": PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid"),
    }

    for row_idx, doc in enumerate(qs, 2):
        data = [
            doc.encf,
            doc.get_tipo_documento_display(),
            doc.get_estado_display(),
            doc.track_id,
            doc.fecha_emision,
            doc.creado_en.strftime("%Y-%m-%d %H:%M") if doc.creado_en else "",
            doc.firmado_en.strftime("%Y-%m-%d %H:%M") if doc.firmado_en else "",
            doc.enviado_en.strftime("%Y-%m-%d %H:%M") if doc.enviado_en else "",
            doc.aceptado_en.strftime("%Y-%m-%d %H:%M") if doc.aceptado_en else "",
            doc.rechazado_en.strftime("%Y-%m-%d %H:%M") if doc.rechazado_en else "",
            doc.tenant.rnc,
        ]
        for col, value in enumerate(data, 1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.border = thin_border
        # Color the status cell
        status_cell = ws.cell(row=row_idx, column=3)
        fill = status_fills.get(doc.estado)
        if fill:
            status_cell.fill = fill

    # Auto-width columns
    for col in ws.columns:
        max_length = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_length + 2, 30)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="documentos_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    )
    return response


def generate_documents_pdf(tenant_id, filters=None):
    """Generate PDF summary report."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    except ImportError:
        return HttpResponse("reportlab not installed", status=500)

    qs = DocumentoECF.objects.filter(tenant_id=tenant_id).select_related("tenant")
    qs = _apply_filters(qs, filters)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4))

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("Title2", parent=styles["Title"], fontSize=16, spaceAfter=20)

    elements = []
    elements.append(Paragraph("Reporte de Documentos e-CF", title_style))
    elements.append(Paragraph(
        f"Generado: {timezone.now().strftime('%d-%m-%Y %H:%M')} — Total: {qs.count()} documentos",
        styles["Normal"],
    ))
    elements.append(Spacer(1, 12))

    # Summary table
    summary_data = [["Estado", "Cantidad"]]
    status_counts = qs.values("estado").annotate(count=Count("id"))
    for item in status_counts:
        summary_data.append([item["estado"].upper(), str(item["count"])])

    summary_table = Table(summary_data, colWidths=[6*cm, 4*cm])
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 1, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F4F6")]),
    ]))
    elements.append(summary_table)
    elements.append(Spacer(1, 20))

    # Detail table (first 100 rows)
    detail_data = [["eNCF", "Tipo", "Estado", "TrackID", "Fecha"]]
    for doc in qs[:100]:
        detail_data.append([
            doc.encf,
            str(doc.tipo_documento),
            doc.get_estado_display(),
            doc.track_id or "-",
            doc.fecha_emision.strftime("%d-%m-%Y") if doc.fecha_emision else "-",
        ])

    detail_table = Table(detail_data, colWidths=[4*cm, 2*cm, 3*cm, 4*cm, 3*cm])
    detail_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F4F6")]),
    ]))
    elements.append(detail_table)

    doc.build(elements)
    buffer.seek(0)

    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="reporte_{timezone.now().strftime("%Y%m%d")}.pdf"'
    )
    return response


def generate_certificates_csv(tenant_id):
    """Generate CSV of certificates."""
    qs = CertificadoDigital.objects.filter(tenant_id=tenant_id)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="certificados_{timezone.now().strftime("%Y%m%d")}.csv"'
    )
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(["Emisor CN", "Nº Serie", "Estado", "Activación", "Vencimiento", "Creado"])

    for cert in qs:
        writer.writerow([
            cert.emisor_cn,
            cert.numero_serie,
            cert.get_estado_display(),
            cert.fecha_activacion.strftime("%d-%m-%Y") if cert.fecha_activacion else "",
            cert.fecha_vencimiento.strftime("%d-%m-%Y") if cert.fecha_vencimiento else "",
            cert.created_at.strftime("%d-%m-%Y"),
        ])

    return response


def generate_error_report_csv(tenant_id, filters=None):
    """Generate CSV of rejected/error documents."""
    qs = DocumentoECF.objects.filter(
        tenant_id=tenant_id,
        estado__in=[EstadoDocumento.RECHAZADO, EstadoDocumento.OBSERVADO],
    ).select_related("tenant")
    qs = _apply_filters(qs, filters)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="errores_{timezone.now().strftime("%Y%m%d")}.csv"'
    )
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(["eNCF", "Estado", "TrackID", "Fecha", "Error DGII"])

    for doc in qs:
        error_msg = ""
        if doc.dgii_response:
            error_msg = doc.dgii_response.get("mensaje", str(doc.dgii_response))[:200]
        writer.writerow([
            doc.encf,
            doc.get_estado_display(),
            doc.track_id,
            doc.fecha_emision,
            error_msg,
        ])

    return response


def _apply_filters(qs, filters):
    """Apply common filters to a document queryset."""
    if not filters:
        return qs

    if filters.get("estado"):
        qs = qs.filter(estado=filters["estado"])
    if filters.get("encf"):
        qs = qs.filter(encf__icontains=filters["encf"])
    if filters.get("track_id"):
        qs = qs.filter(track_id__icontains=filters["track_id"])
    if filters.get("fecha_desde"):
        qs = qs.filter(fecha_emision__gte=filters["fecha_desde"])
    if filters.get("fecha_hasta"):
        qs = qs.filter(fecha_emision__lte=filters["fecha_hasta"])
    if filters.get("tipo_documento"):
        qs = qs.filter(tipo_documento=filters["tipo_documento"])

    return qs
