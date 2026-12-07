"""Deterministic, evidence-bounded ingredient lookup and compatibility checks."""

from itertools import combinations
from app.core.exceptions import AppError
from app.schemas.ingredient import (
    CompatibilityCheckResponse,
    IngredientInformation,
    IngredientPairAssessment,
    IngredientSearchResponse,
    IngredientWarning,
    SelectedIngredient,
)
from app.services.skincare_knowledge import (
    ingredient_aliases,
    load_knowledge_base,
    normalize_name,
    resolve_ingredient,
    restricted_ingredient_ids,
    source_urls,
)


class IngredientCompatibilityService:
    def __init__(self, knowledge_base: dict | None = None) -> None:
        self.knowledge_base = knowledge_base

    def _knowledge(self) -> dict:
        return self.knowledge_base or load_knowledge_base()

    def restricted_ingredient_ids(self, profile: dict | None) -> set[str]:
        return restricted_ingredient_ids(profile or {}, self._knowledge())

    def list_ingredients(self, query: str | None = None) -> IngredientSearchResponse:
        knowledge = self._knowledge()
        ingredients = knowledge["ingredients"]
        if query is not None:
            term = normalize_name(query)
            if not term:
                raise AppError(
                    message="Search query must contain an ingredient name",
                    status_code=422,
                    code="invalid_search_query",
                )
            ingredients = [
                ingredient
                for ingredient in ingredients
                if term
                in normalize_name(
                    " ".join(
                        [
                            ingredient["id"],
                            ingredient["name"],
                            *ingredient.get("aliases", []),
                        ]
                    )
                )
            ]
        return IngredientSearchResponse(
            query=query,
            count=len(ingredients),
            knowledge_base_version=knowledge["version"],
            ingredients=[
                self._ingredient_information(item, knowledge)
                for item in ingredients
            ],
        )

    def get_ingredient(self, ingredient_id: str) -> IngredientInformation:
        knowledge = self._knowledge()
        ingredient = resolve_ingredient(ingredient_id, knowledge)
        if ingredient is None:
            raise AppError(
                message="Ingredient not found",
                status_code=404,
                code="ingredient_not_found",
            )
        return self._ingredient_information(ingredient, knowledge)

    def check(
        self,
        values: list[str],
        profile: dict | None = None,
    ) -> CompatibilityCheckResponse:
        if not values or len(values) > 10:
            raise AppError(
                message="Select between 2 and 10 ingredients",
                status_code=422,
                code="invalid_ingredient_selection",
            )

        knowledge = self._knowledge()
        selected = []
        seen_ids: set[str] = set()
        for value in values:
            ingredient = resolve_ingredient(value, knowledge)
            if ingredient is None:
                raise AppError(
                    message=f"Unknown skincare ingredient: {value}",
                    status_code=422,
                    code="unknown_ingredient",
                )
            if ingredient["id"] in seen_ids:
                raise AppError(
                    message="Duplicate ingredients are not allowed",
                    status_code=422,
                    code="duplicate_ingredient",
                )
            seen_ids.add(ingredient["id"])
            selected.append(ingredient)

        user_profile = profile or {}
        restricted_ids = self.restricted_ingredient_ids(user_profile)
        selected_models = [
            SelectedIngredient(
                **self._ingredient_information(item, knowledge).model_dump(),
                user_restricted=item["id"] in restricted_ids,
            )
            for item in selected
        ]
        warnings = self._warnings(selected, restricted_ids, user_profile)
        rule_map = {
            tuple(sorted(rule["ingredient_ids"])): rule
            for rule in knowledge.get("compatibility_rules", [])
        }
        pairs = [
            self._assess_pair(first, second, rule_map, restricted_ids, knowledge)
            for first, second in combinations(selected, 2)
        ]
        categories = {pair.category for pair in pairs}
        if any(item["id"] in restricted_ids for item in selected):
            overall = "user_restriction"
        elif "careful_introduction" in categories:
            overall = "use_caution"
        elif "formulation_dependent" in categories:
            overall = "formulation_dependent"
        elif pairs:
            overall = "evidence_limited"
        else:
            overall = "not_applicable"

        skin_type = user_profile.get("skin_type")
        if not isinstance(skin_type, str):
            skin_type = None
        return CompatibilityCheckResponse(
            selected_ingredients=selected_models,
            pair_assessments=pairs,
            overall_assessment=overall,
            profile_skin_type=skin_type,
            irritation_concerns=warnings,
            precautions=[
                "Ingredient names alone cannot determine product safety; strength, "
                "formulation, schedule, and individual tolerance matter.",
                "Introduce new products gradually, patch test, and follow each "
                "product label.",
                "Use broad-spectrum sun protection when using exfoliating acids.",
                "If you have a known allergy or a persistent reaction, check the "
                "full ingredient label and seek advice from a qualified professional.",
                knowledge.get(
                    "compatibility_assessment_notice",
                    "Ingredient-name checks cannot guarantee safety.",
                ),
            ],
            knowledge_base_version=knowledge["version"],
        )

    def _assess_pair(
        self,
        first: dict,
        second: dict,
        rule_map: dict,
        restricted_ids: set[str],
        knowledge: dict,
    ) -> IngredientPairAssessment:
        ingredient_ids = sorted([first["id"], second["id"]])
        if any(ingredient_id in restricted_ids for ingredient_id in ingredient_ids):
            return IngredientPairAssessment(
                ingredient_ids=ingredient_ids,
                category="user_restricted",
                title="A selected ingredient matches a declared restriction",
                explanation=(
                    "Your profile indicates an allergy or restriction matching at "
                    "least one selected ingredient. Avoid that ingredient and check "
                    "complete product labels; this tool cannot assess an allergy."
                ),
            )

        rule = rule_map.get(tuple(ingredient_ids))
        if rule is None:
            return IngredientPairAssessment(
                ingredient_ids=ingredient_ids,
                category="evidence_limited",
                title="Compatibility cannot be determined from names alone",
                explanation=(
                    "The knowledge base has no source-backed rule for this pair. "
                    "This is not a guarantee of compatibility or incompatibility."
                ),
            )
        return IngredientPairAssessment(
            ingredient_ids=ingredient_ids,
            category=rule["category"],
            title=rule["title"],
            explanation=rule["explanation"],
            source_urls=self._rule_source_urls(rule, knowledge),
        )

    def _warnings(
        self,
        selected: list[dict],
        restricted_ids: set[str],
        profile: dict,
    ) -> list[IngredientWarning]:
        warnings = []
        for ingredient in selected:
            if ingredient["id"] in restricted_ids:
                warnings.append(
                    IngredientWarning(
                        category="user_restriction",
                        ingredient_id=ingredient["id"],
                        message=(
                            "This ingredient matches a declared allergy or "
                            "restriction. Avoid it and check the full product label."
                        ),
                    )
                )
            for concern in ingredient.get("irritation_concerns", []):
                warnings.append(
                    IngredientWarning(
                        category="irritation",
                        ingredient_id=ingredient["id"],
                        message=concern,
                    )
                )
        skin_type = profile.get("skin_type")
        if isinstance(skin_type, str) and skin_type.strip():
            warnings.append(
                IngredientWarning(
                    category="profile",
                    message=(
                        f"Your skin type is self-reported as {skin_type}. The "
                        "knowledge base does not establish ingredient suitability "
                        "by these skin-type labels."
                    ),
                )
            )
        if isinstance(skin_type, str) and skin_type.casefold() == "sensitive":
            warnings.append(
                IngredientWarning(
                    category="sensitive_skin",
                    message=(
                        "Sensitive skin is user-reported. Consider introducing "
                        "products slowly and stop if persistent irritation occurs."
                    ),
                )
            )

        declared = [
            str(value)
            for key in ("allergies", "ingredient_restrictions")
            for value in (
                profile.get(key) if isinstance(profile.get(key), list) else []
            )
        ]
        known_aliases = {
            alias
            for ingredient in self._knowledge()["ingredients"]
            for alias in ingredient_aliases(ingredient)
        }
        unmatched = [
            restriction
            for restriction in declared
            if not any(
                alias and alias in normalize_name(restriction)
                for alias in known_aliases
            )
        ]
        if unmatched:
            warnings.append(
                IngredientWarning(
                    category="unmatched_profile_restriction",
                    message=(
                        "At least one declared restriction did not match a known "
                        "ingredient name or alias; verify product labels manually."
                    ),
                )
            )
        return warnings

    @staticmethod
    def _ingredient_information(
        ingredient: dict,
        knowledge: dict,
    ) -> IngredientInformation:
        return IngredientInformation(
            id=ingredient["id"],
            knowledge_base_version=knowledge["version"],
            name=ingredient["name"],
            aliases=ingredient.get("aliases", []),
            general_purpose=ingredient["general_purpose"],
            suitable_skin_types=ingredient.get("suitable_skin_types", []),
            suitability_note=ingredient["suitability_note"],
            irritation_concerns=ingredient.get("irritation_concerns", []),
            precautions=ingredient.get("precautions", []),
            compatibility_notes=ingredient.get("compatibility_notes", []),
            source_urls=source_urls(ingredient, knowledge),
        )

    @staticmethod
    def _rule_source_urls(rule: dict, knowledge: dict) -> list[str]:
        sources = {
            source["id"]: source["url"]
            for source in knowledge.get("sources", [])
        }
        return [
            sources[source_id]
            for source_id in rule.get("sources", [])
            if source_id in sources
        ]

