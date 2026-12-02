"""Validate supplier records and SKU prices at the API boundary."""
import re
from decimal import Decimal
from html import unescape
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PriceInput(BaseModel):
    """Describe a nonnegative unit price for a normalized SKU."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sku: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: str) -> str:
        """Use a consistent key across supplier prices."""
        return value.upper()


class SupplierInput(BaseModel):
    """Require the complete editable supplier record."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    company: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    region: str = Field(min_length=1, max_length=120)
    lead_days: int = Field(strict=True, ge=0, le=3650)
    prices: list[PriceInput] = Field(default_factory=list, max_length=100)

    @field_validator("company", "contact_name", "email", "region")
    @classmethod
    def reject_markup(cls, value: str) -> str:
        """Reject markup, including entity-encoded markup, in plain-text fields.

        Output consumers must still escape text for their own rendering context.
        """
        decoded = value
        while True:
            expanded = unescape(decoded)
            if expanded == decoded:
                break
            decoded = expanded
        if '<' in decoded or '>' in decoded:
            raise ValueError("Markup is not allowed")
        return value

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        """Make supplier codes case-insensitive at the API boundary."""
        return value.upper()

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        """Reject malformed contact addresses without rewriting the local part."""
        if not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("prices")
    @classmethod
    def unique_prices(cls, value: list[PriceInput]) -> list[PriceInput]:
        """Reject duplicate SKU entries after normalization."""
        if len({price.sku for price in value}) != len(value):
            raise ValueError("Each SKU may appear only once")
        return value


class SupplierStatus(BaseModel):
    """Request a status change separately from ordinary edits."""
    model_config = ConfigDict(extra="forbid")
    active: bool = Field(strict=True)


class PriceRead(BaseModel):
    """Expose the persisted price for a SKU."""
    model_config = ConfigDict(from_attributes=True)
    sku: str
    unit_price: Decimal


class SupplierRead(BaseModel):
    """Expose supplier details and persisted prices."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    company: str
    contact_name: str
    email: str
    region: str
    lead_days: int
    active: bool
    prices: list[PriceRead]


class SupplierPage(BaseModel):
    """Return a bounded supplier page and total count."""
    items: list[SupplierRead]
    total: int
    limit: int
    offset: int
