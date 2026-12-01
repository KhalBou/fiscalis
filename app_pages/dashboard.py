"""Tableau de bord : une information prioritaire, la prochaine échéance."""

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.deadlines import calendar_fr as cal
from core.deadlines.engine import DeadlineStatus, days_left
from db import adjustments as adj_svc
from db import analysis
from db import checklists as chk
from db import services as svc
from ui import components as ui
from ui.state import db, open_case, today
from ui.theme import palette

TODAY = today()
ui.page_header("Tableau de bord", "Fiscalis")

with db() as session:
    settings = svc.get_settings(session)
    cases = svc.list_cases(session)
    deadlines = svc.active_deadlines(session)
    pending = svc.pending_confirmations(session)
    # Données détachées utilisées après fermeture de la session
    rows = [
        {
            "id": d.id, "case_id": d.case_id, "case": d.case.reference, "entity": d.case.entity.name,
            "label": d.label, "kind": d.kind, "display": d.display_date, "legal": d.legal_date,
            "done": d.done, "to_confirm": d.to_confirm,
            "status": svc.status_of(d, TODAY, settings.imminent_days),
        }
        for d in deadlines
    ]
    breakdown = svc.stake_breakdown(cases)
    total_stake = sum(svc.case_stake(c)["total"] for c in cases)
    total_expected = sum(float(adj_svc.case_risk(session, c).total_expected) for c in cases)
    pending_rows = [(n.id, n.case.reference, n.title) for n in pending]
    to_analyse = [(n.case.reference, n.title) for n in analysis.pending_analyses(session)]
    late_items = [(i.target_date, i.label, i.case.reference, i.adjustment.title if i.adjustment else None,
                   i.case_id) for i in chk.overdue_items(session, TODAY)]
    n_cases = len(cases)

limits = [r for r in rows if r["kind"] == "limite" and not r["done"] and r["display"] is not None]
within_7 = [r for r in limits if days_left(r["display"], TODAY) <= 7]

# --- Indicateurs ---------------------------------------------------------------------------------
c1, c2, c3, c4 = st.columns(4)
with c1:
    late = sum(1 for r in within_7 if r["display"] < TODAY)
    ui.kpi_card("Échéances à 7 jours", str(len(within_7)),
                f"dont {late} dépassée(s)" if late else "dates de sécurité", index=0,
                tone="danger" if within_7 else "ok")
with c2:
    ui.kpi_card("Dossiers actifs", str(n_cases), "contrôles et contentieux", index=1)
with c3:
    ui.kpi_card("Enjeu total contesté", ui.euros(total_stake), "droits, intérêts et pénalités", index=2,
                tone="warn")
with c4:
    ui.kpi_card("Risque attendu", ui.euros(total_expected), "pondéré par la probabilité de succès", index=3,
                accent=True)

# --- Information prioritaire : la prochaine échéance -------------------------------------------
upcoming_limits = sorted((r for r in limits if r["display"] >= TODAY), key=lambda r: r["display"])
if upcoming_limits:
    nxt = upcoming_limits[0]
    ui.next_deadline_card(nxt["label"], f'{nxt["case"]} · {nxt["entity"]}', nxt["display"], nxt["legal"], TODAY,
                          nxt["to_confirm"], index=4)
    if st.button("Ouvrir le dossier", key="open_next", icon=":material/arrow_forward:", type="tertiary"):
        open_case(nxt["case_id"])
elif not rows:
    ui.card('<div class="fx-next-title">Bienvenue</div><div class="fx-muted">Aucune échéance enregistrée. '
            "Créez un dossier puis enregistrez une notification pour calculer les délais.</div>", accent=True)

left, right = st.columns([1.15, 1], gap="large")

