"""Export .ics des échéances (bouton de téléchargement partagé)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import streamlit as st

from core.exports.ics import CalendarItem, build_ics
from db.models import Deadline
from ui import components as ui


def calendar_items(deadlines: Iterable[Deadline]) -> list[CalendarItem]:
    return [CalendarItem(uid=f"fiscalis-deadline-{d.id}@fiscalis", title=d.label, day=d.display_date,
                         legal_date=d.legal_date, case_reference=d.case.reference,
                         kind_label=ui.KIND_LABELS.get(d.kind, d.kind), sources=d.sources, to_confirm=d.to_confirm)
            for d in deadlines if d.display_date is not None and not d.done and not d.superseded and d.applicable
            and d.kind in ("limite", "ouverture", "vigilance")]


def ics_button(items: list[CalendarItem], *, reminder_days: list[int], filename: str, key: str,
               today: date) -> None:
    st.download_button(
        "Calendrier (.ics)", data=lambda: build_ics(items, reminder_days=reminder_days).encode("utf-8"),
        file_name=filename, mime="text/calendar", icon=":material/calendar_add_on:", on_click="ignore", key=key,
        help="Importer dans Outlook : événements à la date mise en avant (date de sécurité pour un délai à "
             f"respecter), rappels à J-{', J-'.join(str(d) for d in reminder_days)}.",
        disabled=not items,
    )
