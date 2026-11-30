import pytest

from core.deadlines.rules import load_rules
from core.workflow import (
    INITIAL_PHASE,
    MAIN_TRACK,
    RECOVERY_TRACK,
    ProcedureType,
    StepState,
    WorkflowError,
    build_profile,
    load_catalog,
    next_phase,
    parse_catalog,
    phase,
    recovery_phase,
    stepper,
)

CATALOG = load_catalog()


def test_catalogue_couvre_tous_les_declencheurs_de_delais():
    rules = load_rules()
    periodes = {"PERIODE_IS_IR", "PERIODE_TVA", "PERIODE_AUTRE"}  # saisies dans le dossier, pas des courriers
    missing = rules.triggers - CATALOG.codes - periodes
    assert not missing, missing


def test_catalogue_invalide():
    with pytest.raises(WorkflowError):
        parse_catalog({"version": 1, "types": [{"code": "X", "libelle": "x", "sens": "recue",
                                                "date_saisie": "d", "phase": "INCONNUE"}]})
    dup = {"code": "X", "libelle": "x", "sens": "recue", "date_saisie": "d"}
    with pytest.raises(WorkflowError, match="double"):
        parse_catalog({"version": 1, "types": [dup, dup]})
    with pytest.raises(KeyError):
        CATALOG.get("INCONNU")


def test_transitions_avancent_sans_reculer():
    pr = CATALOG.get("PROPOSITION_RECTIFICATION")
    avis = CATALOG.get("AVIS_VERIFICATION")
    assert next_phase(INITIAL_PHASE, pr) == "3_PR_RECUE"
    assert next_phase("3_PR_RECUE", avis) == "3_PR_RECUE"  # un courrier tardif ne fait pas reculer
    assert next_phase("3_PR_RECUE", CATALOG.get("AVIS_MISE_EN_RECOUVREMENT")) == "8_MISE_EN_RECOUVREMENT"
    assert next_phase("8_MISE_EN_RECOUVREMENT", CATALOG.get("RECLAMATION_DEPOSEE")) == "9_RECLAMATION"


def test_branche_recouvrement_parallele():
    acte = CATALOG.get("ACTE_DE_POURSUITE")
    assert next_phase("9_RECLAMATION", acte) == "9_RECLAMATION"
    assert recovery_phase(None, acte) == "R1_ACTE_POURSUITE"
    assert recovery_phase("R2_CONTESTATION", acte) == "R2_CONTESTATION"
    assert recovery_phase("R1_ACTE_POURSUITE", CATALOG.get("RECLAMATION_DEPOSEE")) == "R1_ACTE_POURSUITE"
    assert next_phase("R1_ACTE_POURSUITE", CATALOG.get("RECLAMATION_DEPOSEE")) == "9_RECLAMATION"
    assert next_phase("R1_ACTE_POURSUITE", CATALOG.get("CONTESTATION_POURSUITE_DEPOSEE")) == "R2_CONTESTATION"


def test_notification_sans_phase():
    sans_phase = parse_catalog({"version": 1, "types": [
        {"code": "NOTE", "libelle": "Note", "sens": "evenement", "date_saisie": "Date"}]}).get("NOTE")
    assert next_phase("3_PR_RECUE", sans_phase) == "3_PR_RECUE"
    assert recovery_phase(None, sans_phase) is None


def test_phase_inconnue():
    with pytest.raises(KeyError, match="phase inconnue"):
        phase("XX")


def test_stepper():
    steps = dict((p.code, s) for p, s in stepper("3_PR_RECUE"))
    assert steps["1_AVIS_RECU"] is StepState.DONE
    assert steps["3_PR_RECUE"] is StepState.CURRENT
    assert steps["5_REPONSE_OBSERVATIONS"] is StepState.TODO
    assert len(steps) == len(MAIN_TRACK)
    assessment = dict((p.code, s) for p, s in stepper("11_TRIBUNAL_ADMINISTRATIF"))
    assert assessment["8_MISE_EN_RECOUVREMENT"] is StepState.DONE
    assert assessment["9_RECLAMATION"] is StepState.DONE
    rec = dict((p.code, s) for p, s in stepper("R2_CONTESTATION", RECOVERY_TRACK))
    assert rec["R1_ACTE_POURSUITE"] is StepState.DONE and rec["R3_JUGE"] is StepState.TODO


def test_profil():
    p = build_profile(procedure_type=ProcedureType.EXAMEN, ca_sous_seuil_l57a=True)
    assert p["procedure_pieces_ou_examen"] is True
    assert p["procedure_abus_de_droit"] is False
    assert p["titres_participation_ge_7_6m"] is None
    assert build_profile(procedure_type=None)["procedure_pieces_ou_examen"] is None
    assert build_profile(procedure_type=ProcedureType.ABUS_DE_DROIT)["procedure_abus_de_droit"] is True
    assert build_profile(procedure_type=ProcedureType.VERIFICATION, abus_de_droit=True)["procedure_abus_de_droit"]
