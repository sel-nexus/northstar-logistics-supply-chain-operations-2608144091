"""Exercise order workflows against a disposable PostgreSQL database."""
import os
import uuid
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

os.environ['DATABASE_URL'] = os.environ.get('TEST_DATABASE_URL', 'postgresql+psycopg://agent@127.0.0.1:5432/postgres')
os.environ['DB_NAME'] = 'northstar_order_test_' + uuid.uuid4().hex[:12]
os.environ['JWT_SECRET'] = 'test-only-random-signing-key-0123456789'
os.environ['SEED_ON_STARTUP'] = 'true'
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.seed import seed_database
from app.main import app
from app.models.inventory import InventoryItem
from app.models.order import OrderAudit, PurchaseOrder, Warehouse


@pytest.fixture(scope='module')
def client():
    """Create, migrate, seed and dispose only a unique test database."""
    admin = create_engine(settings.DATABASE_URL, isolation_level='AUTOCOMMIT')
    name = settings.DB_NAME
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        command.upgrade(Config('alembic.ini'), 'head')
        with TestClient(app) as test_client:
            yield test_client
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        admin.dispose()


def login(client, role):
    """Authenticate a seeded role."""
    assert client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'}).status_code == 200


def body(client, number):
    """Build a multi-line order for existing destination stock."""
    supplier = client.get('/api/v1/suppliers').json()['items'][0]['id']
    return {'po_number': number, 'supplier_id': supplier, 'warehouse': 'Reno DC', 'expected_date': '2027-05-12', 'lines': [{'sku': 'RM-1042', 'quantity': 10, 'unit_price': '2.50'}, {'sku': 'PK-2210', 'quantity': 6, 'unit_price': '1.25'}]}


def action(client, order, name):
    """Request a named lifecycle action."""
    return client.post(f"/api/v1/orders/{order['id']}/actions/{name}")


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
    assert action(client, order, 'submit').json()['status'] == 'Pending Approval'
    assert action(client, order, 'submit').status_code == 409
    login(client, 'manager')
    assert action(client, order, 'approve').json()['status'] == 'Approved'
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
    assert client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 6}, {'line_id': lines[1]['id'], 'quantity': 3}]}).json()['status'] == 'Received'
    assert client.post(path, json={'lines': [{'line_id': lines[0]['id'], 'quantity': 1}]}).status_code == 409
    history = client.get(f"/api/v1/orders/{order['id']}/audit").json()
    assert [x['action'] for x in history] == ['submit', 'approve', 'receive', 'receive']
    assert history[1]['actor_name'] == 'Amara Patel' and history[-1]['actor_name'] == 'Maya Chen'


def test_invalid_inputs_transitions_and_rollback(client):
    """Reject invalid references and leave every stock line unchanged on failure."""
    login(client, 'procurement')
    payload = body(client, 'PO-TEST-2')
    for change in ({'warehouse': 'Nowhere'}, {'lines': []}, {'lines': [{'sku': 'FG-3081', 'quantity': 1, 'unit_price': '1'}]}, {'lines': [payload['lines'][0], payload['lines'][0]]}):
        assert client.post('/api/v1/orders', json={**payload, **change}).status_code == 422
    order = client.post('/api/v1/orders', json=payload).json()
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
    assert action(client, order, 'cancel').json()['status'] == 'Cancelled'
    assert action(client, order, 'cancel').status_code == 409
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
    order = client.post('/api/v1/orders', json=body(client, 'PO-REJECT')).json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'reject').status_code == 403
    login(client, 'manager')
    assert action(client, order, 'reject').json()['status'] == 'Rejected'
    assert action(client, order, 'approve').status_code == 409
    assert client.get(f"/api/v1/orders/{order['id']}/audit").json()[-1]['action'] == 'reject'


def test_concurrent_receipts_serialize_and_cannot_overreceive(client):
    """Race two receipts and retain only the valid one."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    from app.models.user import User
    from app.schemas.order import ReceiptInput
    from app.services.order import receive
    login(client, 'manager')
    order = client.post('/api/v1/orders', json=body(client, 'PO-RACE')).json()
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
    order = client.post('/api/v1/orders', json=body(client, 'PO-DB-ROLLBACK')).json()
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
    order = client.post('/api/v1/orders', json=payload).json()
    assert action(client, order, 'submit').status_code == 200
    assert action(client, order, 'approve').status_code == 200
    path = f"/api/v1/orders/{order['id']}/receipts"
    line_id = order['lines'][0]['id']
    for lines in ([], [{'line_id': 999999, 'quantity': 1}], [{'line_id': line_id, 'quantity': -1}], [{'line_id': line_id, 'quantity': 1}, {'line_id': line_id, 'quantity': 1}]):
        assert client.post(path, json={'lines': lines}).status_code == 422
    assert client.get('/api/v1/orders', params={'limit': 101}).status_code == 422
