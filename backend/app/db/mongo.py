
"""Async MongoDB client. A failed connection does not stop the API process."""

import logging

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class MongoManager:
    """Owns the Motor client for the process lifetime."""

    def __init__(self) -> None:
        self.client: AsyncIOMotorClient | None = None
        self.database: AsyncIOMotorDatabase | None = None

    async def connect(self) -> bool:
        settings = get_settings()

        try:
            self.client = AsyncIOMotorClient(
                settings.mongodb_uri,
                serverSelectionTimeoutMS=settings.mongodb_server_selection_timeout_ms,
            )

            if not await self.ping():
                self.database = None
                logger.warning("MongoDB is unavailable.")
                return False

            self.database = self.client[settings.mongodb_db_name]

            logger.info(
                "MongoDB connected",
                extra={
                    "event": "mongodb_connected",
                    "database": settings.mongodb_db_name,
                },
            )
            return True

        except Exception as exc:
            logger.error(
                "MongoDB connection failed",
                extra={
                    "event": "mongodb_connect_failed",
                    "exception_type": type(exc).__name__,
                },
            )
            self.database = None
            return False

    
    async def ensure_indexes(self) -> None:
        """Create required MongoDB indexes after a successful connection."""

        if self.database is None:
            return

        await self.database["users"].create_index(
            [("email_normalized", ASCENDING)],
            unique=True,
            name="uq_users_email_normalized",
        )

        await self.database["images"].create_index(
            [("filename", ASCENDING)],
            unique=True,
            name="uq_images_filename",
        )

        await self.database["images"].create_index(
            [
                ("user_id", ASCENDING),
                ("uploaded_at", DESCENDING),
            ],
            name="idx_images_user_uploaded_at",
        )

        await self.database["analyses"].create_index(
            [("analysis_id", ASCENDING)],
            unique=True,
            name="uq_analyses_analysis_id",
        )

        await self.database["analyses"].create_index(
            [
                ("user_id", ASCENDING),
                ("timestamp", DESCENDING),
            ],
            name="idx_analyses_user_timestamp",
        )

        await self.database["analyses"].create_index(
            [("image_id", ASCENDING)],
            name="idx_analyses_image_id",
        )

        await self.database["recommendations"].create_index(
            [
                ("user_id", ASCENDING),
                ("analysis_id", ASCENDING),
            ],
            unique=True,
            name="uq_recommendations_user_analysis",
        )

        notifications = self.database["notifications"]
        await notifications.create_index(
            [("notification_id", ASCENDING)],
            unique=True,
            name="uq_notifications_id",
        )
        await notifications.create_index(
            [
                ("user_id", ASCENDING),
                ("event_key", ASCENDING),
            ],
            unique=True,
            name="uq_notifications_user_event",
        )
        await notifications.create_index(
            [
                ("user_id", ASCENDING),
                ("created_at", DESCENDING),
            ],
            name="idx_notifications_user_created_at",
        )
        await notifications.create_index(
            [
                ("user_id", ASCENDING),
                ("is_read", ASCENDING),
            ],
            name="idx_notifications_user_read",
        )

        logger.info("MongoDB indexes ensured")
 

    async def ping(self) -> bool:
        if self.client is None:
            return False

        try:
            await self.client.admin.command("ping")
            return True
        except Exception as exc:
            logger.warning(
                "MongoDB ping failed",
                extra={
                    "event": "mongodb_ping_failed",
                    "exception_type": type(exc).__name__,
                },
            )
            return False

    async def disconnect(self) -> None:
        if self.client is not None:
            self.client.close()

        self.client = None
        self.database = None
        logger.info(
            "MongoDB client closed",
            extra={"event": "mongodb_disconnected"},
        )


mongo = MongoManager()