# --- À traiter aujourd'hui -----------------------------------------------------------------------
with left:
    st.markdown("### À traiter aujourd'hui")
    # Seuls les délais à respecter par le contribuable sont « à traiter » ; les délais de l'administration
    # figurent dans la liste des échéances et dans la fiche du dossier.
    urgent = [r for r in rows if r["kind"] == "limite"
              and r["status"] in (DeadlineStatus.IMMINENTE, DeadlineStatus.DEPASSEE)]
    urgent.sort(key=lambda r: r["display"])
    items = []
    for r in urgent:
        right_html = ui.status_badge(r["status"]) + (" " + ui.to_confirm_badge() if r["to_confirm"] else "")
        items.append(ui.deadline_row(r["display"], r["label"], f'{r["case"]} · {ui.KIND_LABELS[r["kind"]]}',
                                     TODAY, right_html=right_html))
    for ref, title in to_analyse:
        items.append(ui.deadline_row(None, f"Courrier non analysé : {title}", f"{ref} · classification et validation "
                                     "à terminer avant tout calcul de délai", TODAY,
                                     right_html=ui.badge("À analyser", "warn")))
    for _nid, ref, title in pending_rows:
        items.append(ui.deadline_row(None, f"Date de réception à confirmer : {title}", f"{ref} · aucune échéance "
                                     "calculée tant que la date n'est pas confirmée", TODAY,
                                     right_html=ui.badge("À confirmer", "warn")))
    for target, label, ref, chef, _cid in late_items[:10]:
        items.append(ui.deadline_row(target, f"Pièce en retard : {label}",
                                     f"{ref}" + (f" · {chef}" if chef else "") + " · date cible dépassée", TODAY,
                                     right_html=ui.badge("Pièce non reçue", "warn")))
    if len(late_items) > 10:
        items.append(ui.deadline_row(None, f"… et {len(late_items) - 10} autre(s) pièce(s) en retard",
                                     "Voir l'onglet Pièces des dossiers", TODAY, done=True))
    ui.rows_container(items, "Rien d'urgent : aucune échéance à 7 jours, aucune pièce en retard ni notification "
                             "en attente.")
    if (pending_rows or to_analyse) and st.button("Traiter les notifications en attente",
                                                  icon=":material/fact_check:"):
        st.switch_page("app_pages/new_notification.py")

# --- Répartition de l'enjeu -----------------------------------------------------------------------
with right:
    st.markdown("### Répartition de l'enjeu")
    dims = {"Par impôt": "impot", "Par entité": "entite", "Par phase": "phase"}
    choice = st.segmented_control("Dimension", list(dims), default="Par impôt", label_visibility="collapsed")
    data = breakdown.get(dims.get(choice or "Par impôt", "impot"), {})
    if data:
        pal = palette()
        items_sorted = sorted(data.items(), key=lambda kv: kv[1])
        fig = go.Figure(go.Bar(
            x=[v for _, v in items_sorted], y=[k for k, _ in items_sorted], orientation="h",
            marker=dict(color=pal["ink"], cornerradius=8), text=[ui.euros(v) for _, v in items_sorted],
            textposition="auto",
            hovertemplate="%{y} : %{text}<extra></extra>",
        ))
        fig.update_layout(height=max(180, 46 * len(items_sorted) + 60), margin=dict(l=0, r=10, t=10, b=10),
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          font=dict(family="Inter, sans-serif", color=pal["ink"]),
                          xaxis=dict(showgrid=True, gridcolor=pal["border"], zeroline=False, showticklabels=False),
                          yaxis=dict(showgrid=False))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    else:
        st.caption("Aucun chef de redressement contesté n'est encore saisi.")

# --- Frise des 90 prochains jours -----------------------------------------------------------------
st.markdown("### Frise des échéances — 90 prochains jours")
horizon = TODAY + timedelta(days=90)
timeline = [r for r in rows if r["display"] and TODAY - timedelta(days=7) <= r["display"] <= horizon]
if timeline:
    pal = palette()
    tone_color = {"danger": pal["danger"], "warn": pal["warn"], "ok": pal["ok"], "neutral": pal["neutral"]}
    df = pd.DataFrame(timeline)
    df["tone"] = [ui.tone_for_days(days_left(d, TODAY), done)
                  for d, done in zip(df["display"], df["done"], strict=True)]
    df["date_fr"] = [cal.format_date_fr(d, with_weekday=True) for d in df["display"]]
    fig = go.Figure()
    legend = (("danger", "≤ 7 jours"), ("warn", "8 à 30 jours"), ("ok", "> 30 jours"), ("neutral", "Satisfaite"))
    for tone, label in legend:
        sub = df[df["tone"] == tone]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["display"], y=sub["case"], mode="markers", name=label,
            marker=dict(size=13, color=tone_color[tone], line=dict(width=2, color=pal["card"])),
            customdata=sub[["label", "date_fr"]].values,
            hovertemplate="<b>%{customdata[0]}</b><br>%{y} · %{customdata[1]}<extra></extra>",
        ))
    fig.add_vline(x=TODAY, line_width=1, line_dash="dot", line_color=pal["accent"])
    fig.update_layout(
        height=max(200, 52 * df["case"].nunique() + 90), margin=dict(l=0, r=10, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color=pal["ink"]),
        legend=dict(orientation="h", y=-0.2, x=0), hoverlabel=dict(font_family="Inter, sans-serif"),
        xaxis=dict(range=[TODAY - timedelta(days=7), horizon], showgrid=True, gridcolor=pal["border"],
                   tickformat="%d/%m"),
        yaxis=dict(showgrid=False, type="category"),
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
else:
    st.caption("Aucune échéance dans les 90 prochains jours.")
