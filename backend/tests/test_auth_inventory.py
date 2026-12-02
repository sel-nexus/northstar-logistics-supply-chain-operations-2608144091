"""Exercise authentication and stock changes against isolated PostgreSQL."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

# A fresh database is created and removed by this suite, never a shared application database.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://agent@127.0.0.1:5432/postgres")
os.environ["DB_NAME"] = "northstar_test_" + uuid.uuid4().hex[:12]
os.environ["JWT_SECRET"] = "test-only-random-signing-key-0123456789"
os.environ["SEED_ON_STARTUP"] = "true"

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.main import app
from app.models.audit import AuditEntry
from app.models.inventory import InventoryItem


@pytest.fixture(scope="module")
def client():
    """Migrate a uniquely named test database and remove only that database."""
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


def login(client, role="coordinator"):
    """Sign in as one of the seeded staff accounts."""
    return client.post("/api/v1/auth/login", json={"email": f"{role}@example.com", "password": "Northstar123!"})


def test_authentication_and_session(client):
    """Reject bad credentials and accept a signed token and cookie."""
    client.post("/api/v1/auth/logout")
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/v1/inventory").status_code == 401
    assert client.get("/api/v1/inventory", headers={"Authorization": "Bearer forged"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "coordinator@example.com", "password": "wrong"}).status_code == 401
    response = login(client)
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "coordinator"
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/api/v1/auth/me").json()["name"] == "Maya Chen"
    token = response.json()["access_token"]
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_filters_and_pagination(client):
    """Filter seeded stock and enforce bounded pagination."""
    login(client)
    result = client.get("/api/v1/inventory", params={"search": "carton", "warehouse": "Reno DC", "category": "Packaging", "status": "Low Stock"}).json()
    assert result["total"] == 1 and result["items"][0]["sku"] == "PK-2210"
    assert client.get("/api/v1/inventory", params={"status": "Out of Stock"}).json()["items"][0]["on_hand"] == 0
    assert client.get("/api/v1/inventory", params={"search": "not-found"}).json()["total"] == 0
    assert len(client.get("/api/v1/inventory", params={"limit": 2, "offset": 1}).json()["items"]) == 2
    assert client.get("/api/v1/inventory", params={"limit": 101}).status_code == 422
    assert client.get("/api/v1/inventory", params={"status": "bogus"}).status_code == 422


def test_adjustment_persistence_and_rejections(client):
    """Persist stock and audit together, rejecting invalid and unauthorized changes."""
    login(client)
    item = client.get("/api/v1/inventory", params={"search": "RM-1042"}).json()["items"][0]
    path = f"/api/v1/inventory/{item['id']}/adjustments"
    for payload in ({"delta": -999999, "reason": "too many"}, {"delta": 1, "reason": "  "}, {"delta": 0, "reason": "count"}, {"delta": 1.5, "reason": "count"}, {"delta": 1}):
        assert client.post(path, json=payload).status_code == 422
    assert client.post("/api/v1/inventory/999999/adjustments", json={"delta": 1, "reason": "count"}).status_code == 404
    response = client.post(path, json={"delta": -3, "reason": "Cycle count"})
    assert response.status_code == 200 and response.json()["on_hand"] == item["on_hand"] - 3
    with SessionLocal() as db:
        persisted = db.get(InventoryItem, item["id"])
        entries = db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item["id"])).all()
        assert persisted.on_hand == item["on_hand"] - 3
        assert len(entries) == 1
        assert (entries[0].actor_name, entries[0].previous_value, entries[0].new_value, entries[0].reason) == ("Maya Chen", item["on_hand"], item["on_hand"] - 3, "Cycle count")
    login(client, "procurement")
    assert client.post(path, json={"delta": 1, "reason": "unauthorized"}).status_code == 403
    login(client, "manager")
    assert client.post(path, json={"delta": 3, "reason": "Manager correction"}).status_code == 200


def test_failed_audit_insert_rolls_back_stock(client):
    """A database failure writing the audit must roll back the stock change."""
    token = login(client).json()["access_token"]
    item = client.get("/api/v1/inventory", params={"search": "PK-2245"}).json()["items"][0]
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE audit_entries ADD CONSTRAINT test_reject_reason CHECK (reason <> 'Force audit failure')"))
    try:
        with TestClient(app, raise_server_exceptions=False) as other:
            result = other.post(f"/api/v1/inventory/{item['id']}/adjustments", headers={"Authorization": f"Bearer {token}"}, json={"delta": 2, "reason": "Force audit failure"})
        assert result.status_code == 500
        with SessionLocal() as db:
            assert db.get(InventoryItem, item["id"]).on_hand == item["on_hand"]
            assert db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item["id"])).all() == []
    finally:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE audit_entries DROP CONSTRAINT test_reject_reason"))


def test_concurrent_adjustments_serialize(client):
    """Ensure concurrent corrections do not lose increments or audit entries."""
    token = login(client).json()["access_token"]
    item = client.get("/api/v1/inventory", params={"search": "SP-4106"}).json()["items"][0]
    def change():
        with TestClient(app) as other:
            return other.post(f"/api/v1/inventory/{item['id']}/adjustments", headers={"Authorization": f"Bearer {token}"}, json={"delta": 1, "reason": "Concurrent count"}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: change(), range(2))) == [200, 200]
    with SessionLocal() as db:
        assert db.get(InventoryItem, item["id"]).on_hand == item["on_hand"] + 2
        assert len(db.scalars(select(AuditEntry).where(AuditEntry.inventory_id == item["id"])).all()) == 2
