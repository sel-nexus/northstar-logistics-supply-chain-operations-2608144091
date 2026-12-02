"""Security boundaries and integrity checks against migrated PostgreSQL."""
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.models.user import User


def login(client, role):
    response = client.post('/api/v1/auth/login', json={'email': f'{role}@example.com', 'password': 'Northstar123!'})
    assert response.status_code == 200
    return response.json()['access_token']


def test_signed_expired_orphan_and_bad_subject_tokens(client):
    token = login(client, 'coordinator')
    assert client.post('/api/v1/auth/logout').status_code == 204
    now = datetime.now(timezone.utc)
    for claims in ({'sub': '1', 'exp': now - timedelta(minutes=1)},
                   {'sub': '999999999', 'exp': now + timedelta(minutes=5)},
                   {'sub': 'not-an-id', 'exp': now + timedelta(minutes=5)},
                   {'exp': now + timedelta(minutes=5)}):
        signed = jwt.encode(claims, settings.JWT_SECRET, algorithm='HS256')
        assert client.get('/api/v1/auth/me', headers={'Authorization': f'Bearer {signed}'}).status_code == 401
    assert client.get('/api/v1/auth/me', headers={'Authorization': f'Bearer {token}'}).status_code == 200


def test_injection_search_and_login_do_not_bypass_auth(client):
    assert client.post('/api/v1/auth/logout').status_code == 204
    attack = "' OR 1=1 --"
    assert client.post('/api/v1/auth/login', json={'email': attack, 'password': attack}).status_code == 401
    login(client, 'coordinator')
    for endpoint in ('inventory', 'shipments'):
        result = client.get(f'/api/v1/{endpoint}', params={'search': attack})
        assert result.status_code == 200
        assert result.json()['total'] == 0
    inventory = client.get('/api/v1/inventory')
    assert inventory.status_code == 200
    assert inventory.json()['total'] > 0


def test_malformed_stored_bcrypt_hash_rejects_login_without_session_or_mutation(client):
    assert client.post('/api/v1/auth/logout').status_code == 204
    with SessionLocal() as db:
        user = User(email='corrupt-hash@example.com', name='Corrupt Hash', role='coordinator', password_hash='not-a-bcrypt-hash')
        db.add(user)
        db.commit()
        user_id = user.id
    response = client.post('/api/v1/auth/login', json={'email': 'corrupt-hash@example.com', 'password': 'Northstar123!'})
    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid email or password'
    assert 'northstar_token' not in client.cookies
    assert client.get('/api/v1/auth/me').status_code == 401
    with SessionLocal() as db:
        stored = db.get(User, user_id)
        assert (stored.email, stored.name, stored.role, stored.password_hash) == ('corrupt-hash@example.com', 'Corrupt Hash', 'coordinator', 'not-a-bcrypt-hash')


def test_database_constraints_and_delete_rules(client):
    login(client, 'manager')
    # Each rejected write has its own transaction so one violation cannot mask another.
    invalid = [
        ("INSERT INTO supplier_prices (supplier_id, sku, unit_price) VALUES (999999999, 'TEST', 1)", '23503'),
        ("UPDATE suppliers SET company = NULL WHERE id = (SELECT min(id) FROM suppliers)", '23502'),
        ("UPDATE suppliers SET lead_days = -1 WHERE id = (SELECT min(id) FROM suppliers)", '23514'),
        ("INSERT INTO supplier_prices (supplier_id, sku, unit_price) SELECT supplier_id, sku, unit_price FROM supplier_prices LIMIT 1", '23505'),
        ("DELETE FROM suppliers WHERE id = (SELECT supplier_id FROM purchase_orders LIMIT 1)", '23503'),
    ]
    for statement, sqlstate in invalid:
        with pytest.raises(IntegrityError) as exc:
            with engine.begin() as connection:
                connection.execute(text(statement))
        assert exc.value.orig.sqlstate == sqlstate
    with engine.begin() as connection:
        supplier_id = connection.execute(text("INSERT INTO suppliers (code, company, contact_name, email, region, lead_days, active) VALUES ('CASCADE-TEST', 'Cascade', 'Person', 'test@example.com', 'West', 1, true) RETURNING id")).scalar_one()
        connection.execute(text("INSERT INTO supplier_prices (supplier_id, sku, unit_price) VALUES (:id, 'TEST', 1)"), {'id': supplier_id})
        connection.execute(text('DELETE FROM suppliers WHERE id = :id'), {'id': supplier_id})
        assert connection.execute(text('SELECT count(*) FROM supplier_prices WHERE supplier_id = :id'), {'id': supplier_id}).scalar_one() == 0
