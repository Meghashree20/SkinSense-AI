"""Schemas for conservative, rule-based skincare guidance."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class IngredientRecommendation(BaseModel):
    ingredient_id: str
    name: str
    general_purpose: str
    explanation: str
    suitable_skin_types: list[str] = Field(default_factory=list)
    suitability_note: str
    precautions: list[str]
    compatibility_notes: list[str]
    source_urls: list[str]

    model_config = ConfigDict(extra="forbid")


class RoutineStep(BaseModel):
    order: int = Field(ge=1)
    product_type: Literal[
        "cleanser", "moisturizer", "sun_protection", "optional_active"
    ]
    instruction: str
    ingredient_id: str | None = None

    model_config = ConfigDict(extra="forbid")


class Routine(BaseModel):
    steps: list[RoutineStep]

    model_config = ConfigDict(extra="forbid")


class RecommendationResponse(BaseModel):
    recommendation_id: str
    analysis_id: str
    analysis_target: Literal["acne"] = "acne"
    ai_detected_acne: bool
    detection_count: int = Field(ge=0)
    detection_count_note: str
    profile_skin_type: str | None = None
    personalization_notes: list[str] = Field(default_factory=list)
    morning_routine: Routine
    evening_routine: Routine
    ingredient_recommendations: list[IngredientRecommendation]
    excluded_ingredients: list[str]
    cautions: list[str]
    knowledge_base_version: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(extra="forbid")
