from datetime import date, datetime

import pytest

from db import services as svc
from db import users
from db.session import create_all, make_engine, make_session_factory, session_scope
from scripts import daily_digest


@pytest.fixture()
def factory(tmp_path, monkeypatch):
    monkeypatch.setenv("FISCALIS_UPLOADS_DIR", str(tmp_path / "uploads"))
    engine = make_engine(f"sqlite:///{tmp_path / 'd.db'}")
    create_all(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        entity = svc.create_entity(session, "Démo")
        case = svc.create_case(session, entity=entity, reference="VC-1", title="Vérification",
                               procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5))
        svc.record_notification(session, case, "PROPOSITION_RECTIFICATION", received_on=date(2026, 11, 20),
                                confirmed=True, user="Me")
        svc.record_notification(session, case, "REPONSE_AUX_OBSERVATIONS", received_on=date(2026, 11, 30),
                                confirmed=False, user="Me")
        users.save_user(session, "chef@cabinet.fr", role="admin")
        users.save_user(session, "off@cabinet.fr", role="fiscaliste", receives_digest=False)
    return factory


def test_collecte_et_message(factory):
    with session_scope(factory) as session:
        digest, recipients = daily_digest.collect(session, date(2026, 12, 7))  # sécurité de la réponse : 14/12
    assert recipients == ["chef@cabinet.fr"]
    titles = [i.title for i in digest.imminent + digest.overdue + [i for _, i in digest.reminders]]
    assert any("proposition de rectification" in t for t in titles)
    assert any("Réponse aux observations" in p for p in digest.pending)
    msg = daily_digest.build_message(digest, recipients, "fiscalis@cabinet.fr")
    assert msg["To"] == "chef@cabinet.fr" and msg["Subject"].startswith("Fiscalis — échéances du 07/12/2026")
    assert msg.get_body(("html",)) is not None


def test_apercu_et_envoi(factory, capsys, monkeypatch):
    assert daily_digest.run_once(dry_run=True, today=date(2026, 12, 1), factory=factory) == 0
    assert "Destinataires : chef@cabinet.fr" in capsys.readouterr().out
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            sent.append(("starttls",))

        def login(self, user, password):
            sent.append(("login", user))

        def send_message(self, message):
            sent.append(("send", message["To"]))

    monkeypatch.setattr(daily_digest.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("FISCALIS_SMTP_HOST", "smtp.cabinet.local")
    monkeypatch.setenv("FISCALIS_SMTP_USER", "fiscalis")
    assert daily_digest.run_once(dry_run=False, today=date(2026, 12, 1), factory=factory) == 0
    assert ("connect", "smtp.cabinet.local", 587) in sent and ("send", "chef@cabinet.fr") in sent
    assert ("login", "fiscalis") in sent and ("starttls",) in sent


def test_sans_serveur_ou_sans_destinataire(factory, monkeypatch, tmp_path):
    monkeypatch.delenv("FISCALIS_SMTP_HOST", raising=False)
    with pytest.raises(SystemExit, match="FISCALIS_SMTP_HOST"):
        daily_digest.run_once(dry_run=False, today=date(2026, 12, 1), factory=factory)
    empty_engine = make_engine(f"sqlite:///{tmp_path / 'vide.db'}")
    create_all(empty_engine)
    empty = make_session_factory(empty_engine)
    assert daily_digest.run_once(dry_run=False, today=date(2026, 12, 1), factory=empty) == 0  # rien à signaler
    monkeypatch.setenv("FISCALIS_DIGEST_SKIP_EMPTY", "0")
    assert daily_digest.run_once(dry_run=False, today=date(2026, 12, 1), factory=empty) == 1  # aucun destinataire


def test_prochaine_execution():
    assert daily_digest.seconds_until("07:30", datetime(2026, 12, 1, 7, 0)) == 1800
    assert daily_digest.seconds_until("07:30", datetime(2026, 12, 1, 8, 0)) == 23.5 * 3600
