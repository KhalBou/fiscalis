"""Cas de test juridiques obligatoires (prompt initial § 7), validés avec l'utilisateur le 30/11/2026.

Résultats attendus après vérification sur le BOFiP : voir docs/DECISIONS_JURIDIQUES.md.
"""

from datetime import date

import pytest

from core.deadlines.engine import compute_deadline, compute_for_trigger
from core.deadlines.rules import load_rules

RULES = load_rules()


def by_id(results):
    return {r.rule_id: r for r in results}


# --------------------------------------------------------------------------- cas 1 et 2


def test_cas1_pr_recue_15_01_2026():
    res = by_id(compute_for_trigger(RULES, "PROPOSITION_RECTIFICATION", date(2026, 1, 15)))
    pr = res["REPONSE_PR"]
    # Date légale prudente : samedi 14/02/2026
    assert pr.legal_date == date(2026, 2, 14)
    assert pr.prudent_date == date(2026, 2, 14)
    # Report possible au lundi 16/02/2026 signalé en information (BOFiP : délai franc + report)
    assert [v.day for v in pr.variants] == [date(2026, 2, 16)]
    assert "BOI-CF-IOR-10-50-10 § 192" in pr.variants[0].label
    assert any("samedi" in w for w in pr.warnings)
    # Date de sécurité : 5 jours ouvrés avant, lundi 09/02/2026
    assert pr.safety_date == date(2026, 2, 9)
    assert pr.display_date == date(2026, 2, 9)


def test_cas2_prorogation():
    initial = by_id(compute_for_trigger(RULES, "PROPOSITION_RECTIFICATION", date(2026, 1, 15)))
    # La date limite pour demander la prorogation reste le 14/02/2026
    demande = initial["PROROGATION_PR_DEMANDE"]
    assert demande.legal_date == date(2026, 2, 14)
    assert demande.prudent_date == date(2026, 2, 14)
    # Prorogation demandée : nouvelle échéance au 16/03/2026 (14/02 + 30 jours)
    pro = by_id(compute_for_trigger(RULES, "DEMANDE_PROROGATION_PR_ENVOYEE", date(2026, 2, 10),
                                    existing=initial))["PROROGATION_PR"]
    assert pro.legal_date == date(2026, 3, 16)
    assert pro.prudent_date == date(2026, 3, 16)
    # Information : lecture « 60 jours francs » du BOFiP -> mardi 17/03/2026
    assert [v.day for v in pro.variants] == [date(2026, 3, 17)]


# --------------------------------------------------------------------------- cas 3


def test_cas3_amr_recu_10_03_2025_reclamation_31_12_2027():
    res = by_id(compute_for_trigger(RULES, "AVIS_MISE_EN_RECOUVREMENT", date(2025, 3, 10)))
    rec = res["RECLAMATION_GENERAL"]
    assert rec.legal_date == date(2027, 12, 31)
    assert rec.prudent_date == date(2027, 12, 31)
    assert rec.variants == []  # vendredi : aucun report à envisager
    # Le sursis de paiement est rappelé sans date
    assert res["SURSIS_PAIEMENT"].legal_date is None
    assert res["SURSIS_PAIEMENT"].to_confirm


# --------------------------------------------------------------------------- cas 4


def test_cas4_rejet_recu_05_06_2026_saisine_ta_06_08_2026():
    ta = by_id(compute_for_trigger(RULES, "DECISION_REJET_RECLAMATION", date(2026, 6, 5)))["SAISINE_TA"]
    assert ta.legal_date == date(2026, 8, 6)  # délai franc appliqué (jurisprudence CE)
    assert ta.prudent_date == date(2026, 8, 6)
    assert ta.variants == []
    assert not ta.to_confirm


# --------------------------------------------------------------------------- cas 5


