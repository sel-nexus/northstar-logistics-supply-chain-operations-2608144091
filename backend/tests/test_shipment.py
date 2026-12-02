"""Exercise shipment and ledger operations on disposable PostgreSQL."""
import pytest
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from app.core.database import SessionLocal, engine
from app.core.seed import seed_database
from app.main import app
from app.models.shipment import Shipment, ShipmentAudit


def login(client, role):
    """Authenticate a seeded employee."""
    assert client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'}).status_code == 200


def payload(ref='SHP-TEST-1'):
    """Describe a valid shipment for Reno."""
    return {'tracking_reference': ref, 'carrier': 'North Line', 'origin': 'Portland', 'warehouse': 'Reno DC', 'promised_date': '2027-01-01', 'eta': '2027-01-02', 'order_id': None}


def shipment_snapshot(shipment_id):
    """Read every stored shipment and audit column in a fresh session."""
    with engine.connect() as conn:
        shipment = conn.execute(select(Shipment.__table__).where(Shipment.id == shipment_id)).mappings().one()
        audit = conn.execute(select(ShipmentAudit.__table__).where(ShipmentAudit.shipment_id == shipment_id).order_by(ShipmentAudit.id)).mappings().all()
        return dict(shipment), [dict(entry) for entry in audit]


@pytest.mark.parametrize('body', [
    pytest.param({}, id='absent'), pytest.param({'reason': None}, id='null'),
    pytest.param({'reason': 42}, id='wrong-type'), pytest.param({'reason': ''}, id='empty'),
    pytest.param({'reason': '   '}, id='blank'), pytest.param({'reason': 'x' * 501}, id='oversize'),
])
@pytest.mark.parametrize('action', ['escalate', 'resolve'])
def test_action_reason_validation_preserves_shipment_and_audit(client, action, body):
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json=payload(f'SHP-REASON-{uuid4().hex}'))
    assert created.status_code == 201
    shipment_id = created.json()['id']
    path = f'/api/v1/shipments/{shipment_id}'
    assert client.patch(path, json={'status': 'Delayed', 'reason': 'Road closure'}).status_code == 200
    if action == 'resolve':
        assert client.post(path + '/actions/escalate', json={'reason': 'Urgent'}).status_code == 200
    before = shipment_snapshot(shipment_id)
    before_response = client.get(path)
    assert before_response.status_code == 200
    response = client.post(path + f'/actions/{action}', json=body)
    assert response.status_code == 422
    after = client.get(path)
    assert after.status_code == 200
    assert after.json() == before_response.json()
    assert shipment_snapshot(shipment_id) == before


@pytest.mark.parametrize('reason', [
    pytest.param({}, id='absent'), pytest.param({'reason': None}, id='null'),
    pytest.param({'reason': 42}, id='wrong-type'), pytest.param({'reason': ''}, id='empty'),
    pytest.param({'reason': '   '}, id='blank'), pytest.param({'reason': 'x' * 501}, id='oversize'),
])
@pytest.mark.parametrize('status', ['Delayed', 'Customs Hold'])
def test_exception_patch_reason_validation_preserves_shipment_and_audit(client, status, reason):
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json=payload(f'SHP-PATCH-{uuid4().hex}'))
    assert created.status_code == 201
    shipment_id = created.json()['id']
    path = f'/api/v1/shipments/{shipment_id}'
    before = shipment_snapshot(shipment_id)
    response = client.patch(path, json={'status': status, 'eta': '2027-01-10', **reason})
    assert response.status_code == 422
    reread = client.get(path)
    assert reread.status_code == 200
    assert reread.json() == created.json()
    assert shipment_snapshot(shipment_id) == before


