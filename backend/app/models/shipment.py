"""Persist shipments and their attributable change history."""
from datetime import date, datetime
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class Shipment(Base):
    """Keep a shipment and its current exception state."""
    __tablename__ = "shipments"
    __table_args__ = (CheckConstraint("status IN ('Scheduled', 'In Transit', 'Customs Hold', 'Delayed', 'Delivered')", name="ck_shipment_status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tracking_reference: Mapped[str] = mapped_column(String(80), unique=True)
    carrier: Mapped[str] = mapped_column(String(120), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id", ondelete="RESTRICT"), index=True)
    origin: Mapped[str] = mapped_column(String(200))
    warehouse: Mapped[str] = mapped_column(ForeignKey("warehouses.name", ondelete="RESTRICT"), index=True)
    promised_date: Mapped[date] = mapped_column(Date)
    eta: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), index=True)
    exception_reason: Mapped[str | None] = mapped_column(String(500))
    escalated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ShipmentAudit(Base):
    """Record a single shipment field change in the same transaction."""
    __tablename__ = "shipment_audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id", ondelete="RESTRICT"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_name: Mapped[str] = mapped_column(String(120))
    entity_reference: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(30))
    previous_value: Mapped[str] = mapped_column(Text)
    new_value: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
