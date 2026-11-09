from __future__ import annotations

import csv
import io
import re
import html
from typing import Optional

from backend.chats.utils.text_utils import (
    normalize_text,
    extract_title,
    is_bullet_line,
    get_table_header_and_rows,
)


def generate_csv_from_text(text: str, user_title: Optional[str] = None) -> io.StringIO:
    headers, rows = get_table_header_and_rows(text)
    title = extract_title(text, user_title)

    output = io.StringIO(newline="")
    writer = csv.writer(output)

    writer.writerow([title])
    writer.writerow([])
    writer.writerow(headers)

    for row in rows:
        writer.writerow(row)

    output.seek(0)
    return output


def generate_doc_from_text(text: str, user_title: Optional[str] = None) -> io.BytesIO:
    from docx import Document
    from docx.shared import Pt, Inches, RGBColor

    headers, rows = get_table_header_and_rows(text)
    title = extract_title(text, user_title)

    document = Document()

    # Title
    heading = document.add_heading(title, 0)
    heading.alignment = 1

    if headers == ["Content"]:
        lines = text.splitlines()
        for line in lines:
            trimmed = line.strip()
            if not trimmed:
                document.add_paragraph()
                continue
            if trimmed.startswith("# "):
                h = document.add_heading(trimmed[2:], level=1)
                h.style.font.color.rgb = RGBColor(30, 41, 59)
            elif trimmed.startswith("## "):
                h = document.add_heading(trimmed[3:], level=2)
                h.style.font.color.rgb = RGBColor(79, 70, 229)
            elif trimmed.startswith("### "):
                h = document.add_heading(trimmed[4:], level=3)
            elif is_bullet_line(trimmed):
                clean_bullet = re.sub(r"^\s*[-*•]\s+", "", trimmed).strip()
                document.add_paragraph(clean_bullet, style="List Bullet")
            else:
                document.add_paragraph(trimmed)
    else:
        table = document.add_table(rows=1 + len(rows), cols=len(headers))
        table.style = "Table Grid"

        header_cells = table.rows[0].cells
        for col, key in enumerate(headers):
            header_cells[col].text = str(key)

        for i, row in enumerate(rows, start=1):
            for col in range(len(headers)):
                value = row[col] if col < len(row) else ""
                table.rows[i].cells[col].text = str(value)

    file_stream = io.BytesIO()
    document.save(file_stream)
    file_stream.seek(0)
    return file_stream


def _format_markdown_for_reportlab(text: str) -> str:
    """Safely convert markdown bold/italic/entities into ReportLab XML-like tags."""
    # Escape HTML special chars first
    clean = html.escape(text)
    clean = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2" color="#1d4ed8"><u>\1</u></a>', clean)
    # Convert **bold** to <b>bold</b>
    clean = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", clean)
    # Convert *italic* or _italic_ to <i>italic</i>
    clean = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<i>\1</i>", clean)
    clean = re.sub(r"(?<!_)_([^_]+?)_(?!_)", r"<i>\1</i>", clean)
    # Convert `code` to <font name="Courier">code</font>
    clean = re.sub(r"`([^`]+?)`", r'<font face="Courier">\1</font>', clean)
    return clean


