"""Transparent skincare guidance rules backed by a versioned knowledge base."""

import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.core.exceptions import AppError
from app.repositories.analysis import AnalysisRepository
from app.repositories.recommendation import RecommendationRepository
from app.schemas.recommendation import (
    IngredientRecommendation,
    RecommendationResponse,
    Routine,
    RoutineStep,
)
from app.services.ingredient_compatibility import IngredientCompatibilityService
from app.services.skincare_knowledge import load_knowledge_base

SUPPORTED_SKIN_TYPES = {
    "oily",
    "dry",
    "combination",
    "normal",
    "sensitive",
}


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


class RecommendationService:
    def __init__(
        self,
        analysis_repository: Any | None = None,
        recommendation_repository: Any | None = None,
        knowledge_base: dict | None = None,
        compatibility_service: IngredientCompatibilityService | None = None,
    ) -> None:
        self.analysis_repository = analysis_repository or AnalysisRepository()
        self.recommendation_repository = (
            recommendation_repository or RecommendationRepository()
        )
        self.knowledge_base = knowledge_base
        self.compatibility_service = compatibility_service or (
            IngredientCompatibilityService(knowledge_base=knowledge_base)
        )

    def _knowledge(self) -> dict:
        return self.knowledge_base or load_knowledge_base()

    def _build(self, analysis: dict, profile: dict) -> dict:
        knowledge = self._knowledge()
        ingredients = {
            ingredient["id"]: ingredient
            for ingredient in knowledge["ingredients"]
        }
        sources = {
            source["id"]: source["url"]
            for source in knowledge.get("sources", [])
        }

        restrictions = [
            str(value)
            for key in ("allergies", "ingredient_restrictions")
            for value in (
                profile.get(key)
                if isinstance(profile.get(key), list)
                else []
            )
            if str(value).strip()
        ]
        normalized_restrictions = [_normalize(value) for value in restrictions]
        goals = [
            str(value)
            for value in (
                profile.get("skincare_goals")
                if isinstance(profile.get("skincare_goals"), list)
                else []
            )
        ]
        normalized_goals = [_normalize(value) for value in goals]
        prefers_minimal_routine = any(
            phrase in goal
            for goal in normalized_goals
            for phrase in ("simpleroutine", "minimalroutine", "fewproducts")
        )
        prefers_to_avoid_actives = any(
            phrase in goal
            for goal in normalized_goals
            for phrase in ("avoidactives", "avoidacids", "noactives", "noexfoliant")
        )
        excluded_set = self.compatibility_service.restricted_ingredient_ids(profile)

        raw_skin_type = profile.get("skin_type")
        skin_type = (
            raw_skin_type.casefold()
            if isinstance(raw_skin_type, str)
            and raw_skin_type.casefold() in SUPPORTED_SKIN_TYPES
            else None
        )
        detected_count = int(analysis.get("detection_count", 0))
        acne_detected = detected_count > 0
        notes = []
        if skin_type:
            notes.append(f"Uses your self-reported skin type: {skin_type}.")
        else:
            notes.append(
                "No skin type was available, so guidance stays with a basic routine."
            )
        if profile.get("skincare_goals"):
            notes.append(
                "Your skincare goals are user-reported preferences, not AI findings."
            )
        if profile.get("skin_concerns"):
            notes.append(
                "Skin concerns are user-reported and are not confirmed by the AI model."
            )
        if restrictions:
            notes.append(
                "Declared ingredient restrictions were applied by matching known "
                "ingredient names and aliases; check full product labels."
            )

        ingredient_recommendations = []
        optional_active_id = None
        if (
            acne_detected
            and skin_type in {"oily", "combination", "normal"}
            and not restrictions
            and not prefers_minimal_routine
            and not prefers_to_avoid_actives
            and "salicylic_acid" not in excluded_set
        ):
            entry = ingredients["salicylic_acid"]
            ingredient_recommendations.append(
                IngredientRecommendation(
                    ingredient_id=entry["id"],
                    name=entry["name"],
                    general_purpose=entry["general_purpose"],
                    explanation=(
                        "The model flagged one or more acne-like areas. This is "
                        "optional general ingredient information, not a severity "
                        "assessment or treatment instruction."
                    ),
                    suitable_skin_types=entry.get("suitable_skin_types", []),
                    suitability_note=entry["suitability_note"],
                    precautions=entry["precautions"],
                    compatibility_notes=entry["compatibility_notes"],
                    source_urls=[
                        sources[source_id]
                        for source_id in entry.get("sources", [])
                        if source_id in sources
                    ],
                )
            )
            optional_active_id = entry["id"]
            notes.append(
                "The optional salicylic-acid information is shown because you "
                "reported a skin type other than dry or sensitive; this is not "
                "a clinical suitability assessment."
            )
        elif acne_detected:
            if skin_type in {"dry", "sensitive"}:
                notes.append(
                    "The optional exfoliating active was omitted because you "
                    "reported dry or sensitive skin."
                )
            elif restrictions:
                notes.append(
                    "Optional active ingredients were omitted because restrictions "
                    "or allergies were declared."
                )
            elif prefers_minimal_routine or prefers_to_avoid_actives:
                notes.append(
                    "Optional active ingredients were omitted to respect your "
                    "stated preference for a minimal routine or avoiding actives."
                )
            else:
                notes.append(
                    "No skin type was available, so optional active ingredients "
                    "were omitted."
                )

        compatibility_result = None
        if ingredient_recommendations:
            compatibility_result = self.compatibility_service.check(
                [item.ingredient_id for item in ingredient_recommendations],
                profile,
            )
            ingredient_recommendations = [
                item
                for item in ingredient_recommendations
                if item.ingredient_id not in excluded_set
            ]
            if len(ingredient_recommendations) != len(
                compatibility_result.selected_ingredients
            ):
                optional_active_id = None

        guidance = knowledge["routine_guidance"]
        morning_steps = [
            RoutineStep(
                order=1,
                product_type="cleanser",
                instruction=guidance["cleanser"],
            ),
            RoutineStep(
                order=2,
                product_type="moisturizer",
                instruction=guidance["moisturizer"],
            ),
            RoutineStep(
                order=3,
                product_type="sun_protection",
                instruction=guidance["sun_protection"],
            ),
        ]
        evening_steps = [
            RoutineStep(
                order=1,
                product_type="cleanser",
                instruction=guidance["cleanser"],
            )
        ]
        if optional_active_id:
            evening_steps.append(
                RoutineStep(
                    order=2,
                    product_type="optional_active",
                    ingredient_id=optional_active_id,
                    instruction=(
                        "Optional: if you choose a product with this ingredient, "
                        "follow its label, introduce only one new active at a time, "
                        "and discontinue if persistent irritation occurs."
                    ),
                )
            )
        evening_steps.append(
            RoutineStep(
                order=len(evening_steps) + 1,
                product_type="moisturizer",
                instruction=guidance["moisturizer"],
            )
        )

        now = datetime.now(timezone.utc)
        return {
            "recommendation_id": str(uuid4()),
            "analysis_id": analysis["analysis_id"],
            "analysis_target": "acne",
            "ai_detected_acne": acne_detected,
            "detection_count": detected_count,
            "detection_count_note": (
                "Detection count is the model's count of image regions; it is not "
                "a clinical acne severity score."
            ),
            "profile_skin_type": skin_type,
            "personalization_notes": notes,
            "morning_routine": Routine(steps=morning_steps).model_dump(),
            "evening_routine": Routine(steps=evening_steps).model_dump(),
            "ingredient_recommendations": [
                item.model_dump()
                for item in ingredient_recommendations
            ],
            "excluded_ingredients": sorted(excluded_set),
            "cautions": [
                guidance["patch_testing"],
                knowledge["disclaimer"],
            ]
            + (
                [
                    pair.explanation
                    for pair in compatibility_result.pair_assessments
                    if pair.category != "evidence_limited"
                ]
                if compatibility_result
                else []
            ),
            "knowledge_base_version": knowledge["version"],
            "created_at": now,
            "updated_at": now,
        }

    async def generate(
        self,
        analysis_id: str,
        user_id: str,
        profile: dict,
    ) -> RecommendationResponse:
        analysis = await self.analysis_repository.get_by_id(analysis_id, user_id)
        if not analysis:
            raise AppError(
                message="Analysis not found",
                status_code=404,
                code="analysis_not_found",
            )

        record = self._build(analysis, profile)
        record["user_id"] = user_id
        saved = await self.recommendation_repository.upsert_for_analysis(record)
        return self._response(saved)

    async def get(
        self,
        analysis_id: str,
        user_id: str,
    ) -> RecommendationResponse:
        record = await self.recommendation_repository.get_by_analysis(
            analysis_id,
            user_id,
        )
        if not record:
            raise AppError(
                message="Recommendation not found",
                status_code=404,
                code="recommendation_not_found",
            )
        return self._response(record)

    @staticmethod
    def _response(record: dict) -> RecommendationResponse:
        public_fields = RecommendationResponse.model_fields
        return RecommendationResponse.model_validate(
            {
                key: value
                for key, value in record.items()
                if key in public_fields
            }
        )
