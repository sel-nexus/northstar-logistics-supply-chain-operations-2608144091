# Northstar Logistics — operations workbench

Internal warehouse inventory workbench built with FastAPI, PostgreSQL, and Vite/React. The implemented slices include authentication, inventory, suppliers, purchase orders, shipments and a unified audit ledger.

## Run with Docker Compose

Install Docker and Compose. Set a unique signing secret of at least 32 characters in your shell, then run:

```sh
export JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
docker compose up --build
```

Open http://localhost:8080. Compose persists PostgreSQL in the `northstar_data` volume; the backend applies Alembic migrations before starting and inserts missing demo records without resetting existing quantities. Port 5432 must be free. Compose's credentials and demo accounts are for local development only.

## Run locally

1. Start PostgreSQL 16 and create a database named `northstar` and a user with access to it. Alternatively, `docker compose up -d db` starts the provided database.
2. Copy `backend/.env.example` to `backend/.env`, replace `JWT_SECRET` with a fresh random value of at least 32 characters, and set `DATABASE_URL` and `DB_NAME` to your database. The URL points at the maintenance database; `DB_NAME` selects the already-created application database. The backend does not create databases automatically.
3. From `backend`:

   ```sh
   python3 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements.txt
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```

4. From `frontend`, run `npm install --no-bin-links` and `node node_modules/vite/bin/vite.js`. Open http://localhost:5173. Vite proxies `/api` to port 8000; set `API_PROXY_TARGET` if the backend is elsewhere. The deployed nginx container proxies the same path to the backend service. API docs: http://localhost:8000/docs; process liveness: `/api/health`.

## Local demo accounts

Choose an account on the login screen; each uses password `Northstar123!`:

| Name | Email | Role |
| --- | --- | --- |
| Maya Chen | coordinator@example.com | Warehouse Coordinator |
| Jordan Ellis | procurement@example.com | Procurement Specialist |
| Amara Patel | manager@example.com | Operations Manager |

All roles can read inventory; coordinators and managers can adjust it. That adjustment boundary is an inferred conservative choice, not a specified PRD restriction. The status rule is also inferred: zero is Out of Stock, positive on-hand at or below the threshold is Low Stock, otherwise Healthy. Adjustments require a nonzero whole-number delta and reason; negative totals are rejected. Each accepted adjustment locks the position and commits its prior and new quantities and actor in one transaction.

Supplier codes and SKU prices are normalized to uppercase; supplier codes are unique and each supplier has at most one nonnegative, two-decimal price per existing inventory SKU. This pricing association and the validation limits are inferred. All signed-in staff can read suppliers; procurement and managers can create, edit and reactivate them, while only managers can deactivate them. Supplier edits replace the complete price list, and deactivation retains the record. Seeded suppliers are inserted only when their code is absent; existing records and prices are never reset.

Orders require an active supplier and active destination. Migration 003 registers existing inventory warehouse names as active; the seed inserts its own destinations without reactivating existing records. An inferred conservative rule requires every ordered SKU to already have a stock position at that destination: no location, category, cost or reorder settings are invented. Procurement and managers create and submit drafts; only managers approve, reject or cancel in-progress orders. Coordinators and managers receive. Rejected, cancelled and fully received orders are terminal; cancellation after partial receipt retains already received stock. Receipts require distinct positive whole-number lines and cannot exceed the remaining quantity. Order, line and inventory locks serialize concurrent receipts and stock adjustments, and the order audit entry and all changes commit together. Order history is available at `/api/v1/orders/{id}/audit`; inventory adjustments remain in the existing inventory audit table. These choices are inferred and need operational review.

Shipment references are normalized to uppercase and must start with `SHP-`. Coordinators and managers create and update shipments; only managers can override a carrier or resolve an escalation. A new shipment starts Scheduled; Delayed and Customs Hold changes require a reason, and only those exceptions can be escalated. A manager must resolve an escalation before its status can change; Delivered is terminal. These rules are inferred because the PRD leaves transition and role details open. A linked order must match the destination, and new shipments require an active warehouse. Status, ETA, carrier and escalation changes are committed with their audit entries; the ledger at `/api/v1/audit` merges existing inventory, order and shipment history newest first. Shipment search and filters are stored in the URL. Managers can deactivate or reactivate a warehouse via `PATCH /api/v1/warehouses/{name}/status` with `{"active": false}` or `true`; existing references and history are retained. Migration 004 creates shipment tables, and the seed inserts missing shipment examples without resetting existing data.

The seed is enabled by `SEED_ON_STARTUP=true` and must be disabled for production. Seeded credentials, development database credentials and HTTP cookies are not suitable for production. Set `COOKIE_SECURE=true` behind HTTPS, supply a unique secret from a secret manager, and configure deployment-specific CORS and PostgreSQL TLS. The session cookie is HttpOnly and SameSite=Strict; a short-lived bearer token is also returned for API clients. Logging out clears the browser cookie but does not revoke a previously issued bearer token, which remains valid until expiry. This slice does not implement user provisioning, token revocation or rate limiting.

## Tests

Backend tests create and drop a uniquely named isolated PostgreSQL database per module. They require a reachable PostgreSQL maintenance database and a user with `CREATEDB` privileges. They never use the application database. By default they connect to `postgresql+psycopg://agent@127.0.0.1:5432/postgres`; set `TEST_DATABASE_URL` to another **test-only** maintenance URL as needed. Install the backend dependencies and activate the virtual environment as described above. From `backend`:

```sh
# Complete backend suite, including unit, API, security and cross-feature integration tests
python -m pytest -q tests

# API and security tests only
python -m pytest -q tests/test_auth_inventory.py tests/test_supplier.py tests/test_order.py tests/test_shipment.py tests/test_critic_api.py tests/test_security_constraints.py

# Cross-feature integration tests only
python -m pytest -q tests/test_cross_feature.py
```

From `frontend`, after installing dependencies:

```sh
# Complete frontend unit/component suite (all src/**/*.test.ts and .test.tsx)
node node_modules/vitest/vitest.mjs run

# Type-check and production build
npm run build
```

### Browser tests

Run Playwright on POSIX with PostgreSQL reachable and backend dependencies installed. The suite starts its own backend and Vite servers on ports 8000 and 5173; do not run existing services on those ports. It creates, migrates and seeds a uniquely named disposable database, then drops it on graceful shutdown. The PostgreSQL role must have `CREATEDB` and permission to drop its own databases. A hard kill, lost connection or failed cleanup may leave an orphan for manual inspection. Do not use an application database as the test target.

Set `E2E_DATABASE_URL` to an explicit PostgreSQL maintenance URL with host, user and database `postgres` (only `sslmode` is allowed as a URL query parameter), unset any `PG*` environment variables, and provide a unique `JWT_SECRET` of at least 32 characters. `E2E_PYTHON` selects the Python interpreter containing the backend dependencies and defaults to `python3`; use an absolute path if using a virtual environment. `E2E_PASSWORD` must match the seeded account password for the manual sign-in test. For example, from `frontend`:

```sh
export E2E_DATABASE_URL='postgresql+psycopg://agent@127.0.0.1:5432/postgres'
export JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
export E2E_PYTHON="$HOME/venvs/northstar/bin/python"
export E2E_PASSWORD='Northstar123!'
node node_modules/@playwright/test/cli.js test
```

Do not set `E2E_BASE_URL`; the configuration rejects it. Playwright 1.64.1 uses the Chromium channel. The browser journeys modify data only in the disposable database, including inventory adjustments, orders, suppliers and shipments.
