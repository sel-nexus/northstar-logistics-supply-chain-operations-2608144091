"""Validate shipment and unified ledger contracts."""
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

State = Literal['Scheduled', 'In Transit', 'Customs Hold', 'Delayed', 'Delivered']


class ShipmentInput(BaseModel):
    """Describe a newly scheduled shipment."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    tracking_reference: str = Field(min_length=5, max_length=80, pattern=r'^SHP-[A-Z0-9][A-Z0-9-]*$')
    carrier: str = Field(min_length=1, max_length=120)
    order_id: int | None = Field(default=None, strict=True, gt=0)
    origin: str = Field(min_length=1, max_length=200)
    warehouse: str = Field(min_length=1, max_length=120)
    promised_date: date
    eta: date

    @field_validator('tracking_reference', mode='before')
    @classmethod
    def normalize_reference(cls, value: object) -> object:
        """Normalize references before applying the format rule."""
        return value.strip().upper() if isinstance(value, str) else value


class ShipmentUpdate(BaseModel):
    """Accept changes without permitting unknown or null values."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    status: State | None = None
    eta: date | None = None
    carrier: str | None = Field(default=None, min_length=1, max_length=120)
    reason: str | None = Field(default=None, min_length=1, max_length=500)


class ReasonInput(BaseModel):
    """Require an explanation for escalation or resolution."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=500)


class ShipmentRead(BaseModel):
    """Expose the persisted current shipment."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    tracking_reference: str
    carrier: str
    order_id: int | None
    origin: str
    warehouse: str
    promised_date: date
    eta: date
    status: State
    exception_reason: str | None
    escalated: bool


class ShipmentPage(BaseModel):
    """Return a bounded shipment page."""
    items: list[ShipmentRead]
    total: int
    limit: int
    offset: int


class LedgerEntry(BaseModel):
    """Expose one attributable operational event."""
    entity_type: str
    actor_name: str
    entity_reference: str
    action: str
    previous_value: str
    new_value: str
    reason: str | None
    created_at: datetime


class LedgerPage(BaseModel):
    """Return a bounded, chronological ledger page."""
    items: list[LedgerEntry]
    total: int
    limit: int
    offset: int
