"""Request and response models for ingredient lookup and compatibility."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IngredientInformation(BaseModel):
    id: str
    knowledge_base_version: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    general_purpose: str
    suitable_skin_types: list[str] = Field(default_factory=list)
    suitability_note: str
    irritation_concerns: list[str] = Field(default_factory=list)
    precautions: list[str] = Field(default_factory=list)
    compatibility_notes: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


class IngredientSearchResponse(BaseModel):
    query: str | None = None
    count: int = Field(ge=0)
    knowledge_base_version: str
    ingredients: list[IngredientInformation]

    model_config = ConfigDict(extra="forbid")


class CompatibilityCheckRequest(BaseModel):
    ingredients: list[str] = Field(min_length=2, max_length=10)

    @field_validator("ingredients")
    @classmethod
    def validate_ingredients(cls, values: list[str]) -> list[str]:
        normalized = [value.strip().casefold() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Ingredient names must not be empty")
        if len(set(normalized)) != len(normalized):
            raise ValueError("Duplicate ingredients are not allowed")
        return [value.strip() for value in values]

    model_config = ConfigDict(extra="forbid")


class SelectedIngredient(IngredientInformation):
    user_restricted: bool = False


class IngredientPairAssessment(BaseModel):
    ingredient_ids: list[str] = Field(min_length=2, max_length=2)
    category: Literal[
        "user_restricted",
        "careful_introduction",
        "formulation_dependent",
        "evidence_limited",
    ]
    title: str
    explanation: str
    source_urls: list[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


class IngredientWarning(BaseModel):
    category: Literal[
        "user_restriction",
        "irritation",
        "profile",
        "sensitive_skin",
        "unmatched_profile_restriction",
        "general",
    ]
    ingredient_id: str | None = None
    message: str

    model_config = ConfigDict(extra="forbid")


class CompatibilityCheckResponse(BaseModel):
    selected_ingredients: list[SelectedIngredient]
    pair_assessments: list[IngredientPairAssessment]
    overall_assessment: Literal[
        "user_restriction",
        "use_caution",
        "formulation_dependent",
        "evidence_limited",
        "not_applicable",
    ]
    profile_skin_type: str | None = None
    irritation_concerns: list[IngredientWarning] = Field(default_factory=list)
    precautions: list[str] = Field(default_factory=list)
    knowledge_base_version: str

    model_config = ConfigDict(extra="forbid")
