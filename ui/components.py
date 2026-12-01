"""Composants d'interface : cartes, badges, compte à rebours, stepper, chronologie, lignes d'échéance."""

from __future__ import annotations

import math
from datetime import date
from html import escape

import streamlit as st

from core.auth import can_edit
from core.deadlines import calendar_fr as cal
from core.deadlines.engine import STATUS_LABELS_FR, DeadlineStatus, countdown_label, days_left
from core.workflow import Phase, StepState

DISCLAIMER = (
    "Outil d'aide au suivi. Ne remplace pas l'analyse d'un professionnel. "
    "Délais à vérifier au regard des textes en vigueur et de la jurisprudence."
)

KIND_LABELS = {
    "limite": "Délai à respecter",
    "ouverture": "Ouverture",
    "vigilance": "Délai de l'administration",
    "information": "Rappel",
}


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def tone_for_days(n: int | None, done: bool = False) -> str:
    """Code couleur : rouge ≤ 7 j, ambre 8–30 j, vert > 30 j, gris si satisfait."""
    if done or n is None:
        return "neutral"
    if n <= 7:
        return "danger"
    if n <= 30:
        return "warn"
    return "ok"


STATUS_TONE = {
    DeadlineStatus.A_VENIR: "ok",
    DeadlineStatus.IMMINENTE: "danger",
    DeadlineStatus.DEPASSEE: "danger",
    DeadlineStatus.SATISFAITE: "neutral",
    DeadlineStatus.SANS_OBJET: "neutral",
}


def badge(text: str, tone: str = "neutral") -> str:
    return f'<span class="fx-badge {tone}">{escape(text)}</span>'


def status_badge(status: DeadlineStatus) -> str:
    return badge(STATUS_LABELS_FR[status], STATUS_TONE[status])


def to_confirm_badge() -> str:
    return '<span class="fx-badge outline" title="Règle ou computation à confirmer">à confirmer</span>'


def breadcrumb(*parts: str) -> None:
    *head, last = parts
    trail = " / ".join(escape(p) for p in head)
    sep = " / " if head else ""
    html(f'<div class="fx-crumb">{trail}{sep}<b>{escape(last)}</b></div>')


def page_header(title: str, *crumbs: str, action: bool = True) -> None:
    """Fil d'Ariane, titre en serif et bouton principal unique « Nouvelle notification »."""
    left, right = st.columns([4, 1.3], vertical_alignment="bottom")
    with left:
        breadcrumb(*crumbs, title)
        st.markdown(f"# {title}")
    identity = st.session_state.get("identity")
    if action and (identity is None or can_edit(identity.role)):
        with right:
            if st.button("Nouvelle notification", icon=":material/add:", type="primary", width="stretch"):
                st.switch_page("app_pages/new_notification.py")


def kpi_card(label: str, value: str, sub: str = "", index: int = 0, accent: bool = False,
             tone: str | None = None) -> None:
    cls = "fx-card fx-accent" if accent else "fx-card"
    color = f"var(--fx-{tone})" if tone else ("var(--fx-accent)" if accent else "var(--fx-ink)")
    html(
        f'<div class="{cls}" style="--i:{index};--fx-tone:{color}"><div class="fx-kpi-top">'
        f'<div class="fx-kpi-label">{escape(label)}</div><span class="fx-kpi-dot"></span></div>'
        f'<div class="fx-kpi-value fx-num">{escape(value)}</div>'
        f'<div class="fx-kpi-sub">{escape(sub)}</div></div>'
    )


def card(inner_html: str, index: int = 0, accent: bool = False) -> None:
    cls = "fx-card fx-accent" if accent else "fx-card"
    html(f'<div class="{cls}" style="--i:{index}">{inner_html}</div>')