@pytest.mark.parametrize('field,value', [
    ('status', None), ('status', 42), ('status', []), ('status', ''),
    ('status', ' '), ('status', 'Not a status'), ('status', 'x' * 501),
    ('eta', None), ('eta', []), ('eta', {}), ('eta', ''),
    ('eta', 'not-a-date'), ('eta', '2' * 501),
    ('carrier', None), ('carrier', 42), ('carrier', []), ('carrier', ''),
    ('carrier', '   '), ('carrier', 'x' * 121),
])
def test_invalid_patch_field_preserves_shipment_and_audit(client, field, value):
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json=payload(f'SHP-INVALID-{uuid4().hex}'))
    assert created.status_code == 201
    item = created.json()
    path = f"/api/v1/shipments/{item['id']}"
    before = shipment_snapshot(item['id'])
    # Include another valid change to verify atomic rejection.
    changes = {'eta': '2027-01-10'} if field != 'eta' else {'status': 'In Transit'}
    changes[field] = value
    response = client.patch(path, json=changes)
    assert response.status_code == 422
    reread = client.get(path)
    assert reread.status_code == 200
    assert reread.json() == item
    assert shipment_snapshot(item['id']) == before


def test_same_value_patch_is_successful_without_audit_change(client):
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json=payload(f'SHP-NOOP-{uuid4().hex}'))
    assert created.status_code == 201
    item = created.json()
    path = f"/api/v1/shipments/{item['id']}"
    before = shipment_snapshot(item['id'])
    updated = client.patch(path, json={'status': item['status'], 'eta': item['eta'], 'carrier': item['carrier'], 'reason': 'No changes'})
    assert updated.status_code == 200
    assert updated.json() == item
    reread = client.get(path)
    assert reread.status_code == 200
    assert reread.json() == item
    assert shipment_snapshot(item['id']) == before


@pytest.mark.parametrize('field', ['tracking_reference', 'carrier', 'origin', 'warehouse', 'promised_date', 'eta'])
def test_shipment_missing_required_fields(client, field):
    login(client, 'coordinator')
    data = payload('SHP-MISSING-FIELD')
    del data[field]
    response = client.post('/api/v1/shipments', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


@pytest.mark.parametrize('field,value', [
    ('tracking_reference', 42), ('carrier', []), ('origin', {}), ('warehouse', False),
    ('promised_date', 'invalid'), ('eta', 'invalid'), ('order_id', '1'),
    ('tracking_reference', 'SHP-' + 'X' * 77), ('carrier', 'X' * 121),
    ('origin', 'X' * 201), ('warehouse', 'X' * 121),
])
def test_shipment_invalid_type_or_oversized_field(client, field, value):
    login(client, 'coordinator')
    data = payload('SHP-INVALID-FIELD')
    data[field] = value
    response = client.post('/api/v1/shipments', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


def test_empty_or_reason_only_update_does_not_change_shipment_or_audit(client):
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json=payload('SHP-EMPTY-UPDATE'))
    assert created.status_code == 201
    item = created.json()
    path = f"/api/v1/shipments/{item['id']}"
    before = shipment_snapshot(item['id'])
    for data in ({}, {'reason': 'no change'}, {'status': None}):
        assert client.patch(path, json=data).status_code == 422
        assert shipment_snapshot(item['id']) == before
    detail = client.get(path)
    assert detail.status_code == 200 and detail.json() == item
    with SessionLocal() as db:
        stored = db.get(Shipment, item['id'])
        assert stored.status == 'Scheduled' and stored.carrier == item['carrier']
        entries = db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == item['id'])).all()
        assert len(entries) == 1 and entries[0].new_value == 'Scheduled'


