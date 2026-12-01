"""Export iCalendar (.ics, RFC 5545) des échéances, pour import dans Outlook (Python pur, sans dépendance).

Chaque échéance donne un événement « journée entière » à la date mise en avant (date de sécurité pour
un délai à respecter), avec la date légale dans le titre et des rappels aux jours paramétrés.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

PRODID = "-//Fiscalis//Echeances//FR"
DISCLAIMER = ("Outil d'aide au suivi. Ne remplace pas l'analyse d'un professionnel. Délais à vérifier au regard des "
              "textes en vigueur et de la jurisprudence.")


@dataclass(frozen=True)
class CalendarItem:
    uid: str
    title: str
    day: date
    legal_date: date | None
    case_reference: str
    kind_label: str
    sources: str
    to_confirm: bool = False


def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line: str) -> list[str]:
    """Pliage des lignes à 75 octets (RFC 5545 § 3.1), sans couper un caractère UTF-8."""
    out: list[str] = []
    current, size = "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        limit = 75 if not out else 74  # les lignes de continuation commencent par une espace
        if size + width > limit:
            out.append(current)
            current, size = char, width
        else:
            current += char
            size += width
    out.append(current)
    return [out[0], *(" " + part for part in out[1:])]


def build_ics(items: Iterable[CalendarItem], *, reminder_days: Sequence[int] = (), now: datetime | None = None,
              calendar_name: str = "Fiscalis — échéances") -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_escape(calendar_name)}"]
    for item in items:
        legal = f" (date légale {item.legal_date:%d/%m/%Y})" if item.legal_date and item.legal_date != item.day else ""
        flag = " [à confirmer]" if item.to_confirm else ""
        summary = f"{item.case_reference} — {item.title}{legal}{flag}"
        description = (f"{item.kind_label}. Date mise en avant : {item.day:%d/%m/%Y}"
                       + (f" ; date légale : {item.legal_date:%d/%m/%Y}" if item.legal_date else "")
                       + f".\nSources : {item.sources}\n{DISCLAIMER}")
        lines += ["BEGIN:VEVENT", f"UID:{item.uid}", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{item.day:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{item.day + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{_escape(summary)}", f"DESCRIPTION:{_escape(description)}",
                  "TRANSP:TRANSPARENT", "CATEGORIES:Fiscalis"]
        for days in sorted({d for d in reminder_days if d > 0}, reverse=True):
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escape(summary)}",
                      f"TRIGGER:-P{days}D", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"
