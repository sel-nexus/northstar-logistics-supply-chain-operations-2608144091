"""Expose authenticated stock queries and adjustments."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import current_user
from app.models.user import User
from app.schemas.inventory import Adjustment, InventoryList, InventoryRead
from app.services.inventory import adjust_inventory, list_inventory

router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"])


@router.get("", response_model=InventoryList, summary="Search stock positions")
def get_inventory(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], search: str = Query(default="", max_length=100), warehouse: str = Query(default="", max_length=120), category: Literal["", "Raw Materials", "Packaging", "Finished Goods", "Spare Parts"] = "", status: Literal["", "Healthy", "Low Stock", "Out of Stock"] = "", limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)) -> InventoryList:
    """List stock visible to authenticated staff."""
    return list_inventory(db, search, warehouse, category, status, limit, offset)


@router.post("/{item_id}/adjustments", response_model=InventoryRead, summary="Adjust on-hand stock")
def adjust(item_id: int, body: Adjustment, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> InventoryRead:
    """Apply a reasoned adjustment using the authenticated actor."""
    return adjust_inventory(db, item_id, body, user)
