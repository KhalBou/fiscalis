"""Gestion des utilisateurs autorisés et résolution de l'identité."""

from __future__ import annotations

import os
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.auth import Identity, Role, normalize_email, parse_admin_emails, resolve_role
from db.models import User
from db.services import ServiceError


def admin_emails() -> set[str]:
    return parse_admin_emails(os.environ.get("FISCALIS_ADMIN_EMAILS"))


def list_users(session: Session) -> list[User]:
    return list(session.scalars(select(User).order_by(User.email)))


def get_user(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == normalize_email(email)))


def save_user(session: Session, email: str, *, name: str | None = None, role: str = Role.FISCALISTE.value,
              active: bool = True, receives_digest: bool = True) -> User:
    key = normalize_email(email)
    if "@" not in key:
        raise ServiceError(f"Adresse e-mail invalide : {email}")
    try:
        Role(role)
    except ValueError as exc:
        raise ServiceError(f"Rôle inconnu : {role}") from exc
    user = get_user(session, key)
    if user is None:
        user = User(email=key)
        session.add(user)
    user.name, user.role, user.active, user.receives_digest = name, role, active, receives_digest
    session.flush()
    _ensure_one_admin(session)
    return user


def _ensure_one_admin(session: Session) -> None:
    users = list_users(session)
    if users and not any(u.active and u.role == Role.ADMIN for u in users) and not admin_emails():
        raise ServiceError("Au moins un administrateur actif doit être conservé.")


def identify(session: Session, email: str, name: str | None) -> Identity | None:
    """Identité d'un utilisateur authentifié, ou None s'il n'est pas autorisé.

    Premier accès d'un administrateur d'amorçage (FISCALIS_ADMIN_EMAILS) : son compte est créé.
    """
    users = {u.email: (u.role, u.active) for u in list_users(session)}
    role = resolve_role(email, users, admin_emails())
    if role is None:
        return None
    user = get_user(session, email)
    if user is None:
        user = User(email=normalize_email(email), name=name, role=role.value, active=True)
        session.add(user)
    user.last_login_at = datetime.now()
    if name and not user.name:
        user.name = name
    session.flush()
    return Identity(email=user.email, name=user.name or name or user.email, role=role, authenticated=True)


def digest_recipients(session: Session, extra: str | None = None) -> list[str]:
    emails = {u.email for u in list_users(session) if u.active and u.receives_digest}
    emails |= parse_admin_emails(extra)
    return sorted(emails)
