"""Seed a repeatable local operating picture and demo identities."""
from decimal import Decimal
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from app.core.security import hash_password
from app.models.inventory import InventoryItem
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
    db.commit()
