"""Persist purchase orders, their lines, destinations and audit history."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class Warehouse(Base):
    """Identify a destination independently of its stock positions."""
    __tablename__ = "warehouses"
    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class PurchaseOrder(Base):
    """Retain an order and its immutable purchasing terms."""
    __tablename__ = "purchase_orders"
    __table_args__ = (CheckConstraint("status IN ('Draft', 'Pending Approval', 'Approved', 'Partially Received', 'Received', 'Rejected', 'Cancelled')", name="ck_order_status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    po_number: Mapped[str] = mapped_column(String(80), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="RESTRICT"), index=True)
    warehouse: Mapped[str] = mapped_column(ForeignKey("warehouses.name", ondelete="RESTRICT"))
    expected_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), default="Draft")
    supplier: Mapped["Supplier"] = relationship(lazy="selectin")
    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", lazy="selectin", cascade="all, delete-orphan", order_by="OrderLine.id")


class OrderLine(Base):
    """Track ordered and received units for one destination SKU."""
    __tablename__ = "order_lines"
    __table_args__ = (UniqueConstraint("order_id", "sku", name="uq_order_sku"), CheckConstraint("quantity > 0 AND received >= 0 AND received <= quantity AND unit_price >= 0", name="ck_order_line_values"))
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True)
    sku: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[int] = mapped_column(Integer)
    received: Mapped[int] = mapped_column(Integer, default=0)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    order: Mapped[PurchaseOrder] = relationship(back_populates="lines", lazy="selectin")


class OrderAudit(Base):
    """Record attributable order transitions and receipt details."""
    __tablename__ = "order_audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id", ondelete="RESTRICT"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_name: Mapped[str] = mapped_column(String(120))
    entity_reference: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(30))
    previous_value: Mapped[str] = mapped_column(Text)
    new_value: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
