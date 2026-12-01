"""Récapitulatif quotidien des échéances (contenu de l'e-mail), Python pur.

Sélection : échéances dépassées, échéances dont la date mise en avant tombe exactement à J-n pour un
jour de rappel paramétré, échéances imminentes (≤ seuil), notifications en attente. L'envoi (SMTP
interne) est fait par scripts/daily_digest.py.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from html import escape

DISCLAIMER = ("Outil d'aide au suivi. Ne remplace pas l'analyse d'un professionnel. Délais à vérifier au regard des "
              "textes en vigueur et de la jurisprudence.")


@dataclass(frozen=True)
class DigestItem:
    case_reference: str
    title: str
    day: date  # date mise en avant (sécurité pour une limite)
    legal_date: date | None
    kind_label: str
    to_confirm: bool = False


@dataclass
class Digest:
    today: date
    overdue: list[DigestItem] = field(default_factory=list)
    reminders: list[tuple[int, DigestItem]] = field(default_factory=list)
    imminent: list[DigestItem] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.overdue or self.reminders or self.imminent or self.pending)

    @property
    def subject(self) -> str:
        parts = []
        if self.overdue:
            parts.append(f"{len(self.overdue)} dépassée(s)")
        urgent = len(self.imminent) + len(self.reminders)
        if urgent:
            parts.append(f"{urgent} à surveiller")
        if self.pending:
            parts.append(f"{len(self.pending)} notification(s) en attente")
        return f"Fiscalis — échéances du {self.today:%d/%m/%Y}" + (f" : {', '.join(parts)}" if parts else "")


def build_digest(items: Sequence[DigestItem], today: date, *, reminder_days: Sequence[int], imminent_days: int = 7,
                 pending: Sequence[str] = ()) -> Digest:
    digest = Digest(today=today, pending=list(pending))
    reminder_set = set(reminder_days)
    for item in sorted(items, key=lambda i: i.day):
        delta = (item.day - today).days
        if delta < 0:
            digest.overdue.append(item)
        elif delta <= imminent_days:
            digest.imminent.append(item)
        elif delta in reminder_set:
            digest.reminders.append((delta, item))
    return digest


def _line(item: DigestItem, today: date) -> str:
    delta = (item.day - today).days
    when = f"J{delta:+d}".replace("+", "-") if delta > 0 else ("J0" if delta == 0 else f"J+{-delta}")
    legal = f" — date légale {item.legal_date:%d/%m/%Y}" if item.legal_date and item.legal_date != item.day else ""
    flag = " [à confirmer]" if item.to_confirm else ""
    return f"{item.day:%d/%m/%Y} ({when}) · {item.case_reference} · {item.title} ({item.kind_label}){legal}{flag}"


def render_text(digest: Digest) -> str:
    out = [digest.subject, ""]
    sections = (("Échéances dépassées", digest.overdue), ("Échéances imminentes", digest.imminent),
                ("Rappels", [i for _, i in digest.reminders]))
    for title, items in sections:
        if items:
            out.append(f"{title} :")
            out += [f"- {_line(i, digest.today)}" for i in items]
            out.append("")
    if digest.pending:
        out.append("Notifications en attente :")
        out += [f"- {p}" for p in digest.pending]
        out.append("")
    if digest.empty:
        out += ["Aucune échéance à signaler aujourd'hui.", ""]
    out.append(DISCLAIMER)
    return "\n".join(out)


def render_html(digest: Digest) -> str:
    def block(title: str, items: Sequence[DigestItem], color: str) -> str:
        if not items:
            return ""
        rows = "".join(f"<li>{escape(_line(i, digest.today))}</li>" for i in items)
        return f'<h3 style="color:{color};font-family:Georgia,serif">{escape(title)}</h3><ul>{rows}</ul>'

    body = (block("Échéances dépassées", digest.overdue, "#B23B3B")
            + block("Échéances imminentes", digest.imminent, "#C08A2E")
            + block("Rappels", [i for _, i in digest.reminders], "#1F2A44"))
    if digest.pending:
        body += ("<h3 style=\"font-family:Georgia,serif\">Notifications en attente</h3><ul>"
                 + "".join(f"<li>{escape(p)}</li>" for p in digest.pending) + "</ul>")
    if digest.empty:
        body += "<p>Aucune échéance à signaler aujourd'hui.</p>"
    footer = f'<p style="color:#5F6573;font-size:12px">{escape(DISCLAIMER)}</p>'
    return (f'<div style="font-family:Arial,sans-serif;color:#1F2A44"><h2 style="font-family:Georgia,serif">'
            f"{escape(digest.subject)}</h2>{body}{footer}</div>")
