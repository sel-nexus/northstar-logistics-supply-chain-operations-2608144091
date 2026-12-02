"""Expose authenticated purchase order and receiving operations."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import current_user
from app.models.order import OrderAudit, Warehouse
from app.models.user import User
from app.schemas.order import AuditRead, OrderInput, OrderPage, OrderRead, ReceiptInput
from app.services.order import create_order, get_order, list_orders, receive, serialize, transition

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])


@router.get("/warehouses", response_model=list[str])
def warehouses(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> list[str]:
    """List active destinations available for new orders."""
    return list(db.scalars(select(Warehouse.name).where(Warehouse.active.is_(True)).order_by(Warehouse.name)).all())


@router.get("", response_model=OrderPage)
def orders(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)) -> OrderPage:
    """List orders visible to staff."""
    return list_orders(db, limit, offset)


@router.post("", response_model=OrderRead, status_code=201)
def create(body: OrderInput, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> OrderRead:
    """Create a draft purchase order."""
    return create_order(db, body, user)


@router.get("/{order_id}", response_model=OrderRead)
def detail(order_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> OrderRead:
    """Return the persisted order and its lines."""
    return serialize(get_order(db, order_id))


@router.get("/{order_id}/audit", response_model=list[AuditRead])
def history(order_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], limit: int = Query(default=100, ge=1, le=100), offset: int = Query(default=0, ge=0)) -> list[AuditRead]:
    """Return attributable order changes in chronological order."""
    get_order(db, order_id)
    return [AuditRead.model_validate(entry) for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order_id).order_by(OrderAudit.created_at, OrderAudit.id).limit(limit).offset(offset)).all()]


@router.post("/{order_id}/actions/{action}", response_model=OrderRead)
def change(order_id: int, action: Literal['submit', 'approve', 'reject', 'cancel'], db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> OrderRead:
    """Enforce a lifecycle transition."""
    return transition(db, order_id, action, user)


@router.post("/{order_id}/receipts", response_model=OrderRead)
def receipt(order_id: int, body: ReceiptInput, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> OrderRead:
    """Record delivered units and increase destination stock."""
    return receive(db, order_id, body, user)
