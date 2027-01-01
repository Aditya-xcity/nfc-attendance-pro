"""PDF and Excel report builders. Text is escaped / guarded against markup and formula injection."""
from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import openpyxl
from openpyxl.styles import Font
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PRIMARY, INK, MUTED, RULE = colors.HexColor("#2563EB"), colors.HexColor("#17202A"), colors.HexColor("#64748B"), colors.HexColor("#E2E8F0")
PHOTO_NAME = re.compile(r"[\w.\-]+\.(jpe?g|png)", re.I)
THUMB = 11 * mm

_base = getSampleStyleSheet()["Normal"]
BODY = ParagraphStyle("body", parent=_base, fontName="Helvetica", fontSize=9, leading=11, textColor=INK)
MUTED_STYLE = ParagraphStyle("muted", parent=BODY, textColor=MUTED)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=PRIMARY)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=12, leading=16, spaceBefore=14, spaceAfter=6)
TH = ParagraphStyle("th", parent=BODY, textColor=colors.white, fontName="Helvetica-Bold")
STAT = ParagraphStyle("stat", parent=BODY, alignment=TA_CENTER, fontName="Helvetica-Bold", fontSize=16, leading=20)
STAT_LABEL = ParagraphStyle("statl", parent=MUTED_STYLE, alignment=TA_CENTER, fontSize=8)


def _p(text, style=BODY) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "")), style)


def _thumb(photo_url: str | None, photo_dir: Path):
    """Small JPEG thumbnail of a photo that really lives inside photo_dir, else an empty cell."""
    name = Path(photo_url or "").name
    if not PHOTO_NAME.fullmatch(name):
        return ""
    path = (photo_dir / name).resolve()
    if not path.is_relative_to(photo_dir.resolve()) or not path.is_file():
        return ""
    try:
        with PILImage.open(path) as im:
            im.thumbnail((200, 200))
            w, h = im.size
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=80)
    except OSError:
        return ""
    buf.seek(0)
    scale = THUMB / max(w, h)
    return Image(buf, width=w * scale, height=h * scale)


def _table(rows: list[list], widths: list[float]) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PRIMARY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _footer(canvas, text: str) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, text)
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()


def build_pdf(path: Path, session: dict, roster: list[dict], stats: dict, photo_dir: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"Attendance {session['session_id']}", author="NFC Attendance")
    width = A4[0] - 36 * mm
    label = lambda t: _p(t, MUTED_STYLE)  # noqa: E731
    class_time = f"{session['class_start']} - {session['class_end']}" if session["class_start"] else "-"
    meta = [[label("Subject"), _p(session["subject"]), label("Section"), _p(session["section"])],
            [label("Date"), _p(session["started_at"][:10]), label("Class time"), _p(class_time)],
            [label("Started"), _p(session["started_at"].replace("T", " ")), label("Ended"),
             _p(session["ended_at"].replace("T", " ") or "in progress")]]
    meta_t = Table(meta, colWidths=[20 * mm, width / 2 - 20 * mm, 24 * mm, width / 2 - 24 * mm])
    meta_t.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 0.8, PRIMARY), ("LINEBELOW", (0, -1), (-1, -1), 0.4, RULE),
                                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    values = [stats["total"], stats["present"], stats["absent"], f"{stats['percent']}%"]
    stat_t = Table([[_p(v, STAT) for v in values], [_p(t, STAT_LABEL) for t in ("Enrolled", "Present", "Absent", "Attendance")]],
                   colWidths=[width / 4] * 4)
    stat_t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, RULE), ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE),
                                ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story = [_p("Attendance Report", H1), Spacer(1, 4 * mm), meta_t, Spacer(1, 5 * mm), stat_t]

    present = [r for r in roster if r["status"] == "present"]
    absent = [r for r in roster if r["status"] != "present"]
    story.append(_p(f"Present ({len(present)})", H2))
    if present:
        rows = [[_p(h, TH) for h in ("Roll", "Name", "Enrollment", "Time", "Method", "Photo")]]
        rows += [[_p(r["roll_no"]), _p(r["name"]), _p(r["enrollment_no"]), _p(r["time"]), _p((r["method"] or "").upper()),
                  _thumb(r["photo_url"], photo_dir)] for r in present]
        story.append(_table(rows, [14 * mm, width - 100 * mm, 32 * mm, 20 * mm, 18 * mm, 16 * mm]))
    else:
        story.append(_p("No students were marked present.", MUTED_STYLE))
    story.append(_p(f"Absent ({len(absent)})", H2))
    if absent:
        rows = [[_p(h, TH) for h in ("Roll", "Name", "Enrollment")]]
        rows += [[_p(r["roll_no"]), _p(r["name"]), _p(r["enrollment_no"])] for r in absent]
        story.append(_table(rows, [14 * mm, width - 46 * mm, 32 * mm]))
    else:
        story.append(_p("Everyone was present.", MUTED_STYLE))
    stamp = f"Generated {datetime.now():%Y-%m-%d %H:%M} - session {session['session_id']}"
    doc.build(story, onFirstPage=lambda c, d: _footer(c, stamp), onLaterPages=lambda c, d: _footer(c, stamp))


def _safe_cell(value):
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@") else value


def xlsx_bytes(sheet_title: str, header: list[str], rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([_safe_cell(v) for v in row])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, str):
                c.data_type = "s"
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(40, max(len(str(c.value or "")) for c in col) + 2)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def session_xlsx(session: dict, roster: list[dict]) -> bytes:
    rows = [[r["roll_no"], r["name"], r["enrollment_no"], r["student_id"], session["section"], session["subject"],
             session["started_at"][:10], r["status"].title(), r["time"] or "", (r["method"] or "").upper()] for r in roster]
    return xlsx_bytes("Attendance", ["Roll No", "Name", "Enrollment No", "Student ID", "Section", "Subject", "Date",
                                     "Status", "Time", "Method"], rows)


def students_xlsx(students: list[dict]) -> bytes:
    rows = [[s["name"], s["enrollment_no"], s["roll_no"], s["section"], s["subject"], s["nfc_uid"]] for s in students]
    return xlsx_bytes("Students", ["Name", "Enrollment No", "Roll No", "Section", "Subject", "NFC UID"], rows)
