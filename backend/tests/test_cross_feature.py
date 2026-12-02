"""Cross-feature receipt, shipment, and ledger flow (run after critic loop)."""
import json
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.inventory import InventoryItem
from app.models.order import OrderAudit, PurchaseOrder
from app.models.shipment import Shipment, ShipmentAudit


def login(client, role):
    response = client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'})
    assert response.status_code == 200


def test_supplier_order_receipt_shipment_and_ledger(client):
    login(client, 'procurement')
    supplier = client.post('/api/v1/suppliers', json={'code': 'FLOW-SUPPLIER', 'company': 'Flow Supply', 'contact_name': 'Sam', 'email': 'sam@example.com', 'region': 'West', 'lead_days': 3, 'prices': [{'sku': 'RM-1042', 'unit_price': '2.50'}]})
    assert supplier.status_code == 201
    supplier_id = supplier.json()['id']
    body = {'po_number': 'PO-FLOW-2027', 'supplier_id': supplier_id, 'warehouse': 'Reno DC', 'expected_date': '2027-05-12', 'lines': [{'sku': 'RM-1042', 'quantity': 3, 'unit_price': '2.50'}]}
    order = client.post('/api/v1/orders', json=body)
    assert order.status_code == 201
    order_id, line_id = order.json()['id'], order.json()['lines'][0]['id']
    assert client.post(f'/api/v1/orders/{order_id}/actions/submit').status_code == 200
    login(client, 'manager')
    assert client.post(f'/api/v1/orders/{order_id}/actions/approve').status_code == 200
    with SessionLocal() as db:
        before = db.scalar(select(InventoryItem.on_hand).where(InventoryItem.sku == 'RM-1042', InventoryItem.warehouse == 'Reno DC'))
    login(client, 'coordinator')
    receipt_path = f'/api/v1/orders/{order_id}/receipts'
    assert client.post(receipt_path, json={'lines': [{'line_id': line_id, 'quantity': 4}]}).status_code == 422
    with SessionLocal() as db:
        order_row = db.get(PurchaseOrder, order_id)
        assert order_row.status == 'Approved' and order_row.lines[0].received == 0
        assert db.scalar(select(InventoryItem.on_hand).where(InventoryItem.sku == 'RM-1042', InventoryItem.warehouse == 'Reno DC')) == before
        assert len(db.scalars(select(OrderAudit).where(OrderAudit.order_id == order_id)).all()) == 2
    receipt = client.post(receipt_path, json={'lines': [{'line_id': line_id, 'quantity': 3}]})
    assert receipt.status_code == 200 and receipt.json()['status'] == 'Received'
    shipment_body = {'tracking_reference': 'SHP-FLOW-2027', 'carrier': 'North Line', 'origin': 'Portland', 'warehouse': 'Reno DC', 'promised_date': '2027-05-12', 'eta': '2027-05-13', 'order_id': order_id}
    assert client.post('/api/v1/shipments', json={**shipment_body, 'warehouse': 'Atlanta DC'}).status_code == 422
    with SessionLocal() as db:
        assert db.scalars(select(Shipment).where(Shipment.tracking_reference == 'SHP-FLOW-2027')).all() == []
        assert db.get(PurchaseOrder, order_id).status == 'Received'
        assert db.scalar(select(InventoryItem.on_hand).where(InventoryItem.sku == 'RM-1042', InventoryItem.warehouse == 'Reno DC')) == before + 3
    shipment = client.post('/api/v1/shipments', json=shipment_body)
    assert shipment.status_code == 201
    shipment_id = shipment.json()['id']
    assert client.patch(f'/api/v1/shipments/{shipment_id}', json={'status': 'Delayed', 'reason': 'Weather'}).status_code == 200
    with SessionLocal() as db:
        order_row = db.get(PurchaseOrder, order_id)
        assert order_row.supplier_id == supplier_id and order_row.status == 'Received' and order_row.lines[0].received == 3
        assert db.scalar(select(InventoryItem.on_hand).where(InventoryItem.sku == 'RM-1042', InventoryItem.warehouse == 'Reno DC')) == before + 3
        assert db.get(Shipment, shipment_id).order_id == order_id
        assert db.get(Shipment, shipment_id).status == 'Delayed'
        assert len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == shipment_id)).all()) == 2
    ledger = client.get('/api/v1/audit', params={'limit': 100})
    assert ledger.status_code == 200
    events = ledger.json()['items']
    assert {e['action'] for e in events if e['entity_reference'] == 'PO-FLOW-2027'} == {'submit', 'approve', 'receive'}
    assert {e['new_value'] for e in events if e['entity_reference'] == 'SHP-FLOW-2027'} == {'Scheduled', 'Delayed'}


