"""CSV / JSON / PDF exports of a case and its extracted data."""
from __future__ import annotations

import csv
import io
import json
from xml.sax.saxutils import escape as esc

from ..models import Case


def case_json(case: Case) -> bytes:
    payload = {
        "case": {"id": case.id, "title": case.title, "status": case.status, "priority": case.priority,
                 "description": case.description, "created_at": case.created_at.isoformat()},
        "documents": [{
            "id": d.id, "filename": d.filename, "doc_type": d.doc_type, "status": d.status,
            "summary": d.summary, "fields": d.fields, "compliance_status": d.compliance_status,
            "compliance": d.compliance, "risk_score": d.risk_score, "reviewed": d.reviewed,
        } for d in case.documents],
    }
    return json.dumps(payload, indent=2, default=str).encode()


def case_csv(case: Case) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["document_id", "filename", "doc_type", "field", "value", "confidence",
                     "compliance_status", "risk_score"])
    for d in case.documents:
        for f in d.fields or [{"label": "", "value": "", "confidence": ""}]:
            writer.writerow([d.id, d.filename, d.doc_type, f["label"], f["value"], f["confidence"],
                             d.compliance_status, d.risk_score])
    return buf.getvalue().encode()


def case_pdf(case: Case) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            title=f"Case report - {case.title}")
    story = [Paragraph("DocuMind AI - Case Report", styles["Title"]),
             Paragraph(f"<b>{esc(case.title)}</b> &nbsp; (status: {case.status}, priority: {case.priority})", styles["Normal"]),
             Spacer(1, 6)]
    if case.description:
        story += [Paragraph(esc(case.description), styles["BodyText"]), Spacer(1, 8)]
    colour = {"PASS": colors.HexColor("#16a34a"), "WARN": colors.HexColor("#d97706"), "FAIL": colors.HexColor("#dc2626")}
    for d in case.documents:
        story.append(Paragraph(f"{esc(d.filename)} - {d.doc_type or 'unknown'}", styles["Heading2"]))
        status = d.compliance_status or "-"
        story.append(Paragraph(
            f"Compliance: <font color='{colour.get(status, colors.black).hexval()}'><b>{status}</b></font>"
            f" &nbsp; Risk score: {d.risk_score if d.risk_score is not None else '-'}", styles["Normal"]))
        if d.summary:
            story.append(Paragraph(esc(d.summary), styles["BodyText"]))
        rows = [["Field", "Value", "Confidence"]] + [
            [f["label"][:40], Paragraph(esc(str(f["value"])[:200]) or "-", styles["BodyText"]), f"{f['confidence']:.0%}"]
            for f in (d.fields or [])[:25]]
        if len(rows) > 1:
            table = Table(rows, colWidths=[45 * mm, 100 * mm, 25 * mm])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e1b4b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]))
            story += [Spacer(1, 4), table]
        issues = [r for r in (d.compliance or []) if r["status"] != "PASS"]
        for r in issues:
            story.append(Paragraph(f"• [{r['status']}] {esc(r['message'])}", styles["BodyText"]))
        story.append(Spacer(1, 10))
    doc.build(story)
    return buf.getvalue()
