"""Regression coverage for API authorization, validation, and persisted state."""
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.order import OrderAudit, PurchaseOrder, Warehouse
from app.models.shipment import Shipment, ShipmentAudit
from app.models.supplier import Supplier


def login(client, role):
    response = client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'})
    assert response.status_code == 200


def order_body(client, number):
    listing = client.get('/api/v1/suppliers')
    assert listing.status_code == 200
    supplier = listing.json()['items'][0]['id']
    return {'po_number': number, 'supplier_id': supplier, 'warehouse': 'Reno DC', 'expected_date': '2027-05-12', 'lines': [{'sku': 'RM-1042', 'quantity': 3, 'unit_price': '2.50'}]}


def shipment_body(ref):
    return {'tracking_reference': ref, 'carrier': 'North Line', 'origin': 'Portland', 'warehouse': 'Reno DC', 'promised_date': '2027-01-01', 'eta': '2027-01-02'}


def test_warehouses_authentication_and_status(client):
    client.post('/api/v1/auth/logout')
    assert client.get('/api/v1/orders/warehouses').status_code == 401
    assert client.get('/api/v1/warehouses').status_code == 401
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': False}).status_code == 401
    for role in ('coordinator', 'procurement', 'manager'):
        login(client, role)
        result = client.get('/api/v1/orders/warehouses')
        assert result.status_code == 200 and 'Reno DC' in result.json()
        listing = client.get('/api/v1/warehouses')
        assert listing.status_code == 200
        assert {'name': 'Reno DC', 'active': True} in listing.json()
        assert [item['name'] for item in listing.json()] == sorted(item['name'] for item in listing.json())
        if role != 'manager':
            assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': False}).status_code == 403
    assert client.patch('/api/v1/warehouses/Missing/status', json={'active': False}).status_code == 404
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': False}).status_code == 200
    with SessionLocal() as db:
        assert db.get(Warehouse, 'Reno DC').active is False
    active_warehouses = client.get('/api/v1/orders/warehouses')
    assert active_warehouses.status_code == 200
    assert 'Reno DC' not in active_warehouses.json()
    listing = client.get('/api/v1/warehouses')
    assert listing.status_code == 200
    assert {'name': 'Reno DC', 'active': False} in listing.json()
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': True}).status_code == 200
    with SessionLocal() as db:
        assert db.get(Warehouse, 'Reno DC').active is True
    listing = client.get('/api/v1/warehouses')
    assert listing.status_code == 200
    assert {'name': 'Reno DC', 'active': True} in listing.json()


@pytest.mark.parametrize('role,action,expected', [
    ('coordinator', 'submit', 403), ('coordinator', 'approve', 403), ('coordinator', 'reject', 403), ('coordinator', 'cancel', 403),
    ('procurement', 'approve', 403), ('procurement', 'reject', 403), ('procurement', 'cancel', 403),
])
def test_order_action_denied_roles_preserve_state(client, role, action, expected):
    login(client, 'manager')
    response = client.post('/api/v1/orders', json=order_body(client, f'PO-ROLE-{role}-{action}'))
    assert response.status_code == 201
    order_id = response.json()['id']
    login(client, role)
    assert client.post(f'/api/v1/orders/{order_id}/actions/{action}').status_code == expected
    with SessionLocal() as db:
        assert db.get(PurchaseOrder, order_id).status == 'Draft'
        assert db.scalars(select(OrderAudit).where(OrderAudit.order_id == order_id)).all() == []


def test_missing_and_oversized_order_and_shipment_fields(client):
    login(client, 'manager')
    order = order_body(client, 'PO-VALIDATION-NEW')
    for key in ('po_number', 'supplier_id', 'warehouse', 'expected_date', 'lines'):
        assert client.post('/api/v1/orders', json={k: v for k, v in order.items() if k != key}).status_code == 422
    assert client.post('/api/v1/orders', json={**order, 'po_number': 'A' * 81}).status_code == 422
    assert client.post('/api/v1/orders', json={**order, 'lines': order['lines'] * 101}).status_code == 422
    shipment = shipment_body('SHP-VALIDATION-NEW')
    for key in ('tracking_reference', 'carrier', 'origin', 'warehouse', 'promised_date', 'eta'):
        assert client.post('/api/v1/shipments', json={k: v for k, v in shipment.items() if k != key}).status_code == 422
    assert client.post('/api/v1/shipments', json={**shipment, 'carrier': 'X' * 121}).status_code == 422
    assert client.get('/api/v1/shipments', params={'search': 'X' * 101}).status_code == 422
    assert client.get('/api/v1/orders/999999/audit').status_code == 404
    assert client.post('/api/v1/orders/999999/actions/approve').status_code == 404
    assert client.post('/api/v1/orders/999999/receipts', json={'lines': [{'line_id': 1, 'quantity': 1}]}).status_code == 404
    assert client.patch('/api/v1/shipments/999999', json={'status': 'In Transit'}).status_code == 404
    assert client.post('/api/v1/shipments/999999/actions/escalate', json={'reason': 'missing'}).status_code == 404


