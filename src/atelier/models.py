"""Modèle de données de l'atelier (ADR 0002, ADR 0016)."""

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from atelier.clock import simulated


def utcnow() -> datetime:
    """Heure des lignes et du journal ; celle des données de départ pendant qu'on les joue."""
    return simulated() or datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(
        cls,
        values_callable=lambda e: [m.value for m in e],
        native_enum=False,
        validate_strings=True,
        length=32,
    )


class OrderStatus(StrEnum):
    DRAFT = "draft"
    LAUNCHED = "launched"
    CUTTING = "cutting"
    IN_PRODUCTION = "in_production"
    PARTIALLY_DELIVERED = "partially_delivered"
    DONE = "done"
    CANCELLED = "cancelled"  # par la propriétaire (ADR 0067), ou lot de changements défait


# Plus rien à faire sur l'ordre.
CLOSED_ORDERS = frozenset({OrderStatus.DONE, OrderStatus.CANCELLED})
# L'ordre a des lots : contrôle, retouches et envois sont possibles.
PRODUCING = frozenset({OrderStatus.IN_PRODUCTION, OrderStatus.PARTIALLY_DELIVERED})


class CardKind(StrEnum):
    CUTTING = "cutting"
    BATCH = "batch"
    REWORK = "rework"


class CardStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    DONE = "done"


class PlanStatus(StrEnum):
    PROPOSED = "proposed"
    VALIDATED = "validated"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class PunchKind(StrEnum):
    ARRIVAL = "arrival"
    DEPARTURE = "departure"
    EXIT = "exit"
    RETURN = "return"
    CARD_START = "card_start"
    CARD_END = "card_end"
    CARD_STOP = "card_stop"  # machine en panne : le lot redevient à faire (ADR 0056)


class CorrectionAction(StrEnum):
    ADD = "add"  # pointage oublié, ajouté par la propriétaire
    CANCEL = "cancel"  # pointage erroné, annulé (jamais supprimé ni modifié)


class Operation(Base):
    """Opération de la liste gérée par la propriétaire."""

    __tablename__ = "operation"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class Article(Base):
    __tablename__ = "article"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    variants: Mapped[list["Variant"]] = relationship(
        order_by="Variant.id", back_populates="article"
    )


class Variant(Base):
    __tablename__ = "variant"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("article.id"))
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    article: Mapped[Article] = relationship(back_populates="variants")


class TechSheet(Base):
    """Fiche technique d'un article, saisie une fois."""

    __tablename__ = "tech_sheet"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("article.id"), unique=True)
    instructions: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[list["TechSheetStep"]] = relationship(
        order_by="TechSheetStep.position", cascade="all, delete-orphan"
    )


class TechSheetStep(Base):
    __tablename__ = "tech_sheet_step"
    __table_args__ = (
        UniqueConstraint("sheet_id", "position"),
        CheckConstraint("estimated_seconds_per_piece > 0", name="ck_sheet_step_estimate"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("tech_sheet.id"))
    position: Mapped[int] = mapped_column(Integer)
    operation_id: Mapped[int] = mapped_column(ForeignKey("operation.id"))
    estimated_seconds_per_piece: Mapped[int] = mapped_column(Integer)
    operation: Mapped[Operation] = relationship()


class ProductionOrder(Base):
    """Ordre de fabrication ; ses étapes sont une copie de la fiche, figée au lancement."""

    __tablename__ = "production_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("article.id"))
    due_date: Mapped[date] = mapped_column(Date)
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[OrderStatus] = mapped_column(_enum(OrderStatus), default=OrderStatus.DRAFT)
    instructions: Mapped[str] = mapped_column(Text, default="")
    # Suspendue par la propriétaire (ADR 0067) : plus rien ne commence, l'état ne change pas.
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime)
    article: Mapped[Article] = relationship()
    lines: Mapped[list["OrderLine"]] = relationship(
        order_by="OrderLine.id", cascade="all, delete-orphan"
    )
    steps: Mapped[list["OrderStep"]] = relationship(
        order_by="OrderStep.position", cascade="all, delete-orphan", back_populates="order"
    )


