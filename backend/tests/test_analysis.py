import asyncio
from datetime import datetime, timezone
from io import BytesIO
import sys
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image

from app.api.routes.analysis import image_service
from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.services.skin_analysis import SkinAnalysisService


def make_image_bytes(image_format="JPEG", content_type="image/jpeg"):
    buffer = BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buffer, format=image_format)
    return buffer.getvalue()


class FakeImageRepository:
    def __init__(self):
        self.images = []

    async def create_image(self, **kwargs):
        document = {"_id": str(uuid4()), **kwargs}
        self.images.append(document)
        return document

    async def get_by_id(self, image_id, user_id):
        for item in self.images:
            if item["_id"] == image_id and item["user_id"] == user_id:
                return item
        return None

    async def list_by_user(self, user_id, limit=100):
        return [item for item in self.images if item["user_id"] == user_id][:limit]

    async def delete_by_id(self, image_id, user_id):
        return False


class FakeAnalysisRepository:
    def __init__(self):
        self.records = []

    async def create_analysis(self, record):
        document = dict(record)
        document["_id"] = str(uuid4())
        self.records.append(document)
        return document

    async def list_by_user(self, user_id, page, limit):
        owned = [
            record for record in self.records
            if record["user_id"] == user_id
        ]
        owned.sort(key=lambda item: item["timestamp"], reverse=True)
        start = (page - 1) * limit
        return owned[start:start + limit], len(owned)

    async def get_by_id(self, analysis_id, user_id):
        for record in self.records:
            if (
                record["analysis_id"] == analysis_id
                and record["user_id"] == user_id
            ):
                return record
        return None

    async def delete_by_id(self, analysis_id, user_id):
        for record in list(self.records):
            if (
                record["analysis_id"] == analysis_id
                and record["user_id"] == user_id
            ):
                self.records.remove(record)
                return True
        return False


@pytest.fixture
def analysis_api_setup(client, monkeypatch, tmp_path):
    repo = FakeImageRepository()
    monkeypatch.setattr(image_service, "repo", repo)
    monkeypatch.setattr(
        image_service.settings,
        "image_storage_path",
        tmp_path,
    )
    import app.api.routes.analysis as analysis_route
    analysis_repo = FakeAnalysisRepository()
    monkeypatch.setattr(
        analysis_route,
        "analysis_repository",
        analysis_repo,
    )

    current_user = {
        "_id": "analysis-user",
        "name": "Analysis User",
        "email": "analysis@example.com",
    }
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: current_user

    yield repo, current_user, tmp_path

    client.app.dependency_overrides.clear()
    client.app.dependency_overrides.update(previous_overrides)


def test_successful_acne_detection(client, analysis_api_setup, monkeypatch):
    import app.api.routes.analysis as analysis_route

    monkeypatch.setattr(
        analysis_route.skin_analysis_service,
        "predict",
        lambda path: asyncio.sleep(0, result={
            "detections": [{
                "class": "acne",
                "confidence": 0.91,
                "bounding_box": {"x1": 10, "y1": 12, "x2": 20, "y2": 24},
            }]
        }),
    )

    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", make_image_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["condition"] == "acne"
    assert body["detection_count"] == 1
    assert body["detections"][0]["class"] == "acne"
    assert body["detections"][0]["confidence"] == 0.91
    assert body["model"]["name"] == "YOLO11n"
    assert body["model"]["device"] == "cpu"
    assert body["timestamp"]


def test_no_detections(client, analysis_api_setup, monkeypatch):
    import app.api.routes.analysis as analysis_route

    async def no_detections(path):
        return {"detections": []}

    monkeypatch.setattr(
        analysis_route.skin_analysis_service,
        "predict",
        no_detections,
    )

    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", make_image_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json()["detection_count"] == 0
    assert response.json()["detections"] == []


def test_invalid_image_upload(client, analysis_api_setup):
    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", b"not-an-image", "image/jpeg")},
    )

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_image"


def test_unsupported_image_type(client, analysis_api_setup):
    data = make_image_bytes("GIF", "image/gif")
    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.gif", data, "image/gif")},
    )

    assert response.status_code == 415
    assert response.json()["error"] == "unsupported_image_format"


def test_oversized_image(client, analysis_api_setup):
    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", b"x" * (5 * 1024 * 1024 + 1), "image/jpeg")},
    )

    assert response.status_code == 413
    assert response.json()["error"] == "image_too_large"


