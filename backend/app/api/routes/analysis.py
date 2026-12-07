"""Authenticated YOLO acne analysis route."""

import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Query, UploadFile

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.repositories.analysis import AnalysisRepository
from app.schemas.analysis import (
    AcneDetection,
    AnalysisDeletionResponse,
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    AnalysisResponse,
    ModelInfo,
)
from app.services.image import ImageService
from app.services.notification import NotificationService
from app.services.skin_analysis import skin_analysis_service

router = APIRouter(prefix="/api/analysis", tags=["analysis"])

logger = logging.getLogger(__name__)
image_service = ImageService()
analysis_repository = AnalysisRepository()
notification_service = NotificationService()


def _record_to_response(record: dict) -> AnalysisHistoryItem:
    image_id = record.get("image_id")
    if image_id is not None:
        image_id = str(image_id)
    else:
        image_id = None

    model = record.get("model", {})
    detections = record.get("detections", [])
    return AnalysisHistoryItem(
        analysis_id=record["analysis_id"],
        condition=record.get("condition", "acne"),
        detection_count=record["detection_count"],
        detections=detections,
        model=ModelInfo(
            name=model.get("name", "YOLO11n"),
            checkpoint=model.get("checkpoint", "best.pt"),
            device=model.get("device", "cpu"),
            confidence_threshold=model.get(
                "confidence_threshold",
                0.25,
            ),
        ),
        timestamp=record["timestamp"],
        image_id=image_id,
        model_version=record.get("model_version"),
    )


@router.post("/predict", response_model=AnalysisResponse)
async def predict_acne(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
) -> AnalysisResponse:
    image = await image_service.upload_image(str(current_user["_id"]), file)
    stored = await image_service.get_image(image.id, str(current_user["_id"]))

    result = await skin_analysis_service.predict(stored["file_path"])
    detections = [AcneDetection(**item) for item in result["detections"]]
    timestamp = datetime.now(timezone.utc)
    analysis_id = str(uuid4())
    model_info = ModelInfo(
        checkpoint=Path(
            skin_analysis_service.settings.model_checkpoint_path
        ).name,
        device=skin_analysis_service.settings.model_device,
        confidence_threshold=skin_analysis_service.settings.model_confidence,
    )
    record = {
        "analysis_id": analysis_id,
        "user_id": str(current_user["_id"]),
        "image_id": image.id,
        "condition": "acne",
        "detection_count": len(detections),
        "detections": [
            detection.model_dump(by_alias=True)
            for detection in detections
        ],
        "model": model_info.model_dump(),
        "timestamp": timestamp,
        "model_version": None,
    }

    try:
        await analysis_repository.create_analysis(record)
    except Exception as exc:
        logger.error(
            "Analysis result persistence failed",
            extra={
                "event": "analysis_save_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Analysis result could not be saved",
            status_code=503,
            code="analysis_save_failed",
        ) from exc

    await notification_service.analysis_completed(
        str(current_user["_id"]),
        analysis_id,
    )

    return AnalysisResponse(
        analysis_id=analysis_id,
        detection_count=len(detections),
        detections=detections,
        model=model_info,
        timestamp=timestamp,
    )


@router.get("/history", response_model=AnalysisHistoryResponse)
async def get_analysis_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
) -> AnalysisHistoryResponse:
    records, total = await analysis_repository.list_by_user(
        str(current_user["_id"]),
        page,
        limit,
    )
    total_pages = (total + limit - 1) // limit
    return AnalysisHistoryResponse(
        page=page,
        limit=limit,
        total=total,
        total_pages=total_pages,
        items=[_record_to_response(record) for record in records],
    )


@router.get("/{analysis_id}", response_model=AnalysisHistoryItem)
async def get_analysis(
    analysis_id: str,
    current_user: dict = Depends(get_current_user),
) -> AnalysisHistoryItem:
    record = await analysis_repository.get_by_id(
        analysis_id,
        str(current_user["_id"]),
    )
    if not record:
        raise AppError(
            message="Analysis not found",
            status_code=404,
            code="analysis_not_found",
        )
    return _record_to_response(record)


@router.delete(
    "/{analysis_id}",
    response_model=AnalysisDeletionResponse,
)
async def delete_analysis(
    analysis_id: str,
    current_user: dict = Depends(get_current_user),
) -> AnalysisDeletionResponse:
    deleted = await analysis_repository.delete_by_id(
        analysis_id,
        str(current_user["_id"]),
    )
    if not deleted:
        raise AppError(
            message="Analysis not found",
            status_code=404,
            code="analysis_not_found",
        )
    return AnalysisDeletionResponse(analysis_id=analysis_id)
