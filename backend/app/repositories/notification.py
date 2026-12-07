"""MongoDB repository for user-owned in-app notifications."""

from typing import Optional

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.exceptions import AppError
from app.db.mongo import mongo


class NotificationRepository:
    @property
    def collection(self):
        if mongo.database is None:
            raise AppError(
                message="Database service is temporarily unavailable",
                status_code=503,
                code="database_unavailable",
            )
        return mongo.database["notifications"]

    @staticmethod
    def _owner_id(user_id: str):
        try:
            return ObjectId(user_id)
        except Exception:
            return user_id

    async def create_once(self, record: dict) -> bool:
        document = dict(record)
        document["user_id"] = self._owner_id(str(record["user_id"]))

        try:
            await self.collection.insert_one(document)
        except DuplicateKeyError:
            existing = await self.collection.find_one(
                {
                    "user_id": document["user_id"],
                    "event_key": document["event_key"],
                },
                {"_id": 1},
            )
            if existing is not None:
                return False
            raise

        return True

    async def list_by_user(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[dict], int]:
        query = {"user_id": self._owner_id(user_id)}
        total = await self.collection.count_documents(query)
        cursor = (
            self.collection.find(query)
            .sort("created_at", DESCENDING)
            .skip((page - 1) * limit)
            .limit(limit)
        )
        return await cursor.to_list(length=limit), total

    async def unread_count_by_user(self, user_id: str) -> int:
        return await self.collection.count_documents(
            {
                "user_id": self._owner_id(user_id),
                "is_read": False,
            }
        )

    async def mark_read_by_id(
        self,
        notification_id: str,
        user_id: str,
    ) -> bool:
        result = await self.collection.update_one(
            {
                "notification_id": notification_id,
                "user_id": self._owner_id(user_id),
            },
            {"$set": {"is_read": True}},
        )
        return result.matched_count == 1

    async def mark_all_read(self, user_id: str) -> int:
        result = await self.collection.update_many(
            {
                "user_id": self._owner_id(user_id),
                "is_read": False,
            },
            {"$set": {"is_read": True}},
        )
        return result.modified_count

    async def delete_by_id(
        self,
        notification_id: str,
        user_id: str,
    ) -> bool:
        result = await self.collection.delete_one(
            {
                "notification_id": notification_id,
                "user_id": self._owner_id(user_id),
            }
        )
        return result.deleted_count == 1
