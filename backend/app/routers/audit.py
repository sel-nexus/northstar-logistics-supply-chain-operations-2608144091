"""Expose a single chronological operational ledger."""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, cast, func, literal, select, union_all
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import current_user
from app.models.audit import AuditEntry
from app.models.order import OrderAudit
from app.models.shipment import ShipmentAudit
from app.models.user import User
from app.schemas.shipment import LedgerEntry, LedgerPage

router = APIRouter(prefix='/api/v1/audit', tags=['audit'])


@router.get('', response_model=LedgerPage)
def ledger(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)) -> LedgerPage:
    """Merge existing inventory, order and shipment history in time order."""
    inventory = select(literal('inventory').label('entity_type'), AuditEntry.id.label('source_id'), AuditEntry.actor_name, AuditEntry.entity_reference, literal('adjustment').label('action'), cast(AuditEntry.previous_value, String).label('previous_value'), cast(AuditEntry.new_value, String).label('new_value'), AuditEntry.reason, AuditEntry.created_at)
    orders = select(literal('order'), OrderAudit.id, OrderAudit.actor_name, OrderAudit.entity_reference, OrderAudit.action, OrderAudit.previous_value, OrderAudit.new_value, literal(None), OrderAudit.created_at)
    shipments = select(literal('shipment'), ShipmentAudit.id, ShipmentAudit.actor_name, ShipmentAudit.entity_reference, ShipmentAudit.action, ShipmentAudit.previous_value, ShipmentAudit.new_value, ShipmentAudit.reason, ShipmentAudit.created_at)
    events = union_all(inventory, orders, shipments).subquery()
    total = db.scalar(select(func.count()).select_from(events)) or 0
    rows = db.execute(select(events).order_by(events.c.created_at.desc(), events.c.entity_type, events.c.source_id.desc()).limit(limit).offset(offset)).mappings().all()
    return LedgerPage(items=[LedgerEntry.model_validate(dict(row)) for row in rows], total=total, limit=limit, offset=offset)