def test_adjustment_rejection_and_partial_receipt_ledger(client):
    login(client, 'manager')
    listing = client.get('/api/v1/inventory', params={'search': 'RM-1042', 'warehouse': 'Reno DC'})
    assert listing.status_code == 200
    item = listing.json()['items'][0]
    before = item['on_hand']
    adjustment = client.post(f"/api/v1/inventory/{item['id']}/adjustments", json={'delta': 2, 'reason': 'Flow correction'})
    assert adjustment.status_code == 200 and adjustment.json()['on_hand'] == before + 2
    supplier_listing = client.get('/api/v1/suppliers')
    assert supplier_listing.status_code == 200
    supplier_id = supplier_listing.json()['items'][0]['id']
    body = {'po_number': 'PO-FLOW-REJECT', 'supplier_id': supplier_id, 'warehouse': 'Reno DC', 'expected_date': '2027-05-12', 'lines': [{'sku': 'RM-1042', 'quantity': 3, 'unit_price': '2.50'}]}
    rejected = client.post('/api/v1/orders', json=body)
    assert rejected.status_code == 201
    rejected_id = rejected.json()['id']
    assert client.post(f'/api/v1/orders/{rejected_id}/actions/submit').status_code == 200
    decision = client.post(f'/api/v1/orders/{rejected_id}/actions/reject')
    assert decision.status_code == 200 and decision.json()['status'] == 'Rejected'
    assert client.post(f'/api/v1/orders/{rejected_id}/receipts', json={'lines': [{'line_id': rejected.json()['lines'][0]['id'], 'quantity': 1}]}).status_code == 409
    partial_order = client.post('/api/v1/orders', json={**body, 'po_number': 'PO-FLOW-PARTIAL'})
    assert partial_order.status_code == 201
    order_id = partial_order.json()['id']
    line_id = partial_order.json()['lines'][0]['id']
    assert client.post(f'/api/v1/orders/{order_id}/actions/submit').status_code == 200
    assert client.post(f'/api/v1/orders/{order_id}/actions/approve').status_code == 200
    login(client, 'coordinator')
    received = client.post(f'/api/v1/orders/{order_id}/receipts', json={'lines': [{'line_id': line_id, 'quantity': 1}]})
    assert received.status_code == 200 and received.json()['status'] == 'Partially Received'
    with SessionLocal() as db:
        assert db.get(InventoryItem, item['id']).on_hand == before + 3
        assert db.get(PurchaseOrder, rejected_id).status == 'Rejected'
        assert db.get(PurchaseOrder, rejected_id).lines[0].received == 0
        order = db.get(PurchaseOrder, order_id)
        assert order.status == 'Partially Received' and order.lines[0].received == 1
    ledger = client.get('/api/v1/audit', params={'limit': 100})
    assert ledger.status_code == 200
    events = ledger.json()['items']
    adjustment_event = next(e for e in events if e['entity_type'] == 'inventory' and e['reason'] == 'Flow correction')
    assert (adjustment_event['actor_name'], adjustment_event['previous_value'], adjustment_event['new_value']) == ('Amara Patel', str(before), str(before + 2))
    rejection = next(e for e in events if e['entity_reference'] == 'PO-FLOW-REJECT' and e['action'] == 'reject')
    assert (rejection['actor_name'], rejection['previous_value'], rejection['new_value']) == ('Amara Patel', 'Pending Approval', 'Rejected')
    receipt = next(e for e in events if e['entity_reference'] == 'PO-FLOW-PARTIAL' and e['action'] == 'receive')
    assert receipt['actor_name'] == 'Maya Chen'
    assert json.loads(receipt['previous_value']) == {'status': 'Approved', 'lines': {'RM-1042': {'received': 0, 'on_hand': before + 2}}}
    assert json.loads(receipt['new_value']) == {'status': 'Partially Received', 'lines': {'RM-1042': {'received': 1, 'on_hand': before + 3}}}