def test_lifecycle_filters_roles_and_ledger(client):
    """Persist exceptions, enforce role boundaries and expose all audit sources."""
    assert client.post('/api/v1/auth/logout').status_code == 204
    assert client.get('/api/v1/shipments').status_code == 401
    assert client.get('/api/v1/audit').status_code == 401
    login(client, 'procurement')
    assert client.post('/api/v1/shipments', json=payload()).status_code == 403
    login(client, 'coordinator')
    created = client.post('/api/v1/shipments', json=payload())
    assert created.status_code == 201
    item = created.json()
    path = f"/api/v1/shipments/{item['id']}"
    detail = client.get(path)
    assert detail.status_code == 200
    assert item['status'] == 'Scheduled' and detail.json() == item
    assert client.post('/api/v1/shipments', json=payload()).status_code == 409
    assert client.patch(path, json={'status': 'Delayed'}).status_code == 422
    assert client.patch(path, json={'carrier': 'Other'}).status_code == 403
    assert client.patch(path, json={'status': 'Delayed', 'eta': '2027-01-04', 'reason': 'Road closure'}).status_code == 200
    filtered = client.get('/api/v1/shipments', params={'status': 'Delayed', 'carrier': 'north', 'warehouse': 'Reno DC', 'search': 'TEST-1'})
    assert filtered.status_code == 200
    assert filtered.json()['total'] == 1
    escalated = client.post(path + '/actions/escalate', json={'reason': 'Need reroute'})
    assert escalated.status_code == 200
    assert escalated.json()['escalated'] is True
    assert client.patch(path, json={'status': 'Delivered'}).status_code == 409
    assert client.post(path + '/actions/resolve', json={'reason': 'Rerouted'}).status_code == 403
    login(client, 'manager')
    carrier = client.patch(path, json={'carrier': 'Alternate'})
    assert carrier.status_code == 200
    assert carrier.json()['carrier'] == 'Alternate'
    resolved = client.post(path + '/actions/resolve', json={'reason': 'Rerouted'})
    assert resolved.status_code == 200
    assert resolved.json()['escalated'] is False
    delivered = client.patch(path, json={'status': 'Delivered'})
    assert delivered.status_code == 200
    assert delivered.json()['status'] == 'Delivered'
    assert client.patch(path, json={'eta': '2027-01-05'}).status_code == 409
    inventory_response = client.get('/api/v1/inventory')
    assert inventory_response.status_code == 200
    inventory = inventory_response.json()['items'][0]
    assert client.post(f"/api/v1/inventory/{inventory['id']}/adjustments", json={'delta': 1, 'reason': 'Cycle count'}).status_code == 200
    ledger_response = client.get('/api/v1/audit?limit=100')
    assert ledger_response.status_code == 200
    ledger = ledger_response.json()['items']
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
    listing = client.get('/api/v1/shipments', params={'warehouse': 'Reno DC'})
    assert listing.status_code == 200
    assert listing.json()['total'] > 0
    assert client.patch('/api/v1/warehouses/Reno%20DC/status', json={'active': True}).status_code == 200
    warehouses = client.get('/api/v1/warehouses')
    assert warehouses.status_code == 200
    assert {'name': 'Reno DC', 'active': True} in warehouses.json()
    with SessionLocal() as db:
        seed_database(db); seed_database(db)
        assert len(db.scalars(select(Shipment).where(Shipment.tracking_reference == 'SHP-25018')).all()) == 1


def test_linked_order_and_exception_actions(client):
    """Validate linked destinations, reason requirements and escalation state."""
    login(client, 'manager')
    orders = client.get('/api/v1/orders')
    assert orders.status_code == 200
    order = next(row for row in orders.json()['items'] if row['po_number'] == 'PO-2025-104')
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
    with SessionLocal() as db:
        row = db.get(Shipment, result.json()['id'])
        assert (row.status, row.exception_reason, row.escalated) == ('Customs Hold', 'Inspection', True)
        events = db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == row.id).order_by(ShipmentAudit.id)).all()
        assert [(e.action, e.reason) for e in events] == [('status', None), ('status', 'Inspection'), ('escalate', 'Inspection backlog')]
    assert client.post(path + '/actions/escalate', json={'reason': 'Again'}).status_code == 409
    with SessionLocal() as db:
        assert db.get(Shipment, result.json()['id']).escalated is True
        assert len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == result.json()['id'])).all()) == 3
    assert client.post(path + '/actions/resolve', json={'reason': 'Released'}).status_code == 200
    assert client.post(path + '/actions/resolve', json={'reason': 'Again'}).status_code == 409
    with SessionLocal() as db:
        row = db.get(Shipment, result.json()['id'])
        assert (row.status, row.escalated) == ('Customs Hold', False)
        events = db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == row.id).order_by(ShipmentAudit.id)).all()
        assert [(e.action, e.reason) for e in events][-1] == ('resolve', 'Released') and len(events) == 4


