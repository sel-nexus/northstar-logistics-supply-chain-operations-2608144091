"""Exercise supplier API against a disposable PostgreSQL database."""
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from app.core.database import SessionLocal, engine
from app.core.seed import seed_database
from app.main import app
from app.models.supplier import Supplier


def login(client, role):
    """Authenticate one seeded role."""
    assert client.post("/api/v1/auth/login", json={"email": f"{role}@example.com", "password": "Northstar123!"}).status_code == 200


def payload(**changes):
    """Build a valid supplier request with an inventory-linked price."""
    value = {"code": "test-123", "company": "Test Supply", "contact_name": "Robin Lane", "email": "robin@example.com", "region": "West", "lead_days": 9, "prices": [{"sku": "rm-1042", "unit_price": "12.35"}]}
    value.update(changes)
    return value


def test_auth_seed_pagination_and_idempotence(client):
    """Require authentication and retain seeded records on repeated seeding."""
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get('/api/v1/suppliers').status_code == 401
    login(client, "coordinator")
    response = client.get('/api/v1/suppliers')
    assert response.status_code == 200
    result = response.json()
    seeded_codes = {'SUP-1001', 'SUP-1014', 'SUP-1032'}
    with SessionLocal() as db:
        before = {supplier.code: supplier.id for supplier in db.scalars(select(Supplier)).all()}
    assert seeded_codes <= before.keys()
    assert result['total'] == len(before) and result['items'][0]['prices']
    page = client.get('/api/v1/suppliers', params={'limit': 1, 'offset': 1})
    assert page.status_code == 200
    assert page.json()['total'] == len(before)
    assert client.get('/api/v1/suppliers', params={'limit': 101}).status_code == 422
    with SessionLocal() as db:
        seed_database(db)
        seed_database(db)
        assert {supplier.code: supplier.id for supplier in db.scalars(select(Supplier)).all()} == before


def test_create_update_status_and_persistence(client):
    """Enforce role boundaries and persist edits, prices and status."""
    login(client, 'coordinator')
    assert client.post('/api/v1/suppliers', json=payload()).status_code == 403
    login(client, 'procurement')
    response = client.post('/api/v1/suppliers', json=payload())
    assert response.status_code == 201
    item = response.json()
    assert item['code'] == 'TEST-123' and item['active'] and item['prices'][0]['sku'] == 'RM-1042'
    path = f"/api/v1/suppliers/{item['id']}"
    assert client.patch(path + '/status', json={'active': False}).status_code == 403
    assert client.put(path, json=payload(lead_days=15, prices=[{'sku': 'PK-2210', 'unit_price': '2.45'}])).status_code == 200
    with SessionLocal() as db:
        stored = db.get(Supplier, item['id'])
        assert stored.lead_days == 15 and stored.active
        assert [(p.sku, p.unit_price) for p in stored.prices] == [('PK-2210', Decimal('2.45'))]
    login(client, 'coordinator')
    assert client.put(path, json=payload()).status_code == 403
    assert client.patch(path + '/status', json={'active': True}).status_code == 403
    login(client, 'manager')
    deactivated = client.patch(path + '/status', json={'active': False})
    assert deactivated.status_code == 200 and deactivated.json()['active'] is False
    with SessionLocal() as db:
        seed_database(db)
        stored = db.get(Supplier, item['id'])
        assert not stored.active and stored.lead_days == 15
        assert [(p.sku, p.unit_price) for p in stored.prices] == [('PK-2210', Decimal('2.45'))]
    login(client, 'procurement')
    detail = client.get(path)
    assert detail.status_code == 200 and detail.json()['active'] is False
    reactivated = client.patch(path + '/status', json={'active': True})
    assert reactivated.status_code == 200 and reactivated.json()['active'] is True
    detail = client.get(path)
    assert detail.status_code == 200 and detail.json()['active'] is True and detail.json()['prices'][0]['unit_price'] == '2.45'
    with SessionLocal() as db:
        stored = db.get(Supplier, item['id'])
        assert stored.active and stored.lead_days == 15
        assert [(p.sku, p.unit_price) for p in stored.prices] == [('PK-2210', Decimal('2.45'))]