def _build_pdf_styles():
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT, TA_CENTER
    from reportlab.lib import colors

    styles = getSampleStyleSheet()

    if "DocTitle" not in styles:
        styles.add(
            ParagraphStyle(
                name="DocTitle",
                parent=styles["Title"],
                alignment=TA_LEFT,
                fontName="Helvetica-Bold",
                fontSize=20,
                leading=24,
                textColor=colors.HexColor("#1e1b4b"),
                spaceAfter=6,
            )
        )

    if "DocSubTitle" not in styles:
        styles.add(
            ParagraphStyle(
                name="DocSubTitle",
                parent=styles["Normal"],
                alignment=TA_LEFT,
                fontName="Helvetica",
                fontSize=10,
                leading=13,
                textColor=colors.HexColor("#64748b"),
                spaceAfter=14,
            )
        )

    if "SectionHeader" not in styles:
        styles.add(
            ParagraphStyle(
                name="SectionHeader",
                parent=styles["Heading2"],
                alignment=TA_LEFT,
                fontName="Helvetica-Bold",
                fontSize=13,
                leading=16,
                textColor=colors.HexColor("#4338ca"),
                spaceBefore=10,
                spaceAfter=5,
            )
        )

    if "SubSectionHeader" not in styles:
        styles.add(
            ParagraphStyle(
                name="SubSectionHeader",
                parent=styles["Heading3"],
                alignment=TA_LEFT,
                fontName="Helvetica-Bold",
                fontSize=11,
                leading=14,
                textColor=colors.HexColor("#334155"),
                spaceBefore=6,
                spaceAfter=3,
            )
        )

    if "DocBody" not in styles:
        styles.add(
            ParagraphStyle(
                name="DocBody",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=9.5,
                leading=13,
                textColor=colors.HexColor("#1e293b"),
                spaceAfter=4,
                alignment=TA_LEFT,
            )
        )

    if "DocBullet" not in styles:
        styles.add(
            ParagraphStyle(
                name="DocBullet",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=9.5,
                leading=13,
                textColor=colors.HexColor("#1e293b"),
                leftIndent=14,
                firstLineIndent=-10,
                spaceAfter=3,
                alignment=TA_LEFT,
            )
        )

    return styles


def is_explicit_markdown_table(text: str) -> bool:
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    table_lines = [l for l in lines if l.startswith("|") and l.endswith("|")]
    has_separator = any(re.match(r"^\|(?:\s*:?-+:?\s*\|)+$", l) for l in table_lines)
    return len(table_lines) >= 3 and has_separator


