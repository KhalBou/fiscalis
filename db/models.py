"""Modèle de données (SQLAlchemy 2.x). Identifiants en anglais, libellés d'interface en français."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Entity(TimestampMixin, Base):
    """Société contrôlée."""

    __tablename__ = "entities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    siren: Mapped[str | None] = mapped_column(String(9))
    tax_group_member: Mapped[bool] = mapped_column(Boolean, default=False)  # intégration fiscale (223 A)
    tax_group_head: Mapped[bool] = mapped_column(Boolean, default=False)
    # Profil pour les règles conditionnelles (None = non renseigné)
    revenue_under_l57a: Mapped[bool | None] = mapped_column(Boolean)
    revenue_under_l52: Mapped[bool | None] = mapped_column(Boolean)
    securities_over_7_6m: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(Text)

    cases: Mapped[list[Case]] = relationship(back_populates="entity")


class Case(TimestampMixin, Base):
    """Dossier de contrôle ou de contentieux."""

    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(50), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"))
    procedure_type: Mapped[str] = mapped_column(String(40))
    taxes: Mapped[str | None] = mapped_column(String(200))  # ex. « IS, TVA »
    periods: Mapped[str | None] = mapped_column(String(200))  # ex. « 2022, 2023 »
    tax_office: Mapped[str | None] = mapped_column(String(200))  # service vérificateur
    phase: Mapped[str] = mapped_column(String(40), default="0_PRE_CONTROLE")
    recovery_phase: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="actif")  # actif | clos
    owner: Mapped[str | None] = mapped_column(String(120))  # responsable interne
    external_counsel: Mapped[str | None] = mapped_column(String(200))
    opened_on: Mapped[date] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    serious_irregularities: Mapped[bool | None] = mapped_column(Boolean)  # graves irrégularités
    abuse_of_law: Mapped[bool | None] = mapped_column(Boolean)  # rectifications fondées sur L. 64
    notes: Mapped[str | None] = mapped_column(Text)

    entity: Mapped[Entity] = relationship(back_populates="cases")
    notifications: Mapped[list[Notification]] = relationship(back_populates="case", cascade="all, delete-orphan")
    deadlines: Mapped[list[Deadline]] = relationship(back_populates="case", cascade="all, delete-orphan")
    adjustments: Mapped[list[Adjustment]] = relationship(back_populates="case", cascade="all, delete-orphan")
    actors: Mapped[list[Actor]] = relationship(back_populates="case", cascade="all, delete-orphan")
    events: Mapped[list[Event]] = relationship(back_populates="case", cascade="all, delete-orphan")
    documents: Mapped[list[Document]] = relationship(back_populates="case", cascade="all, delete-orphan")
    checklist_items: Mapped[list[ChecklistItem]] = relationship(back_populates="case", cascade="all, delete-orphan")
    exhibit_lists: Mapped[list[ExhibitList]] = relationship(back_populates="case", cascade="all, delete-orphan")


class Notification(TimestampMixin, Base):
    """Courrier reçu ou émis, ou événement de procédure."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    type_code: Mapped[str] = mapped_column(String(60))
    direction: Mapped[str] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(String(300))
    issued_on: Mapped[date | None] = mapped_column(Date)  # date d'émission
    delivery_mode: Mapped[str | None] = mapped_column(String(30))  # lrar | main_propre | messagerie | autre
    first_presentation_on: Mapped[date | None] = mapped_column(Date)
    received_on: Mapped[date | None] = mapped_column(Date)  # date retenue comme point de départ
    reception_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_by: Mapped[str | None] = mapped_column(String(120))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    file_path: Mapped[str | None] = mapped_column(String(500))
    extracted_text: Mapped[str | None] = mapped_column(Text)
    analysis_status: Mapped[str] = mapped_column(String(20), default="saisie_manuelle")
    # saisie_manuelle | a_analyser | analysee_regles | analysee_ia | validee
    analysis_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="notifications")
    deadlines: Mapped[list[Deadline]] = relationship(back_populates="notification")


