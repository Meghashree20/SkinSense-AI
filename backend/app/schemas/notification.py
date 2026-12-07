"""Schemas for authenticated in-app notifications."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


NotificationType = Literal[
    "analysis_completed",
    "recommendations_generated",
]


class NotificationItem(BaseModel):
    notification_id: str = Field(
        min_length=32,
        max_length=32,
        pattern=r"^[a-f0-9]{32}$",
    )
    notification_type: NotificationType
    title: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=500)
    related_analysis_id: str | None = Field(default=None, max_length=128)
    is_read: bool
    created_at: datetime

    model_config = ConfigDict(extra="forbid")


class NotificationListResponse(BaseModel):
    success: Literal[True] = True
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    items: list[NotificationItem]

    model_config = ConfigDict(extra="forbid")


class NotificationUnreadCountResponse(BaseModel):
    success: Literal[True] = True
    unread_count: int = Field(ge=0)

    model_config = ConfigDict(extra="forbid")


class NotificationReadResponse(BaseModel):
    success: Literal[True] = True
    notification_id: str
    is_read: Literal[True] = True

    model_config = ConfigDict(extra="forbid")


class NotificationReadAllResponse(BaseModel):
    success: Literal[True] = True
    updated_count: int = Field(ge=0)

    model_config = ConfigDict(extra="forbid")


class NotificationDeleteResponse(BaseModel):
    success: Literal[True] = True
    notification_id: str
    deleted: Literal[True] = True

    model_config = ConfigDict(extra="forbid")