def generate_pdf_from_text(text: str, user_title: Optional[str] = None) -> io.BytesIO:
    """Generate high-quality professional ATS-friendly PDF from document text or structured table."""
    from reportlab.platypus import (
        SimpleDocTemplate,
        Table,
        TableStyle,
        Paragraph,
        Spacer,
        HRFlowable,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT, TA_CENTER
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter

    buffer = io.BytesIO()

    # 1. If explicit markdown table syntax is present, render structured grid table
    if is_explicit_markdown_table(text):
        headers, rows = get_table_header_and_rows(text)
        title = extract_title(text, user_title)
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            leftMargin=36,
            rightMargin=36,
            topMargin=36,
            bottomMargin=36,
        )
        styles = _build_pdf_styles()
        elements = [
            Paragraph(_format_markdown_for_reportlab(title), styles["DocTitle"]),
            Paragraph("Vitya AI &bull; Tabular Data Export", styles["DocSubTitle"]),
            HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cbd5e1"), spaceAfter=12),
        ]
        table_data = [[Paragraph(_format_markdown_for_reportlab(str(h)), styles["SubSectionHeader"]) for h in headers]]
        for row in rows:
            table_data.append([Paragraph(_format_markdown_for_reportlab(str(cell)), styles["DocBody"]) for cell in row])
        table = Table(table_data, repeatRows=1)
        table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ])
        )
        elements.append(table)
        doc.build(elements)
        buffer.seek(0)
        return buffer

    # 2. Professional ATS-Friendly Document & Resume Layout
    # Strip any conversational preamble
    doc_match = re.search(r"(?:---\s*\n+)?(#{1,4}\s+\**[A-Za-z\s]{3,}\**.*)", text, flags=re.DOTALL)
    clean_body = doc_match.group(1).strip() if (doc_match and len(doc_match.group(1).strip()) > 80) else text.strip()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=30,
        rightMargin=30,
        topMargin=26,
        bottomMargin=26,
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle('DocHeaderName', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=16, leading=19, textColor=colors.HexColor('#0f172a'), alignment=TA_CENTER, spaceAfter=2))
    styles.add(ParagraphStyle('DocHeaderContact', parent=styles['Normal'], fontName='Helvetica', fontSize=8.5, leading=11.5, textColor=colors.HexColor('#475569'), alignment=TA_CENTER, spaceAfter=5))
    styles.add(ParagraphStyle('SectionTitle', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=10, leading=13, textColor=colors.HexColor('#1e40af'), spaceBefore=5, spaceAfter=2))
    styles.add(ParagraphStyle('DocBodyText', parent=styles['Normal'], fontName='Helvetica', fontSize=8.5, leading=11.5, textColor=colors.HexColor('#1e293b'), spaceAfter=2))
    styles.add(ParagraphStyle('DocItemHeading', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=9, leading=12, textColor=colors.HexColor('#0f172a'), spaceBefore=3, spaceAfter=1))
    styles.add(ParagraphStyle('DocBulletText', parent=styles['Normal'], fontName='Helvetica', fontSize=8.5, leading=11.5, textColor=colors.HexColor('#334155'), leftIndent=10, firstLineIndent=-7, spaceAfter=1.5))
    styles.add(ParagraphStyle('DocSubBulletText', parent=styles['Normal'], fontName='Helvetica', fontSize=8, leading=11, textColor=colors.HexColor('#475569'), leftIndent=18, firstLineIndent=-7, spaceAfter=1.5))

    elements = []
    lines = clean_body.splitlines()
    in_contact_block = False
    contact_parts = []

    for i, line in enumerate(lines):
        raw_l = line
        trimmed = line.strip()
        if not trimmed or trimmed == '---':
            if in_contact_block and contact_parts:
                elements.append(Paragraph(" &bull; ".join(contact_parts), styles['DocHeaderContact']))
                elements.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#2563eb"), spaceAfter=5, spaceBefore=2))
                contact_parts = []
                in_contact_block = False
            continue

        # Header / Candidate Name
        if i < 5 and re.match(r'^#{1,3}\s*\**([A-Za-z\s]+)\**$', trimmed):
            name = re.sub(r'[*#]', '', trimmed).strip()
            elements.append(Paragraph(name, styles['DocHeaderName']))
            in_contact_block = True
            continue

        # Contact line inside contact block
        if in_contact_block and re.match(r'^\s*[-*•]\s*\**([A-Za-z\s]+)\**:\s*(.+)$', trimmed):
            c_val = re.sub(r'^\s*[-*•]\s*', '', trimmed)
            contact_parts.append(_format_markdown_for_reportlab(c_val))
            continue

        if in_contact_block:
            if contact_parts:
                elements.append(Paragraph(" &bull; ".join(contact_parts), styles['DocHeaderContact']))
                elements.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#2563eb"), spaceAfter=5, spaceBefore=2))
                contact_parts = []
            in_contact_block = False

        # Section Headings (e.g. ### **PROJECTS**, ## EDUCATION)
        if re.match(r'^#{1,3}\s+\**([A-Z\s&/]{3,})\**$', trimmed):
            sec_title = re.sub(r'[*#]', '', trimmed).strip()
            elements.append(Paragraph(sec_title, styles['SectionTitle']))
            elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1"), spaceAfter=3, spaceBefore=1))
            continue

        # Numbered items (e.g. 1. **Vitya.ai (AI-Based Personal Finance Advisor)**)
        if re.match(r'^\d+\.\s+\**(.+)\**$', trimmed):
            elements.append(Paragraph(_format_markdown_for_reportlab(trimmed), styles['DocItemHeading']))
            continue

        # Sub-bullet points (indented 2+ spaces or tab)
        if re.match(r'^(?:\s{2,}|	)[-*•]\s+(.+)$', raw_l):
            bullet_c = re.sub(r'^(?:\s{2,}|	)[-*•]\s+', '', raw_l).strip()
            elements.append(Paragraph(f"&bull; {_format_markdown_for_reportlab(bullet_c)}", styles['DocSubBulletText']))
            continue

        # Regular bullet points
        if re.match(r'^\s*[-*•]\s+(.+)$', trimmed):
            bullet_c = re.sub(r'^\s*[-*•]\s+', '', trimmed).strip()
            elements.append(Paragraph(f"&bull; {_format_markdown_for_reportlab(bullet_c)}", styles['DocBulletText']))
            continue

        # Regular paragraph text
        elements.append(Paragraph(_format_markdown_for_reportlab(trimmed), styles['DocBodyText']))

    if in_contact_block and contact_parts:
        elements.append(Paragraph(" &bull; ".join(contact_parts), styles['DocHeaderContact']))
        elements.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#2563eb"), spaceAfter=5, spaceBefore=2))

    doc.build(elements)
    buffer.seek(0)
    return buffer