class Deadline(TimestampMixin, Base):
    """Échéance calculée par le moteur de délais (copie figée du calcul, avec ses explications)."""

    __tablename__ = "deadlines"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    notification_id: Mapped[int | None] = mapped_column(ForeignKey("notifications.id"))
    rule_id: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))  # limite | ouverture | vigilance | information
    nature: Mapped[str] = mapped_column(String(20))  # contribuable | administration
    start_date: Mapped[date | None] = mapped_column(Date)
    legal_date: Mapped[date | None] = mapped_column(Date)
    prudent_date: Mapped[date | None] = mapped_column(Date)
    safety_date: Mapped[date | None] = mapped_column(Date)
    variants: Mapped[list[Any]] = mapped_column(JSON, default=list)
    explanations: Mapped[list[Any]] = mapped_column(JSON, default=list)
    warnings: Mapped[list[Any]] = mapped_column(JSON, default=list)
    sources: Mapped[str] = mapped_column(Text, default="")
    effect: Mapped[str | None] = mapped_column(Text)
    applicable: Mapped[bool] = mapped_column(Boolean, default=True)
    not_applicable_reason: Mapped[str | None] = mapped_column(Text)
    to_confirm: Mapped[bool] = mapped_column(Boolean, default=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_on: Mapped[date | None] = mapped_column(Date)
    proof: Mapped[str | None] = mapped_column(Text)  # preuve d'exécution (référence d'envoi…)
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)  # remplacée (ex. prorogation)

    case: Mapped[Case] = relationship(back_populates="deadlines")
    notification: Mapped[Notification | None] = relationship(back_populates="deadlines")

    @property
    def display_date(self) -> date | None:
        return self.safety_date if self.kind == "limite" else self.prudent_date


class Adjustment(TimestampMixin, Base):
    """Chef de redressement."""

    __tablename__ = "adjustments"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    title: Mapped[str] = mapped_column(String(300))
    nature_code: Mapped[str | None] = mapped_column(String(40))  # nature du chef (rules/pieces_par_chef.yaml)
    legal_basis: Mapped[str | None] = mapped_column(String(300))
    fiscal_year: Mapped[str | None] = mapped_column(String(20))
    tax: Mapped[str | None] = mapped_column(String(40))
    base_amount: Mapped[float | None] = mapped_column(Numeric(16, 2))
    duties: Mapped[float | None] = mapped_column(Numeric(16, 2))
    interest: Mapped[float | None] = mapped_column(Numeric(16, 2))
    penalty_rate: Mapped[float | None] = mapped_column(Numeric(5, 2))
    penalty_basis: Mapped[str | None] = mapped_column(String(200))
    penalties: Mapped[float | None] = mapped_column(Numeric(16, 2))
    position: Mapped[str] = mapped_column(String(20), default="conteste")  # accepte | conteste | partiel
    success_probability: Mapped[str | None] = mapped_column(String(10))  # faible | moyenne | forte
    provision: Mapped[float | None] = mapped_column(Numeric(16, 2))
    status: Mapped[str | None] = mapped_column(String(60))
    argument: Mapped[str | None] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="adjustments")
    documents: Mapped[list[Document]] = relationship(secondary="document_adjustments", back_populates="adjustments")
    checklist_items: Mapped[list[ChecklistItem]] = relationship(back_populates="adjustment")
    stages: Mapped[list[AdjustmentStage]] = relationship(back_populates="adjustment", cascade="all, delete-orphan")

    @property
    def total_at_stake(self) -> float:
        return float(self.duties or 0) + float(self.interest or 0) + float(self.penalties or 0)


class AdjustmentStage(TimestampMixin, Base):
    """Situation d'un chef de redressement à une étape de la procédure (PR, réponse, commission, AMR…)."""

    __tablename__ = "adjustment_stages"
    __table_args__ = (UniqueConstraint("adjustment_id", "stage", name="uq_adjustment_stage"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    adjustment_id: Mapped[int] = mapped_column(ForeignKey("adjustments.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # maintenu | partiel | abandonne
    duties: Mapped[float | None] = mapped_column(Numeric(16, 2))
    motivated: Mapped[bool | None] = mapped_column(Boolean)
    decided_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)

    adjustment: Mapped[Adjustment] = relationship(back_populates="stages")


class Actor(TimestampMixin, Base):
    __tablename__ = "actors"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"))
    role: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    organisation: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))

    case: Mapped[Case | None] = relationship(back_populates="actors")


class Event(TimestampMixin, Base):
    """Chronologie du dossier (entrées libres et automatiques)."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    occurred_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(30))  # notification | echeance | reunion | appel | note…
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_id: Mapped[int | None] = mapped_column(ForeignKey("notifications.id"))

    case: Mapped[Case] = relationship(back_populates="events")


class DocumentAdjustment(Base):
    """Lien pièce ↔ chef(s) de redressement."""

    __tablename__ = "document_adjustments"

    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    adjustment_id: Mapped[int] = mapped_column(ForeignKey("adjustments.id", ondelete="CASCADE"), primary_key=True)


class Document(TimestampMixin, Base):
    """Pièce de la GED. Le fichier est stocké sous uploads/, identifié par son empreinte SHA-256."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    notification_id: Mapped[int | None] = mapped_column(ForeignKey("notifications.id"))
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(40))
    phase: Mapped[str | None] = mapped_column(String(40))
    document_date: Mapped[date | None] = mapped_column(Date)
    author: Mapped[str | None] = mapped_column(String(200))
    confidentiality: Mapped[str] = mapped_column(String(20), default="standard")  # standard | confidentiel
    original_filename: Mapped[str] = mapped_column(String(300))
    storage_path: Mapped[str] = mapped_column(String(500))  # relatif au dossier de stockage
    mime_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    version_group: Mapped[str] = mapped_column(String(36), index=True)  # identifiant commun aux versions
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="documents")
    adjustments: Mapped[list[Adjustment]] = relationship(secondary="document_adjustments",
                                                         back_populates="documents")

    @property
    def is_confidential(self) -> bool:
        return self.confidentiality == "confidentiel"


