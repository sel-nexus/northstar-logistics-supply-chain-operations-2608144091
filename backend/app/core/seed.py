"""Seed a repeatable local operating picture and demo identities."""
from decimal import Decimal
from datetime import date, datetime, timezone
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from app.core.security import hash_password
from app.models.inventory import InventoryItem
from app.models.order import Warehouse, PurchaseOrder, OrderLine, OrderAudit
from app.models.supplier import Supplier, SupplierPrice
from app.models.shipment import Shipment, ShipmentAudit
from app.models.user import User


def seed_database(db: Session) -> None:
    """Insert missing demo accounts and stock without resetting existing data."""
    accounts = [("coordinator@example.com", "Maya Chen", "coordinator"), ("procurement@example.com", "Jordan Ellis", "procurement"), ("manager@example.com", "Amara Patel", "manager")]
    for email, name, role in accounts:
        db.execute(insert(User).values(email=email, name=name, role=role, password_hash=hash_password("Northstar123!")).on_conflict_do_nothing(index_elements=["email"]))
    rows = [
        ("RM-1042", "Aluminum coil, 2mm", "Raw Materials", "Reno DC", "A-04-12", 184, 24, 70, "42.50"),
        ("PK-2210", "Corrugated shipping carton", "Packaging", "Reno DC", "B-02-06", 36, 12, 50, "1.85"),
        ("FG-3081", "Industrial pump assembly", "Finished Goods", "Columbus DC", "D-11-02", 0, 0, 15, "285.00"),
        ("SP-4106", "Bearing kit 6204", "Spare Parts", "Columbus DC", "C-03-09", 72, 8, 25, "14.75"),
        ("PK-2245", "Protective foam inserts", "Packaging", "Atlanta DC", "B-07-03", 312, 40, 90, "2.40"),
        ("RM-1088", "Polymer resin pellets", "Raw Materials", "Atlanta DC", "A-08-04", 48, 10, 60, "7.25"),
        ("FG-3024", "Valve control module", "Finished Goods", "Reno DC", "D-05-01", 63, 6, 20, "168.00"),
        ("SP-4199", "Drive belt type B", "Spare Parts", "Atlanta DC", "C-02-11", 19, 4, 18, "21.90"),
    ]
    for sku, name, category, warehouse, location, on_hand, reserved, threshold, cost in rows:
        db.execute(insert(InventoryItem).values(sku=sku, name=name, category=category, warehouse=warehouse, location=location, on_hand=on_hand, reserved=reserved, reorder_threshold=threshold, unit_cost=Decimal(cost)).on_conflict_do_nothing(constraint="uq_inventory_sku_warehouse"))
    for warehouse in {row[3] for row in rows}:
        db.execute(insert(Warehouse).values(name=warehouse, active=True).on_conflict_do_nothing(index_elements=["name"]))
    suppliers = [
        ("SUP-1001", "Sierra Metals Supply", "Elena Ruiz", "elena@sierrametals.example.com", "West", 12, [("RM-1042", "41.75")]),
        ("SUP-1014", "Midland Packaging Co.", "Daniel Brooks", "daniel@midlandpack.example.com", "Midwest", 8, [("PK-2210", "1.72"), ("PK-2245", "2.25")]),
        ("SUP-1032", "Atlantic Industrial Parts", "Priya Shah", "priya@atlanticparts.example.com", "Southeast", 16, [("SP-4106", "13.90"), ("SP-4199", "20.50")]),
    ]
    for code, company, contact, email, region, lead_days, prices in suppliers:
        supplier_id = db.scalar(insert(Supplier).values(code=code, company=company, contact_name=contact, email=email, region=region, lead_days=lead_days, active=True).on_conflict_do_nothing(index_elements=["code"]).returning(Supplier.id))
        if supplier_id is not None:
            for sku, price in prices:
                db.add(SupplierPrice(supplier_id=supplier_id, sku=sku, unit_price=Decimal(price)))
    supplier = db.scalar(select(Supplier).where(Supplier.code == "SUP-1001"))
    manager = db.scalar(select(User).where(User.email == "manager@example.com"))
    if supplier and manager:
        order_id = db.scalar(insert(PurchaseOrder).values(po_number="PO-2025-104", supplier_id=supplier.id, warehouse="Reno DC", expected_date=date(2025, 6, 20), status="Approved").on_conflict_do_nothing(index_elements=["po_number"]).returning(PurchaseOrder.id))
        if order_id is not None:
            db.add(OrderLine(order_id=order_id, sku="RM-1042", quantity=40, received=0, unit_price=Decimal("41.75")))
            db.add(OrderAudit(order_id=order_id, actor_id=manager.id, actor_name=manager.name, entity_reference="PO-2025-104", action="approve", previous_value="Pending Approval", new_value="Approved"))
    seeded_order = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == 'PO-2025-104'))
    coordinator = db.scalar(select(User).where(User.email == 'coordinator@example.com'))
    if manager and coordinator:
        history = [
            ('SHP-25018', 'Cascade Freight', 'Sacramento, CA', 'Reno DC', date(2025, 6, 20), date(2025, 6, 23), 'Delayed', 'Weather disruption at Donner Pass', True, seeded_order.id if seeded_order else None),
            ('SHP-25032', 'Meridian Transport', 'Dayton, OH', 'Columbus DC', date(2025, 7, 8), date(2025, 7, 8), 'Delivered', None, False, None),
            ('SHP-25041', 'Cascade Freight', 'Savannah, GA', 'Atlanta DC', date(2025, 7, 14), date(2025, 7, 15), 'In Transit', None, False, None),
        ]
        for ref, carrier, origin, destination, promised, eta, status, reason, escalated, order_id in history:
            shipment_id = db.scalar(insert(Shipment).values(tracking_reference=ref, carrier=carrier, order_id=order_id, origin=origin, warehouse=destination, promised_date=promised, eta=eta, status=status, exception_reason=reason, escalated=escalated).on_conflict_do_nothing(index_elements=['tracking_reference']).returning(Shipment.id))
            if shipment_id is not None:
                recorded = datetime(promised.year, promised.month, promised.day, 14, 30, tzinfo=timezone.utc)
                db.add(ShipmentAudit(shipment_id=shipment_id, actor_id=coordinator.id, actor_name=coordinator.name, entity_reference=ref, action='status', previous_value='Scheduled', new_value=status, reason=reason, created_at=recorded))
                if eta != promised:
                    db.add(ShipmentAudit(shipment_id=shipment_id, actor_id=coordinator.id, actor_name=coordinator.name, entity_reference=ref, action='eta', previous_value=promised.isoformat(), new_value=eta.isoformat(), reason=reason, created_at=recorded))
                if escalated:
                    db.add(ShipmentAudit(shipment_id=shipment_id, actor_id=coordinator.id, actor_name=coordinator.name, entity_reference=ref, action='escalate', previous_value='false', new_value='true', reason='Carrier reroute requested', created_at=recorded))
    db.commit()
