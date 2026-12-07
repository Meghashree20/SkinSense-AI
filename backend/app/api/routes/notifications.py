"""Authenticated in-app notification endpoints."""

from datetime import timezone

from fastapi import APIRouter, Depends, Path, Query

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.schemas.notification import (
    NotificationDeleteResponse,
    NotificationItem,
    NotificationListResponse,
    NotificationReadAllResponse,
    NotificationReadResponse,
    NotificationUnreadCountResponse,
)
from app.services.notification import NotificationService

router = APIRouter(
    prefix="/api/notifications",
    tags=["notifications"],
)
notification_service = NotificationService()


def _to_notification_item(record: dict) -> NotificationItem:
    created_at = record["created_at"]
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    else:
        created_at = created_at.astimezone(timezone.utc)

    return NotificationItem(
        notification_id=record["notification_id"],
        notification_type=record["notification_type"],
        title=record["title"],
        message=record["message"],
        related_analysis_id=record.get("related_analysis_id"),
        is_read=record["is_read"],
        created_at=created_at,
    )


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
) -> NotificationListResponse:
    records, total = await notification_service.list_by_user(
        str(current_user["_id"]),
        page,
        limit,
    )
    return NotificationListResponse(
        page=page,
        limit=limit,
        total=total,
        total_pages=(total + limit - 1) // limit,
        items=[_to_notification_item(record) for record in records],
    )


@router.get(
    "/unread-count",
    response_model=NotificationUnreadCountResponse,
)
async def get_unread_count(
    current_user: dict = Depends(get_current_user),
) -> NotificationUnreadCountResponse:
    count = await notification_service.unread_count(
        str(current_user["_id"]),
    )
    return NotificationUnreadCountResponse(unread_count=count)


@router.patch(
    "/read-all",
    response_model=NotificationReadAllResponse,
)
async def mark_all_read(
    current_user: dict = Depends(get_current_user),
) -> NotificationReadAllResponse:
    updated_count = await notification_service.mark_all_read(
        str(current_user["_id"]),
    )
    return NotificationReadAllResponse(updated_count=updated_count)


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationReadResponse,
)
async def mark_notification_read(
    notification_id: str = Path(
        min_length=32,
        max_length=32,
        pattern=r"^[a-f0-9]{32}$",
    ),
    current_user: dict = Depends(get_current_user),
) -> NotificationReadResponse:
    updated = await notification_service.mark_read(
        notification_id,
        str(current_user["_id"]),
    )
    if not updated:
        raise AppError(
            message="Notification not found",
            status_code=404,
            code="notification_not_found",
        )
    return NotificationReadResponse(notification_id=notification_id)


@router.delete(
    "/{notification_id}",
    response_model=NotificationDeleteResponse,
)
async def delete_notification(
    notification_id: str = Path(
        min_length=32,
        max_length=32,
        pattern=r"^[a-f0-9]{32}$",
    ),
    current_user: dict = Depends(get_current_user),
) -> NotificationDeleteResponse:
    deleted = await notification_service.delete(
        notification_id,
        str(current_user["_id"]),
    )
    if not deleted:
        raise AppError(
            message="Notification not found",
            status_code=404,
            code="notification_not_found",
        )
    return NotificationDeleteResponse(notification_id=notification_id)
