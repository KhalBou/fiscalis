"""Rôles et droits (Python pur).

- admin : tout, y compris paramètres, référentiels, utilisateurs et journal d'audit ;
- fiscaliste : consultation et modification des dossiers (notifications, pièces, chefs, courriers) ;
- lecteur : consultation seule (imposée au niveau de la base de données).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    FISCALISTE = "fiscaliste"
    LECTEUR = "lecteur"


ROLE_LABELS = {Role.ADMIN: "Administrateur", Role.FISCALISTE: "Fiscaliste", Role.LECTEUR: "Lecteur"}


def can_edit(role: Role | str | None) -> bool:
    return role in (Role.ADMIN, Role.FISCALISTE)


def can_admin(role: Role | str | None) -> bool:
    return role == Role.ADMIN


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def parse_admin_emails(raw: str | None) -> set[str]:
    """FISCALIS_ADMIN_EMAILS : liste séparée par des virgules ou des points-virgules."""
    return {normalize_email(e) for e in (raw or "").replace(";", ",").split(",") if e.strip()}


@dataclass(frozen=True)
class Identity:
    email: str
    name: str
    role: Role
    authenticated: bool  # False en mode poste local (pas de fournisseur d'identité configuré)

    @property
    def label(self) -> str:
        return self.name or self.email


def resolve_role(email: str, users: Mapping[str, tuple[str, bool]], admin_emails: Iterable[str] = ()) -> Role | None:
    """Rôle d'un utilisateur authentifié : table des utilisateurs (rôle, actif), sinon liste d'amorçage admin.

    Un compte désactivé n'a aucun accès, même s'il figure dans la liste d'amorçage.
    """
    key = normalize_email(email)
    if key in users:
        role, active = users[key]
        return Role(role) if active else None
    if key in {normalize_email(e) for e in admin_emails}:
        return Role.ADMIN
    return None