def test_unauthenticated_request(client, analysis_api_setup):
    client.app.dependency_overrides.pop(get_current_user)

    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", make_image_bytes(), "image/jpeg")},
    )

    assert response.status_code == 401


def test_successful_prediction_is_persisted(client, analysis_api_setup, monkeypatch):
    import app.api.routes.analysis as analysis_route

    notifications = []

    class NotificationSpy:
        async def analysis_completed(self, user_id, analysis_id):
            notifications.append((user_id, analysis_id))

    async def detections(path):
        return {"detections": []}

    monkeypatch.setattr(
        analysis_route.skin_analysis_service,
        "predict",
        detections,
    )
    monkeypatch.setattr(
        analysis_route,
        "notification_service",
        NotificationSpy(),
    )

    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", make_image_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    records = analysis_route.analysis_repository.records
    assert len(records) == 1
    assert records[0]["analysis_id"] == response.json()["analysis_id"]
    assert records[0]["user_id"] == "analysis-user"
    assert records[0]["image_id"]
    assert records[0]["condition"] == "acne"
    assert "detections" in records[0]
    assert notifications == [
        ("analysis-user", response.json()["analysis_id"]),
    ]


def test_database_save_failure_does_not_return_success(
    client,
    analysis_api_setup,
    monkeypatch,
):
    import app.api.routes.analysis as analysis_route

    notifications = []

    class NotificationSpy:
        async def analysis_completed(self, user_id, analysis_id):
            notifications.append((user_id, analysis_id))

    async def detections(path):
        return {"detections": []}

    async def fail_save(record):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(
        analysis_route.skin_analysis_service,
        "predict",
        detections,
    )
    monkeypatch.setattr(
        analysis_route.analysis_repository,
        "create_analysis",
        fail_save,
    )
    monkeypatch.setattr(
        analysis_route,
        "notification_service",
        NotificationSpy(),
    )

    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", make_image_bytes(), "image/jpeg")},
    )

    assert response.status_code == 503
    assert response.json()["error"] == "analysis_save_failed"
    assert notifications == []


