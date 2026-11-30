import shutil

import pytest

from db import referentials as refs
from db import services as svc
from db.session import APP_DIR


@pytest.fixture(autouse=True)
def rules_copy(tmp_path, monkeypatch):
    target = tmp_path / "rules"
    shutil.copytree(APP_DIR / "rules", target)
    monkeypatch.setenv("FISCALIS_RULES_DIR", str(target))
    svc.rules.cache_clear()
    yield target
    svc.rules.cache_clear()


def test_validation(rules_copy):
    content = refs.read("delais.yaml")
    assert refs.validate("delais.yaml", content) is None
    assert "Syntaxe YAML" in refs.validate("delais.yaml", "regles: [")
    sans_source = content.replace(
        '    sources:\n      - {ref: "LPF L. 68", verifie_le: 2026-11-30, statut: verifie}\n', "    sources: []\n", 1)
    assert sans_source != content
    assert "source" in refs.validate("delais.yaml", sans_source)  # règle non négociable n° 1
    assert refs.validate("delais.yaml", refs.read("pieces_par_chef.yaml")) is not None
    assert refs.validate("pieces_par_chef.yaml", "version: 1\nmis_a_jour_le: 2026-11-30\nnatures: []") is not None
    with pytest.raises(svc.ServiceError, match="inconnu"):
        refs.read("autre.yaml")


def test_enregistrement_trace_et_restauration(session, rules_copy):
    before = refs.read("delais.yaml")
    after = before.replace('report: {statut: doctrine, source: "CPC art. 642 ; BOI-REC-EVTS-20-10-20 § 90',
                           'report: {statut: oui, source: "CPC art. 642 ; BOI-REC-EVTS-20-10-20 § 90', 1)
    assert after != before
    with pytest.raises(svc.ServiceError, match="commentaire"):
        refs.save(session, "delais.yaml", after, comment=" ", user="Me")
    with pytest.raises(svc.ServiceError, match="Aucune modification"):
        refs.save(session, "delais.yaml", before, comment="rien", user="Me")
    with pytest.raises(svc.ServiceError):
        refs.save(session, "delais.yaml", "regles: [", comment="cassé", user="Me")
    assert svc.rules().get("CONTESTATION_POURSUITE").computation.report.statut.value == "doctrine"
    rev = refs.save(session, "delais.yaml", after, comment="Report appliqué (décision du cabinet)", user="Me")
    assert "modifiees : CONTESTATION_POURSUITE" in rev.comment
    assert rev.sha256_before != rev.sha256_after
    assert (rules_copy / "delais.yaml").read_text(encoding="utf-8") == after
    # Le cache est vidé : le moteur utilise immédiatement la nouvelle règle
    assert svc.rules().get("CONTESTATION_POURSUITE").computation.report.statut.value == "oui"
    assert "+" in refs.unified_diff(before, after, "delais.yaml")
    restored = refs.restore(session, rev, user="Me")
    assert refs.read("delais.yaml") == before
    assert [r.id for r in refs.history(session, "delais.yaml")] == [restored.id, rev.id]
    assert refs.history(session) and refs.history(session, "pieces_par_chef.yaml") == []


def test_regles_modifiees():
    before = "regles:\n  - {id: A, x: 1}\n  - {id: B, x: 1}\n"
    after = "regles:\n  - {id: A, x: 2}\n  - {id: C, x: 1}\n"
    assert refs.changed_rules(before, after) == {"ajoutees": ["C"], "supprimees": ["B"], "modifiees": ["A"]}


def test_bibliotheque_editee(session, rules_copy):
    from db import checklists

    content = refs.read("pieces_par_chef.yaml")
    new = content.replace('      - "Factures intragroupe"\n',
                          '      - "Factures intragroupe"\n      - "Contrats de licence de marque"\n')
    refs.save(session, "pieces_par_chef.yaml", new, comment="Ajout d'une pièce", user="Me")
    assert "Contrats de licence de marque" in checklists.library().get("prix_transfert").pieces
