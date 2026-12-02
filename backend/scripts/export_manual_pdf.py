"""Dev-only: render domain/manufacturing/docs/cv-100-conveyor-vfd-manual.md to PDF (reportlab).

Run: cd backend && uv run python scripts/export_manual_pdf.py
Headings are written as plain numbered lines (`4.2 Troubleshooting`) so the PDF heading
detector in app.services.ingest.split can section the text. Not part of the app runtime.
"""

import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

DOCS = Path(__file__).resolve().parents[2] / "domain" / "manufacturing" / "docs"
SRC = DOCS / "cv-100-conveyor-vfd-manual.md"
OUT = DOCS / "cv-100-conveyor-vfd-manual.pdf"


def _table(rows: list[list[str]], body: ParagraphStyle) -> Table:
    data = [[Paragraph(escape(c), body) for c in r] for r in rows]
    t = Table(data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e5e7eb")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return t


def build(src: Path, out: Path) -> None:
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13)
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=20)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], spaceBefore=10)
    h3 = ParagraphStyle("h3", parent=ss["Heading3"], spaceBefore=6)
    flow: list = []
    table: list[list[str]] = []

    def flush() -> None:
        if table:
            flow.extend([_table(table, body), Spacer(1, 4 * mm)])
            table.clear()

    for line in src.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r"-+", c) for c in cells):
                table.append(cells)
            continue
        flush()
        if not line.strip():
            continue
        if line.startswith("# "):
            flow.append(Paragraph(escape(line[2:]), h1))
        elif line.startswith("## "):
            flow.append(Paragraph(escape(line[3:]), h2))
        elif line.startswith("### "):
            flow.append(Paragraph(escape(line[4:]), h3))
        elif line.startswith("> "):
            flow.append(Paragraph(f"<b>{escape(line[2:])}</b>", body))
        elif line.startswith("- "):
            flow.append(Paragraph("&bull; " + escape(line[2:]), body))
        else:
            flow.append(Paragraph(escape(line), body))
    flush()
    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        title="CV-100 Conveyor VFD Manual (SYNTHETIC)",
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    doc.build(flow)


if __name__ == "__main__":
    build(SRC, OUT)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)", file=sys.stdout)
