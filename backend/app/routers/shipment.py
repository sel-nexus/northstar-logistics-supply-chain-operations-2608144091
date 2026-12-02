"""Expose shipment and warehouse management to authenticated staff."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import current_user
from app.models.order import Warehouse
from app.models.user import User
from app.schemas.shipment import ReasonInput, ShipmentInput, ShipmentPage, ShipmentRead, ShipmentUpdate, State
from app.services.shipment import create_shipment, escalation, get_shipment, list_shipments, update_shipment

router = APIRouter(prefix='/api/v1', tags=['shipments'])


class WarehouseStatus(BaseModel):
    """Describe the requested warehouse availability."""
    model_config = ConfigDict(extra='forbid')
    active: StrictBool


class WarehouseRead(WarehouseStatus):
    """Expose a warehouse and its availability to staff."""
    name: str


@router.get('/warehouses', response_model=list[WarehouseRead])
def warehouse_listing(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> list[WarehouseRead]:
    """List all warehouses, including inactive destinations."""
    return [WarehouseRead(name=warehouse.name, active=warehouse.active) for warehouse in db.scalars(select(Warehouse).order_by(Warehouse.name)).all()]


@router.get('/shipments', response_model=ShipmentPage)
def listing(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], search: str = Query(default='', max_length=100), status: State | Literal[''] = '', carrier: str = Query(default='', max_length=120), warehouse: str = Query(default='', max_length=120), limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)) -> ShipmentPage:
    """Find shipments by tracking, origin, carrier, status and destination."""
    return list_shipments(db, search, status, carrier, warehouse, limit, offset)


@router.post('/shipments', response_model=ShipmentRead, status_code=201)
def create(body: ShipmentInput, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> ShipmentRead:
    """Create a scheduled shipment."""
    return create_shipment(db, body, user)


@router.get('/shipments/{shipment_id}', response_model=ShipmentRead)
def detail(shipment_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> ShipmentRead:
    """Retrieve one shipment."""
    return ShipmentRead.model_validate(get_shipment(db, shipment_id))


@router.patch('/shipments/{shipment_id}', response_model=ShipmentRead)
def update(shipment_id: int, body: ShipmentUpdate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> ShipmentRead:
    """Update transit information and record changes."""
    return update_shipment(db, shipment_id, body, user)


@router.post('/shipments/{shipment_id}/actions/{action}', response_model=ShipmentRead)
def action(shipment_id: int, action: Literal['escalate', 'resolve'], body: ReasonInput, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> ShipmentRead:
    """Escalate or resolve a reasoned exception."""
    return escalation(db, shipment_id, body.reason, user, action == 'resolve')


@router.patch('/warehouses/{name}/status', response_model=WarehouseStatus)
def warehouse_status(name: str, body: WarehouseStatus, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> WarehouseStatus:
    """Change availability without deleting a warehouse or its history."""
    if user.role != 'manager':
        raise HTTPException(403, 'Only managers can change warehouse status')
    warehouse = db.scalar(select(Warehouse).where(Warehouse.name == name).with_for_update())
    if not warehouse:
        raise HTTPException(404, 'Warehouse not found')
    warehouse.active = body.active
    db.commit()
    return WarehouseStatus(active=warehouse.active)
