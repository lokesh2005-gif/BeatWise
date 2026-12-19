"""Pydantic v2 request and response schemas for BeatWise API."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class VisitOutcome(str, Enum):
    ordered = "ordered"
    will_order_later = "will_order_later"
    collected_payment = "collected_payment"
    issue_raised = "issue_raised"
    owner_unavailable = "owner_unavailable"
    shop_closed = "shop_closed"
    no_action = "no_action"


class CheckinRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "11111111-1111-4111-8111-111111111111",
                "bdm_code": "BDM002",
                "outlet_code": "OA0215",
                "lat": 9.939093,
                "lon": 78.121719,
                "accuracy_m": 15.0,
                "confirmed_outlet_code": "OA0215",
                "client_time": "2026-08-01T04:30:00Z",
            }
        }
    )

    id: str = Field(..., min_length=1, description="Client-generated UUID for idempotency")
    bdm_code: str = Field(..., min_length=1)
    outlet_code: str = Field(..., min_length=1)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    accuracy_m: float | None = Field(default=None, ge=0.0)
    confirmed_outlet_code: str | None = None
    client_time: str | None = None


class ChecklistAnswerIn(BaseModel):
    item_id: str = Field(..., min_length=1)
    value: Any


class CompleteVisitRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "outcome": "ordered",
                "next_order_units": 12,
                "next_order_value": 1440000,
                "follow_up_date": "2026-08-08",
                "notes": "Owner agreed to display refresh and 12-unit order.",
                "responses": [
                    {"item_id": "ms_review", "value": "Reviewed -74% MoM drop"},
                    {"item_id": "ms_blocker", "value": "Allocation"},
                ],
            }
        }
    )

    outcome: VisitOutcome
    next_order_units: int | None = Field(default=None, ge=0)
    next_order_value: int | None = Field(default=None, ge=0)
    follow_up_date: str | None = None
    notes: str | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    accuracy_m: float | None = Field(default=None, ge=0.0)
    responses: list[ChecklistAnswerIn] = Field(default_factory=list)


class FlagReasonRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=200)


class ConfirmOutletRequest(BaseModel):
    confirmed_outlet_code: str = Field(..., min_length=1)
