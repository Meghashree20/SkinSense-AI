"""MongoDB repository for generated skincare recommendations."""

from typing import Optional

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.exceptions import AppError
from app.db.mongo import mongo


class RecommendationRepository:
    @property
    def collection(self):
        if mongo.database is None:
            raise AppError(
                message="Database service is temporarily unavailable",
                status_code=503,
                code="database_unavailable",
            )
        return mongo.database["recommendations"]

    @staticmethod
    def _owner_id(user_id: str):
        try:
            return ObjectId(user_id)
        except Exception:
            return user_id

    async def upsert_for_analysis(self, record: dict) -> dict:
        user_id = self._owner_id(str(record["user_id"]))
        query = {
            "user_id": user_id,
            "analysis_id": record["analysis_id"],
        }
        fields = {
            key: value
            for key, value in record.items()
            if key not in {"recommendation_id", "created_at", "user_id"}
        }
        try:
            result = await self.collection.find_one_and_update(
                query,
                {
                    "$set": fields,
                    "$setOnInsert": {
                        "user_id": user_id,
                        "recommendation_id": record["recommendation_id"],
                        "created_at": record["created_at"],
                    },
                },
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            result = await self.collection.find_one_and_update(
                query,
                {"$set": fields},
                upsert=False,
                return_document=ReturnDocument.AFTER,
            )
        if result is None:
            raise RuntimeError("MongoDB did not return the saved recommendation")
        return result

    async def get_by_analysis(
        self,
        analysis_id: str,
        user_id: str,
    ) -> Optional[dict]:
        return await self.collection.find_one(
            {
                "analysis_id": analysis_id,
                "user_id": self._owner_id(user_id),
            }
        )

    async def list_by_analysis_ids(
        self,
        analysis_ids: list[str],
        user_id: str,
    ) -> list[dict]:
        if not analysis_ids:
            return []
        cursor = self.collection.find(
            {
                "analysis_id": {"$in": analysis_ids},
                "user_id": self._owner_id(user_id),
            }
        )
        return await cursor.to_list(length=len(analysis_ids))
