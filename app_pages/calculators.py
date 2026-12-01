"""Calculateurs : intérêt de retard (CGI art. 1727), majorations (CGI art. 1728, 1729), risque du portefeuille."""

from datetime import date

import pandas as pd
import streamlit as st

from core.penalties import compute_interest, compute_surcharge, fr_money, fr_pct, load_penalties
from db import adjustments as adj_svc
from db import services as svc
from db.session import rules_dir
from ui import components as ui
from ui.state import db, today

TODAY = today()
ui.page_header("Calculateurs", "Fiscalis")
RULES = load_penalties(rules_dir() / "penalites.yaml")


def money(value) -> str:
    return fr_money(value)


tab_interest, tab_portfolio = st.tabs(["Intérêt de retard et majorations", "Risque du portefeuille"])

with tab_interest:
    st.caption("Calcul indicatif à partir des textes relus le " + RULES.mis_a_jour_le.strftime("%d/%m/%Y")
               + ". Les points de départ et d'arrêt sont à choisir selon la situation : le calculateur ne les tranche "
                 "pas.")
    if RULES.interest_to_confirm:
        st.warning(RULES.interet_retard.note or "Taux de l'intérêt de retard à confirmer.", icon=":material/gavel:")
    c1, c2 = st.columns(2)
    base = c1.number_input("Droits en principal (€)", min_value=0.0, value=100_000.0, step=1_000.0,
                           help="Base de l'intérêt de retard et des majorations : droits, hors majorations "
                                "(BOI-CF-INF-10-10-20 § 30 et 40).")
    income_tax = c2.toggle("Impôt sur le revenu (point de départ au 1er juillet N+1)",
                           help="Hors plus-values immobilières (CGI art. 1727, IV, 1).")
    c1, c2 = st.columns(2)
    if income_tax:
        year = int(c1.number_input("Année au titre de laquelle l'impôt est établi", min_value=2000, max_value=2100,
                                   value=TODAY.year - 3, step=1))
        due = date(year + 1, 6, 30)
    else:
        year = None
        due = c1.date_input("Date à laquelle l'impôt devait être acquitté (exigibilité)",
                            value=date(TODAY.year - 3, 5, 15), format="DD/MM/YYYY",
                            help="Ex. : solde d'IS exigible le 15 du 4e mois suivant la clôture.")
    stop_codes = [p.code for p in RULES.interet_retard.points_arret]
    stop_code = c2.selectbox("Point d'arrêt", stop_codes,
                             format_func=lambda c: RULES.stop_point(c).libelle,
                             help="Rectification (avec ou sans majoration) : mois de la proposition de rectification "
                                  "— décision validée le 01/12/2026.")
    stop_date = c2.date_input("Mois du point d'arrêt (date de la PR, du dépôt ou du paiement)", value=TODAY,
                              format="DD/MM/YYYY")
    st.caption(f"Source du point d'arrêt : {RULES.stop_point(stop_code).sources[0].ref}")
    c1, c2 = st.columns(2)
    reductions = {"": "Aucune", **{r.code: r.libelle for r in RULES.interet_retard.reductions}}
    reduction = c1.selectbox("Réduction de l'intérêt de retard", list(reductions), format_func=lambda c: reductions[c])
    surcharges = {"": "Aucune", **{s.code: f"{s.libelle} — {s.taux_pct:g} %" for s in RULES.majorations}}
    surcharge = c2.selectbox("Majoration", list(surcharges), format_func=lambda c: surcharges[c])

    interest = compute_interest(RULES, base, due_date=due, stop_date=stop_date, stop_point=stop_code,
                                reduction=reduction or None, income_tax_year=year)
    surcharge_result = compute_surcharge(RULES, base, surcharge) if surcharge else None
    total = float(base) + float(interest.amount) + (float(surcharge_result.amount) if surcharge_result else 0)
    k1, k2, k3 = st.columns(3)
    with k1:
        ui.kpi_card("Intérêt de retard", money(interest.amount),
                    f"{interest.months} mois · {fr_pct(interest.rate_pct)}")
    with k2:
        ui.kpi_card("Majoration", money(surcharge_result.amount) if surcharge_result else "—",
                    f"{surcharge_result.surcharge.taux_pct:g} % des droits" if surcharge_result else "aucune", index=1)
    with k3:
        ui.kpi_card("Total (droits compris)", money(total), "droits + intérêt + majoration", index=2, accent=True)
    for w in interest.warnings:
        if w != RULES.interet_retard.note:  # déjà affiché en tête
            st.warning(w, icon=":material/warning:")
    with st.expander("Détail du calcul et sources", expanded=True):
        for line in interest.explanations:
            st.markdown(f"- {line}")
        if surcharge_result:
            s = surcharge_result.surcharge
            st.markdown(f"- Majoration : {s.libelle} — {s.taux_pct:g} % × {money(base)} = "
                        f"**{money(surcharge_result.amount)}** ({s.sources[0].ref}, vérifié le "
                        f"{s.sources[0].verifie_le:%d/%m/%Y}).")
            st.markdown("- L'intérêt de retard se cumule avec les majorations (BOI-CF-INF-10-10-20 § 150).")
        st.markdown(f"- Taux de l'intérêt de retard : {fr_pct(RULES.interet_retard.taux_mensuel_pct)} par mois "
                    f"({RULES.interet_retard.sources[0].ref}).")
        st.caption("Montants au centime, sans arrondi.")

with tab_portfolio:
    with db() as session:
        settings = svc.get_settings(session)
        rows = []
        for case in svc.list_cases(session):
            summary = adj_svc.case_risk(session, case)
            rows.append({"Dossier": case.reference, "Entité": case.entity.name,
                         "Enjeu (€)": float(summary.total_at_stake),
                         "Risque attendu (€)": float(summary.total_expected),
                         "Montant le plus probable (€)": float(summary.total_most_likely),
                         "Provisionné (€)": float(summary.total_provision),
                         "Chefs non appréciés": len(summary.unassessed)})
    if not rows:
        st.caption("Aucun dossier actif.")
    else:
        df = pd.DataFrame(rows)
        k1, k2, k3 = st.columns(3)
        with k1:
            ui.kpi_card("Enjeu total", ui.euros(df["Enjeu (€)"].sum()), "dossiers actifs")
        with k2:
            ui.kpi_card("Risque attendu", ui.euros(df["Risque attendu (€)"].sum()), "valeur attendue", index=1)
        with k3:
            ui.kpi_card("Provisionné", ui.euros(df["Provisionné (€)"].sum()), "montants saisis par chef", index=2)
        st.dataframe(df, hide_index=True, use_container_width=True, column_config={
            c: st.column_config.NumberColumn(format="%.0f €") for c in df.columns if c.endswith("(€)")})
        st.caption("Probabilités de succès retenues : " + ", ".join(
            f"{k} {round(v * 100)} %" for k, v in settings.success_probabilities.items())
            + " (modifiables dans Paramètres).")