def test_audit_failure_rolls_back_both_fields(client):
    """Abort the history insert and verify no status or ETA change survives."""
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json=payload('SHP-ROLLBACK'))
    assert created.status_code == 201
    item = created.json()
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


@pytest.mark.parametrize('field', ['carrier', 'origin', 'warehouse'])
@pytest.mark.parametrize('markup', ['<svg onload=alert(1)>', '&lt;script&gt;alert(1)&lt;/script&gt;', '&amp;lt;svg&amp;gt;'])
def test_shipment_create_markup_rejected_without_mutation(client, field, markup):
    login(client, 'manager')
    data = payload('SHP-XSS-CREATE')
    data[field] = markup
    with SessionLocal() as db:
        before = len(db.scalars(select(ShipmentAudit)).all())
    response = client.post('/api/v1/shipments', json=data)
    assert response.status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(Shipment).where(Shipment.tracking_reference == data['tracking_reference'])) is None
        assert len(db.scalars(select(ShipmentAudit)).all()) == before


@pytest.mark.parametrize('markup', ['<img src=x onerror=alert(1)>', '&lt;svg onload=alert(1)&gt;', '&amp;lt;script&amp;gt;'])
@pytest.mark.parametrize('boundary', ['carrier', 'update_reason', 'escalate', 'resolve'])
def test_shipment_mutation_markup_rejected_without_mutation(client, boundary, markup):
    login(client, 'manager')
    with SessionLocal() as db:
        number = len(db.scalars(select(Shipment)).all())
    created = client.post('/api/v1/shipments', json=payload(f'SHP-XSS-{number}'))
    assert created.status_code == 201
    path = f"/api/v1/shipments/{created.json()['id']}"
    if boundary in ('escalate', 'resolve'):
        assert client.patch(path, json={'status': 'Delayed', 'reason': 'Road closure'}).status_code == 200
    if boundary == 'resolve':
        assert client.post(path + '/actions/escalate', json={'reason': 'Urgent'}).status_code == 200
    before = client.get(path)
    assert before.status_code == 200
    before_stored = shipment_snapshot(created.json()['id'])
    with SessionLocal() as db:
        count = len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == created.json()['id'])).all())
    if boundary == 'carrier':
        response = client.patch(path, json={'carrier': markup})
    elif boundary == 'update_reason':
        response = client.patch(path, json={'status': 'Delayed', 'reason': markup})
    else:
        response = client.post(path + f'/actions/{boundary}', json={'reason': markup})
    assert response.status_code == 422
    after = client.get(path)
    assert after.status_code == 200 and after.json() == before.json()
    with SessionLocal() as db:
        assert len(db.scalars(select(ShipmentAudit).where(ShipmentAudit.shipment_id == created.json()['id'])).all()) == count
    assert shipment_snapshot(created.json()['id']) == before_stored


def test_plain_shipment_text_is_preserved(client):
    login(client, 'manager')
    created = client.post('/api/v1/shipments', json={**payload('SHP-PLAIN-TEXT'), 'carrier': "O'Neil & Sons", 'origin': 'Port & Harbor'})
    assert created.status_code == 201
    path = f"/api/v1/shipments/{created.json()['id']}"
    updated = client.patch(path, json={'status': 'Delayed', 'reason': 'Road & bridge closure'})
    assert updated.status_code == 200
    reread = client.get(path)
    assert reread.status_code == 200
    assert (reread.json()['carrier'], reread.json()['origin'], reread.json()['exception_reason']) == ("O'Neil & Sons", 'Port & Harbor', 'Road & bridge closure')