def test_cas5_reclamation_02_02_2026_sans_reponse():
    res = by_id(compute_for_trigger(RULES, "RECLAMATION_DEPOSEE", date(2026, 2, 2)))
    # Les 6 mois expirent le dimanche 02/08/2026 ; saisine prudente le lundi 03/08/2026 (validé)
    assert res["DECISION_ADMIN"].legal_date == date(2026, 8, 2)
    ouverture = res["SAISINE_TA_SILENCE"]
    assert ouverture.legal_date == date(2026, 8, 3)
    assert ouverture.prudent_date == date(2026, 8, 3)
    assert ouverture.safety_date is None
    # Aucune échéance de forclusion n'est générée après le silence (point B)
    assert "SAISINE_TA" not in res
    # Prorogation notifiée : décision au plus tard le 02/11/2026
    pro = by_id(compute_for_trigger(RULES, "PROROGATION_DECISION_NOTIFIEE", date(2026, 2, 2)))
    assert pro["DECISION_ADMIN_PROROGEE"].legal_date == date(2026, 11, 2)


# --------------------------------------------------------------------------- cas 6


def test_cas6_avis_examen_recu_20_11_2026_fec_05_12_2026():
    fec = by_id(compute_for_trigger(RULES, "AVIS_EXAMEN_COMPTABILITE", date(2026, 11, 20)))["FEC_EXAMEN"]
    assert fec.legal_date == date(2026, 12, 5)  # samedi
    assert fec.prudent_date == date(2026, 12, 5)
    # Information : délai franc (BOFiP) -> dimanche 06/12, report à valider -> lundi 07/12
    assert [v.day for v in fec.variants] == [date(2026, 12, 7)]
    assert fec.to_confirm  # report non tranché
    assert fec.safety_date == date(2026, 11, 30)


# --------------------------------------------------------------------------- cas 7


def test_cas7_titres_superieurs_7_6m_aucune_echeance_l57a():
    profile = {"ca_sous_seuil_l57a": True, "titres_participation_ge_7_6m": True, "graves_irregularites": False}
    res = by_id(compute_for_trigger(RULES, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION", date(2026, 3, 1),
                                    profile=profile))
    l57a = res["REPONSE_ADMIN_PME"]
    assert not l57a.applicable
    assert l57a.legal_date is None
    assert "7 600 000" in l57a.not_applicable_reason


def test_cas7_bis_pme_eligible_l57a():
    profile = {"ca_sous_seuil_l57a": True, "titres_participation_ge_7_6m": False, "graves_irregularites": False}
    l57a = by_id(compute_for_trigger(RULES, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION", date(2026, 3, 2),
                                     profile=profile))["REPONSE_ADMIN_PME"]
    assert l57a.applicable
    assert l57a.legal_date == date(2026, 5, 1)  # 02/03 + 60 jours
    # Vigilance : la date prudente est la plus tardive
    # (franc selon BOFiP -> samedi 02/05, report à valider -> lundi 04/05)
    assert l57a.prudent_date == date(2026, 5, 4)
    assert l57a.safety_date is None


def test_cas7_ter_profil_incomplet_genere_par_prudence():
    l57a = by_id(compute_for_trigger(RULES, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION",
                                     date(2026, 3, 2)))["REPONSE_ADMIN_PME"]
    assert l57a.applicable
    assert len(l57a.warnings) == 3


# --------------------------------------------------------------------------- cas 8


def test_cas8_acte_de_poursuite_31_08_2026():
    res = by_id(compute_for_trigger(RULES, "ACTE_DE_POURSUITE", date(2026, 8, 31)))
    c = res["CONTESTATION_POURSUITE"]
    assert c.legal_date == date(2026, 10, 31)  # samedi : date légale prudente
    # Report (doctrine) : dimanche 01/11 Toussaint -> lundi 02/11/2026
    assert [v.day for v in c.variants] == [date(2026, 11, 2)]
    assert "BOI-REC-EVTS-20-10-20 § 90" in c.variants[0].label


# --------------------------------------------------------------------------- autres règles


def test_regul_l62_selon_type_de_procedure():
    verif = by_id(compute_for_trigger(RULES, "PROPOSITION_RECTIFICATION", date(2026, 1, 15),
                                      profile={"procedure_pieces_ou_examen": False}))["REGUL_L62"]
    assert not verif.applicable
    assert "avant l'envoi de la PR" in verif.not_applicable_reason
    examen = by_id(compute_for_trigger(RULES, "PROPOSITION_RECTIFICATION", date(2026, 1, 15),
                                       profile={"procedure_pieces_ou_examen": True}))["REGUL_L62"]
    assert examen.legal_date == date(2026, 2, 14)