def countdown_ring(target: date, today: date, horizon: int = 30) -> str:
    """Anneau qui se remplit à l'affichage (600 ms, une fois). Plein = échéance atteinte."""
    n = days_left(target, today)
    radius = 38
    circ = 2 * math.pi * radius
    ratio = 1.0 if n <= 0 else max(0.04, 1 - min(n, horizon) / horizon)
    offset = circ * (1 - ratio)
    tone = tone_for_days(n)
    color = f"var(--fx-{tone})"
    label = escape(countdown_label(target, today))
    return (
        f'<svg class="fx-ring" viewBox="0 0 92 92" role="img" aria-label="{label}" style="--fx-circ:{circ:.1f}">'
        f'<circle class="track" cx="46" cy="46" r="{radius}"/>'
        f'<circle class="bar" cx="46" cy="46" r="{radius}" stroke="{color}" '
        f'stroke-dasharray="{circ:.1f}" stroke-dashoffset="{offset:.1f}"/>'
        f'<text x="46" y="52" text-anchor="middle">{label}</text></svg>'
    )


def next_deadline_card(label: str, case_label: str, safety: date, legal: date, today: date,
                       to_confirm: bool = False, index: int = 0) -> None:
    extra = to_confirm_badge() if to_confirm else ""
    card(
        f'<div class="fx-next">{countdown_ring(safety, today)}<div>'
        f'<div class="fx-kpi-label">Prochaine échéance</div>'
        f'<div class="fx-next-title">{escape(label)} {extra}</div>'
        f'<div class="fx-muted fx-small">{escape(case_label)}</div>'
        f'<div class="fx-next-date">Date de sécurité : <b class="fx-num">{cal.format_date_long_fr(safety)}</b></div>'
        f'<div class="fx-muted fx-small">Date légale : {cal.format_date_fr(legal, with_weekday=True)}</div>'
        f"</div></div>",
        index=index,
        accent=True,
    )


def stepper(steps: list[tuple[Phase, StepState]]) -> None:
    items = "".join(
        f'<div class="fx-step {state.value}" title="{escape(p.label)}"><span class="dot"></span>{escape(p.short)}</div>'
        for p, state in steps
    )
    html(f'<div class="fx-stepper" role="list">{items}</div>')


def timeline(items: list[tuple[date, str, str | None, bool]]) -> None:
    """Chronologie verticale : (date, titre, description, automatique)."""
    if not items:
        html('<div class="fx-empty">Aucun événement.</div>')
        return
    rows = []
    for i, (day, title, desc, auto) in enumerate(items):
        cls = "fx-tl-item auto" if auto else "fx-tl-item"
        description = f'<div class="fx-muted fx-small">{escape(desc)}</div>' if desc else ""
        rows.append(
            f'<div class="{cls}" style="--i:{min(i, 12)}"><div class="fx-tl-date">{cal.format_date_fr(day)}</div>'
            f'<div class="fx-tl-title">{escape(title)}</div>{description}</div>'
        )
    html(f'<div class="fx-timeline">{"".join(rows)}</div>')


def deadline_row(day: date | None, title: str, subtitle: str, today: date, *, done: bool = False,
                 right_html: str = "") -> str:
    n = days_left(day, today) if day else None
    tone = tone_for_days(n, done)
    when = cal.format_date_fr(day) if day else "—"
    countdown = f'<div class="fx-muted fx-small">{countdown_label(day, today)}</div>' if day and not done else ""
    return (
        f'<div class="fx-row"><span class="fx-bar {tone}"></span><div class="when">{when}{countdown}</div>'
        f'<div class="what"><div class="t">{escape(title)}</div><div class="s">{escape(subtitle)}</div>'
        f'<div class="b">{right_html}</div></div></div>'
    )


def rows_container(rows: list[str], empty: str = "Rien à signaler.") -> None:
    if not rows:
        html(f'<div class="fx-empty">{escape(empty)}</div>')
        return
    card("".join(rows))


def footer() -> None:
    html(f'<div class="fx-footer">{escape(DISCLAIMER)}</div>')


def euros(amount: float) -> str:
    """Montant au format français : 1 234 567 €."""
    return f"{amount:,.0f} €".replace(",", " ")
