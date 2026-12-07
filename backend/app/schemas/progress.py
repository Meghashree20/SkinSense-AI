"""Schemas for user-owned skin-analysis progress views."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AnalysisComparisonRequest(BaseModel):
    analysis_id_1: str = Field(min_length=1, max_length=128)
    analysis_id_2: str = Field(min_length=1, max_length=128)

    @field_validator("analysis_id_1", "analysis_id_2")
    @classmethod
    def validate_analysis_ids(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Analysis IDs must not be blank")
        return value

    model_config = ConfigDict(extra="forbid")


class ProgressRecommendationReference(BaseModel):
    recommendation_id: str
    analysis_id: str
    created_at: datetime
    knowledge_base_version: str | None = None
    ingredient_names: list[str] = Field(default_factory=list)
    retrieval_url: str

    model_config = ConfigDict(extra="forbid")


class ProgressHistoryItem(BaseModel):
    analysis_id: str
    timestamp: datetime
    detection_count: int | None = Field(default=None, ge=0)
    average_confidence: float | None = Field(default=None, ge=0, le=1)
    model_name: str | None = None
    checkpoint: str | None = None
    model_version: str | None = None
    device: str | None = None
    confidence_threshold: float | None = Field(default=None, ge=0, le=1)
    image_id: str | None = None
    recommendation: ProgressRecommendationReference | None = None

    model_config = ConfigDict(extra="forbid")


class ProgressHistoryResponse(BaseModel):
    success: Literal[True] = True
    page: int = Field(ge=1)
    limit: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    items: list[ProgressHistoryItem]
    limitation_notice: str

    model_config = ConfigDict(extra="forbid")


class ProgressSummary(BaseModel):
    success: Literal[True] = True
    total_analyses: int = Field(ge=0)
    first_analysis_date: datetime | None = None
    latest_analysis_date: datetime | None = None
    latest_detection_count: int | None = Field(default=None, ge=0)
    previous_detection_count: int | None = Field(default=None, ge=0)
    detection_count_change: int | None = None
    percentage_change: float | None = None
    model_comparison_status: Literal[
        "verified_same_version",
        "model_metadata_unverified",
        "unavailable",
        "not_comparable",
    ]
    limitation_notice: str
    notes: list[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


class ChartDataItem(BaseModel):
    analysis_id: str
    timestamp: datetime
    detection_count: int | None = Field(default=None, ge=0)
    average_confidence: float | None = Field(default=None, ge=0, le=1)

    model_config = ConfigDict(extra="forbid")


class ProgressChartResponse(BaseModel):
    success: Literal[True] = True
    page: int = Field(ge=1)
    limit: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    items: list[ChartDataItem]
    limitation_notice: str

    model_config = ConfigDict(extra="forbid")


class ComparisonAnalysis(BaseModel):
    analysis_id: str
    timestamp: datetime
    detection_count: int | None = Field(default=None, ge=0)
    average_confidence: float | None = Field(default=None, ge=0, le=1)
    model_name: str | None = None
    checkpoint: str | None = None
    model_version: str | None = None
    device: str | None = None
    confidence_threshold: float | None = Field(default=None, ge=0, le=1)
    image_id: str | None = None

    model_config = ConfigDict(extra="forbid")


class AnalysisComparisonResponse(BaseModel):
    success: Literal[True] = True
    earlier_analysis: ComparisonAnalysis
    later_analysis: ComparisonAnalysis
    time_interval_days: float = Field(ge=0)
    detection_count_change: int | None = None
    absolute_detection_count_difference: int | None = Field(default=None, ge=0)
    percentage_change: float | None = None
    average_confidence_change: float | None = Field(default=None, ge=-1, le=1)
    model_comparison_status: Literal[
        "verified_same_version",
        "model_metadata_unverified",
    ]
    comparison_available: bool
    notes: list[str] = Field(default_factory=list)
    limitation_notice: str

    model_config = ConfigDict(extra="forbid")
