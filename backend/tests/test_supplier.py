"""Exercise supplier API against a disposable PostgreSQL database."""
import os
import uuid
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://agent@127.0.0.1:5432/postgres")
os.environ["DB_NAME"] = "northstar_supplier_test_" + uuid.uuid4().hex[:12]
os.environ["JWT_SECRET"] = "test-only-random-signing-key-0123456789"
os.environ["SEED_ON_STARTUP"] = "true"

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.seed import seed_database
from app.main import app
from app.models.supplier import Supplier


@pytest.fixture(scope="module")
def client():
    """Migrate and seed a unique database, then drop only that database."""
    admin = create_engine(settings.DATABASE_URL, isolation_level="AUTOCOMMIT")
    name = settings.DB_NAME
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app) as test_client:
            yield test_client
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}"'))
        admin.dispose()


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
    client.post("/api/v1/auth/logout")
    assert client.get('/api/v1/suppliers').status_code == 401
    login(client, "coordinator")
    result = client.get('/api/v1/suppliers').json()
    assert result['total'] == 3 and result['items'][0]['prices']
    assert client.get('/api/v1/suppliers', params={'limit': 1, 'offset': 1}).json()['total'] == 3
    assert client.get('/api/v1/suppliers', params={'limit': 101}).status_code == 422
    with SessionLocal() as db:
        seed_database(db)
        seed_database(db)
        assert len(db.scalars(select(Supplier)).all()) == 3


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
    assert client.patch(path + '/status', json={'active': False}).json()['active'] is False
    with SessionLocal() as db:
        seed_database(db)
        stored = db.get(Supplier, item['id'])
        assert not stored.active and stored.lead_days == 15
        assert [(p.sku, p.unit_price) for p in stored.prices] == [('PK-2210', Decimal('2.45'))]
    login(client, 'procurement')
    assert client.get(path).json()['active'] is False
    assert client.patch(path + '/status', json={'active': True}).json()['active'] is True
    assert client.get(path).json()['prices'][0]['unit_price'] == '2.45'


def test_validation_conflicts_and_not_found(client):
    """Reject malformed values, duplicate keys, unknown SKUs and missing records."""
    login(client, 'procurement')
    for body in (payload(company='   '), payload(email='invalid'), payload(lead_days=-1), payload(lead_days=1.5), payload(prices=[{'sku': 'RM-1042', 'unit_price': '-1'}]), payload(prices=[{'sku': 'RM-1042', 'unit_price': '1.234'}]), payload(prices=[{'sku': 'NO-SKU', 'unit_price': '1'}]), payload(prices=[{'sku': 'RM-1042', 'unit_price': '1'}, {'sku': 'rm-1042', 'unit_price': '2'}]), payload(active=False)):
        assert client.post('/api/v1/suppliers', json=body).status_code == 422
    assert client.post('/api/v1/suppliers', json=payload(code='test-123')).status_code == 409
    original = client.get('/api/v1/suppliers').json()['items'][0]
    assert client.put(f"/api/v1/suppliers/{original['id']}", json=payload(code='test-123')).status_code == 409
    assert client.get(f"/api/v1/suppliers/{original['id']}").json() == original
    assert client.get('/api/v1/suppliers/999999').status_code == 404
    assert client.put('/api/v1/suppliers/999999', json=payload(code='other')).status_code == 404
    assert client.patch('/api/v1/suppliers/999999/status', json={'active': True}).status_code == 404
    assert client.patch('/api/v1/suppliers/999999/status', json={'active': 'false'}).status_code == 422
