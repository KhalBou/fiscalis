"""Bordereau de communication de pièces numéroté : export Word (.docx) et PDF.

Python pur (python-docx, fpdf2), génération locale. Le PDF utilise une police Unicode du système
(DejaVu Sans ou Liberation Sans) si elle est disponible, sinon Helvetica avec translittération.
"""

from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from core.deadlines.calendar_fr import format_date_fr, format_date_long_fr

FONT_CANDIDATES = (
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
)


@dataclass(frozen=True)
class Exhibit:
    number: int
    label: str
    document_date: date | None = None


@dataclass
class ExhibitSheet:
    title: str
    recipient: str
    produced_on: date
    case_reference: str
    case_title: str
    entity: str
    items: list[Exhibit] = field(default_factory=list)
    signatory: str | None = None

    @property
    def range_label(self) -> str:
        if not self.items:
            return "aucune pièce"
        first, last = self.items[0].number, self.items[-1].number
        return f"pièce n° {first}" if first == last else f"pièces n° {first} à {last}"


def _date_or_dash(day: date | None) -> str:
    return format_date_fr(day) if day else "—"


# --------------------------------------------------------------------------- Word


def to_docx(sheet: ExhibitSheet) -> bytes:
    import docx
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    document = docx.Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    for section in document.sections:
        section.left_margin = section.right_margin = Cm(2.2)

    heading = document.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run("BORDEREAU DE COMMUNICATION DE PIÈCES")
    run.bold = True
    run.font.size = Pt(15)
    subtitle = document.add_paragraph(sheet.title)
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

    info = document.add_paragraph()
    for label, value in (("Destinataire", sheet.recipient), ("Société", sheet.entity),
                         ("Dossier", f"{sheet.case_reference} — {sheet.case_title}"),
                         ("Date", format_date_long_fr(sheet.produced_on)), ("Pièces", sheet.range_label)):
        info.add_run(f"{label} : ").bold = True
        info.add_run(f"{value}\n")

    table = document.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    header = table.rows[0].cells
    for cell, text in zip(header, ("N°", "Intitulé de la pièce", "Date"), strict=True):
        cell.text = ""
        cell.paragraphs[0].add_run(text).bold = True
    for item in sheet.items:
        cells = table.add_row().cells
        cells[0].text = str(item.number)
        cells[1].text = item.label
        cells[2].text = _date_or_dash(item.document_date)
    for row in table.rows:
        row.cells[0].width, row.cells[1].width, row.cells[2].width = Cm(1.5), Cm(12), Cm(3)

    if sheet.signatory:
        closing = document.add_paragraph(f"\nFait le {format_date_fr(sheet.produced_on)}\n{sheet.signatory}")
        closing.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# --------------------------------------------------------------------------- PDF


def _find_font() -> tuple[str, str] | None:
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).exists() and Path(bold).exists():
            return regular, bold
    return None


def _latin1(text: str) -> str:
    replacements = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "€": "EUR",
                    "\u202f": " ", "\u00a0": " ", "œ": "oe", "Œ": "OE"}
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return unicodedata.normalize("NFC", text).encode("latin-1", "replace").decode("latin-1")


def to_pdf(sheet: ExhibitSheet, *, font_paths: tuple[str, str] | bool | None = True) -> bytes:
    """PDF A4. `font_paths=False` force Helvetica (tests)."""
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(auto=True, margin=18)
    fonts = _find_font() if font_paths is True else (font_paths or None)
    if fonts:
        pdf.add_font("Body", "", fonts[0])
        pdf.add_font("Body", "B", fonts[1])
        family, clean = "Body", (lambda s: s)
    else:
        family, clean = "helvetica", _latin1

    pdf.add_page()
    pdf.set_font(family, "B", 14)
    pdf.cell(0, 9, clean("BORDEREAU DE COMMUNICATION DE PIÈCES"), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(family, "", 11)
    pdf.multi_cell(0, 6, clean(sheet.title), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    for label, value in (("Destinataire", sheet.recipient), ("Société", sheet.entity),
                         ("Dossier", f"{sheet.case_reference} — {sheet.case_title}"),
                         ("Date", format_date_long_fr(sheet.produced_on)), ("Pièces", sheet.range_label)):
        pdf.set_font(family, "B", 10)
        pdf.cell(32, 6, clean(f"{label} :"))
        pdf.set_font(family, "", 10)
        pdf.multi_cell(0, 6, clean(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    widths = (16, 124, 30)
    pdf.set_font(family, "B", 10)
    pdf.set_fill_color(242, 241, 236)
    for width, text in zip(widths, ("N°", "Intitulé de la pièce", "Date"), strict=True):
        pdf.cell(width, 8, clean(text), border=1, fill=True, align="C")
    pdf.ln()
    pdf.set_font(family, "", 10)
    with pdf.table(col_widths=widths, first_row_as_headings=False, line_height=6,
                   text_align=("CENTER", "LEFT", "CENTER")) as table:
        for item in sheet.items:
            row = table.row()
            row.cell(str(item.number))
            row.cell(clean(item.label))
            row.cell(clean(_date_or_dash(item.document_date)))

    if sheet.signatory:
        pdf.ln(8)
        pdf.multi_cell(0, 6, clean(f"Fait le {format_date_fr(sheet.produced_on)}\n{sheet.signatory}"), align="R")
    return bytes(pdf.output())
