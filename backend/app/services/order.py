"""Enforce purchasing transitions and atomic stock receipt."""
import json
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.inventory import InventoryItem
from app.models.order import OrderAudit, OrderLine, PurchaseOrder, Warehouse
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.order import LineRead, OrderInput, OrderPage, OrderRead, ReceiptInput


def serialize(order: PurchaseOrder) -> OrderRead:
    """Present order terms and an exact decimal total."""
    return OrderRead(id=order.id, po_number=order.po_number, supplier_id=order.supplier_id, supplier=order.supplier.company, warehouse=order.warehouse, expected_date=order.expected_date, status=order.status, lines=[LineRead.model_validate(line) for line in order.lines], total=sum((line.unit_price * line.quantity for line in order.lines), Decimal('0')))


def get_order(db: Session, order_id: int, lock: bool = False) -> PurchaseOrder:
    """Find an order and optionally serialize updates with a row lock."""
    query = select(PurchaseOrder).where(PurchaseOrder.id == order_id)
    order = db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


def list_orders(db: Session, limit: int, offset: int) -> OrderPage:
    """Return a stable bounded order page."""
    total = db.scalar(select(func.count()).select_from(PurchaseOrder)) or 0
    rows = db.scalars(select(PurchaseOrder).order_by(PurchaseOrder.id.desc()).limit(limit).offset(offset)).all()
    return OrderPage(items=[serialize(row) for row in rows], total=total, limit=limit, offset=offset)


def require(actor: User, roles: set[str]) -> None:
    """Reject staff outside the permitted roles."""
    if actor.role not in roles:
        raise HTTPException(403, "Your role cannot perform this action")


def create_order(db: Session, body: OrderInput, actor: User) -> OrderRead:
    """Create a draft only for active partners and existing destination stock."""
    require(actor, {"procurement", "manager"})
    supplier = db.scalar(select(Supplier).where(Supplier.id == body.supplier_id).with_for_update())
    warehouse = db.scalar(select(Warehouse).where(Warehouse.name == body.warehouse).with_for_update())
    if not supplier or not supplier.active:
        raise HTTPException(422, "Select an active supplier")
    if not warehouse or not warehouse.active:
        raise HTTPException(422, "Select an active destination warehouse")
    skus = {line.sku for line in body.lines}
    present = set(db.scalars(select(InventoryItem.sku).where(InventoryItem.warehouse == body.warehouse, InventoryItem.sku.in_(skus))).all())
    if skus - present:
        raise HTTPException(422, f"Missing destination inventory for: {', '.join(sorted(skus - present))}")
    order = PurchaseOrder(po_number=body.po_number, supplier_id=body.supplier_id, warehouse=body.warehouse, expected_date=body.expected_date, status="Draft", lines=[OrderLine(sku=line.sku, quantity=line.quantity, received=0, unit_price=line.unit_price) for line in body.lines])
    db.add(order)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, 'sqlstate', None) == '23505':
            raise HTTPException(409, "Order number already exists") from exc
        raise
    db.refresh(order)
    return serialize(order)


def audit(db: Session, order: PurchaseOrder, actor: User, action: str, previous: str, new: str) -> None:
    """Add a transition to the current transaction's ledger."""
    db.add(OrderAudit(order_id=order.id, actor_id=actor.id, actor_name=actor.name, entity_reference=order.po_number, action=action, previous_value=previous, new_value=new))


def transition(db: Session, order_id: int, action: str, actor: User) -> OrderRead:
    """Apply a role-protected state transition and record its actor."""
    roles = {"procurement", "manager"} if action == "submit" else {"manager"}
    require(actor, roles)
    order = get_order(db, order_id, True)
    allowed = {"submit": ({"Draft"}, "Pending Approval"), "approve": ({"Pending Approval"}, "Approved"), "reject": ({"Pending Approval"}, "Rejected"), "cancel": ({"Draft", "Pending Approval", "Approved", "Partially Received"}, "Cancelled")}
    states, new = allowed[action]
    if order.status not in states:
        raise HTTPException(409, "Invalid order transition")
    if action == "submit":
        supplier = db.scalar(select(Supplier).where(Supplier.id == order.supplier_id).with_for_update())
        warehouse = db.scalar(select(Warehouse).where(Warehouse.name == order.warehouse).with_for_update())
        if not supplier or not supplier.active or not warehouse or not warehouse.active:
            raise HTTPException(422, "Supplier and destination must be active")
    previous = order.status
    order.status = new
    audit(db, order, actor, action, previous, new)
    db.commit()
    return serialize(order)


def receive(db: Session, order_id: int, body: ReceiptInput, actor: User) -> OrderRead:
    """Lock order, lines and stock in stable order, then commit receipt and audit together."""
    require(actor, {"coordinator", "manager"})
    order = get_order(db, order_id, True)
    if order.status not in {"Approved", "Partially Received"}:
        raise HTTPException(409, "Order is not ready for receipt")
    lines = db.scalars(select(OrderLine).where(OrderLine.order_id == order.id).order_by(OrderLine.id).with_for_update()).all()
    by_id = {line.id: line for line in lines}
    if any(item.line_id not in by_id for item in body.lines):
        raise HTTPException(422, "Receipt contains a line outside this order")
    changes = sorted(((by_id[item.line_id], item.quantity) for item in body.lines), key=lambda pair: pair[0].sku)
    stocks = db.scalars(select(InventoryItem).where(InventoryItem.warehouse == order.warehouse, InventoryItem.sku.in_([line.sku for line, _ in changes])).order_by(InventoryItem.id).with_for_update()).all()
    by_sku = {stock.sku: stock for stock in stocks}
    before, after = {}, {}
    for line, quantity in changes:
        stock = by_sku.get(line.sku)
        if not stock:
            raise HTTPException(422, f"Missing destination inventory for: {line.sku}")
        if line.received + quantity > line.quantity:
            raise HTTPException(422, f"Receipt exceeds remaining quantity for {line.sku}")
        if stock.on_hand + quantity > 2147483647:
            raise HTTPException(422, f"Stock quantity out of range for {line.sku}")
        before[line.sku] = {"received": line.received, "on_hand": stock.on_hand}
        line.received += quantity
        stock.on_hand += quantity
        after[line.sku] = {"received": line.received, "on_hand": stock.on_hand}
    old_status = order.status
    order.status = "Received" if all(line.received == line.quantity for line in lines) else "Partially Received"
    audit(db, order, actor, "receive", json.dumps({"status": old_status, "lines": before}, sort_keys=True), json.dumps({"status": order.status, "lines": after}, sort_keys=True))
    db.commit()
    db.refresh(order)
    return serialize(order)
