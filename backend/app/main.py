"""Run the Northstar inventory API."""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.seed import seed_database
from app.routers import auth, inventory, supplier, order, shipment, audit

logger = logging.getLogger(__name__)


def seed() -> None:
    """Run the seed in a dedicated session after migrations are applied."""
    with SessionLocal() as db:
        seed_database(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Refuse insecure configuration and optionally populate demo records."""
    if len(settings.JWT_SECRET) < 32 or settings.JWT_SECRET in {"replace-with-your-own-long-random-secret", "dev-secret-change-in-production"}:
        raise RuntimeError("JWT_SECRET must be a unique secret of at least 32 characters")
    if settings.SEED_ON_STARTUP:
        try:
            await run_in_threadpool(seed)
        except Exception:
            logger.exception("Database seed failed")
            raise
    yield


app = FastAPI(title="Northstar Logistics API", version="1.0.0", description="Warehouse inventory operations", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.CORS_ORIGINS.split(",") if x.strip()], allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH"], allow_headers=["Authorization", "Content-Type"])
app.include_router(auth.router)
app.include_router(inventory.router)
app.include_router(supplier.router)
app.include_router(order.router)
app.include_router(shipment.router)
app.include_router(audit.router)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Report process liveness independently of database connectivity."""
    return {"status": "ok"}