class ChecklistItem(TimestampMixin, Base):
    """Pièce à fournir (bibliothèque par nature de chef de redressement)."""

    __tablename__ = "checklist_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    adjustment_id: Mapped[int | None] = mapped_column(ForeignKey("adjustments.id", ondelete="SET NULL"))
    deadline_id: Mapped[int | None] = mapped_column(ForeignKey("deadlines.id", ondelete="SET NULL"))
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    label: Mapped[str] = mapped_column(String(300))
    nature_code: Mapped[str | None] = mapped_column(String(40))
    owner: Mapped[str | None] = mapped_column(String(120))
    target_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="a_demander")  # a_demander | recue | validee | produite
    notes: Mapped[str | None] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="checklist_items")
    adjustment: Mapped[Adjustment | None] = relationship(back_populates="checklist_items")
    deadline: Mapped[Deadline | None] = relationship()
    document: Mapped[Document | None] = relationship()


class ExhibitList(TimestampMixin, Base):
    """Bordereau de communication de pièces."""

    __tablename__ = "exhibit_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    title: Mapped[str] = mapped_column(String(300))
    recipient: Mapped[str] = mapped_column(String(200))
    produced_on: Mapped[date] = mapped_column(Date)
    created_by: Mapped[str | None] = mapped_column(String(120))

    case: Mapped[Case] = relationship(back_populates="exhibit_lists")
    items: Mapped[list[ExhibitItem]] = relationship(back_populates="exhibit_list", cascade="all, delete-orphan",
                                                    order_by="ExhibitItem.number")


class ExhibitItem(Base):
    __tablename__ = "exhibit_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    exhibit_list_id: Mapped[int] = mapped_column(ForeignKey("exhibit_lists.id", ondelete="CASCADE"))
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    number: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(300))  # intitulé figé au moment de la production
    document_date: Mapped[date | None] = mapped_column(Date)

    exhibit_list: Mapped[ExhibitList] = relationship(back_populates="items")
    document: Mapped[Document] = relationship()


class RuleRevision(Base):
    """Historique des modifications des référentiels YAML (délais, pièces par chef)."""

    __tablename__ = "rule_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    user: Mapped[str] = mapped_column(String(120))
    file_name: Mapped[str] = mapped_column(String(100))
    comment: Mapped[str] = mapped_column(Text)
    sha256_before: Mapped[str] = mapped_column(String(64))
    sha256_after: Mapped[str] = mapped_column(String(64))
    content_before: Mapped[str] = mapped_column(Text)
    content_after: Mapped[str] = mapped_column(Text)


class User(TimestampMixin, Base):
    """Utilisateur autorisé (identifié par son e-mail auprès du fournisseur d'identité)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="fiscaliste")  # admin | fiscaliste | lecteur
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    receives_digest: Mapped[bool] = mapped_column(Boolean, default=True)  # récapitulatif quotidien par e-mail
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuditLog(Base):
    """Journal d'audit : qui a créé, modifié ou supprimé quoi, et quand."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    user: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(10))  # create | update | delete
    table_name: Mapped[str] = mapped_column(String(60))
    record_id: Mapped[str | None] = mapped_column(String(40))
    changes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Setting(Base):
    """Paramètres applicatifs (marge de sécurité, jours de rappel, IA…)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
