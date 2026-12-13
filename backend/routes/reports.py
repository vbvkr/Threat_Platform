
"""
THREATPLATFORM - Report Routes

Generates downloadable PDF reports for investigations.
"""

from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

from db import get_db
from models import Investigation, Flow


router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
)


def risk_level(score: float) -> str:
    if score >= 80:
        return "Critical"
    if score >= 60:
        return "High"
    if score >= 35:
        return "Medium"
    if score > 0:
        return "Low"
    return "No Risk"


def generate_pdf(investigation, flows):
    from services.report_generator import report_generator
    return report_generator.generate_pdf(investigation, flows)


@router.get("/{inv_id}/pdf")
def download_investigation_report(
    inv_id: int,
    db: Session = Depends(get_db),
):
    """Generate and download an investigation PDF report."""

    investigation = db.get(Investigation, inv_id)

    if investigation is None:
        raise HTTPException(404, "Investigation not found.")

    flows = (
        db.query(Flow)
        .filter(Flow.investigation_id == inv_id)
        .order_by(Flow.row.asc())
        .all()
    )

    try:
        pdf_buffer = generate_pdf(investigation, flows)
    except Exception as exc:
        raise HTTPException(
            500,
            f"PDF report generation failed: {str(exc)}",
        )

    filename = f"ThreatPlatform_Investigation_{inv_id}.pdf"

    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )
