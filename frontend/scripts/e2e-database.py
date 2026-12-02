"""Run the E2E backend against a database owned by this process only.

E2E_DATABASE_URL must be an explicit PostgreSQL maintenance URL for the
postgres database. Its role needs CREATEDB and permission to drop databases
it creates. No existing application database is migrated, seeded, or dropped.
A hard kill or lost connection can leave an orphan; inspect it manually.
"""
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


NAME_PATTERN = re.compile(r"northstar_e2e_[0-9a-f]{32}\Z")
child: subprocess.Popen | None = None
stopping = False


def stop(signum: int, _frame: object) -> None:
    """Forward shutdown and let the main thread clean up its own database."""
    global stopping
    if stopping:
        return
    stopping = True
    if child is not None and child.poll() is None:
        child.send_signal(signum)


def run_process(args: list[str], env: dict[str, str]) -> int:
    """Run a backend process while forwarding Playwright's shutdown signals."""
    global child
    if stopping:
        return 1
    # Playwright signals the launcher's process group; isolate the actual
    # backend so it receives exactly one forwarded shutdown signal.
    child = subprocess.Popen(args, env=env, start_new_session=(os.name == 'posix'))
    try:
        if stopping and child.poll() is None:
            child.terminate()
        return child.wait()
    finally:
        child = None


def main() -> int:
    """Create, migrate, serve, and finally drop a unique owned database."""
    raw_url = os.environ.get('E2E_DATABASE_URL', '')
    if not raw_url:
        raise ValueError('E2E_DATABASE_URL must name the PostgreSQL maintenance database postgres')
    if any(key.startswith('PG') for key in os.environ):
        raise ValueError('Unset PG* environment variables; E2E_DATABASE_URL must fully specify the connection')
    url = make_url(raw_url)
    if (url.get_backend_name() != 'postgresql' or url.database != 'postgres'
            or not url.host or not url.username or set(url.query) - {'sslmode'}):
        raise ValueError('E2E_DATABASE_URL must explicitly specify a PostgreSQL host, user and postgres database; only sslmode is allowed in the query')
    secret = os.environ.get('JWT_SECRET', '')
    if len(secret) < 32 or secret in {'replace-with-your-own-long-random-secret', 'dev-secret-change-in-production'}:
        raise ValueError('JWT_SECRET must be a unique secret of at least 32 characters')

    name = 'northstar_e2e_' + secrets.token_hex(16)
    if not NAME_PATTERN.fullmatch(name):
        raise RuntimeError('Generated database name failed validation')
    env = {**os.environ, 'DATABASE_URL': url.set(drivername='postgresql+psycopg').render_as_string(hide_password=False),
           'DB_NAME': name, 'SEED_ON_STARTUP': 'true', 'COOKIE_SECURE': 'false'}
    python = os.environ.get('E2E_PYTHON') or sys.executable
    created = False
    oid = None
    connection_url = url.set(drivername='postgresql').render_as_string(hide_password=False)
    with psycopg.connect(connection_url, autocommit=True) as connection:
        try:
            if stopping:
                return 1
            # template0 prevents copying any shared application data. A collision
            # fails rather than reusing or deleting a pre-existing database.
            connection.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(name)))
            created = True
            row = connection.execute('SELECT oid FROM pg_database WHERE datname = %s', (name,)).fetchone()
            if row is None:
                raise RuntimeError('Created E2E database could not be identified')
            oid = row[0]
            print(f'Created disposable E2E database {name}', flush=True)
            if run_process([python, '-m', 'alembic', 'upgrade', 'head'], env) != 0:
                return 1
            return run_process([python, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'], env)
        finally:
            if created and oid is not None:
                row = connection.execute('SELECT oid FROM pg_database WHERE datname = %s', (name,)).fetchone()
                if row is None or row[0] != oid:
                    raise RuntimeError(f'Refusing cleanup: ownership of E2E database {name} changed')
                # Never terminate unrelated connections or use DROP DATABASE FORCE.
                connection.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
                print(f'Dropped disposable E2E database {name}', flush=True)
            elif created:
                print(f'Could not verify ownership; left E2E database {name} for manual inspection', file=sys.stderr)


if __name__ == '__main__':
    os.chdir(Path(__file__).resolve().parents[2] / 'backend')
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    sys.exit(main())
