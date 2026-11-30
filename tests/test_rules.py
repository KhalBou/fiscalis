from copy import deepcopy

import pytest
import yaml

from core.deadlines.rules import (
    DEFAULT_RULES_PATH,
    DateKind,
    ParamStatus,
    RulesError,
    VerificationStatus,
    load_rules,
    parse_rules,
)

RAW = yaml.safe_load(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))


def _rule(**overrides):
    base = {
        "id": "TEST",
        "libelle": "Test",
        "phase": "X",
        "declencheurs": ["T"],
        "nature": "contribuable",
        "type_date": "limite",
        "point_de_depart": "reception",
        "duree": {"unite": "jours", "valeur": 30},
        "effet": "effet",
        "sources": [{"ref": "LPF R*57-1", "verifie_le": "2026-11-30", "statut": "verifie"}],
    }
    base.update(overrides)
    return base


def _ruleset(*rules):
    return {"version": 1, "mis_a_jour_le": "2026-11-30", "regles": list(rules)}


def test_referentiel_charge_et_toutes_les_regles_sont_sourcees():
    rs = load_rules()
    assert len(rs.regles) >= 30
    for rule in rs.regles:
        assert rule.sources, rule.id
        assert all(s.verifie_le for s in rule.sources)


def test_regle_sans_source_refusee():
    with pytest.raises(RulesError, match="source"):
        parse_rules(_ruleset(_rule(sources=[])))


def test_source_sans_date_de_verification_refusee():
    with pytest.raises(RulesError):
        parse_rules(_ruleset(_rule(sources=[{"ref": "LPF L. 57", "statut": "verifie"}])))


def test_identifiants_en_double_refuses():
    with pytest.raises(RulesError, match="double"):
        parse_rules(_ruleset(_rule(), _rule()))


def test_parent_inconnu_refuse():
    with pytest.raises(RulesError, match="parent inconnu"):
        parse_rules(_ruleset(_rule(point_de_depart="echeance", parent="ABSENT")))


def test_chainage_sans_parent_refuse():
    with pytest.raises(RulesError, match="parent"):
        parse_rules(_ruleset(_rule(point_de_depart="echeance")))
    with pytest.raises(RulesError, match="parent"):
        parse_rules(_ruleset(_rule(meme_date_que_parent=True)))


def test_information_sans_duree():
    with pytest.raises(RulesError, match="information"):
        parse_rules(_ruleset(_rule(type_date="information")))


def test_durees_negatives_refusees():
    with pytest.raises(RulesError):
        parse_rules(_ruleset(_rule(duree={"unite": "jours", "valeur": -1})))
    with pytest.raises(RulesError):
        parse_rules(_ruleset(_rule(duree={"unite": "fin_annee", "annees": -1})))


def test_champ_inconnu_refuse():
    with pytest.raises(RulesError):
        parse_rules(_ruleset(_rule(champ_inattendu=True)))


def test_fichier_illisible(tmp_path):
    with pytest.raises(RulesError, match="Lecture impossible"):
        load_rules(tmp_path / "absent.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("regles: [", encoding="utf-8")
    with pytest.raises(RulesError):
        load_rules(bad)


def test_statut_de_verification_et_badge():
    rs = load_rules()
    assert rs.get("REPONSE_PR").verification_status is VerificationStatus.VERIFIE
    assert not rs.get("REPONSE_PR").to_confirm
    assert rs.get("APPEL_CAA").to_confirm
    assert rs.get("REPONSE_PR").last_verified.isoformat() == "2026-11-30"
    assert "R*57-1" in rs.get("REPONSE_PR").sources_label()


def test_regles_marquees_a_verifier_dans_le_prompt_initial():
    rs = load_rules()
    for rule_id in ["AVIS_VERIF_DELAI", "REPRISE_TVA", "REPRISE_DROIT_COMMUN", "APPEL_CAA",
                    "CASSATION_CE", "RECOURS_HIERARCHIQUE"]:
        assert rs.get(rule_id).to_confirm, rule_id


def test_parametres_verifies_sur_le_bofip():
    rs = load_rules()
    pr = rs.get("REPONSE_PR").computation
    assert pr.franc.statut is ParamStatus.DOCTRINE and pr.report.statut is ParamStatus.DOCTRINE
    ta = rs.get("SAISINE_TA").computation
    assert ta.franc.statut is ParamStatus.OUI and ta.report.statut is ParamStatus.OUI
    assert rs.get("SAISINE_TA_SILENCE").type_date is DateKind.OUVERTURE


def test_acces_par_declencheur():
    rs = load_rules()
    ids = {r.id for r in rs.for_trigger("PROPOSITION_RECTIFICATION")}
    assert {"REPONSE_PR", "PROROGATION_PR_DEMANDE", "REGUL_L62", "RECLAMATION_RECTIF"} <= ids
    with pytest.raises(KeyError):
        rs.get("INCONNU")


def test_statut_parametre():
    assert ParamStatus.OUI.applied and not ParamStatus.OUI.informative
    assert ParamStatus.DOCTRINE.informative and not ParamStatus.DOCTRINE.applied
    assert ParamStatus.A_VALIDER.informative
    assert not ParamStatus.NON.informative


def test_referentiel_brut_non_modifie_par_la_validation():
    raw = deepcopy(RAW)
    parse_rules(raw)
    assert raw == RAW
