"""Persist suppliers and their SKU-specific prices."""
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class Supplier(Base):
    """Represent a supplier retained even when inactive."""
    __tablename__ = "suppliers"
    __table_args__ = (CheckConstraint("lead_days >= 0 AND lead_days <= 3650", name="ck_supplier_lead_days"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    company: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255))
    region: Mapped[str] = mapped_column(String(120))
    lead_days: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    prices: Mapped[list["SupplierPrice"]] = relationship(back_populates="supplier", lazy="selectin", cascade="all, delete-orphan", order_by="SupplierPrice.sku")


class SupplierPrice(Base):
    """Associate one supplier's price with a normalized inventory SKU."""
    __tablename__ = "supplier_prices"
    __table_args__ = (
        UniqueConstraint("supplier_id", "sku", name="uq_supplier_price_sku"),
        CheckConstraint("unit_price >= 0", name="ck_supplier_price_nonnegative"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"), index=True)
    sku: Mapped[str] = mapped_column(String(80))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    supplier: Mapped[Supplier] = relationship(back_populates="prices", lazy="selectin")
