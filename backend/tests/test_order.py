"""Exercise order workflows against a disposable PostgreSQL database."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from app.core.database import SessionLocal, engine
from app.core.seed import seed_database
from app.main import app
from app.models.inventory import InventoryItem
from app.models.order import OrderAudit, PurchaseOrder, Warehouse


def login(client, role):
    """Authenticate a seeded role."""
    assert client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'}).status_code == 200


def body(client, number):
    """Build a multi-line order for existing destination stock."""
    response = client.get('/api/v1/suppliers')
    assert response.status_code == 200
    supplier = response.json()['items'][0]['id']
    return {'po_number': number, 'supplier_id': supplier, 'warehouse': 'Reno DC', 'expected_date': '2027-05-12', 'lines': [{'sku': 'RM-1042', 'quantity': 10, 'unit_price': '2.50'}, {'sku': 'PK-2210', 'quantity': 6, 'unit_price': '1.25'}]}


def action(client, order, name):
    """Request a named lifecycle action."""
    return client.post(f"/api/v1/orders/{order['id']}/actions/{name}")


@pytest.mark.parametrize('field', ['po_number', 'supplier_id', 'warehouse', 'expected_date', 'lines'])
def test_order_missing_required_field(client, field):
    login(client, 'procurement')
    data = body(client, 'PO-FIELD-REQUIRED')
    del data[field]
    response = client.post('/api/v1/orders', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


@pytest.mark.parametrize('field,value', [
    ('po_number', 42), ('supplier_id', '1'), ('warehouse', []), ('expected_date', 'not-a-date'),
    ('lines', {}), ('po_number', 'X' * 81), ('warehouse', 'X' * 121),
    ('lines', [{'sku': 'RM-1042', 'quantity': 1, 'unit_price': '1'}] * 101),
])
def test_order_invalid_field_type_or_size(client, field, value):
    login(client, 'procurement')
    data = body(client, 'PO-FIELD-INVALID')
    data[field] = value
    response = client.post('/api/v1/orders', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


@pytest.mark.parametrize('field', ['sku', 'quantity', 'unit_price'])
def test_order_line_missing_each_required_field(client, field):
    login(client, 'procurement')
    data = body(client, 'PO-LINE-MISSING')
    del data['lines'][0][field]
    response = client.post('/api/v1/orders', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


@pytest.mark.parametrize('field,value', [
    ('sku', 2), ('sku', 'X' * 81), ('quantity', '3'), ('quantity', 2147483648),
    ('unit_price', {}), ('unit_price', '10000000000.00'),
])
def test_order_line_invalid_field_type_or_size(client, field, value):
    login(client, 'procurement')
    data = body(client, 'PO-LINE-INVALID')
    data['lines'][0][field] = value
    response = client.post('/api/v1/orders', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


def test_order_detail_found_missing_and_unauthenticated(client):
    login(client, 'procurement')
    created = client.post('/api/v1/orders', json=body(client, 'PO-DETAIL'))
    assert created.status_code == 201
    path = f"/api/v1/orders/{created.json()['id']}"
    detail = client.get(path)
    assert detail.status_code == 200 and detail.json() == created.json()
    assert client.get('/api/v1/orders/999999999').status_code == 404
    client.post('/api/v1/auth/logout')
    assert client.get(path).status_code == 401


def test_submit_rejects_deactivated_supplier_and_warehouse_without_audit(client):
    login(client, 'manager')
    data = body(client, 'PO-INACTIVE-SUBMIT')
    created = client.post('/api/v1/orders', json=data)
    assert created.status_code == 201
    order_id = created.json()['id']
    supplier_status = f"/api/v1/suppliers/{data['supplier_id']}/status"
    warehouse_status = '/api/v1/warehouses/Reno%20DC/status'
    try:
        assert client.patch(supplier_status, json={'active': False}).status_code == 200
        assert client.post(f'/api/v1/orders/{order_id}/actions/submit').status_code == 422
        assert client.patch(supplier_status, json={'active': True}).status_code == 200
        assert client.patch(warehouse_status, json={'active': False}).status_code == 200
        assert client.post(f'/api/v1/orders/{order_id}/actions/submit').status_code == 422
        with SessionLocal() as db:
            assert db.get(PurchaseOrder, order_id).status == 'Draft'
            assert db.scalars(select(OrderAudit).where(OrderAudit.order_id == order_id)).all() == []
    finally:
        assert client.patch(supplier_status, json={'active': True}).status_code == 200
        assert client.patch(warehouse_status, json={'active': True}).status_code == 200
    submitted = client.post(f'/api/v1/orders/{order_id}/actions/submit')
    assert submitted.status_code == 200 and submitted.json()['status'] == 'Pending Approval'
    with SessionLocal() as db:
        assert db.get(PurchaseOrder, order_id).status == 'Pending Approval'
        assert [entry.action for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order_id)).all()] == ['submit']


def test_lifecycle_roles_receipts_and_audit(client):
    """Persist partial and full multi-line receipts with correct attribution."""
    client.post('/api/v1/auth/logout')
    assert client.get('/api/v1/orders').status_code == 401
    login(client, 'coordinator')
    assert client.post('/api/v1/orders', json=body(client, 'PO-TEST-1')).status_code == 403
    login(client, 'procurement')
    response = client.post('/api/v1/orders', json=body(client, 'PO-TEST-1'))
    assert response.status_code == 201
    order = response.json()
    assert order['status'] == 'Draft' and order['total'] == '32.50'
    assert action(client, order, 'approve').status_code == 403
    submitted = action(client, order, 'submit')
    assert submitted.status_code == 200 and submitted.json()['status'] == 'Pending Approval'
    assert action(client, order, 'submit').status_code == 409
    login(client, 'manager')
    approved = action(client, order, 'approve')
    assert approved.status_code == 200 and approved.json()['status'] == 'Approved'
    login(client, 'procurement')
    path = f"/api/v1/orders/{order['id']}/receipts"
    lines = order['lines']
    assert client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 1}]}).status_code == 403
    login(client, 'coordinator')
    with SessionLocal() as db:
        before = {x.sku: x.on_hand for x in db.scalars(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC')).all()}
    result = client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 4}, {'line_id': lines[1]['id'], 'quantity': 3}]})
    assert result.status_code == 200 and result.json()['status'] == 'Partially Received'
    with SessionLocal() as db:
        stock = {x.sku: x.on_hand for x in db.scalars(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC')).all()}
        assert stock['RM-1042'] == before['RM-1042'] + 4 and stock['PK-2210'] == before['PK-2210'] + 3
    assert client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 7}]}).status_code == 422
    assert client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 0}]}).status_code == 422
    received = client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 6}, {'line_id': lines[1]['id'], 'quantity': 3}]})
    assert received.status_code == 200 and received.json()['status'] == 'Received'
    with SessionLocal() as db:
        stored = db.get(PurchaseOrder, order['id'])
        assert stored.status == 'Received' and all(line.received == line.quantity for line in stored.lines)
        stock = {x.sku: x.on_hand for x in db.scalars(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC')).all()}
        assert stock['RM-1042'] == before['RM-1042'] + 10 and stock['PK-2210'] == before['PK-2210'] + 6
    assert client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 1}]}).status_code == 409
    history_response = client.get(f"/api/v1/orders/{order['id']}/audit")
    assert history_response.status_code == 200
    history = history_response.json()
    assert [x['action'] for x in history] == ['submit', 'approve', 'receive', 'receive']
    assert history[1]['actor_name'] == 'Amara Patel' and history[-1]['actor_name'] == 'Maya Chen'


def test_invalid_inputs_transitions_and_rollback(client):
    """Reject invalid references and leave every stock line unchanged on failure."""
    login(client, 'procurement')
    payload = body(client, 'PO-TEST-2')
    for change in ({'warehouse': 'Nowhere'}, {'lines': []}, {'lines': [{'sku': 'FG-3081', 'quantity': 1, 'unit_price': '1'}]}, {'lines': [payload['lines'][0], payload['lines'][0]]}):
        assert client.post('/api/v1/orders', json={**payload, **change}).status_code == 422
    created = client.post('/api/v1/orders', json=payload)
    assert created.status_code == 201
    order = created.json()
    assert client.post('/api/v1/orders', json=payload).status_code == 409
    assert action(client, order, 'submit').status_code == 200
    login(client, 'manager')
    assert action(client, order, 'approve').status_code == 200
    ids = [line['id'] for line in order['lines']]
    with SessionLocal() as db:
        before = {x.sku: x.on_hand for x in db.scalars(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC')).all()}
    bad = client.post(f"/api/v1/orders/{order['id']}/receipts", json={'lines': [{'line_id': ids[0], 'quantity': 1}, {'line_id': ids[1], 'quantity': 999}]})
    assert bad.status_code == 422
    with SessionLocal() as db:
        after = {x.sku: x.on_hand for x in db.scalars(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC')).all()}
        stored = db.get(PurchaseOrder, order['id'])
        assert before == after and stored.status == 'Approved' and all(line.received == 0 for line in stored.lines)
        assert len(db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id'])).all()) == 2
    cancelled = action(client, order, 'cancel')
    assert cancelled.status_code == 200
    assert cancelled.json()['status'] == 'Cancelled'
    detail = client.get(f"/api/v1/orders/{order['id']}")
    assert detail.status_code == 200
    assert detail.json()['status'] == 'Cancelled'
    audit = client.get(f"/api/v1/orders/{order['id']}/audit")
    assert audit.status_code == 200
    assert [entry['action'] for entry in audit.json()] == ['submit', 'approve', 'cancel']
    with SessionLocal() as db:
        assert db.get(PurchaseOrder, order['id']).status == 'Cancelled'
        assert [entry.action for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id']).order_by(OrderAudit.id)).all()] == ['submit', 'approve', 'cancel']
    assert action(client, order, 'cancel').status_code == 409
    detail_after = client.get(f"/api/v1/orders/{order['id']}")
    assert detail_after.status_code == 200
    assert detail_after.json() == detail.json()
    audit_after = client.get(f"/api/v1/orders/{order['id']}/audit")
    assert audit_after.status_code == 200
    assert audit_after.json() == audit.json()
    with SessionLocal() as db:
        assert db.get(PurchaseOrder, order['id']).status == 'Cancelled'
        assert [entry.action for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id']).order_by(OrderAudit.id)).all()] == ['submit', 'approve', 'cancel']
    assert client.get('/api/v1/orders/999999').status_code == 404
    with SessionLocal() as db:
        seed_database(db)
        seed_database(db)
        assert len(db.scalars(select(PurchaseOrder).where(PurchaseOrder.po_number == 'PO-2025-104')).all()) == 1
        wh = db.get(Warehouse, 'Reno DC'); wh.active = False; db.commit()
    assert client.post('/api/v1/orders', json=body(client, 'PO-INACTIVE')).status_code == 422
    with SessionLocal() as db:
        db.get(Warehouse, 'Reno DC').active = True; db.commit()


def test_rejection(client):
    """Allow only managers to reject pending orders and retain the decision."""
    login(client, 'procurement')
    created = client.post('/api/v1/orders', json=body(client, 'PO-REJECT'))
    assert created.status_code == 201
    order = created.json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'reject').status_code == 403
    login(client, 'manager')
    rejected = action(client, order, 'reject')
    assert rejected.status_code == 200
    assert rejected.json()['status'] == 'Rejected'
    detail = client.get(f"/api/v1/orders/{order['id']}")
    assert detail.status_code == 200
    assert detail.json()['status'] == 'Rejected'
    audit = client.get(f"/api/v1/orders/{order['id']}/audit")
    assert audit.status_code == 200
    assert [entry['action'] for entry in audit.json()] == ['submit', 'reject']
    with SessionLocal() as db:
        assert db.get(PurchaseOrder, order['id']).status == 'Rejected'
        assert [entry.action for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id']).order_by(OrderAudit.id)).all()] == ['submit', 'reject']
    assert action(client, order, 'approve').status_code == 409
    assert action(client, order, 'reject').status_code == 409
    detail_after = client.get(f"/api/v1/orders/{order['id']}")
    assert detail_after.status_code == 200
    assert detail_after.json() == detail.json()
    audit_after = client.get(f"/api/v1/orders/{order['id']}/audit")
    assert audit_after.status_code == 200
    assert audit_after.json() == audit.json()
    assert audit_after.json()[-1]['action'] == 'reject'
    with SessionLocal() as db:
        assert db.get(PurchaseOrder, order['id']).status == 'Rejected'
        assert [entry.action for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id']).order_by(OrderAudit.id)).all()] == ['submit', 'reject']


def test_concurrent_receipts_serialize_and_cannot_overreceive(client):
    """Race two receipts and retain only the valid one."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    from app.models.user import User
    from app.schemas.order import ReceiptInput
    from app.services.order import receive
    login(client, 'manager')
    created = client.post('/api/v1/orders', json=body(client, 'PO-RACE'))
    assert created.status_code == 201
    order = created.json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'approve').status_code == 200
    line = order['lines'][0]
    with SessionLocal() as db:
        before = db.scalar(select(InventoryItem.on_hand).where(InventoryItem.warehouse == 'Reno DC', InventoryItem.sku == line['sku']))
    barrier = Barrier(2)
    def attempt():
        """Issue a receipt from an independent transaction."""
        with SessionLocal() as db:
            actor = db.scalar(select(User).where(User.role == 'coordinator'))
            barrier.wait(timeout=10)
            try:
                receive(db, order['id'], ReceiptInput(lines=[{'line_id': line['id'], 'quantity': 7}]), actor)
                return 200
            except HTTPException as exc:
                db.rollback()
                return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(results) == [200, 422]
    with SessionLocal() as db:
        assert db.scalar(select(InventoryItem.on_hand).where(InventoryItem.warehouse == 'Reno DC', InventoryItem.sku == line['sku'])) == before + 7
        assert db.get(PurchaseOrder, order['id']).lines[0].received == 7
        assert len([entry for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id'])).all() if entry.action == 'receive']) == 1


def test_database_failure_rolls_back_receipt(client):
    """Abort the audit insert and verify every receipt write rolls back."""
    from sqlalchemy.exc import DBAPIError
    login(client, 'manager')
    created = client.post('/api/v1/orders', json=body(client, 'PO-DB-ROLLBACK'))
    assert created.status_code == 201
    order = created.json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'approve').status_code == 200
    with engine.begin() as conn:
        conn.execute(text("CREATE FUNCTION reject_test_receipt() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.action = 'receive' THEN RAISE EXCEPTION 'test audit failure'; END IF; RETURN NEW; END $$"))
        conn.execute(text('CREATE TRIGGER reject_test_receipt BEFORE INSERT ON order_audit FOR EACH ROW EXECUTE FUNCTION reject_test_receipt()'))
        before = dict(conn.execute(text("SELECT sku, on_hand FROM inventory_items WHERE warehouse = 'Reno DC'")).all())
    try:
        with pytest.raises(DBAPIError, match='test audit failure'):
            client.post(f"/api/v1/orders/{order['id']}/receipts", json={'lines': [{'line_id': order['lines'][0]['id'], 'quantity': 1}, {'line_id': order['lines'][1]['id'], 'quantity': 1}]})
        with SessionLocal() as db:
            after = {x.sku: x.on_hand for x in db.scalars(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC')).all()}
            stored = db.get(PurchaseOrder, order['id'])
            assert before == after and stored.status == 'Approved' and all(line.received == 0 for line in stored.lines)
            assert len(db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id'])).all()) == 2
    finally:
        with engine.begin() as conn:
            conn.execute(text('DROP TRIGGER reject_test_receipt ON order_audit'))
            conn.execute(text('DROP FUNCTION reject_test_receipt()'))


def test_inactive_supplier_and_receipt_validation(client):
    """Reject inactive suppliers and malformed or unrelated receipt lines."""
    login(client, 'manager')
    payload = body(client, 'PO-BAD-SUPPLIER')
    supplier_path = f"/api/v1/suppliers/{payload['supplier_id']}/status"
    assert client.patch(supplier_path, json={'active': False}).status_code == 200
    assert client.post('/api/v1/orders', json=payload).status_code == 422
    assert client.patch(supplier_path, json={'active': True}).status_code == 200
    created = client.post('/api/v1/orders', json=payload)
    assert created.status_code == 201
    order = created.json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'approve').status_code == 200
    path = f"/api/v1/orders/{order['id']}/receipts"
    line_id = order['lines'][0]['id']
    for lines in ([], [{'line_id': 999999, 'quantity': 1}], [{'line_id': line_id, 'quantity': -1}], [{'line_id': line_id, 'quantity': 1}, {'line_id': line_id, 'quantity': 1}]):
        assert client.post(path, json={'lines': lines}).status_code == 422
    assert client.get('/api/v1/orders', params={'limit': 101}).status_code == 422


@pytest.mark.parametrize('bad', [
    {}, {'lines': []}, {'lines': {}}, {'lines': [{'quantity': 1}]},
    {'lines': [{'line_id': 1}]}, {'lines': [{'line_id': '1', 'quantity': 1}]},
    {'lines': [{'line_id': 1, 'quantity': '1'}]}, {'lines': [{'line_id': 0, 'quantity': 1}]},
    {'lines': [{'line_id': 1, 'quantity': 0}]}, {'lines': [{'line_id': 1, 'quantity': 2147483648}]},
    {'lines': [{'line_id': 9223372036854775808, 'quantity': 1}]},
    {'lines': [{'line_id': 1, 'quantity': 1}] * 101},
])
def test_receipt_required_fields_and_boundaries_preserve_state(client, bad):
    login(client, 'manager')
    created = client.post('/api/v1/orders', json=body(client, f'PO-RECEIPT-{uuid4().hex}'))
    assert created.status_code == 201
    order = created.json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'approve').status_code == 200
    with SessionLocal() as db:
        stock_before = [(i.id, i.on_hand) for i in db.scalars(select(InventoryItem).order_by(InventoryItem.id)).all()]
        audits_before = len(db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id'])).all())
    response = client.post(f"/api/v1/orders/{order['id']}/receipts", json=bad)
    assert response.status_code == 422
    with SessionLocal() as db:
        stored = db.get(PurchaseOrder, order['id'])
        assert stored.status == 'Approved' and all(line.received == 0 for line in stored.lines)
        assert [(i.id, i.on_hand) for i in db.scalars(select(InventoryItem).order_by(InventoryItem.id)).all()] == stock_before
        assert len(db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id'])).all()) == audits_before


@pytest.mark.parametrize('markup', ['<script>alert(1)</script>', '&lt;svg onload=alert(1)&gt;', '&amp;lt;svg&amp;gt;'])
def test_order_markup_destination_rejected_without_order_mutation(client, markup):
    login(client, 'manager')
    data = body(client, 'PO-XSS-DESTINATION')
    data['warehouse'] = markup
    response = client.post('/api/v1/orders', json=data)
    assert response.status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == data['po_number'])) is None


@pytest.mark.parametrize('guard', ['missing', 'overflow'])
def test_receipt_missing_stock_or_overflow_rolls_back_all_lines(client, guard):
    login(client, 'manager')
    created = client.post('/api/v1/orders', json=body(client, f'PO-GUARD-{guard}'))
    assert created.status_code == 201
    order = created.json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'approve').status_code == 200
    with SessionLocal() as db:
        stock = db.scalar(select(InventoryItem).where(InventoryItem.warehouse == 'Reno DC', InventoryItem.sku == 'RM-1042'))
        stock_id, original_sku, original_on_hand = stock.id, stock.sku, stock.on_hand
        if guard == 'missing':
            stock.sku = 'TEMP-RECEIPT-MISSING'
        else:
            stock.on_hand = 2147483647
        db.commit()
    try:
        with SessionLocal() as db:
            before = [(x.id, x.sku, x.on_hand) for x in db.scalars(select(InventoryItem).order_by(InventoryItem.id)).all()]
        response = client.post(f"/api/v1/orders/{order['id']}/receipts", json={'lines': [{'line_id': line['id'], 'quantity': 1} for line in order['lines']]})
        assert response.status_code == 422
        assert ('Missing destination inventory' if guard == 'missing' else 'Stock quantity out of range') in response.json()['detail']
        with SessionLocal() as db:
            stored = db.get(PurchaseOrder, order['id'])
            assert stored.status == 'Approved' and all(line.received == 0 for line in stored.lines)
            assert [(x.id, x.sku, x.on_hand) for x in db.scalars(select(InventoryItem).order_by(InventoryItem.id)).all()] == before
            assert [entry.action for entry in db.scalars(select(OrderAudit).where(OrderAudit.order_id == order['id']).order_by(OrderAudit.id)).all()] == ['submit', 'approve']
    finally:
        with SessionLocal() as db:
            stock = db.get(InventoryItem, stock_id)
            stock.sku, stock.on_hand = original_sku, original_on_hand
            db.commit()
