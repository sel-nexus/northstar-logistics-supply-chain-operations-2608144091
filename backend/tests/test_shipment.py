"""Exercise shipment and ledger operations on disposable PostgreSQL."""
import os
import uuid
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

os.environ['DATABASE_URL'] = os.environ.get('TEST_DATABASE_URL', 'postgresql+psycopg://agent@127.0.0.1:5432/postgres')
os.environ['DB_NAME'] = 'northstar_shipment_test_' + uuid.uuid4().hex[:12]
os.environ['JWT_SECRET'] = 'test-only-random-signing-key-0123456789'
os.environ['SEED_ON_STARTUP'] = 'true'
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.seed import seed_database
from app.main import app
from app.models.shipment import Shipment, ShipmentAudit


@pytest.fixture(scope='module')
def client():
    """Migrate and seed a unique database, then dispose of it."""
    admin = create_engine(settings.DATABASE_URL, isolation_level='AUTOCOMMIT')
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{settings.DB_NAME}"'))
    try:
        command.upgrade(Config('alembic.ini'), 'head')
        with TestClient(app) as test_client:
            yield test_client
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{settings.DB_NAME}"'))
        admin.dispose()


def login(client, role):
    """Authenticate a seeded employee."""
    assert client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'}).status_code == 200


def payload(ref='SHP-TEST-1'):
    """Describe a valid shipment for Reno."""
    return {'tracking_reference': ref, 'carrier': 'North Line', 'origin': 'Portland', 'warehouse': 'Reno DC', 'promised_date': '2027-01-01', 'eta': '2027-01-02', 'order_id': None}


def test_lifecycle_filters_roles_and_ledger(client):
    """Persist exceptions, enforce role boundaries and expose all audit sources."""
    client.post('/api/v1/auth/logout')
    assert client.get('/api/v1/shipments').status_code == 401
    assert client.get('/api/v1/audit').status_code == 401
    login(client, 'procurement')
    assert client.post('/api/v1/shipments', json=payload()).status_code == 403
    login(client, 'coordinator')
    created = client.post('/api/v1/shipments', json=payload())
    assert created.status_code == 201
    item = created.json()
    path = f"/api/v1/shipments/{item['id']}"
    assert item['status'] == 'Scheduled' and client.get(path).json() == item
    assert client.post('/api/v1/shipments', json=payload()).status_code == 409
    assert client.patch(path, json={'status': 'Delayed'}).status_code == 422
    assert client.patch(path, json={'carrier': 'Other'}).status_code == 403
    assert client.patch(path, json={'status': 'Delayed', 'eta': '2027-01-04', 'reason': 'Road closure'}).status_code == 200
    assert client.get('/api/v1/shipments', params={'status': 'Delayed', 'carrier': 'north', 'warehouse': 'Reno DC', 'search': 'TEST-1'}).json()['total'] == 1
    assert client.post(path + '/actions/escalate', json={'reason': 'Need reroute'}).json()['escalated'] is True
    assert client.patch(path, json={'status': 'Delivered'}).status_code == 409
    assert client.post(path + '/actions/resolve', json={'reason': 'Rerouted'}).status_code == 403
    login(client, 'manager')
    assert client.patch(path, json={'carrier': 'Alternate'}).json()['carrier'] == 'Alternate'
    assert client.post(path + '/actions/resolve', json={'reason': 'Rerouted'}).json()['escalated'] is False
    assert client.patch(path, json={'status': 'Delivered'}).json()['status'] == 'Delivered'
    assert client.patch(path, json={'eta': '2027-01-05'}).status_code == 409
    inventory = client.get('/api/v1/inventory').json()['items'][0]
    assert client.post(f"/api/v1/inventory/{inventory['id']}/adjustments", json={'delta': 1, 'reason': 'Cycle count'}).status_code == 200
    ledger = client.get('/api/v1/audit?limit=100').json()['items']
    assert {'inventory', 'order', 'shipment'} <= {event['entity_type'] for event in ledger}
    assert [event['created_at'] for event in ledger] == sorted([event['created_at'] for event in ledger], reverse=True)
    events = [event for event in ledger if event['entity_reference'] == item['tracking_reference']]
    assert any(e['action'] == 'eta' and e['previous_value'] == '2027-01-02' and e['new_value'] == '2027-01-04' and e['actor_name'] == 'Maya Chen' for e in events)
    assert client.get('/api/v1/audit?limit=101').status_code == 422


