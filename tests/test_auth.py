import pytest

from core.auth import (
    ROLE_LABELS,
    Identity,
    Role,
    can_admin,
    can_edit,
    normalize_email,
    parse_admin_emails,
    resolve_role,
)
from db import services as svc
from db import users
from db.session import ReadOnlyError


def test_droits_par_role():
    assert can_edit(Role.ADMIN) and can_edit("fiscaliste") and not can_edit(Role.LECTEUR) and not can_edit(None)
    assert can_admin("admin") and not can_admin(Role.FISCALISTE)
    assert ROLE_LABELS[Role.LECTEUR] == "Lecteur"
    assert Identity("a@x.fr", "", Role.LECTEUR, True).label == "a@x.fr"


def test_resolution_du_role():
    table = {"a@x.fr": ("lecteur", True), "b@x.fr": ("admin", False)}
    assert resolve_role(" A@X.fr ", table) is Role.LECTEUR
    assert resolve_role("b@x.fr", table, ["b@x.fr"]) is None  # désactivé : aucun accès
    assert resolve_role("c@x.fr", table, ["C@x.fr"]) is Role.ADMIN
    assert resolve_role("d@x.fr", table) is None
    assert parse_admin_emails("a@x.fr; B@x.fr ,") == {"a@x.fr", "b@x.fr"}
    assert normalize_email(None) == ""


def test_utilisateurs_et_amorcage(session, monkeypatch):
    monkeypatch.setenv("FISCALIS_ADMIN_EMAILS", "chef@cabinet.fr")
    assert users.identify(session, "inconnu@cabinet.fr", "X") is None
    ident = users.identify(session, "Chef@Cabinet.fr", "Me Chef")
    assert ident.role is Role.ADMIN and ident.authenticated and ident.label == "Me Chef"
    assert users.get_user(session, "chef@cabinet.fr").last_login_at is not None
    users.save_user(session, "lecteur@cabinet.fr", name="Lecteur", role="lecteur", receives_digest=False)
    assert users.identify(session, "lecteur@cabinet.fr", None).role is Role.LECTEUR
    users.save_user(session, "lecteur@cabinet.fr", role="lecteur", active=False)
    assert users.identify(session, "lecteur@cabinet.fr", None) is None
    with pytest.raises(svc.ServiceError, match="invalide"):
        users.save_user(session, "pas-un-email")
    with pytest.raises(svc.ServiceError, match="Rôle"):
        users.save_user(session, "x@cabinet.fr", role="super")
    assert users.digest_recipients(session, "dg@groupe.fr") == ["chef@cabinet.fr", "dg@groupe.fr"]


def test_au_moins_un_admin(session, monkeypatch):
    monkeypatch.delenv("FISCALIS_ADMIN_EMAILS", raising=False)
    users.save_user(session, "seul@cabinet.fr", role="admin")
    with pytest.raises(svc.ServiceError, match="administrateur"):
        users.save_user(session, "seul@cabinet.fr", role="fiscaliste")


def test_lecture_seule_imposee_par_la_base(session):
    entity = svc.create_entity(session, "Démo")
    session.commit()
    session.info["read_only"] = True
    entity.name = "Modifié"
    with pytest.raises(ReadOnlyError):
        session.flush()
    session.rollback()
    session.info["read_only"] = False
    assert entity.name == "Démo"
