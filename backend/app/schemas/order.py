"""Validate purchase order and receipt contracts."""
from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.supplier import PriceInput, SupplierInput


class LineInput(PriceInput):
    """Specify a SKU, its ordered units and agreed unit price."""
    quantity: int = Field(strict=True, gt=0, le=2147483647)


class OrderInput(BaseModel):
    """Describe a new draft and its purchasing terms."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    po_number: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    supplier_id: int = Field(strict=True, gt=0)
    warehouse: str = Field(min_length=1, max_length=120)
    expected_date: date
    lines: list[LineInput] = Field(min_length=1, max_length=100)

    @field_validator("warehouse")
    @classmethod
    def reject_markup(cls, value: str) -> str:
        """Require plain text for the destination name."""
        return SupplierInput.reject_markup(value)

    @field_validator("po_number")
    @classmethod
    def normalize_number(cls, value: str) -> str:
        """Treat order numbers as case-insensitive identifiers."""
        return value.upper()

    @field_validator("lines")
    @classmethod
    def unique_lines(cls, value: list[LineInput]) -> list[LineInput]:
        """Reject repeated SKUs after normalization."""
        if len({line.sku for line in value}) != len(value):
            raise ValueError("Each SKU may appear only once")
        return value


class ReceiptLine(BaseModel):
    """Specify a positive quantity against a particular line."""
    model_config = ConfigDict(extra="forbid")
    line_id: int = Field(strict=True, gt=0)
    quantity: int = Field(strict=True, gt=0, le=2147483647)


class ReceiptInput(BaseModel):
    """Require distinct nonempty receipt lines."""
    model_config = ConfigDict(extra="forbid")
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)

    @field_validator("lines")
    @classmethod
    def unique_lines(cls, value: list[ReceiptLine]) -> list[ReceiptLine]:
        """Reject repeated line identifiers in one receipt."""
        if len({line.line_id for line in value}) != len(value):
            raise ValueError("Each line may appear only once")
        return value


class LineRead(BaseModel):
    """Expose a line's ordered and received quantities."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    sku: str
    quantity: int
    received: int
    unit_price: Decimal


class OrderRead(BaseModel):
    """Expose persisted order terms and total value."""
    id: int
    po_number: str
    supplier_id: int
    supplier: str
    warehouse: str
    expected_date: date
    status: str
    lines: list[LineRead]
    total: Decimal


class OrderPage(BaseModel):
    """Return a bounded page of orders."""
    items: list[OrderRead]
    total: int
    limit: int
    offset: int


class AuditRead(BaseModel):
    """Expose a chronological order audit entry."""
    model_config = ConfigDict(from_attributes=True)
    actor_name: str
    entity_reference: str
    action: str
    previous_value: str
    new_value: str
    created_at: datetime