def test_validation_conflicts_and_not_found(client):
    """Reject malformed values, duplicate keys, unknown SKUs and missing records."""
    login(client, 'procurement')
    for body in (payload(company='   '), payload(email='invalid'), payload(lead_days=-1), payload(lead_days=1.5), payload(prices=[{'sku': 'RM-1042', 'unit_price': '-1'}]), payload(prices=[{'sku': 'RM-1042', 'unit_price': '1.234'}]), payload(prices=[{'sku': 'NO-SKU', 'unit_price': '1'}]), payload(prices=[{'sku': 'RM-1042', 'unit_price': '1'}, {'sku': 'rm-1042', 'unit_price': '2'}]), payload(active=False)):
        assert client.post('/api/v1/suppliers', json=body).status_code == 422
    duplicate = client.post('/api/v1/suppliers', json=payload(code='CONFLICT-OWN'))
    assert duplicate.status_code == 201
    assert client.post('/api/v1/suppliers', json=payload(code='conflict-own')).status_code == 409
    listing = client.get('/api/v1/suppliers')
    assert listing.status_code == 200
    original = next(item for item in listing.json()['items'] if item['id'] != duplicate.json()['id'])
    assert client.put(f"/api/v1/suppliers/{original['id']}", json=payload(code='conflict-own')).status_code == 409
    reread = client.get(f"/api/v1/suppliers/{original['id']}")
    assert reread.status_code == 200
    assert reread.json() == original
    assert client.get('/api/v1/suppliers/999999').status_code == 404
    assert client.put('/api/v1/suppliers/999999', json=payload(code='other')).status_code == 404
    assert client.patch('/api/v1/suppliers/999999/status', json={'active': True}).status_code == 404
    assert client.patch('/api/v1/suppliers/999999/status', json={'active': 'false'}).status_code == 422


@pytest.mark.parametrize('body', [
    {}, {'active': None}, {'active': 'false'}, {'active': 0}, {'active': 1},
    {'active': []}, {'active': {}}, {'active': False, 'extra': 'unexpected'},
], ids=['missing', 'null', 'string', 'zero', 'one', 'array', 'object', 'extra'])
def test_invalid_supplier_status_preserves_existing_supplier(client, body):
    """Reject invalid status requests without changing the supplier or its prices."""
    login(client, 'manager')
    listing = client.get('/api/v1/suppliers')
    assert listing.status_code == 200
    original = listing.json()['items'][0]
    path = f"/api/v1/suppliers/{original['id']}"
    with SessionLocal() as db:
        stored = db.get(Supplier, original['id'])
        before = (stored.code, stored.company, stored.contact_name, stored.email,
                  stored.region, stored.lead_days, stored.active,
                  sorted((p.sku, p.unit_price) for p in stored.prices))
    response = client.patch(path + '/status', json=body)
    assert response.status_code == 422
    reread = client.get(path)
    assert reread.status_code == 200
    assert reread.json() == original
    with SessionLocal() as db:
        stored = db.get(Supplier, original['id'])
        assert (stored.code, stored.company, stored.contact_name, stored.email,
                stored.region, stored.lead_days, stored.active,
                sorted((p.sku, p.unit_price) for p in stored.prices)) == before


@pytest.mark.parametrize('field', ['code', 'company', 'contact_name', 'email', 'region', 'lead_days'])
def test_supplier_required_fields_are_individually_validated(client, field):
    login(client, 'procurement')
    data = payload(code='VALIDATE-MISSING')
    del data[field]
    response = client.post('/api/v1/suppliers', json=data)
    assert response.status_code == 422
    assert any(error['loc'][-1] == field for error in response.json()['detail'])


@pytest.mark.parametrize('field,value', [
    ('code', 42), ('company', []), ('contact_name', False), ('email', {}),
    ('region', 12), ('lead_days', '2'), ('prices', {}),
    ('code', 'X' * 41), ('company', 'X' * 201), ('contact_name', 'X' * 121),
    ('email', 'a' * 244 + '@example.com'), ('region', 'X' * 121),
    ('lead_days', 3651), ('prices', [{'sku': 'RM-1042', 'unit_price': '1'}] * 101),
])
def test_supplier_wrong_type_and_oversized_field(client, field, value):
    login(client, 'procurement')
    data = payload(code='VALIDATE-FIELDS')
    data[field] = value
    response = client.post('/api/v1/suppliers', json=data)
    assert response.status_code == 422
    assert any(field in error['loc'] for error in response.json()['detail'])


