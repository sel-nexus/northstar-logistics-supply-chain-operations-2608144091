"""Provision one isolated PostgreSQL database per test module.

The application settings and engine are import-time singletons: configure them
before pytest imports any test module, then recreate that one unique database
for each module. No existing application database is ever dropped.
"""
import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

os.environ['DATABASE_URL'] = os.environ.get('TEST_DATABASE_URL', 'postgresql+psycopg://agent@127.0.0.1:5432/postgres')
os.environ['DB_NAME'] = 'northstar_test_' + uuid.uuid4().hex
os.environ['JWT_SECRET'] = 'test-only-random-signing-key-0123456789'
os.environ['SEED_ON_STARTUP'] = 'true'

from app.core.config import settings
from app.core.database import engine
from app.main import app


@pytest.fixture(scope='module')
def client():
    """Migrate and seed the uniquely named database, then drop it."""
    admin = create_engine(settings.DATABASE_URL, isolation_level='AUTOCOMMIT')
    name = settings.DB_NAME
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
        config.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
        command.upgrade(config, 'head')
        with TestClient(app) as test_client:
            yield test_client
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}"'))
        admin.dispose()
