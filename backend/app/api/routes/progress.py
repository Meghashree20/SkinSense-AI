"""Authenticated views over saved skin-analysis progress."""

import logging

from fastapi import APIRouter, Depends, Path, Query

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.schemas.progress import (
    AnalysisComparisonRequest,
    AnalysisComparisonResponse,
    ProgressChartResponse,
    ProgressHistoryResponse,
    ProgressSummary,
)
from app.services.progress import ProgressService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/progress", tags=["progress"])
progress_service = ProgressService()


@router.get("/history", response_model=ProgressHistoryResponse)
async def get_progress_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
) -> ProgressHistoryResponse:
    try:
        return await progress_service.history(
            str(current_user["_id"]),
            page,
            limit,
        )
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not retrieve progress history",
            extra={
                "event": "progress_history_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Progress history is temporarily unavailable",
            status_code=503,
            code="progress_unavailable",
        ) from exc


@router.get(
    "/compare/{analysis_id_1}/{analysis_id_2}",
    response_model=AnalysisComparisonResponse,
)
async def compare_analyses(
    analysis_id_1: str = Path(
        min_length=1,
        max_length=128,
        pattern=r".*\S.*",
    ),
    analysis_id_2: str = Path(
        min_length=1,
        max_length=128,
        pattern=r".*\S.*",
    ),
    current_user: dict = Depends(get_current_user),
) -> AnalysisComparisonResponse:
    try:
        request = AnalysisComparisonRequest(
            analysis_id_1=analysis_id_1,
            analysis_id_2=analysis_id_2,
        )
        return await progress_service.compare(
            request,
            str(current_user["_id"]),
        )
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not compare analyses",
            extra={
                "event": "progress_comparison_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Analysis comparison is temporarily unavailable",
            status_code=503,
            code="progress_unavailable",
        ) from exc


@router.get("/summary", response_model=ProgressSummary)
async def get_progress_summary(
    current_user: dict = Depends(get_current_user),
) -> ProgressSummary:
    try:
        return await progress_service.summary(str(current_user["_id"]))
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not retrieve progress summary",
            extra={
                "event": "progress_summary_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Progress summary is temporarily unavailable",
            status_code=503,
            code="progress_unavailable",
        ) from exc


@router.get("/chart-data", response_model=ProgressChartResponse)
async def get_progress_chart_data(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=100, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
) -> ProgressChartResponse:
    try:
        return await progress_service.chart_data(
            str(current_user["_id"]),
            page,
            limit,
        )
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not retrieve progress chart data",
            extra={
                "event": "progress_chart_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Progress chart data is temporarily unavailable",
            status_code=503,
            code="progress_unavailable",
        ) from exc