@pytest.mark.parametrize('field', ['company', 'contact_name', 'email', 'region'])
@pytest.mark.parametrize('markup', ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '&lt;svg onload=alert(1)&gt;', '&amp;lt;script&amp;gt;'])
def test_supplier_markup_rejected_on_create_and_update(client, field, markup):
    login(client, 'procurement')
    code = f'SAFE-{field}'
    listing = client.get('/api/v1/suppliers')
    assert listing.status_code == 200
    existing = next((item for item in listing.json()['items'] if item['code'] == code.upper()), None)
    if existing is None:
        response = client.post('/api/v1/suppliers', json=payload(code=code))
        assert response.status_code == 201
        existing = response.json()
    bad = payload(code='BAD-MARKUP', **{field: markup})
    assert client.post('/api/v1/suppliers', json=bad).status_code == 422
    bad['code'] = code
    assert client.put(f"/api/v1/suppliers/{existing['id']}", json=bad).status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(Supplier).where(Supplier.code == 'BAD-MARKUP')) is None
        assert getattr(db.get(Supplier, existing['id']), field) == existing[field]


def test_supplier_plain_text_with_ampersand_is_preserved(client):
    login(client, 'procurement')
    response = client.post('/api/v1/suppliers', json=payload(code='PLAIN-TEXT', company="O'Neil & Sons"))
    assert response.status_code == 201
    reread = client.get(f"/api/v1/suppliers/{response.json()['id']}")
    assert reread.status_code == 200 and reread.json()['company'] == "O'Neil & Sons"


@pytest.mark.parametrize('price,field', [
    ({'unit_price': '1.00'}, 'sku'),
    ({'sku': 'RM-1042'}, 'unit_price'),
    ({'sku': 42, 'unit_price': '1.00'}, 'sku'),
    ({'sku': 'RM-1042', 'unit_price': {}}, 'unit_price'),
    ({'sku': '', 'unit_price': '1.00'}, 'sku'),
    ({'sku': '   ', 'unit_price': '1.00'}, 'sku'),
    ({'sku': 'X' * 81, 'unit_price': '1.00'}, 'sku'),
    ({'sku': 'RM-1042', 'unit_price': ''}, 'unit_price'),
    ({'sku': 'RM-1042', 'unit_price': '-0.01'}, 'unit_price'),
    ({'sku': 'RM-1042', 'unit_price': '1.001'}, 'unit_price'),
    ({'sku': 'RM-1042', 'unit_price': '10000000000.00'}, 'unit_price'),
])
def test_nested_price_validation_on_create_and_update_preserves_storage(client, price, field):
    login(client, 'procurement')
    listing = client.get('/api/v1/suppliers')
    assert listing.status_code == 200
    original = listing.json()['items'][0]
    path = f"/api/v1/suppliers/{original['id']}"
    with SessionLocal() as db:
        stored = db.get(Supplier, original['id'])
        before = (stored.code, stored.company, stored.lead_days,
                  sorted((p.sku, p.unit_price) for p in stored.prices))
    bad_create = payload(code='BAD-NESTED-PRICE', prices=[price])
    response = client.post('/api/v1/suppliers', json=bad_create)
    assert response.status_code == 422
    assert any('prices' in error['loc'] and field in error['loc'] for error in response.json()['detail'])
    bad_update = payload(code=original['code'], company='Must not persist', prices=[price])
    response = client.put(path, json=bad_update)
    assert response.status_code == 422
    assert any('prices' in error['loc'] and field in error['loc'] for error in response.json()['detail'])
    reread = client.get(path)
    assert reread.status_code == 200
    assert reread.json() == original
    with SessionLocal() as db:
        assert db.scalar(select(Supplier).where(Supplier.code == 'BAD-NESTED-PRICE')) is None
        stored = db.get(Supplier, original['id'])
        assert (stored.code, stored.company, stored.lead_days,
                sorted((p.sku, p.unit_price) for p in stored.prices)) == before
