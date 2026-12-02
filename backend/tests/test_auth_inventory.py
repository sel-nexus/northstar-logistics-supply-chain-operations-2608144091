"""Exercise authentication and stock changes against isolated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

# A fresh database is created and removed by this suite, never a shared application database.
from app.core.database import SessionLocal, engine
from app.main import app
from app.models.audit import AuditEntry
from app.models.inventory import InventoryItem


def login(client, role="coordinator"):
    """Sign in as one of the seeded staff accounts."""
    return client.post("/api/v1/auth/login", json={"email": f"{role}@example.com", "password": "Northstar123!"})


def test_authentication_and_session(client):
    """Reject bad credentials and accept a signed token and cookie."""
    assert client.post("/api/v1/auth/logout").status_code == 204
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert client.get("/api/v1/inventory").status_code == 401
    assert client.get("/api/v1/inventory", headers={"Authorization": "Bearer forged"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "coordinator@example.com", "password": "wrong"}).status_code == 401
    response = login(client)
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "coordinator"
    assert "HttpOnly" in response.headers["set-cookie"]
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == "Maya Chen"
    token = response.json()["access_token"]
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_filters_and_pagination(client):
    """Filter seeded stock and enforce bounded pagination."""
    assert login(client).status_code == 200
    result = client.get("/api/v1/inventory", params={"search": "carton", "warehouse": "Reno DC", "category": "Packaging", "status": "Low Stock"})
    assert result.status_code == 200
    assert result.json()["total"] == 1 and result.json()["items"][0]["sku"] == "PK-2210"
    out = client.get("/api/v1/inventory", params={"status": "Out of Stock"})
    assert out.status_code == 200 and out.json()["items"][0]["on_hand"] == 0
    missing = client.get("/api/v1/inventory", params={"search": "not-found"})
    assert missing.status_code == 200 and missing.json()["total"] == 0
    page = client.get("/api/v1/inventory", params={"limit": 2, "offset": 1})
    assert page.status_code == 200 and len(page.json()["items"]) == 2
    assert client.get("/api/v1/inventory", params={"limit": 101}).status_code == 422
    assert client.get("/api/v1/inventory", params={"status": "bogus"}).status_code == 422


def test_adjustment_persistence_and_rejections(client):
    """Persist stock and audit together, rejecting invalid and unauthorized changes."""
    assert login(client).status_code == 200
    listing = client.get("/api/v1/inventory", params={"search": "RM-1042"})
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    path = f"/api/v1/inventory/{item['id']}/adjustments"
    with SessionLocal() as db:
        before_count = len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all())
    for payload in ({"delta": -999999, "reason": "too many"}, {"delta": 1, "reason": "  "}, {"delta": 0, "reason": "count"}, {"delta": 1.5, "reason": "count"}, {"delta": 1}):
        assert client.post(path, json=payload).status_code == 422
    assert client.post("/api/v1/inventory/999999/adjustments", json={"delta": 1, "reason": "count"}).status_code == 404
    response = client.post(path, json={"delta": -3, "reason": "Cycle count"})
    assert response.status_code == 200 and response.json()["on_hand"] == item["on_hand"] - 3
    with SessionLocal() as db:
        persisted = db.get(InventoryItem, item["id"])
        entries = db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item["id"])).all()
        assert persisted.on_hand == item["on_hand"] - 3
        assert len(entries) == before_count + 1
        entry = max(entries, key=lambda e: e.id)
        assert (entry.actor_name, entry.previous_value, entry.new_value, entry.reason) == ("Maya Chen", item["on_hand"], item["on_hand"] - 3, "Cycle count")
    assert login(client, "procurement").status_code == 200
    assert client.post(path, json={"delta": 1, "reason": "unauthorized"}).status_code == 403
    with SessionLocal() as db:
        assert db.get(InventoryItem, item['id']).on_hand == item['on_hand'] - 3
        assert len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all()) == before_count + 1
    assert login(client, "manager").status_code == 200
    corrected = client.post(path, json={"delta": 3, "reason": "Manager correction"})
    assert corrected.status_code == 200 and corrected.json()['on_hand'] == item['on_hand']
    with SessionLocal() as db:
        assert db.get(InventoryItem, item['id']).on_hand == item['on_hand']
        entries = db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id']).order_by(AuditEntry.id)).all()
        assert len(entries) == before_count + 2
        assert (entries[-1].actor_name, entries[-1].previous_value, entries[-1].new_value, entries[-1].reason) == ('Amara Patel', item['on_hand'] - 3, item['on_hand'], 'Manager correction')


@pytest.mark.parametrize('payload', [
    {'reason': 'count'}, {'delta': 1}, {'delta': '1', 'reason': 'count'},
    {'delta': 1, 'reason': []}, {'delta': 1000000001, 'reason': 'count'},
    {'delta': 1, 'reason': 'x' * 501},
])
def test_adjustment_validation_does_not_change_stock_or_audit(client, payload):
    assert login(client).status_code == 200
    listing = client.get('/api/v1/inventory', params={'search': 'PK-2245'})
    assert listing.status_code == 200
    item = listing.json()['items'][0]
    with SessionLocal() as db:
        before = len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all())
    response = client.post(f"/api/v1/inventory/{item['id']}/adjustments", json=payload)
    assert response.status_code == 422
    with SessionLocal() as db:
        assert db.get(InventoryItem, item['id']).on_hand == item['on_hand']
        assert len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all()) == before


def test_failed_audit_insert_rolls_back_stock(client):
    """A database failure writing the audit must roll back the stock change."""
    auth = login(client)
    assert auth.status_code == 200
    token = auth.json()["access_token"]
    listing = client.get("/api/v1/inventory", params={"search": "PK-2245"})
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    with engine.connect() as connection:
        rows = connection.execute(select(AuditEntry.__table__).where(AuditEntry.inventory_id == item['id']).order_by(AuditEntry.id)).mappings().all()
        before_audit = [dict(row) for row in rows]
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE audit_entries ADD CONSTRAINT test_reject_reason CHECK (reason <> 'Force audit failure')"))
    try:
        with TestClient(app, raise_server_exceptions=False) as other:
            result = other.post(f"/api/v1/inventory/{item['id']}/adjustments", headers={"Authorization": f"Bearer {token}"}, json={"delta": 2, "reason": "Force audit failure"})
        assert result.status_code == 500
        with SessionLocal() as db:
            assert db.get(InventoryItem, item["id"]).on_hand == item["on_hand"]
            rows = db.execute(select(AuditEntry.__table__).where(AuditEntry.inventory_id == item['id']).order_by(AuditEntry.id)).mappings().all()
            assert [dict(row) for row in rows] == before_audit
    finally:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE audit_entries DROP CONSTRAINT test_reject_reason"))


def test_concurrent_adjustments_serialize(client):
    """Ensure concurrent corrections do not lose increments or audit entries."""
    auth = login(client)
    assert auth.status_code == 200
    token = auth.json()["access_token"]
    listing = client.get("/api/v1/inventory", params={"search": "SP-4106"})
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    with SessionLocal() as db:
        before_count = len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all())
    def change():
        with TestClient(app) as other:
            return other.post(f"/api/v1/inventory/{item['id']}/adjustments", headers={"Authorization": f"Bearer {token}"}, json={"delta": 1, "reason": "Concurrent count"}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: change(), range(2))) == [200, 200]
    with SessionLocal() as db:
        assert db.get(InventoryItem, item["id"]).on_hand == item["on_hand"] + 2
        assert len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item["id"])).all()) == before_count + 2


@pytest.mark.parametrize('payload', [
    {'password': 'Northstar123!'}, {'email': 'coordinator@example.com'},
    {'email': '', 'password': 'Northstar123!'}, {'email': 'coordinator@example.com', 'password': ''},
    {'email': [], 'password': 'Northstar123!'}, {'email': 'coordinator@example.com', 'password': {}},
    {'email': 'x' * 256, 'password': 'Northstar123!'}, {'email': 'coordinator@example.com', 'password': 'x' * 73},
])
def test_invalid_credentials_do_not_create_session_or_mutate_users(client, payload):
    from app.models.user import User
    assert client.post('/api/v1/auth/logout').status_code == 204
    with SessionLocal() as db:
        before = [(u.id, u.email, u.password_hash) for u in db.scalars(select(User).order_by(User.id)).all()]
    response = client.post('/api/v1/auth/login', json=payload)
    assert response.status_code == 422
    assert client.get('/api/v1/auth/me').status_code == 401
    with SessionLocal() as db:
        assert [(u.id, u.email, u.password_hash) for u in db.scalars(select(User).order_by(User.id)).all()] == before


@pytest.mark.parametrize('email', ['not-an-email', '   '])
def test_malformed_login_email_does_not_create_session(client, email):
    assert client.post('/api/v1/auth/logout').status_code == 204
    response = client.post('/api/v1/auth/login', json={'email': email, 'password': 'Northstar123!'})
    assert response.status_code == 401
    assert client.get('/api/v1/auth/me').status_code == 401


def test_healthy_inventory_filter(client):
    assert login(client).status_code == 200
    response = client.get('/api/v1/inventory', params={'status': 'Healthy'})
    assert response.status_code == 200
    items = response.json()['items']
    assert items and all(i['status'] == 'Healthy' and i['on_hand'] > i['reorder_threshold'] for i in items)


@pytest.mark.parametrize('reason', ['<script>alert(1)</script>', '&lt;img src=x onerror=alert(1)&gt;', '&amp;lt;svg&amp;gt;'])
def test_adjustment_markup_is_rejected_without_stock_or_audit_mutation(client, reason):
    assert login(client).status_code == 200
    listing = client.get('/api/v1/inventory', params={'search': 'PK-2245'})
    assert listing.status_code == 200
    item = listing.json()['items'][0]
    with SessionLocal() as db:
        before = len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all())
    response = client.post(f"/api/v1/inventory/{item['id']}/adjustments", json={'delta': 1, 'reason': reason})
    assert response.status_code == 422
    with SessionLocal() as db:
        assert db.get(InventoryItem, item['id']).on_hand == item['on_hand']
        assert len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id'])).all()) == before


def test_adjustment_preserves_ordinary_plain_text(client):
    assert login(client).status_code == 200
    listing = client.get('/api/v1/inventory', params={'search': 'PK-2245'})
    assert listing.status_code == 200
    item = listing.json()['items'][0]
    response = client.post(f"/api/v1/inventory/{item['id']}/adjustments", json={'delta': 1, 'reason': "O'Neil & Sons count"})
    assert response.status_code == 200
    with SessionLocal() as db:
        entry = db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item['id']).order_by(AuditEntry.id.desc())).first()
        assert entry.reason == "O'Neil & Sons count"
