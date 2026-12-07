"""Authenticated personalized skincare guidance endpoints."""

import logging

from fastapi import APIRouter, Depends, Path

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.schemas.recommendation import RecommendationResponse
from app.services.notification import NotificationService
from app.services.recommendation import RecommendationService

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/recommendations",
    tags=["recommendations"],
)
recommendation_service = RecommendationService()
notification_service = NotificationService()


@router.post("/{analysis_id}", response_model=RecommendationResponse)
async def generate_recommendations(
    analysis_id: str = Path(min_length=1, max_length=128),
    current_user: dict = Depends(get_current_user),
) -> RecommendationResponse:
    try:
        recommendation = await recommendation_service.generate(
            analysis_id,
            str(current_user["_id"]),
            current_user,
        )
        await notification_service.recommendations_generated(
            str(current_user["_id"]),
            analysis_id,
        )
        return recommendation
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not generate skincare recommendations",
            extra={
                "event": "recommendation_generation_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Recommendations are temporarily unavailable",
            status_code=503,
            code="recommendation_unavailable",
        ) from exc


@router.get("/{analysis_id}", response_model=RecommendationResponse)
async def get_recommendations(
    analysis_id: str = Path(min_length=1, max_length=128),
    current_user: dict = Depends(get_current_user),
) -> RecommendationResponse:
    try:
        return await recommendation_service.get(
            analysis_id,
            str(current_user["_id"]),
        )
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not retrieve skincare recommendations",
            extra={
                "event": "recommendation_retrieval_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Recommendations are temporarily unavailable",
            status_code=503,
            code="recommendation_unavailable",
        ) from exc