def test_notification_storage_failure_does_not_fail_analysis(
    client,
    analysis_api_setup,
    monkeypatch,
):
    import app.api.routes.analysis as analysis_route
    from app.services.notification import NotificationService

    class FailingNotificationRepository:
        async def create_once(self, record):
            raise RuntimeError("notification database unavailable")

    async def detections(path):
        return {"detections": []}

    monkeypatch.setattr(
        analysis_route.skin_analysis_service,
        "predict",
        detections,
    )
    monkeypatch.setattr(
        analysis_route,
        "notification_service",
        NotificationService(FailingNotificationRepository()),
    )

    response = client.post(
        "/api/analysis/predict",
        files={"file": ("face.jpg", make_image_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    assert len(analysis_route.analysis_repository.records) == 1


def test_history_is_paginated_and_owned(client, analysis_api_setup, monkeypatch):
    import app.api.routes.analysis as analysis_route

    now = datetime.now(timezone.utc)
    analysis_route.analysis_repository.records.extend([
        {
            "analysis_id": "own-old",
            "user_id": "analysis-user",
            "image_id": "image-old",
            "condition": "acne",
            "detection_count": 0,
            "detections": [],
            "model": {
                "name": "YOLO11n",
                "checkpoint": "best.pt",
                "device": "cpu",
                "confidence_threshold": 0.25,
            },
            "timestamp": now,
        },
        {
            "analysis_id": "other",
            "user_id": "another-user",
            "image_id": "image-other",
            "condition": "acne",
            "detection_count": 1,
            "detections": [],
            "model": {
                "name": "YOLO11n",
                "checkpoint": "best.pt",
                "device": "cpu",
                "confidence_threshold": 0.25,
            },
            "timestamp": now,
        },
    ])

    response = client.get("/api/analysis/history?page=1&limit=20")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["total_pages"] == 1
    assert [item["analysis_id"] for item in body["items"]] == ["own-old"]


def test_get_other_users_analysis_returns_404(client, analysis_api_setup, monkeypatch):
    import app.api.routes.analysis as analysis_route

    analysis_route.analysis_repository.records.append({
        "analysis_id": "protected",
        "user_id": "another-user",
        "condition": "acne",
        "detection_count": 0,
        "detections": [],
        "model": {
            "name": "YOLO11n",
            "checkpoint": "best.pt",
            "device": "cpu",
            "confidence_threshold": 0.25,
        },
        "timestamp": datetime.now(timezone.utc),
    })

    response = client.get("/api/analysis/protected")

    assert response.status_code == 404


def test_delete_analysis_verifies_ownership(client, analysis_api_setup):
    import app.api.routes.analysis as analysis_route

    analysis_route.analysis_repository.records.append({
        "analysis_id": "own-delete",
        "user_id": "analysis-user",
        "condition": "acne",
        "detection_count": 0,
        "detections": [],
        "model": {
            "name": "YOLO11n",
            "checkpoint": "best.pt",
            "device": "cpu",
            "confidence_threshold": 0.25,
        },
        "timestamp": datetime.now(timezone.utc),
    })

    response = client.delete("/api/analysis/own-delete")

    assert response.status_code == 200
    assert response.json()["deleted"] is True


class FakeLoadFailureModel:
    names = {0: "other"}


class FakeInferenceFailureModel:
    names = {0: "acne"}

    def predict(self, **kwargs):
        raise RuntimeError("simulated inference failure")


def test_model_loading_failure(tmp_path):
    image_path = tmp_path / "face.jpg"
    image_path.write_bytes(make_image_bytes())
    service = SkinAnalysisService(model=None)
    service.settings = SimpleNamespace(
        model_checkpoint_path=tmp_path / "missing.pt",
        model_image_size=640,
        model_confidence=0.25,
        model_max_detections=300,
        model_device="cpu",
    )

    with pytest.raises(AppError) as exc:
        asyncio.run(service.predict(image_path))

    assert exc.value.code == "model_unavailable"
    assert exc.value.status_code == 503


def test_model_class_mismatch(tmp_path):
    image_path = tmp_path / "face.jpg"
    image_path.write_bytes(make_image_bytes())
    service = SkinAnalysisService(model=FakeLoadFailureModel())

    with pytest.raises(ValueError):
        service._load_model()


def test_inference_failure(tmp_path):
    image_path = tmp_path / "face.jpg"
    image_path.write_bytes(make_image_bytes())
    service = SkinAnalysisService(model=FakeInferenceFailureModel())
    service.settings = SimpleNamespace(
        model_image_size=640,
        model_confidence=0.25,
        model_max_detections=300,
        model_device="cpu",
    )

    with pytest.raises(AppError) as exc:
        asyncio.run(service.predict(image_path))

    assert exc.value.code == "inference_failed"
    assert exc.value.status_code == 502


def test_concurrent_predictions_load_model_once_and_serialize_inference(
    tmp_path,
    monkeypatch,
):
    image_path = tmp_path / "face.jpg"
    image_path.write_bytes(make_image_bytes())
    state = {"loads": 0}

    class ConcurrentModel:
        names = {0: "acne"}

        def __init__(self):
            self.active = 0
            self.max_active = 0
            self.calls = 0
            self.guard = threading.Lock()

        def predict(self, **kwargs):
            with self.guard:
                self.active += 1
                self.calls += 1
                self.max_active = max(self.max_active, self.active)
            try:
                time.sleep(0.05)
                return [SimpleNamespace(boxes=[])]
            finally:
                with self.guard:
                    self.active -= 1

    class FakeYOLO:
        def __new__(cls, checkpoint):
            state["loads"] += 1
            return ConcurrentModel()

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeYOLO))
    service = SkinAnalysisService()
    service.settings = SimpleNamespace(
        model_checkpoint_path=image_path,
        model_image_size=640,
        model_confidence=0.25,
        model_max_detections=300,
        model_device="cpu",
    )

    async def run_predictions():
        return await asyncio.gather(
            *(service.predict(image_path) for _ in range(4))
        )

    results = asyncio.run(run_predictions())

    assert len(results) == 4
    assert state["loads"] == 1
    assert service._model.calls == 4
    assert service._model.max_active == 1


def test_actual_checkpoint_loading_and_inference():
    checkpoint = (
        __import__("pathlib").Path(__file__).resolve().parents[2]
        / "ACNE04"
        / "model_outputs"
        / "yolo11n_acne_cpu"
        / "weights"
        / "best.pt"
    )
    image_path = (
        __import__("pathlib").Path(__file__).resolve().parents[2]
        / "ACNE04"
        / "yolo_dataset_v1"
        / "images"
        / "validation"
        / "levle0_1.jpg"
    )

    assert checkpoint.is_file()
    assert image_path.is_file()

    service = SkinAnalysisService(model=None)
    result = asyncio.run(service.predict(image_path))

    assert isinstance(result["detections"], list)