class OrderLine(Base):
    __tablename__ = "order_line"
    __table_args__ = (
        UniqueConstraint("order_id", "variant_id"),
        CheckConstraint("quantity > 0", name="ck_order_line_quantity"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variant.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    variant: Mapped[Variant] = relationship()


class OrderStep(Base):
    __tablename__ = "order_step"
    __table_args__ = (
        UniqueConstraint("order_id", "position"),
        CheckConstraint("estimated_seconds_per_piece > 0", name="ck_order_step_estimate"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    position: Mapped[int] = mapped_column(Integer)
    operation_id: Mapped[int] = mapped_column(ForeignKey("operation.id"))
    estimated_seconds_per_piece: Mapped[int] = mapped_column(Integer)
    operation: Mapped[Operation] = relationship()
    order: Mapped[ProductionOrder] = relationship(back_populates="steps")


class Worker(Base):
    """Ouvrière : `first_name` à l'écran et chez l'agent, `code` pour pointer (ADR 0062)."""

    __tablename__ = "worker"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    first_name: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # La coupe n'est pas une opération de la fiche : compétence à part.
    can_cut: Mapped[bool] = mapped_column(Boolean, default=False)


class Skill(Base):
    __tablename__ = "skill"
    worker_id: Mapped[int] = mapped_column(ForeignKey("worker.id"), primary_key=True)
    operation_id: Mapped[int] = mapped_column(ForeignKey("operation.id"), primary_key=True)


class Card(Base):
    """Carte de travail : coupe, lot sur une opération, ou retouche."""

    __tablename__ = "card"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_card_quantity"),
        CheckConstraint("cut_quantity >= 0", name="ck_card_cut_quantity"),
        CheckConstraint("estimated_minutes > 0", name="ck_card_estimated_minutes"),
        # Ne vise que les lots : batch_number est NULL sur coupe et retouche, et NULL est
        # toujours distinct dans PostgreSQL.
        UniqueConstraint(
            "order_id", "variant_id", "operation_id", "batch_number", name="uq_card_batch"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    kind: Mapped[CardKind] = mapped_column(_enum(CardKind))
    # Coupe : quantité réellement coupée, saisie par la propriétaire à la fin de la coupe.
    cut_quantity: Mapped[int | None] = mapped_column(Integer)
    # Lot : même numéro sur chaque opération, pour suivre le lot d'une étape à l'autre.
    batch_number: Mapped[int | None] = mapped_column(Integer)
    operation_id: Mapped[int | None] = mapped_column(ForeignKey("operation.id"))
    variant_id: Mapped[int | None] = mapped_column(ForeignKey("variant.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    # Retouche : temps de toute la carte, estimé par la propriétaire.
    estimated_minutes: Mapped[int | None] = mapped_column(Integer)
    # Retouche finie : résultat noté par la propriétaire (les nombres sont dans ReworkResult).
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[CardStatus] = mapped_column(_enum(CardStatus), default=CardStatus.TODO)
    order: Mapped[ProductionOrder] = relationship()
    operation: Mapped[Operation | None] = relationship()
    variant: Mapped[Variant | None] = relationship()


class Punch(Base):
    """Pointage par code (ADR 0015)."""

    __tablename__ = "punch"
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("worker.id"))
    kind: Mapped[PunchKind] = mapped_column(_enum(PunchKind))
    at: Mapped[datetime] = mapped_column(DateTime)
    card_id: Mapped[int | None] = mapped_column(ForeignKey("card.id"))


class PunchCorrection(Base):
    """Correction d'un pointage par la propriétaire (tâche 2.4, ADR 0023) : un pointage n'est
    jamais modifié ; l'ajout et l'annulation sont des lignes de plus, avec leur motif."""

    __tablename__ = "punch_correction"
    __table_args__ = (UniqueConstraint("punch_id", "action"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    punch_id: Mapped[int] = mapped_column(ForeignKey("punch.id"))
    action: Mapped[CorrectionAction] = mapped_column(_enum(CorrectionAction))
    reason: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(32))


class PlanSource(StrEnum):
    AGENT = "agent"
    CODE = "code"  # planificateur (ADR 0038)
    MANUAL = "manual"


class PlanningRules(Base):
    """Règles de planification en français, versionnées ; une seule version active."""

    __tablename__ = "planning_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    text: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Plan(Base):
    __tablename__ = "plan"
    # Au plus un plan proposé et un plan validé à la fois (deux demandes simultanées).
    __table_args__ = (
        Index(
            "uq_plan_one_proposed",
            "status",
            unique=True,
            postgresql_where=text("status = 'proposed'"),
        ),
        Index(
            "uq_plan_one_validated",
            "status",
            unique=True,
            postgresql_where=text("status = 'validated'"),
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[PlanStatus] = mapped_column(_enum(PlanStatus), default=PlanStatus.PROPOSED)
    source: Mapped[PlanSource] = mapped_column(_enum(PlanSource), default=PlanSource.AGENT)
    # Événement de la décision de l'agent (entrée, sortie, vérification), pour la rejouer.
    decision_event_id: Mapped[int | None] = mapped_column(ForeignKey("event.id"))
    alerts: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Cartes laissées sans ouvrière, avec leur raison (vérifiées comme le reste du plan).
    unassigned: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    assignments: Mapped[list["Assignment"]] = relationship(
        order_by="Assignment.position", cascade="all, delete-orphan"
    )
    machines: Mapped[list["PlanMachine"]] = relationship(
        order_by="PlanMachine.machine_id", cascade="all, delete-orphan"
    )


class Assignment(Base):
    __tablename__ = "assignment"
    __table_args__ = (UniqueConstraint("plan_id", "card_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"))
    card_id: Mapped[int] = mapped_column(ForeignKey("card.id"))
    worker_id: Mapped[int] = mapped_column(ForeignKey("worker.id"))
    position: Mapped[int] = mapped_column(Integer)
    worker: Mapped[Worker] = relationship()
    card: Mapped[Card] = relationship()


class PlanMachine(Base):
    """Machine prise par une ouvrière dans un plan (ADR 0060) ; la clé interdit de la partager."""

    __tablename__ = "plan_machine"
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machine.id"), primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("worker.id"))
    machine: Mapped["Machine"] = relationship()
    worker: Mapped[Worker] = relationship()


class DayPick(Base):
    """Lot choisi par la propriétaire pour une journée (ADR 0042), dans son ordre. Une coupe
    choisie vaut pour les lots qu'elle donne. Jamais d'ouvrière."""

    __tablename__ = "day_pick"
    __table_args__ = (UniqueConstraint("day", "position", name="uq_day_pick_position"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    position: Mapped[int] = mapped_column(Integer)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    kind: Mapped[CardKind] = mapped_column(_enum(CardKind))
    variant_id: Mapped[int | None] = mapped_column(ForeignKey("variant.id"))
    batch_number: Mapped[int | None] = mapped_column(Integer)


class ShipmentStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    KEPT = "kept"  # rien n'est parti : la boutique ne connaît aucune pièce (ADR 0064)


class Shipment(Base):
    """Envoi de stock vers la boutique ; `batch_id` fixé à la création, réutilisé au rejeu."""

    __tablename__ = "shipment"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    batch_id: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[ShipmentStatus] = mapped_column(
        _enum(ShipmentStatus), default=ShipmentStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    entered_at: Mapped[datetime] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    order: Mapped[ProductionOrder] = relationship()
    lines: Mapped[list["ShipmentLine"]] = relationship(
        order_by="ShipmentLine.id", back_populates="shipment"
    )

    @property
    def waiting_lines(self) -> list["ShipmentLine"]:
        """Ni reçues par la boutique, ni gardées à l'atelier."""
        return [line for line in self.lines if line.sent_at is None and line.kept_at is None]

    @property
    def unknown_lines(self) -> list["ShipmentLine"]:
        """Parmi elles, celles que la boutique ne connaissait pas au dernier essai."""
        return [line for line in self.waiting_lines if line.unknown_at is not None]

    @property
    def sent_lines(self) -> list["ShipmentLine"]:
        return [line for line in self.lines if line.sent_at is not None]


class ShipmentLine(Base):
    __tablename__ = "shipment_line"
    __table_args__ = (
        UniqueConstraint("shipment_id", "variant_id"),
        CheckConstraint("quantity > 0", name="ck_shipment_line_quantity"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipment.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variant.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Boutique qui ne connaît pas la référence, puis choix de la propriétaire (ADR 0064).
    unknown_at: Mapped[datetime | None] = mapped_column(DateTime)
    kept_at: Mapped[datetime | None] = mapped_column(DateTime)
    variant: Mapped[Variant] = relationship()
    shipment: Mapped[Shipment] = relationship(back_populates="lines")


class Defect(Base):
    """Pièces abîmées d'un ordre, notées avant l'envoi (ADR 0028) ; jamais d'ouvrière.
    Une saisie = les lignes de même `entry` (numéro dans l'ordre) ; annulée, elle reste, avec
    `cancelled_at`."""

    __tablename__ = "defect"
    __table_args__ = (
        CheckConstraint(
            "rework >= 0 AND scrap >= 0 AND rework + scrap > 0", name="ck_defect_quantity"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variant.id"))
    rework: Mapped[int] = mapped_column(Integer)
    scrap: Mapped[int] = mapped_column(Integer)
    entry: Mapped[int | None] = mapped_column(Integer)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)


class ReworkResult(Base):
    """Résultat d'une retouche, par variante (ADR 0029) ; jamais de carte ni d'ouvrière."""

    __tablename__ = "rework_result"
    __table_args__ = (
        CheckConstraint(
            "sellable >= 0 AND scrap >= 0 AND sellable + scrap > 0",
            name="ck_rework_result_quantity",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variant.id"))
    sellable: Mapped[int] = mapped_column(Integer)
    scrap: Mapped[int] = mapped_column(Integer)


class KeptPiece(Base):
    """Pièces coupées en plus de la commande, gardées à l'atelier quand la propriétaire envoie
    la commande seule (décision du 13 décembre 2026) ; jamais d'ouvrière."""

    __tablename__ = "kept_piece"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_kept_piece_quantity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    order_id: Mapped[int] = mapped_column(ForeignKey("production_order.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variant.id"))
    quantity: Mapped[int] = mapped_column(Integer)


class IncidentStatus(StrEnum):
    REPORTED = "reported"  # saisi, pas encore lu par l'agent (ou l'agent n'a pas répondu)
    READ = "read"  # reformulé, questions posées
    PLANNED = "planned"  # réponse donnée, plan demandé


class Incident(Base):
    """Imprévu saisi en texte libre par la propriétaire (tâche 2.3)."""

    __tablename__ = "incident"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    at: Mapped[datetime] = mapped_column(DateTime)
    # Jour de l'atelier de l'imprévu ; « à compléter » est gardé comme donnée, sans effet
    # pour la démo (ADR 0024 : aucune évaluation individuelle).
    day: Mapped[date] = mapped_column(Date)
    day_incomplete: Mapped[bool] = mapped_column(Boolean, default=False)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[IncidentStatus] = mapped_column(
        _enum(IncidentStatus), default=IncidentStatus.REPORTED
    )
    reformulation: Mapped[str | None] = mapped_column(Text)
    questions: Mapped[list[str]] = mapped_column(JSON, default=list)
    answer: Mapped[str | None] = mapped_column(Text)
    reading_event_id: Mapped[int | None] = mapped_column(ForeignKey("event.id"))
    plan_event_id: Mapped[int | None] = mapped_column(ForeignKey("event.id"))


class BlockageCause(StrEnum):
    """Pourquoi le travail n'avance pas. L'absence n'y est pas : le pointage la donne."""

    MACHINE = "machine"
    MATERIAL = "material"
    INSTRUCTION = "instruction"
    OTHER = "other"
    # Lue sur la commande (ADR 0067), jamais déclarée sur une carte ni proposée par l'agent.
    SUSPENDED = "suspended"


class Blockage(Base):
    """Blocage déclaré par la propriétaire, sur une opération entière ou une carte (ADR 0026)."""

    __tablename__ = "blockage"
    __table_args__ = (
        CheckConstraint("(operation_id IS NULL) <> (card_id IS NULL)", name="ck_blockage_target"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    cause: Mapped[BlockageCause] = mapped_column(_enum(BlockageCause))
    operation_id: Mapped[int | None] = mapped_column(ForeignKey("operation.id"))
    card_id: Mapped[int | None] = mapped_column(ForeignKey("card.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    operation: Mapped[Operation | None] = relationship()


class Machine(Base):
    """Machine de l'atelier (ADR 0043). Sans opération, elle sert à la coupe, qui n'est pas une
    opération de la fiche. `worker` : l'habitude, reprise chaque jour ; la machine du jour est dans
    le plan (`PlanMachine`, ADR 0060). Une ouvrière au plus par machine, et l'inverse."""

    __tablename__ = "machine"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    operation_id: Mapped[int | None] = mapped_column(ForeignKey("operation.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    down_since: Mapped[datetime | None] = mapped_column(DateTime)
    worker_id: Mapped[int | None] = mapped_column(
        ForeignKey("worker.id", name="fk_machine_worker"), unique=True
    )
    operation: Mapped[Operation | None] = relationship()
    worker: Mapped[Worker | None] = relationship()


class Setting(Base):
    """Réglage choisi à l'écran « Paramètres » (ADR 0049)."""

    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class ChatAuthor(StrEnum):
    OWNER = "owner"
    AGENT = "agent"


class ChatMessage(Base):
    """Message de l'unique conversation de la propriétaire avec l'agent (ADR 0025)."""

    __tablename__ = "chat_message"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    author: Mapped[ChatAuthor] = mapped_column(_enum(ChatAuthor))
    text: Mapped[str] = mapped_column(Text)
    # Écran ouvert à l'envoi : « cet ordre » se comprend, même à un nouvel essai.
    screen: Mapped[str | None] = mapped_column(String(200))
    # Cause de la panne qui a empêché la réponse ; vide dès qu'une réponse arrive.
    outage: Mapped[str | None] = mapped_column(String(32))
    # Réponse de l'agent : une seule par message, même après deux essais simultanés.
    reply_to_id: Mapped[int | None] = mapped_column(ForeignKey("chat_message.id"), unique=True)
    cards: Mapped[list["ChatCard"]] = relationship(order_by="ChatCard.id")


class ChatCardKind(StrEnum):
    ORDER = "order"
    LAUNCH = "launch"
    INCIDENT = "incident"
    PLAN = "plan"
    SKILLS = "skills"  # tâche 3.6
    OPERATION = "operation"
    ARTICLE = "article"
    SHEET = "sheet"
    CUT = "cut"
    SHIPMENT = "shipment"
    CHANGES = "changes"  # lot de changements avec son plan (ADR 0039)


class ChatCardStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REFUSED = "refused"  # par la propriétaire
    REPLACED = "replaced"  # par une carte plus récente
    INVALID = "invalid"  # par le code, à la confirmation
    UNDONE = "undone"  # lot enregistré puis annulé en bloc (ADR 0039)


class ChatCard(Base):
    """Carte de confirmation : proposition de l'agent, sans effet tant qu'elle n'est pas
    confirmée. Une seule attend à la fois."""

    __tablename__ = "chat_card"
    __table_args__ = (
        Index(
            "uq_chat_card_one_pending",
            "status",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("chat_message.id"))
    kind: Mapped[ChatCardKind] = mapped_column(_enum(ChatCardKind))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[ChatCardStatus] = mapped_column(
        _enum(ChatCardStatus), default=ChatCardStatus.PENDING
    )
    # Refus par le code : clé du message et ses paramètres.
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Ce que la confirmation a enregistré.
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incident.id"))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("production_order.id"))


class Event(Base):
    """Journal en ajout seul : ni modification ni suppression (voir `atelier.events`)."""

    __tablename__ = "event"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class OwnerCredential(Base):
    """Haché du mot de passe de la propriétaire (ADR 0034 point 3) : une seule ligne, jamais
    le mot de passe en clair. `ATELIER_OWNER_PASSWORD_HASH` est prioritaire s'il est défini."""

    __tablename__ = "owner_credential"
    id: Mapped[int] = mapped_column(primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    set_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OwnerSession(Base):
    """Session de la propriétaire (ADR 0034 point 4) : seule l'empreinte SHA-256 du jeton."""

    __tablename__ = "owner_session"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