def test_reclamation_delai_special_r196_3():
    res = by_id(compute_for_trigger(RULES, "PROPOSITION_RECTIFICATION", date(2026, 1, 15)))
    assert res["RECLAMATION_RECTIF"].legal_date == date(2029, 12, 31)


def test_saisine_commission_franc_et_report_en_information():
    res = by_id(compute_for_trigger(RULES, "REPONSE_AUX_OBSERVATIONS", date(2026, 4, 1),
                                    profile={"procedure_abus_de_droit": False}))
    cdi = res["SAISINE_COMMISSION"]
    assert cdi.legal_date == date(2026, 5, 1)  # vendredi 1er mai férié
    assert [v.day for v in cdi.variants] == [date(2026, 5, 4)]  # franc 02/05 samedi -> lundi 04/05
    assert not res["SAISINE_CADF"].applicable
    assert res["RECOURS_HIERARCHIQUE"].legal_date is None


def test_documentation_tp_duree_fixee_dans_la_demande():
    res = by_id(compute_for_trigger(RULES, "DEMANDE_DOCUMENTATION_TP", date(2026, 1, 31),
                                    duration_overrides={"DOC_TP_L13B": 3}))
    assert res["DOC_TP_L13B"].legal_date == date(2026, 4, 30)
    trop_court = compute_deadline(RULES.get("DOC_TP_L13B"), date(2026, 1, 31), duration_override=1)
    assert trop_court.legal_date == date(2026, 2, 28)  # fin de mois (CPC art. 641)
    assert any("inférieure au minimum" in w for w in trop_court.warnings)
    with pytest.raises(ValueError, match="pas modifiable"):
        compute_deadline(RULES.get("REPONSE_PR"), date(2026, 1, 15), duration_override=45)


def test_eclaircissements_report_doctrine():
    r = compute_deadline(RULES.get("ECLAIRCISSEMENTS"), date(2026, 3, 14))
    assert r.legal_date == date(2026, 5, 14)  # Ascension
    assert [v.day for v in r.variants] == [date(2026, 5, 15)]


def test_avis_verification_jours_ouvres():
    r = compute_deadline(RULES.get("AVIS_VERIF_DELAI"), date(2026, 2, 12))
    assert r.legal_date == date(2026, 2, 16)
    assert r.to_confirm


def test_appel_et_cassation_francs_avec_report():
    appel = compute_deadline(RULES.get("APPEL_CAA"), date(2026, 5, 13))
    assert appel.legal_date == date(2026, 7, 15)  # 13/07 + franc = 14/07 férié -> 15/07
    assert any("Report" in e for e in appel.explanations)
    assert appel.to_confirm


def test_recouvrement_chainage_silence():
    res = by_id(compute_for_trigger(RULES, "CONTESTATION_POURSUITE_DEPOSEE", date(2026, 3, 10)))
    assert res["DECISION_CHEF_SERVICE"].legal_date == date(2026, 5, 10)
    juge = res["SAISINE_JUGE_RECOUV_SILENCE"]
    assert juge.legal_date == date(2026, 7, 10)
    assert juge.to_confirm


def test_prescription_par_annee():
    r = compute_deadline(RULES.get("REPRISE_IS_IR"), date(2023, 12, 31))
    assert r.legal_date == date(2026, 12, 31)
    assert r.safety_date is None
    assert any("2023" in e for e in r.explanations)


def test_chainage_sans_parent_refuse():
    with pytest.raises(ValueError, match="parente"):
        compute_deadline(RULES.get("PROROGATION_PR"), date(2026, 2, 10))
    with pytest.raises(ValueError, match="date de départ"):
        compute_deadline(RULES.get("REPONSE_PR"), None)


def test_marge_de_securite_parametrable():
    r = compute_deadline(RULES.get("REPONSE_PR"), date(2026, 1, 15), safety_margin=0)
    assert r.safety_date == date(2026, 2, 14)
    r10 = compute_deadline(RULES.get("REPONSE_PR"), date(2026, 1, 15), safety_margin=10)
    assert r10.safety_date == date(2026, 2, 2)
    res = compute_for_trigger(RULES, "PROPOSITION_RECTIFICATION", date(2026, 1, 15), safety_margin=3)
    assert by_id(res)["REPONSE_PR"].safety_date == date(2026, 2, 11)