def test_shipment_roles_persisted_rereads_and_denied_changes(client):
    login(client, 'coordinator')
    response = client.post('/api/v1/shipments', json=shipment_body('SHP-ROLE-CHECK'))
    assert response.status_code == 201
    shipment_id = response.json()['id']
    path = f'/api/v1/shipments/{shipment_id}'
    assert client.patch(path, json={'status': 'Delayed', 'reason': 'Road closure'}).status_code == 200
    assert client.post(path + '/actions/escalate', json={'reason': 'Delay'}).status_code == 200
    with SessionLocal() as db:
        row = db.get(Shipment, shipment_id)
        assert (row.status, row.exception_reason, row.escalated) == ('Delayed', 'Road closure', True)
        assert len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == shipment_id)).all()) == 3
    with SessionLocal() as db:
        before = dict(db.execute(select(Shipment.__table__).where(Shipment.id == shipment_id)).mappings().one())
        audit_before = [dict(row) for row in db.execute(select(ShipmentAudit.__table__).where(ShipmentAudit.shipment_id == shipment_id).order_by(ShipmentAudit.id)).mappings()]
    login(client, 'procurement')
    assert client.patch(path, json={'eta': '2027-01-03'}).status_code == 403
    with SessionLocal() as db:
        assert dict(db.execute(select(Shipment.__table__).where(Shipment.id == shipment_id)).mappings().one()) == before
        assert [dict(row) for row in db.execute(select(ShipmentAudit.__table__).where(ShipmentAudit.shipment_id == shipment_id).order_by(ShipmentAudit.id)).mappings()] == audit_before
    assert client.post(path + '/actions/escalate', json={'reason': 'again'}).status_code == 403
    with SessionLocal() as db:
        assert dict(db.execute(select(Shipment.__table__).where(Shipment.id == shipment_id)).mappings().one()) == before
        assert [dict(row) for row in db.execute(select(ShipmentAudit.__table__).where(ShipmentAudit.shipment_id == shipment_id).order_by(ShipmentAudit.id)).mappings()] == audit_before
    assert client.post(path + '/actions/resolve', json={'reason': 'done'}).status_code == 403
    with SessionLocal() as db:
        assert dict(db.execute(select(Shipment.__table__).where(Shipment.id == shipment_id)).mappings().one()) == before
        assert [dict(row) for row in db.execute(select(ShipmentAudit.__table__).where(ShipmentAudit.shipment_id == shipment_id).order_by(ShipmentAudit.id)).mappings()] == audit_before
    login(client, 'coordinator')
    assert client.post(path + '/actions/resolve', json={'reason': 'done'}).status_code == 403
    with SessionLocal() as db:
        assert dict(db.execute(select(Shipment.__table__).where(Shipment.id == shipment_id)).mappings().one()) == before
        assert [dict(row) for row in db.execute(select(ShipmentAudit.__table__).where(ShipmentAudit.shipment_id == shipment_id).order_by(ShipmentAudit.id)).mappings()] == audit_before
    login(client, 'manager')
    assert client.post(path + '/actions/resolve', json={'reason': 'done'}).status_code == 200
    with SessionLocal() as db:
        assert db.get(Shipment, shipment_id).escalated is False
        assert len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == shipment_id)).all()) == 4
    reread = client.get(path)
    assert reread.status_code == 200
    assert reread.json()['escalated'] is False


def test_supplier_script_is_rejected_without_persistence(client):
    login(client, 'procurement')
    script = '<script>alert(1)</script>'
    payload = {'code': 'XSS-DATA', 'company': script, 'contact_name': 'Person', 'email': 'person@example.com', 'region': 'West', 'lead_days': 1, 'prices': []}
    response = client.post('/api/v1/suppliers', json=payload)
    assert response.status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(Supplier).where(Supplier.code == 'XSS-DATA')) is None


@pytest.mark.parametrize('body', [{}, {'active': 'false'}, {'active': 0}, {'active': None}, {'active': []}, {'active': {}}])
def test_warehouse_status_requires_strict_active_and_preserves_state(client, body):
    login(client, 'manager')
    path = '/api/v1/warehouses/Reno%20DC/status'
    with SessionLocal() as db:
        before = db.get(Warehouse, 'Reno DC').active
    response = client.patch(path, json=body)
    assert response.status_code == 422
    assert any('active' in error['loc'] for error in response.json()['detail'])
    with SessionLocal() as db:
        assert db.get(Warehouse, 'Reno DC').active is before
    listing = client.get('/api/v1/warehouses')
    assert listing.status_code == 200
    assert {'name': 'Reno DC', 'active': before} in listing.json()
