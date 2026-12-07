"""Builds per-user progress views from existing analysis and recommendation records."""

import math
from datetime import datetime, timezone
from typing import Any

from app.core.exceptions import AppError
from app.repositories.analysis import AnalysisRepository
from app.repositories.recommendation import RecommendationRepository
from app.schemas.progress import (
    AnalysisComparisonRequest,
    AnalysisComparisonResponse,
    ChartDataItem,
    ComparisonAnalysis,
    ProgressChartResponse,
    ProgressHistoryItem,
    ProgressHistoryResponse,
    ProgressRecommendationReference,
    ProgressSummary,
)

PROGRESS_LIMITATION_NOTICE = (
    "Detection counts and confidence are model observations, not clinical "
    "severity scores or evidence of medical improvement or worsening. Results "
    "can vary with lighting, camera angle, image quality, facial position, "
    "capture conditions, and model limitations."
)


class ProgressService:
    def __init__(
        self,
        analysis_repository: Any | None = None,
        recommendation_repository: Any | None = None,
    ) -> None:
        self.analysis_repository = analysis_repository or AnalysisRepository()
        self.recommendation_repository = (
            recommendation_repository or RecommendationRepository()
        )

    async def history(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> ProgressHistoryResponse:
        records, total = await self.analysis_repository.list_chronologically_by_user(
            user_id,
            page,
            limit,
        )
        records = sorted(records, key=self._sort_key)
        recommendation_records = await self.recommendation_repository.list_by_analysis_ids(
            [record["analysis_id"] for record in records],
            user_id,
        )
        recommendations = {
            record["analysis_id"]: record
            for record in recommendation_records
        }
        total_pages = (total + limit - 1) // limit
        return ProgressHistoryResponse(
            page=page,
            limit=limit,
            total=total,
            total_pages=total_pages,
            items=[
                self._history_item(record, recommendations.get(record["analysis_id"]))
                for record in records
            ],
            limitation_notice=PROGRESS_LIMITATION_NOTICE,
        )

    async def chart_data(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> ProgressChartResponse:
        records, total = await self.analysis_repository.list_chronologically_by_user(
            user_id,
            page,
            limit,
        )
        records = sorted(records, key=self._sort_key)
        return ProgressChartResponse(
            page=page,
            limit=limit,
            total=total,
            total_pages=(total + limit - 1) // limit,
            items=[
                ChartDataItem(
                    analysis_id=record["analysis_id"],
                    timestamp=self._timestamp(record),
                    detection_count=self._count(record),
                    average_confidence=self._average_confidence(record),
                )
                for record in records
            ],
            limitation_notice=PROGRESS_LIMITATION_NOTICE,
        )

    async def summary(self, user_id: str) -> ProgressSummary:
        latest_records, total = await self.analysis_repository.list_by_user(
            user_id,
            page=1,
            limit=2,
        )
        if total == 0:
            return ProgressSummary(
                total_analyses=0,
                first_analysis_date=None,
                latest_analysis_date=None,
                latest_detection_count=None,
                previous_detection_count=None,
                detection_count_change=None,
                percentage_change=None,
                model_comparison_status="unavailable",
                limitation_notice=PROGRESS_LIMITATION_NOTICE,
                notes=["No saved analyses are available for this user."],
            )

        earliest_record = await self.analysis_repository.first_by_user(user_id)
        latest_records = sorted(latest_records, key=self._sort_key, reverse=True)
        latest = latest_records[0]
        previous = latest_records[1] if len(latest_records) > 1 else None
        first_date = self._timestamp(earliest_record) if earliest_record else None
        latest_count = self._count(latest)
        previous_count = self._count(previous) if previous else None
        status_value = "unavailable"
        count_change = None
        percentage_change = None
        notes = [
            "A difference in model detections does not establish a change in skin health."
        ]

        if previous is not None:
            compatible, status_value, compatibility_note = self._model_comparability(
                previous,
                latest,
            )
            if compatibility_note:
                notes.append(compatibility_note)
            if self._model_value(previous, "device") != self._model_value(
                latest,
                "device",
            ):
                notes.append(
                    "Inference devices differ; device-level numerical variation "
                    "may affect model output."
                )
            if compatible:
                if latest_count is not None and previous_count is not None:
                    count_change = latest_count - previous_count
                    if previous_count > 0:
                        percentage_change = count_change / previous_count * 100
                    else:
                        notes.append(
                            "Percentage change is undefined because the previous "
                            "detection count was zero."
                        )
                else:
                    notes.append(
                        "A detection-count change is unavailable because a saved "
                        "count is missing."
                    )
            else:
                status_value = "not_comparable"
        elif latest_count is None:
            notes.append("The latest saved record has no detection count.")

        return ProgressSummary(
            total_analyses=total,
            first_analysis_date=first_date,
            latest_analysis_date=self._timestamp(latest),
            latest_detection_count=latest_count,
            previous_detection_count=previous_count,
            detection_count_change=count_change,
            percentage_change=percentage_change,
            model_comparison_status=status_value,
            limitation_notice=PROGRESS_LIMITATION_NOTICE,
            notes=notes,
        )

    async def compare(
        self,
        request: AnalysisComparisonRequest,
        user_id: str,
    ) -> AnalysisComparisonResponse:
        if request.analysis_id_1 == request.analysis_id_2:
            raise AppError(
                message="Choose two different analysis IDs to compare",
                status_code=422,
                code="identical_analyses",
            )

        first, second = await self._get_owned_pair(
            request.analysis_id_1,
            request.analysis_id_2,
            user_id,
        )
        earlier, later = sorted([first, second], key=self._sort_key)
        compatible, model_status, compatibility_note = self._model_comparability(
            earlier,
            later,
        )
        if not compatible:
            raise AppError(
                message=compatibility_note
                or "Analyses do not have compatible model metadata",
                status_code=409,
                code="incompatible_analyses",
            )

        earlier_count = self._count(earlier)
        later_count = self._count(later)
        count_change = None
        absolute_difference = None
        percentage_change = None
        notes = [
            "Detection-count changes describe model output only; they are not a "
            "medical improvement or worsening score."
        ]
        if earlier_count is not None and later_count is not None:
            count_change = later_count - earlier_count
            absolute_difference = abs(count_change)
            if earlier_count > 0:
                percentage_change = count_change / earlier_count * 100
            else:
                notes.append(
                    "Percentage change is undefined because the earlier "
                    "detection count was zero."
                )
        else:
            notes.append(
                "Detection-count difference is unavailable because a saved count "
                "is missing."
            )
        if compatibility_note:
            notes.append(compatibility_note)

        earlier_confidence = self._average_confidence(earlier)
        later_confidence = self._average_confidence(later)
        confidence_change = (
            later_confidence - earlier_confidence
            if earlier_confidence is not None and later_confidence is not None
            else None
        )
        if confidence_change is None:
            notes.append(
                "Average-confidence change is unavailable because one or both "
                "records lack complete confidence measurements."
            )
        if self._model_value(earlier, "device") != self._model_value(later, "device"):
            notes.append(
                "Inference devices differ; device-level numerical variation may "
                "affect model output."
            )

        earlier_time = self._timestamp(earlier)
        later_time = self._timestamp(later)
        interval = (later_time - earlier_time).total_seconds() / 86400
        return AnalysisComparisonResponse(
            earlier_analysis=self._comparison_item(earlier),
            later_analysis=self._comparison_item(later),
            time_interval_days=interval,
            detection_count_change=count_change,
            absolute_detection_count_difference=absolute_difference,
            percentage_change=percentage_change,
            average_confidence_change=confidence_change,
            model_comparison_status=model_status,
            comparison_available=count_change is not None
            or confidence_change is not None,
            notes=notes,
            limitation_notice=PROGRESS_LIMITATION_NOTICE,
        )

    async def _get_owned_pair(
        self,
        analysis_id_1: str,
        analysis_id_2: str,
        user_id: str,
    ) -> tuple[dict, dict]:
        first = await self.analysis_repository.get_by_id(analysis_id_1, user_id)
        second = await self.analysis_repository.get_by_id(analysis_id_2, user_id)
        if not first or not second:
            raise AppError(
                message="One or both analyses were not found",
                status_code=404,
                code="analysis_not_found",
            )
        return first, second

    def _model_comparability(
        self,
        first: dict,
        second: dict,
    ) -> tuple[bool, str, str | None]:
        first_name = self._model_value(first, "name")
        second_name = self._model_value(second, "name")
        first_version = first.get("model_version")
        second_version = second.get("model_version")
        first_checkpoint = self._model_value(first, "checkpoint")
        second_checkpoint = self._model_value(second, "checkpoint")
        first_threshold = self._model_value(first, "confidence_threshold")
        second_threshold = self._model_value(second, "confidence_threshold")

        if first_name is None or second_name is None or first_name != second_name:
            return (
                False,
                "not_comparable",
                "The analyses use different or missing model names.",
            )
        if (
            first_version is not None
            and second_version is not None
            and first_version != second_version
        ):
            return (
                False,
                "not_comparable",
                "The analyses use different model versions; detection counts were "
                "not compared.",
            )
        if (
            first_threshold is not None
            and second_threshold is not None
            and first_threshold != second_threshold
        ):
            return (
                False,
                "not_comparable",
                "The analyses use different confidence thresholds; detection "
                "counts were not compared.",
            )
        if first_threshold is None or second_threshold is None:
            return (
                False,
                "not_comparable",
                "Confidence-threshold metadata is missing; detection counts were "
                "not compared.",
            )

        if first_version is not None and first_version == second_version:
            return True, "verified_same_version", None

        if (
            first_checkpoint is not None
            and first_checkpoint == second_checkpoint
            and first_threshold == second_threshold
        ):
            return (
                True,
                "model_metadata_unverified",
                "Explicit model-version metadata is missing. The matching model "
                "name, checkpoint label, and confidence threshold do not prove "
                "that the checkpoint weights are identical.",
            )
        return (
            False,
            "not_comparable",
            "The analyses lack matching, verifiable model metadata; detection "
            "counts were not compared.",
        )

    def _history_item(
        self,
        record: dict,
        recommendation: dict | None,
    ) -> ProgressHistoryItem:
        recommendation_reference = None
        if recommendation is not None:
            recommendation_id = recommendation.get("recommendation_id")
            created_at = recommendation.get("created_at")
            if recommendation_id and created_at:
                if isinstance(created_at, datetime):
                    created_at = self._utc_datetime(created_at)
                ingredient_names = [
                    item["name"]
                    for item in recommendation.get("ingredient_recommendations", [])
                    if isinstance(item, dict) and isinstance(item.get("name"), str)
                ]
                recommendation_reference = ProgressRecommendationReference(
                    recommendation_id=str(recommendation_id),
                    analysis_id=record["analysis_id"],
                    created_at=created_at,
                    knowledge_base_version=recommendation.get(
                        "knowledge_base_version"
                    ),
                    ingredient_names=ingredient_names,
                    retrieval_url=(
                        f"/api/recommendations/{record['analysis_id']}"
                    ),
                )
        model = record.get("model")
        model = model if isinstance(model, dict) else {}
        image_id = record.get("image_id")
        return ProgressHistoryItem(
            analysis_id=record["analysis_id"],
            timestamp=self._timestamp(record),
            detection_count=self._count(record),
            average_confidence=self._average_confidence(record),
            model_name=model.get("name"),
            checkpoint=model.get("checkpoint"),
            model_version=record.get("model_version"),
            device=model.get("device"),
            confidence_threshold=model.get("confidence_threshold"),
            image_id=str(image_id) if image_id is not None else None,
            recommendation=recommendation_reference,
        )

    def _comparison_item(self, record: dict) -> ComparisonAnalysis:
        model = record.get("model")
        model = model if isinstance(model, dict) else {}
        image_id = record.get("image_id")
        return ComparisonAnalysis(
            analysis_id=record["analysis_id"],
            timestamp=self._timestamp(record),
            detection_count=self._count(record),
            average_confidence=self._average_confidence(record),
            model_name=model.get("name"),
            checkpoint=model.get("checkpoint"),
            model_version=record.get("model_version"),
            device=model.get("device"),
            confidence_threshold=model.get("confidence_threshold"),
            image_id=str(image_id) if image_id is not None else None,
        )

    @staticmethod
    def _model_value(record: dict, key: str) -> Any:
        model = record.get("model")
        return model.get(key) if isinstance(model, dict) else None

    @staticmethod
    def _count(record: dict | None) -> int | None:
        if record is None:
            return None
        value = record.get("detection_count")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
        return None

    @staticmethod
    def _average_confidence(record: dict) -> float | None:
        detections = record.get("detections")
        if not isinstance(detections, list) or not detections:
            return None
        values = []
        for detection in detections:
            if not isinstance(detection, dict):
                return None
            value = detection.get("confidence")
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)
                or value < 0
                or value > 1
            ):
                return None
            values.append(float(value))
        return math.fsum(values) / len(values)

    @staticmethod
    def _timestamp(record: dict) -> datetime:
        value = record.get("timestamp")
        if not isinstance(value, datetime):
            raise RuntimeError("Analysis record has no valid timestamp")
        return ProgressService._utc_datetime(value)

    @staticmethod
    def _utc_datetime(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @classmethod
    def _sort_key(cls, record: dict) -> tuple[datetime, str]:
        return cls._timestamp(record), str(record.get("analysis_id", ""))