def test_validation_warehouse_and_seed(client):
    """Reject invalid references and preserve warehouse-linked history."""
    login(client, 'coordinator')
    for changes in ({'tracking_reference': 'bad'}, {'warehouse': 'Missing'}, {'order_id': 999999}, {'carrier': '  '}):
        assert client.post('/api/v1/shipments', json={**payload('SHP-VALIDATE'), **changes}).status_code == 422
    assert client.get('/api/v1/shipments/999999').status_code == 404
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': False}).status_code == 403
    login(client, 'manager')
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': False}).status_code == 200
    assert client.post('/api/v1/shipments', json=payload('SHP-INACTIVE')).status_code == 422
    assert client.get('/api/v1/shipments', params={'warehouse': 'Reno DC'}).json()['total'] > 0
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': True}).status_code == 200
    with SessionLocal() as db:
        seed_database(db); seed_database(db)
        assert len(db.scalars(select(Shipment).where(Shipment.tracking_reference == 'SHP-25018')).all()) == 1


def test_linked_order_and_exception_actions(client):
    """Validate linked destinations, reason requirements and escalation state."""
    login(client, 'manager')
    order = next(row for row in client.get('/api/v1/orders').json()['items'] if row['po_number'] == 'PO-2025-104')
    assert client.post('/api/v1/shipments', json={**payload('SHP-MISMATCH'), 'warehouse': 'Atlanta DC', 'order_id': order['id']}).status_code == 422
    result = client.post('/api/v1/shipments', json={**payload('SHP-LINKED'), 'order_id': order['id']})
    assert result.status_code == 201 and result.json()['order_id'] == order['id']
    path = f"/api/v1/shipments/{result.json()['id']}"
    assert client.patch(path, json={'eta': None}).status_code == 422
    assert client.patch(path, json={'status': 'Customs Hold', 'reason': '  '}).status_code == 422
    assert client.post(path + '/actions/escalate', json={'reason': 'Attention'}).status_code == 409
    assert client.patch(path, json={'status': 'Customs Hold', 'reason': 'Inspection'}).status_code == 200
    assert client.post(path + '/actions/escalate', json={'reason': ''}).status_code == 422
    assert client.post(path + '/actions/escalate', json={'reason': 'Inspection backlog'}).status_code == 200
    assert client.post(path + '/actions/escalate', json={'reason': 'Again'}).status_code == 409
    assert client.post(path + '/actions/resolve', json={'reason': 'Released'}).status_code == 200
    assert client.post(path + '/actions/resolve', json={'reason': 'Again'}).status_code == 409


def test_audit_failure_rolls_back_both_fields(client):
    """Abort the history insert and verify no status or ETA change survives."""
    login(client, 'manager')
    item = client.post('/api/v1/shipments', json=payload('SHP-ROLLBACK')).json()
    with engine.begin() as conn:
        conn.execute(text("CREATE FUNCTION reject_shipment_audit() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit failed'; END $$"))
        conn.execute(text('CREATE TRIGGER reject_shipment_audit BEFORE INSERT ON shipment_audit FOR EACH ROW EXECUTE FUNCTION reject_shipment_audit()'))
    try:
        with pytest.raises(DBAPIError, match='audit failed'):
            client.patch(f"/api/v1/shipments/{item['id']}", json={'status': 'Delayed', 'eta': '2027-01-10', 'reason': 'Snow'})
        with SessionLocal() as db:
            stored = db.get(Shipment, item['id'])
            assert stored.status == 'Scheduled' and stored.eta.isoformat() == '2027-01-02'
            assert len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == item['id'])).all()) == 1
    finally:
        with engine.begin() as conn:
            conn.execute(text('DROP TRIGGER reject_shipment_audit ON shipment_audit'))
            conn.execute(text('DROP FUNCTION reject_shipment_audit()'))
