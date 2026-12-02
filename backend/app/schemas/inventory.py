"""Define inventory API contracts."""
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.supplier import SupplierInput


class InventoryRead(BaseModel):
    """Expose the stock fields needed by operators."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    sku: str
    name: str
    category: str
    warehouse: str
    location: str
    on_hand: int
    reserved: int
    reorder_threshold: int
    unit_cost: Decimal
    status: Literal["Healthy", "Low Stock", "Out of Stock"]


class InventoryList(BaseModel):
    """Return a bounded page and its total match count."""
    items: list[InventoryRead]
    total: int
    limit: int
    offset: int


class Adjustment(BaseModel):
    """Require a nonzero quantity change and an explanatory reason."""
    delta: int = Field(strict=True, ge=-1000000000, le=1000000000)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        """Reject whitespace-only explanations."""
        value = value.strip()
        if not value:
            raise ValueError("Reason is required")
        return SupplierInput.reject_markup(value)

    @field_validator("delta")
    @classmethod
    def nonzero_delta(cls, value: int) -> int:
        """Reject adjustments that would not change stock."""
        if value == 0:
            raise ValueError("Adjustment must be nonzero")
        return value
