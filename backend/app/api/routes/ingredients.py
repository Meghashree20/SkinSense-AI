"""Ingredient catalog and authenticated compatibility-check endpoints."""

import logging

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.schemas.ingredient import (
    CompatibilityCheckRequest,
    CompatibilityCheckResponse,
    IngredientInformation,
    IngredientSearchResponse,
)
from app.services.ingredient_compatibility import IngredientCompatibilityService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ingredients", tags=["ingredients"])
ingredient_service = IngredientCompatibilityService()


@router.get("", response_model=IngredientSearchResponse)
async def list_ingredients() -> IngredientSearchResponse:
    try:
        return ingredient_service.list_ingredients()
    except Exception as exc:
        logger.error(
            "Could not load ingredient catalog",
            extra={
                "event": "ingredient_catalog_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Ingredient information is temporarily unavailable",
            status_code=503,
            code="ingredient_catalog_unavailable",
        ) from exc


@router.get("/search", response_model=IngredientSearchResponse)
async def search_ingredients(
    q: str = Query(min_length=1, max_length=100),
) -> IngredientSearchResponse:
    try:
        return ingredient_service.list_ingredients(q)
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not search ingredient catalog",
            extra={
                "event": "ingredient_search_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Ingredient information is temporarily unavailable",
            status_code=503,
            code="ingredient_catalog_unavailable",
        ) from exc


@router.post("/check", response_model=CompatibilityCheckResponse)
async def check_ingredient_compatibility(
    request: CompatibilityCheckRequest,
    current_user: dict = Depends(get_current_user),
) -> CompatibilityCheckResponse:
    try:
        return ingredient_service.check(request.ingredients, current_user)
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not check ingredient compatibility",
            extra={
                "event": "ingredient_compatibility_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Ingredient compatibility is temporarily unavailable",
            status_code=503,
            code="compatibility_unavailable",
        ) from exc


@router.get("/{ingredient_id}", response_model=IngredientInformation)
async def get_ingredient(ingredient_id: str) -> IngredientInformation:
    try:
        return ingredient_service.get_ingredient(ingredient_id)
    except AppError:
        raise
    except Exception as exc:
        logger.error(
            "Could not retrieve ingredient details",
            extra={
                "event": "ingredient_details_failed",
                "exception_type": type(exc).__name__,
            },
        )
        raise AppError(
            message="Ingredient information is temporarily unavailable",
            status_code=503,
            code="ingredient_catalog_unavailable",
        ) from exc
