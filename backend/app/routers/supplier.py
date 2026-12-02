"""Expose authenticated supplier registry operations."""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import current_user
from app.models.user import User
from app.schemas.supplier import SupplierInput, SupplierPage, SupplierRead, SupplierStatus
from app.services.supplier import get_supplier, list_suppliers, save_supplier, set_supplier_status

router = APIRouter(prefix="/api/v1/suppliers", tags=["suppliers"])


@router.get("", response_model=SupplierPage, summary="List suppliers")
def list_registry(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)) -> SupplierPage:
    """List supplier records for authenticated staff."""
    return list_suppliers(db, limit, offset)


@router.get("/{supplier_id}", response_model=SupplierRead, summary="Get a supplier")
def read_supplier(supplier_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> SupplierRead:
    """Return a persisted supplier and its prices."""
    return SupplierRead.model_validate(get_supplier(db, supplier_id))


@router.post("", response_model=SupplierRead, status_code=201, summary="Create a supplier")
def create_supplier(body: SupplierInput, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> SupplierRead:
    """Create an active supplier under procurement authority."""
    return save_supplier(db, body, user)


@router.put("/{supplier_id}", response_model=SupplierRead, summary="Update a supplier")
def update_supplier(supplier_id: int, body: SupplierInput, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> SupplierRead:
    """Replace editable supplier fields and prices without changing status."""
    return save_supplier(db, body, user, supplier_id)


@router.patch("/{supplier_id}/status", response_model=SupplierRead, summary="Change supplier status")
def update_status(supplier_id: int, body: SupplierStatus, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]) -> SupplierRead:
    """Apply the manager-only deactivation rule."""
    return set_supplier_status(db, supplier_id, body.active, user)
