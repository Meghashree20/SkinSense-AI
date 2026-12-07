"""Schemas for YOLO acne analysis responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BoundingBox(BaseModel):
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float = Field(ge=0)
    y2: float = Field(ge=0)


class AcneDetection(BaseModel):
    class_name: Literal["acne"] = Field(default="acne", alias="class")
    confidence: float = Field(ge=0, le=1)
    bounding_box: BoundingBox
    model_config = ConfigDict(populate_by_name=True)


class ModelInfo(BaseModel):
    name: Literal["YOLO11n"] = "YOLO11n"
    checkpoint: str
    device: str
    confidence_threshold: float = Field(ge=0, le=1)


class AnalysisResponse(BaseModel):
    success: bool = True
    analysis_id: str
    condition: Literal["acne"] = "acne"
    detection_count: int = Field(ge=0)
    detections: list[AcneDetection]
    model: ModelInfo
    timestamp: datetime

    model_config = ConfigDict(extra="forbid")


class AnalysisHistoryItem(AnalysisResponse):
    image_id: str | None = None
    model_version: str | None = None


class AnalysisHistoryResponse(BaseModel):
    success: Literal[True] = True
    page: int = Field(ge=1)
    limit: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    items: list[AnalysisHistoryItem]

    model_config = ConfigDict(extra="forbid")


class AnalysisDeletionResponse(BaseModel):
    success: Literal[True] = True
    analysis_id: str
    deleted: Literal[True] = True
