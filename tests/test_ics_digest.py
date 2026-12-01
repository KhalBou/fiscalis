from datetime import date, datetime

import icalendar

from core.digest import DigestItem, build_digest, render_html, render_text
from core.exports.ics import CalendarItem, _fold, build_ics

TODAY = date(2026, 12, 1)


def test_ics_valide_et_complet():
    items = [CalendarItem("fiscalis-deadline-1@fiscalis", "Observations ou acceptation de la proposition de "
                          "rectification, avec un titre très long pour forcer le pliage des lignes ; virgule",
                          date(2026, 12, 4), date(2026, 12, 11), "VC-2026-01", "Délai à respecter",
                          "LPF R*57-1 ; BOI-CF-IOR-10-50-10 § 192", to_confirm=True)]
    text = build_ics(items, reminder_days=[30, 7, 1, 0], now=datetime(2026, 12, 1, 8, 0))
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    cal = icalendar.Calendar.from_ical(text)
    events = [c for c in cal.walk("VEVENT")]
    assert len(events) == 1
    ev = events[0]
    assert ev.decoded("DTSTART") == date(2026, 12, 4)
    assert "date légale 11/12/2026" in str(ev["SUMMARY"]) and "[à confirmer]" in str(ev["SUMMARY"])
    assert "virgule" in str(ev["SUMMARY"])
    assert "Ne remplace pas" in str(ev["DESCRIPTION"])
    assert len([a for a in ev.walk("VALARM")]) == 3  # J-30, J-7, J-1 (J0 ignoré)
    assert str(ev["UID"]) == "fiscalis-deadline-1@fiscalis"


def test_pliage_utf8():
    parts = _fold("SUMMARY:" + "é" * 100)
    assert all(len(p.encode()) <= 75 for p in parts) and all(p.startswith(" ") for p in parts[1:])


def test_recapitulatif():
    items = [
        DigestItem("VC-1", "Réponse à la PR", date(2026, 11, 28), date(2026, 12, 4), "Délai à respecter"),
        DigestItem("VC-1", "Saisine de la commission", date(2026, 12, 3), None, "Délai à respecter", True),
        DigestItem("CT-7", "Réclamation", date(2026, 12, 16), None, "Délai à respecter"),  # J-15
        DigestItem("CT-7", "Saisine du TA", date(2027, 1, 20), None, "Ouverture"),  # hors rappel
    ]
    digest = build_digest(items, TODAY, reminder_days=[30, 15, 7], pending=["VC-4 · Réponse aux observations"])
    assert [i.title for i in digest.overdue] == ["Réponse à la PR"]
    assert [i.title for i in digest.imminent] == ["Saisine de la commission"]
    assert [(d, i.title) for d, i in digest.reminders] == [(15, "Réclamation")]
    assert "1 dépassée(s)" in digest.subject and "1 notification(s) en attente" in digest.subject
    text = render_text(digest)
    assert "28/11/2026 (J+3)" in text and "03/12/2026 (J-2)" in text and "[à confirmer]" in text
    assert "date légale 04/12/2026" in text and "Ne remplace pas" in text
    html = render_html(digest)
    assert "#B23B3B" in html and "Réclamation" in html and "<script" not in html
    empty = build_digest([], TODAY, reminder_days=[7])
    assert empty.empty and "Aucune échéance" in render_text(empty) and "Aucune échéance" in render_html(empty)
    assert build_digest([DigestItem("X", "Y", TODAY, None, "Z")], TODAY, reminder_days=[]).imminent
