"""MongoDB repository for persisted skin analysis records."""

from typing import Optional

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING

from app.core.exceptions import AppError
from app.db.mongo import mongo


class AnalysisRepository:
    @property
    def collection(self):
        if mongo.database is None:
            raise AppError(
                message="Database service is temporarily unavailable",
                status_code=503,
                code="database_unavailable",
            )
        return mongo.database["analyses"]

    @staticmethod
    def _object_id(value: str) -> Optional[ObjectId]:
        try:
            return ObjectId(value)
        except Exception:
            return None

    async def create_analysis(self, record: dict) -> dict:
        document = dict(record)
        document["user_id"] = self._object_id(str(record["user_id"])) or record["user_id"]

        image_id = record.get("image_id")
        if image_id:
            document["image_id"] = self._object_id(str(image_id)) or image_id

        result = await self.collection.insert_one(document)
        document["_id"] = result.inserted_id
        return document

    async def list_by_user(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[dict], int]:
        return await self._list_by_user(user_id, page, limit, DESCENDING)

    async def list_chronologically_by_user(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[dict], int]:
        return await self._list_by_user(user_id, page, limit, ASCENDING)

    async def first_by_user(self, user_id: str) -> Optional[dict]:
        owner_id = self._object_id(user_id) or user_id
        return await self.collection.find_one(
            {"user_id": owner_id},
            sort=[("timestamp", ASCENDING)],
        )

    async def _list_by_user(
        self,
        user_id: str,
        page: int,
        limit: int,
        sort_direction: int,
    ) -> tuple[list[dict], int]:
        owner_id = self._object_id(user_id) or user_id
        query = {"user_id": owner_id}
        total = await self.collection.count_documents(query)
        cursor = (
            self.collection.find(query)
            .sort("timestamp", sort_direction)
            .skip((page - 1) * limit)
            .limit(limit)
        )
        records = await cursor.to_list(length=limit)
        return records, total

    async def get_by_id(self, analysis_id: str, user_id: str) -> Optional[dict]:
        owner_id = self._object_id(user_id) or user_id
        return await self.collection.find_one(
            {"analysis_id": analysis_id, "user_id": owner_id}
        )

    async def delete_by_id(self, analysis_id: str, user_id: str) -> bool:
        owner_id = self._object_id(user_id) or user_id
        result = await self.collection.delete_one(
            {"analysis_id": analysis_id, "user_id": owner_id}
        )
        return result.deleted_count == 1
