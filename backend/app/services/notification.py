"""Create and retrieve in-app notifications."""

import logging
from datetime import datetime, timezone
from uuid import uuid4

from app.repositories.notification import NotificationRepository

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(
        self,
        repository: NotificationRepository | None = None,
    ) -> None:
        self.repository = (
            repository if repository is not None else NotificationRepository()
        )

    async def analysis_completed(
        self,
        user_id: str,
        analysis_id: str,
    ) -> None:
        await self._create_best_effort(
            user_id=user_id,
            analysis_id=analysis_id,
            notification_type="analysis_completed",
            title="Skin analysis complete",
            message="Your acne analysis is ready to review.",
        )

    async def recommendations_generated(
        self,
        user_id: str,
        analysis_id: str,
    ) -> None:
        await self._create_best_effort(
            user_id=user_id,
            analysis_id=analysis_id,
            notification_type="recommendations_generated",
            title="Skincare recommendations ready",
            message="Your skincare recommendations are ready to review.",
        )

    async def _create_best_effort(
        self,
        *,
        user_id: str,
        analysis_id: str,
        notification_type: str,
        title: str,
        message: str,
    ) -> None:
        record = {
            "notification_id": uuid4().hex,
            "user_id": user_id,
            "notification_type": notification_type,
            "title": title,
            "message": message,
            "related_analysis_id": analysis_id,
            "event_key": f"{notification_type}:{analysis_id}",
            "is_read": False,
            "created_at": datetime.now(timezone.utc),
        }

        try:
            await self.repository.create_once(record)
        except Exception as exc:
            logger.error(
                "Notification could not be saved",
                extra={
                    "event": "notification_save_failed",
                    "notification_type": notification_type,
                    "exception_type": type(exc).__name__,
                },
            )

    async def list_by_user(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[dict], int]:
        return await self.repository.list_by_user(user_id, page, limit)

    async def unread_count(self, user_id: str) -> int:
        return await self.repository.unread_count_by_user(user_id)

    async def mark_read(
        self,
        notification_id: str,
        user_id: str,
    ) -> bool:
        return await self.repository.mark_read_by_id(notification_id, user_id)

    async def mark_all_read(self, user_id: str) -> int:
        return await self.repository.mark_all_read(user_id)

    async def delete(
        self,
        notification_id: str,
        user_id: str,
    ) -> bool:
        return await self.repository.delete_by_id(notification_id, user_id)
