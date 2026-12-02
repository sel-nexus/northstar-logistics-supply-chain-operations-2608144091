"""Query inventory and commit attributable stock corrections."""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.models.audit import AuditEntry
from app.models.inventory import InventoryItem
from app.models.user import User
from app.schemas.inventory import Adjustment, InventoryList, InventoryRead


def stock_status(item: InventoryItem) -> str:
    """Derive the stock condition from on-hand and the reorder threshold."""
    if item.on_hand == 0:
        return "Out of Stock"
    return "Low Stock" if item.on_hand <= item.reorder_threshold else "Healthy"


def serialize(item: InventoryItem) -> InventoryRead:
    """Add the derived stock status to a persisted stock position."""
    return InventoryRead.model_validate({**{key: getattr(item, key) for key in InventoryRead.model_fields if key != "status"}, "status": stock_status(item)})


def list_inventory(db: Session, search: str, warehouse: str, category: str, status: str, limit: int, offset: int) -> InventoryList:
    """Return a filtered and bounded stock page and total."""
    conditions = []
    if search:
        term = f"%{search.replace('%', chr(92) + '%').replace('_', chr(92) + '_')}%"
        conditions.append(or_(InventoryItem.sku.ilike(term), InventoryItem.name.ilike(term)))
    if warehouse:
        conditions.append(InventoryItem.warehouse == warehouse)
    if category:
        conditions.append(InventoryItem.category == category)
    if status == "Out of Stock":
        conditions.append(InventoryItem.on_hand == 0)
    elif status == "Low Stock":
        conditions.extend([InventoryItem.on_hand > 0, InventoryItem.on_hand <= InventoryItem.reorder_threshold])
    elif status == "Healthy":
        conditions.extend([InventoryItem.on_hand > 0, InventoryItem.on_hand > InventoryItem.reorder_threshold])
    total = db.scalar(select(func.count()).select_from(InventoryItem).where(*conditions)) or 0
    rows = db.scalars(select(InventoryItem).where(*conditions).order_by(InventoryItem.sku, InventoryItem.warehouse).limit(limit).offset(offset)).all()
    return InventoryList(items=[serialize(row) for row in rows], total=total, limit=limit, offset=offset)


def adjust_inventory(db: Session, item_id: int, adjustment: Adjustment, actor: User) -> InventoryRead:
    """Lock the stock row and atomically persist the change and its audit entry."""
    if actor.role not in {"coordinator", "manager"}:
        raise HTTPException(status_code=403, detail="Only coordinators and managers can adjust stock")
    item = db.scalar(select(InventoryItem).where(InventoryItem.id == item_id).with_for_update())
    if item is None:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    previous = item.on_hand
    new_value = previous + adjustment.delta
    if new_value < 0 or new_value > 2147483647:
        raise HTTPException(status_code=422, detail="Resulting on-hand quantity is out of range")
    item.on_hand = new_value
    db.add(AuditEntry(inventory_id=item.id, actor_id=actor.id, actor_name=actor.name, entity_reference=f"{item.sku} / {item.warehouse}", previous_value=previous, new_value=new_value, reason=adjustment.reason))
    db.commit()
    db.refresh(item)
    return serialize(item)
