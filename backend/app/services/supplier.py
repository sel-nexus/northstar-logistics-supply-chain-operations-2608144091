"""Manage supplier records and enforce procurement authority."""
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.inventory import InventoryItem
from app.models.supplier import Supplier, SupplierPrice
from app.models.user import User
from app.schemas.supplier import SupplierInput, SupplierPage, SupplierRead


def require_editor(actor: User) -> None:
    """Restrict supplier maintenance to procurement and management."""
    if actor.role not in {"procurement", "manager"}:
        raise HTTPException(status_code=403, detail="Only procurement and managers can maintain suppliers")


def get_supplier(db: Session, supplier_id: int, lock: bool = False) -> Supplier:
    """Find a supplier, optionally locking it for an update."""
    query = select(Supplier).where(Supplier.id == supplier_id)
    if lock:
        query = query.with_for_update()
    supplier = db.scalar(query)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    return supplier


def list_suppliers(db: Session, limit: int, offset: int) -> SupplierPage:
    """Return suppliers in stable code order with bounded pagination."""
    total = db.scalar(select(func.count()).select_from(Supplier)) or 0
    suppliers = db.scalars(select(Supplier).order_by(Supplier.code, Supplier.id).limit(limit).offset(offset)).all()
    return SupplierPage(items=[SupplierRead.model_validate(item) for item in suppliers], total=total, limit=limit, offset=offset)


def save_supplier(db: Session, body: SupplierInput, actor: User, supplier_id: int | None = None) -> SupplierRead:
    """Validate SKU references and atomically save the complete record and prices."""
    require_editor(actor)
    supplier = get_supplier(db, supplier_id, lock=True) if supplier_id is not None else Supplier(active=True)
    skus = {price.sku for price in body.prices}
    if skus:
        existing = set(db.scalars(select(InventoryItem.sku).where(InventoryItem.sku.in_(skus))).all())
        if skus - existing:
            raise HTTPException(status_code=422, detail=f"Unknown inventory SKU: {', '.join(sorted(skus - existing))}")
    for field in ("code", "company", "contact_name", "email", "region", "lead_days"):
        setattr(supplier, field, getattr(body, field))
    try:
        if supplier_id is None:
            db.add(supplier)
        else:
            supplier.prices.clear()
            db.flush()
        supplier.prices = [SupplierPrice(sku=price.sku, unit_price=price.unit_price) for price in body.prices]
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise HTTPException(status_code=409, detail="Supplier code already exists") from exc
        raise
    db.refresh(supplier)
    return SupplierRead.model_validate(supplier)


def set_supplier_status(db: Session, supplier_id: int, active: bool, actor: User) -> SupplierRead:
    """Permit only managers to deactivate; allow procurement to reactivate."""
    require_editor(actor)
    if not active and actor.role != "manager":
        raise HTTPException(status_code=403, detail="Only managers can deactivate suppliers")
    supplier = get_supplier(db, supplier_id, lock=True)
    supplier.active = active
    db.commit()
    db.refresh(supplier)
    return SupplierRead.model_validate(supplier)
