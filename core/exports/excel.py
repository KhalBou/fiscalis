"""Exports Excel (openpyxl) : chefs de redressement, suivi par étape, risque, échéances.

Python pur : les fonctions reçoivent des structures simples et renvoient le classeur en octets.
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

HEADER_FILL = PatternFill("solid", fgColor="1F2A44")
HEADER_FONT = Font(bold=True, color="FFFFFF")
MONEY = '#,##0.00 "€"'
DATE = "DD/MM/YYYY"
DISCLAIMER = ("Outil d'aide au suivi. Ne remplace pas l'analyse d'un professionnel. Délais à vérifier au regard des "
              "textes en vigueur et de la jurisprudence.")


def _sheet(ws: Worksheet, title: str, headers: Sequence[str], rows: Iterable[Sequence[Any]],
           money_cols: Iterable[int] = (), date_cols: Iterable[int] = (), widths: Sequence[int] | None = None) -> None:
    ws.title = title[:31]
    ws.append(list(headers))
    for cell in ws[1]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    count = 0
    for row in rows:
        ws.append(list(row))
        count += 1
    money, dates = set(money_cols), set(date_cols)
    for row_cells in ws.iter_rows(min_row=2, max_row=count + 1):
        for idx, cell in enumerate(row_cells, start=1):
            if idx in money:
                cell.number_format = MONEY
            elif idx in dates:
                cell.number_format = DATE
            else:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    for idx, header in enumerate(headers, start=1):
        width = (widths[idx - 1] if widths and idx <= len(widths) else max(12, min(50, len(header) + 4)))
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"
    if count:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{count + 1}"
    ws.cell(row=count + 3, column=1, value=DISCLAIMER).font = Font(italic=True, color="5F6573")


def case_workbook(
    *,
    case_label: str,
    adjustments: list[dict[str, Any]],
    stage_labels: Sequence[str],
    stage_matrix: list[list[str]],
    risk_lines: list[dict[str, Any]],
    deadlines: list[dict[str, Any]],
    generated_on: date,
) -> bytes:
    """Classeur d'un dossier : chefs, suivi par étape, risque, échéances."""
    wb = Workbook()
    _sheet(wb.active, "Chefs de redressement",
           ["Chef de redressement", "Nature", "Impôt", "Exercice", "Base légale", "Droits", "Intérêts",
            "Majoration (%)", "Majorations", "Position", "Succès", "Provision", "Statut", "Argumentaire"],
           ([a.get(k) for k in ("title", "nature", "tax", "fiscal_year", "legal_basis", "duties", "interest",
                                 "penalty_rate", "penalties", "position", "success_probability", "provision",
                                 "status", "argument")] for a in adjustments),
           money_cols=(6, 7, 9, 12), widths=[40, 24, 8, 10, 22, 14, 14, 10, 14, 12, 10, 14, 20, 50])
    _sheet(wb.create_sheet(), "Suivi par étape", ["Chef de redressement", *stage_labels],
           ([a["title"], *cells] for a, cells in zip(adjustments, stage_matrix, strict=True)),
           widths=[40, *([18] * len(stage_labels))])
    _sheet(wb.create_sheet(), "Risque",
           ["Chef de redressement", "Enjeu", "Probabilité de succès", "Risque (valeur attendue)",
            "Montant le plus probable", "Provision"],
           ([r["title"], r["at_stake"], r["probability"], r["expected"], r["most_likely"], r["provision"]]
            for r in risk_lines),
           money_cols=(2, 4, 5, 6), widths=[40, 16, 14, 18, 18, 16])
    _sheet(wb.create_sheet(), "Échéances",
           ["Échéance", "Nature", "Date mise en avant", "Date légale", "Statut", "Sources"],
           ([d["label"], d["kind"], d["display"], d["legal"], d["status"], d["sources"]] for d in deadlines),
           date_cols=(3, 4), widths=[50, 22, 14, 14, 14, 50])
    info = wb.create_sheet("Informations")
    info.append(["Dossier", case_label])
    info.append(["Export du", generated_on])
    info["B2"].number_format = DATE
    info.append(["Avertissement", DISCLAIMER])
    info.column_dimensions["A"].width, info.column_dimensions["B"].width = 16, 90
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def deadlines_workbook(rows: list[dict[str, Any]], generated_on: date) -> bytes:
    """Classeur de toutes les échéances (page Échéances)."""
    wb = Workbook()
    _sheet(wb.active, "Échéances",
           ["Dossier", "Entité", "Échéance", "Nature", "Date mise en avant", "Date légale", "Statut", "À confirmer",
            "Sources"],
           ([r["case"], r["entity"], r["label"], r["kind"], r["display"], r["legal"], r["status"], r["to_confirm"],
             r["sources"]] for r in rows),
           date_cols=(5, 6), widths=[14, 26, 50, 22, 14, 14, 12, 10, 50])
    wb.active.cell(row=len(rows) + 4, column=1, value=f"Export du {generated_on:%d/%m/%Y}")
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
