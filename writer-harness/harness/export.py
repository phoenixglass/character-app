"""Export output files to .txt, .docx, and .pdf formats."""

import io
from pathlib import Path

from docx import Document
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.units import inch


def to_txt(text: str) -> bytes:
    """Return plain UTF-8 bytes."""
    return text.encode("utf-8")


def to_docx(text: str, title: str = "") -> bytes:
    """Build a .docx in memory and return its bytes."""
    doc = Document()
    if title:
        doc.add_heading(title, level=1)
    for paragraph in text.split("\n\n"):
        doc.add_paragraph(paragraph.strip())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def to_pdf(text: str, title: str = "") -> bytes:
    """Build a .pdf in memory and return its bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=inch,
        rightMargin=inch,
        topMargin=inch,
        bottomMargin=inch,
    )
    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=11,
        leading=15,
        spaceAfter=10,
    )
    story = []
    if title:
        story.append(Paragraph(title, styles["Title"]))
        story.append(Spacer(1, 0.25 * inch))
    for paragraph in text.split("\n\n"):
        clean = paragraph.strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        clean = clean.replace("\n", "<br/>")
        if clean:
            story.append(Paragraph(clean, body_style))
    doc.build(story)
    return buf.getvalue()
