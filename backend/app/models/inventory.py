"""Store stock positions for each warehouse."""
from decimal import Decimal
from sqlalchemy import CheckConstraint, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class InventoryItem(Base):
    """Represent one SKU in one warehouse."""
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("sku", "warehouse", name="uq_inventory_sku_warehouse"),
        CheckConstraint("on_hand >= 0 AND reserved >= 0 AND reorder_threshold >= 0 AND unit_cost >= 0", name="ck_inventory_nonnegative"),
        CheckConstraint("category IN ('Raw Materials', 'Packaging', 'Finished Goods', 'Spare Parts')", name="ck_inventory_category"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    warehouse: Mapped[str] = mapped_column(String(120), index=True)
    location: Mapped[str] = mapped_column(String(80))
    on_hand: Mapped[int] = mapped_column(Integer)
    reserved: Mapped[int] = mapped_column(Integer)
    reorder_threshold: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))
