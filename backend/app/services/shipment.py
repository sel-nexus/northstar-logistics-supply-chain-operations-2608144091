"""Apply shipment updates with role checks and transactional history."""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.order import PurchaseOrder, Warehouse
from app.models.shipment import Shipment, ShipmentAudit
from app.models.user import User
from app.schemas.shipment import ShipmentInput, ShipmentPage, ShipmentRead, ShipmentUpdate


def require_writer(actor: User) -> None:
    """Restrict shipment operations to operational staff."""
    if actor.role not in {'coordinator', 'manager'}:
        raise HTTPException(403, 'Only coordinators and managers can manage shipments')


def get_shipment(db: Session, shipment_id: int, lock: bool = False) -> Shipment:
    """Find a shipment and optionally serialize changes."""
    query = select(Shipment).where(Shipment.id == shipment_id)
    shipment = db.scalar(query.with_for_update() if lock else query)
    if not shipment:
        raise HTTPException(404, 'Shipment not found')
    return shipment


def list_shipments(db: Session, search: str, status: str, carrier: str, warehouse: str, limit: int, offset: int) -> ShipmentPage:
    """Search a bounded page without treating user input as wildcards."""
    conditions = []
    if search:
        term = search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        conditions.append(or_(Shipment.tracking_reference.ilike(f'%{term}%'), Shipment.origin.ilike(f'%{term}%')))
    if status:
        conditions.append(Shipment.status == status)
    if carrier:
        term = carrier.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        conditions.append(Shipment.carrier.ilike(f'%{term}%'))
    if warehouse:
        conditions.append(Shipment.warehouse == warehouse)
    total = db.scalar(select(func.count()).select_from(Shipment).where(*conditions)) or 0
    rows = db.scalars(select(Shipment).where(*conditions).order_by(Shipment.id.desc()).limit(limit).offset(offset)).all()
    return ShipmentPage(items=[ShipmentRead.model_validate(row) for row in rows], total=total, limit=limit, offset=offset)


def add_audit(db: Session, shipment: Shipment, actor: User, action: str, previous: str, new: str, reason: str | None = None) -> None:
    """Stage an attributable change in the current transaction."""
    db.add(ShipmentAudit(shipment_id=shipment.id, actor_id=actor.id, actor_name=actor.name, entity_reference=shipment.tracking_reference, action=action, previous_value=previous, new_value=new, reason=reason))


def create_shipment(db: Session, body: ShipmentInput, actor: User) -> ShipmentRead:
    """Create a scheduled shipment against an active destination."""
    require_writer(actor)
    warehouse = db.scalar(select(Warehouse).where(Warehouse.name == body.warehouse).with_for_update())
    if not warehouse or not warehouse.active:
        raise HTTPException(422, 'Select an active destination warehouse')
    if body.order_id is not None:
        order = db.get(PurchaseOrder, body.order_id)
        if not order or order.warehouse != body.warehouse:
            raise HTTPException(422, 'Order must exist and match the destination')
    shipment = Shipment(**body.model_dump(), status='Scheduled', escalated=False)
    db.add(shipment)
    try:
        db.flush()
        add_audit(db, shipment, actor, 'status', '', 'Scheduled')
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, 'sqlstate', None) == '23505':
            raise HTTPException(409, 'Tracking reference already exists') from exc
        raise
    return ShipmentRead.model_validate(shipment)


def update_shipment(db: Session, shipment_id: int, body: ShipmentUpdate, actor: User) -> ShipmentRead:
    """Lock, validate and audit each material change before committing."""
    require_writer(actor)
    shipment = get_shipment(db, shipment_id, True)
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(changes[key] is None for key in changes):
        raise HTTPException(422, 'Changes must be non-null')
    if not any(key in changes for key in ('status', 'eta', 'carrier')):
        raise HTTPException(422, 'Supply a status, ETA or carrier change')
    if shipment.status == 'Delivered':
        raise HTTPException(409, 'Delivered shipments are final')
    new_status = changes.get('status', shipment.status)
    status_changed = new_status != shipment.status
    carrier_changed = 'carrier' in changes and changes['carrier'] != shipment.carrier
    if carrier_changed and actor.role != 'manager':
        raise HTTPException(403, 'Only managers can override carriers')
    if status_changed and shipment.escalated:
        raise HTTPException(409, 'Resolve the escalation before changing status')
    if status_changed and new_status in {'Delayed', 'Customs Hold'} and not changes.get('reason'):
        raise HTTPException(422, 'An exception reason is required')
    if status_changed:
        add_audit(db, shipment, actor, 'status', shipment.status, new_status, changes.get('reason'))
        shipment.status = new_status
        shipment.exception_reason = changes.get('reason') if new_status in {'Delayed', 'Customs Hold'} else None
    if 'eta' in changes and changes['eta'] != shipment.eta:
        add_audit(db, shipment, actor, 'eta', shipment.eta.isoformat(), changes['eta'].isoformat(), changes.get('reason'))
        shipment.eta = changes['eta']
    if carrier_changed:
        add_audit(db, shipment, actor, 'carrier', shipment.carrier, changes['carrier'], changes.get('reason'))
        shipment.carrier = changes['carrier']
    db.commit()
    return ShipmentRead.model_validate(shipment)


def escalation(db: Session, shipment_id: int, reason: str, actor: User, resolve: bool) -> ShipmentRead:
    """Escalate an exception or let a manager resolve it."""
    require_writer(actor)
    if resolve and actor.role != 'manager':
        raise HTTPException(403, 'Only managers can resolve escalations')
    shipment = get_shipment(db, shipment_id, True)
    if shipment.status not in {'Delayed', 'Customs Hold'} or shipment.escalated != resolve:
        raise HTTPException(409, 'Shipment is not in the required escalation state')
    add_audit(db, shipment, actor, 'resolve' if resolve else 'escalate', str(shipment.escalated).lower(), str(not resolve).lower(), reason)
    shipment.escalated = not resolve
    db.commit()
    return ShipmentRead.model_validate(shipment)
