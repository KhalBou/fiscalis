from core.adjustments import (
    STAGE_LABELS,
    AdjustmentTrack,
    AlertKind,
    Stage,
    StageRecord,
    StageStatus,
    alerts_for,
)

M, P, A = StageStatus.MAINTENU, StageStatus.PARTIEL, StageStatus.ABANDONNE


def kinds(alerts, title=None):
    return {a.kind for a in alerts if title is None or a.adjustment == title}


def test_abandon_en_commission_puis_present_a_l_amr():
    t = AdjustmentTrack("Provisions", argument="Test de dépréciation probant", records=[
        StageRecord(Stage.PR, M, 100_000), StageRecord(Stage.ROC, M, 100_000, motivated=True),
        StageRecord(Stage.COMMISSION, A, 0), StageRecord(Stage.AMR, M, 100_000)])
    alerts = alerts_for([t])
    assert kinds(alerts) == {AlertKind.ABANDON_PUIS_REPRISE}
    assert "Commission" in alerts[0].message and "Mise en recouvrement" in alerts[0].message


def test_abandon_definitif_sans_alerte():
    t = AdjustmentTrack("TVA", argument="x", records=[StageRecord(Stage.PR, M, 10), StageRecord(Stage.ROC, A, 0)])
    assert alerts_for([t]) == []
    assert t.current.stage is Stage.ROC
    assert AdjustmentTrack("vide").current is None


def test_maintenu_sans_reponse_motivee():
    t = AdjustmentTrack("PT", argument="x", records=[StageRecord(Stage.ROC, M, 10, motivated=False)])
    a = alerts_for([t])
    assert kinds(a) == {AlertKind.SANS_MOTIVATION} and a[0].severity == "danger"
    unknown = alerts_for([AdjustmentTrack("PT", argument="x", records=[StageRecord(Stage.ROC, P, 10)])])
    assert unknown[0].severity == "warn"
    assert "L. 57" in unknown[0].source


def test_aggravation_du_montant():
    t = AdjustmentTrack("PT", argument="x", records=[StageRecord(Stage.PR, M, 100_000),
                                                     StageRecord(Stage.ROC, M, None, motivated=True),
                                                     StageRecord(Stage.AMR, M, 120_000)])
    a = alerts_for([t])
    assert kinds(a) == {AlertKind.AGGRAVATION}
    assert "120 000" in a[0].message and "§ 840" in a[0].source


def test_chef_oublie_dans_la_reclamation():
    repris = AdjustmentTrack("PT", argument="x", records=[StageRecord(Stage.AMR, M, 10),
                                                          StageRecord(Stage.RECLAMATION, M, 10)])
    oublie = AdjustmentTrack("Provisions", argument="x", records=[StageRecord(Stage.AMR, P, 5)])
    accepte = AdjustmentTrack("Charges", position="accepte", records=[StageRecord(Stage.AMR, M, 1)])
    alerts = alerts_for([repris, oublie, accepte])
    assert kinds(alerts, "Provisions") == {AlertKind.OUBLI_RECLAMATION}
    assert kinds(alerts, "PT") == set() and kinds(alerts, "Charges") == set()
    # Sans réclamation déposée, pas d'alerte
    assert alerts_for([oublie]) == []


def test_conteste_sans_argumentaire():
    a = alerts_for([AdjustmentTrack("PT", position="partiel")])
    assert kinds(a) == {AlertKind.SANS_ARGUMENTAIRE} and a[0].severity == "warn"
    assert alerts_for([AdjustmentTrack("PT", position="accepte")]) == []
    assert len(STAGE_LABELS) == 9
