"""Thread-safe lazy-loading YOLO11n acne inference service."""

import asyncio
import logging
import threading
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


class SkinAnalysisService:
    def __init__(self, model: Any | None = None) -> None:
        self.settings = get_settings()
        self._model = model
        self._model_lock = threading.Lock()
        self._predict_gate = asyncio.Lock()

    def _load_model(self) -> Any:
        if self._model is not None:
            names = getattr(self._model, "names", None)
            if names is not None:
                normalized_names = (
                    {int(key): str(value) for key, value in names.items()}
                    if isinstance(names, dict)
                    else {index: str(value) for index, value in enumerate(names)}
                )
                if normalized_names != {0: "acne"}:
                    raise ValueError(
                        f"Expected a one-class acne model, found {normalized_names}"
                    )
            return self._model

        checkpoint = Path(self.settings.model_checkpoint_path)
        if not checkpoint.is_file():
            logger.error(
                "AI model checkpoint is unavailable",
                extra={"event": "model_checkpoint_missing"},
            )
            raise AppError(
                message="AI model checkpoint is unavailable",
                status_code=503,
                code="model_unavailable",
            )

        try:
            from ultralytics import YOLO

            model = YOLO(str(checkpoint))
            names = model.names
            normalized_names = (
                {int(key): str(value) for key, value in names.items()}
                if isinstance(names, dict)
                else {index: str(value) for index, value in enumerate(names)}
            )
            if normalized_names != {0: "acne"}:
                raise ValueError(
                    f"Expected a one-class acne model, found {normalized_names}"
                )
            self._model = model
            return model
        except AppError:
            raise
        except Exception as exc:
            logger.error(
                "AI model could not be loaded",
                extra={
                    "event": "model_load_failed",
                    "exception_type": type(exc).__name__,
                },
            )
            raise AppError(
                message="AI model could not be loaded",
                status_code=503,
                code="model_load_failed",
            ) from exc

    def _predict(self, image_path: Path) -> dict:
        with self._model_lock:
            return self._predict_locked(image_path)

    def _predict_locked(self, image_path: Path) -> dict:
        if not image_path.is_file():
            raise AppError(
                message="Image file is unavailable",
                status_code=404,
                code="image_not_found",
            )

        model = self._load_model()
        try:
            results = model.predict(
                source=str(image_path),
                imgsz=self.settings.model_image_size,
                conf=self.settings.model_confidence,
                max_det=self.settings.model_max_detections,
                device=self.settings.model_device,
                verbose=False,
            )
        except Exception as exc:
            logger.error(
                "AI inference failed",
                extra={
                    "event": "model_inference_failed",
                    "exception_type": type(exc).__name__,
                },
            )
            raise AppError(
                message="AI inference failed",
                status_code=502,
                code="inference_failed",
            ) from exc

        if not results:
            return {"detections": []}

        detections = []
        boxes = getattr(results[0], "boxes", None)
        names = getattr(results[0], "names", {0: "acne"})
        if boxes is None:
            return {"detections": detections}

        try:
            for box in boxes:
                class_id = int(box.cls.item())
                confidence = float(box.conf.item())
                x1, y1, x2, y2 = [float(value) for value in box.xyxy[0].tolist()]
                class_name = names.get(class_id, "acne")
                if class_name != "acne":
                    continue
                detections.append(
                    {
                        "class": "acne",
                        "confidence": confidence,
                        "bounding_box": {
                            "x1": x1,
                            "y1": y1,
                            "x2": x2,
                            "y2": y2,
                        },
                    }
                )
        except Exception as exc:
            logger.error(
                "AI inference returned invalid results",
                extra={
                    "event": "model_result_invalid",
                    "exception_type": type(exc).__name__,
                },
            )
            raise AppError(
                message="AI inference returned invalid results",
                status_code=502,
                code="inference_failed",
            ) from exc

        return {"detections": detections}

    async def predict(self, image_path: Path) -> dict:
        async with self._predict_gate:
            return await asyncio.to_thread(self._predict, image_path)


skin_analysis_service = SkinAnalysisService()
