from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
import asyncio

import pytest

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.services.ingredient_compatibility import IngredientCompatibilityService
from app.services.recommendation import RecommendationService


class FakeAnalysisRepository:
    def __init__(self, record=None):
        self.record = record or {
            "analysis_id": "analysis-1",
            "user_id": "user-1",
            "condition": "acne",
            "detection_count": 2,
            "detections": [],
            "timestamp": datetime.now(timezone.utc),
        }

    async def get_by_id(self, analysis_id, user_id):
        if (
            analysis_id == self.record["analysis_id"]
            and user_id == self.record["user_id"]
        ):
            return self.record
        return None


class FakeRecommendationRepository:
    def __init__(self):
        self.records = {}

    async def upsert_for_analysis(self, record):
        key = (record["user_id"], record["analysis_id"])
        existing = self.records.get(key)
        document = deepcopy(record)
        if existing:
            document["recommendation_id"] = existing["recommendation_id"]
            document["created_at"] = existing["created_at"]
        else:
            document["_id"] = str(uuid4())
        self.records[key] = document
        return document

    async def get_by_analysis(self, analysis_id, user_id):
        record = self.records.get((user_id, analysis_id))
        return deepcopy(record) if record else None


def make_service(detection_count=2):
    analysis_repository = FakeAnalysisRepository({
        "analysis_id": "analysis-1",
        "user_id": "user-1",
        "condition": "acne",
        "detection_count": detection_count,
        "detections": [],
        "timestamp": datetime.now(timezone.utc),
    })
    recommendations = FakeRecommendationRepository()
    return RecommendationService(
        analysis_repository=analysis_repository,
        recommendation_repository=recommendations,
    ), recommendations


@pytest.mark.parametrize("skin_type", ["oily", "combination", "normal"])
def test_acne_analysis_can_offer_optional_salicylic_information(skin_type):
    service, _ = make_service()
    result = asyncio.run(
        service.generate("analysis-1", "user-1", {"skin_type": skin_type})
    )

    assert result.ai_detected_acne is True
    assert result.detection_count == 2
    assert "not a clinical acne severity score" in result.detection_count_note
    assert [
        item.ingredient_id for item in result.ingredient_recommendations
    ] == ["salicylic_acid"]
    assert result.evening_routine.steps[1].ingredient_id == "salicylic_acid"


def test_no_analysis_detections_gets_basic_routine_only():
    service, _ = make_service(detection_count=0)
    result = asyncio.run(
        service.generate("analysis-1", "user-1", {})
    )

    assert result.ai_detected_acne is False
    assert result.ingredient_recommendations == []
    assert [step.product_type for step in result.morning_routine.steps] == [
        "cleanser",
        "moisturizer",
        "sun_protection",
    ]
    assert [step.product_type for step in result.evening_routine.steps] == [
        "cleanser",
        "moisturizer",
    ]
    assert any("No skin type" in note for note in result.personalization_notes)


@pytest.mark.parametrize("skin_type", ["dry", "sensitive"])
def test_dry_or_sensitive_profile_omits_optional_active(skin_type):
    service, _ = make_service()
    result = __import__("asyncio").run(
        service.generate("analysis-1", "user-1", {"skin_type": skin_type})
    )

    assert result.ingredient_recommendations == []
    assert all(
        step.ingredient_id != "salicylic_acid"
        for step in result.evening_routine.steps
    )


def test_minimal_routine_preference_omits_optional_active():
    service, _ = make_service()
    result = asyncio.run(
        service.generate(
            "analysis-1",
            "user-1",
            {
                "skin_type": "oily",
                "skincare_goals": ["simple routine"],
            },
        )
    )

    assert result.ingredient_recommendations == []
    assert any(
        "respect your stated preference" in note
        for note in result.personalization_notes
    )


@pytest.mark.parametrize(
    "restriction_key",
    ["allergies", "ingredient_restrictions"],
)
def test_declared_salicylic_restriction_never_appears_in_recommendations(
    restriction_key,
):
    service, _ = make_service()
    result = __import__("asyncio").run(
        service.generate(
            "analysis-1",
            "user-1",
            {
                "skin_type": "oily",
                restriction_key: ["I avoid salicylic acid"],
            },
        )
    )

    assert result.ingredient_recommendations == []
    assert "salicylic_acid" in result.excluded_ingredients
    assert all(
        step.ingredient_id != "salicylic_acid"
        for routine in (result.morning_routine, result.evening_routine)
        for step in routine.steps
    )


def test_recommendation_engine_reuses_compatibility_checker():
    class TrackingCompatibilityService(IngredientCompatibilityService):
        def __init__(self):
            super().__init__()
            self.checked_selections = []

        def check(self, values, profile=None):
            self.checked_selections.append(values)
            return super().check(values, profile)

    service, _ = make_service()
    compatibility_service = TrackingCompatibilityService()
    service.compatibility_service = compatibility_service

    result = asyncio.run(
        service.generate("analysis-1", "user-1", {"skin_type": "oily"})
    )

    assert result.ingredient_recommendations[0].ingredient_id == "salicylic_acid"
    assert compatibility_service.checked_selections == [["salicylic_acid"]]


def test_ownership_check_hides_other_users_analysis():
    service, _ = make_service()

    with pytest.raises(AppError) as exc:
        asyncio.run(
            service.generate("analysis-1", "someone-else", {})
        )

    assert exc.value.status_code == 404
    assert exc.value.code == "analysis_not_found"


def test_repeated_generation_updates_existing_record_without_duplicate():
    service, repository = make_service(detection_count=0)
    first = asyncio.run(
        service.generate("analysis-1", "user-1", {"skin_type": "normal"})
    )
    second = asyncio.run(
        service.generate("analysis-1", "user-1", {"skin_type": "sensitive"})
    )

    assert first.recommendation_id == second.recommendation_id
    assert len(repository.records) == 1
    assert second.profile_skin_type == "sensitive"
    assert second.updated_at >= first.updated_at


def test_get_returns_404_when_no_recommendation_is_saved():
    service, _ = make_service()

    with pytest.raises(AppError) as exc:
        asyncio.run(service.get("analysis-1", "user-1"))

    assert exc.value.status_code == 404
    assert exc.value.code == "recommendation_not_found"


def test_get_does_not_return_another_users_recommendation():
    service, _ = make_service(detection_count=0)
    asyncio.run(
        service.generate("analysis-1", "user-1", {})
    )

    with pytest.raises(AppError) as exc:
        asyncio.run(service.get("analysis-1", "someone-else"))

    assert exc.value.status_code == 404


def test_database_failure_is_not_exposed(client, monkeypatch):
    import app.api.routes.recommendations as routes

    notifications = []

    class NotificationSpy:
        async def recommendations_generated(self, user_id, analysis_id):
            notifications.append((user_id, analysis_id))

    async def fail(*args, **kwargs):
        raise RuntimeError("private database detail")

    monkeypatch.setattr(routes.recommendation_service, "generate", fail)
    monkeypatch.setattr(
        routes,
        "notification_service",
        NotificationSpy(),
    )
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": "user-1",
    }

    try:
        response = client.post("/api/recommendations/analysis-1")
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 503
    assert "private database detail" not in response.text
    assert notifications == []


def test_recommendation_endpoints_require_authentication(client):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides.pop(get_current_user, None)

    try:
        response = client.post("/api/recommendations/analysis-1")
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 401


def test_generate_and_retrieve_recommendation_api(client, monkeypatch):
    import app.api.routes.recommendations as routes
    from app.services.notification import NotificationService

    analysis_repository = FakeAnalysisRepository()
    recommendations = FakeRecommendationRepository()
    notifications = []

    class FakeNotificationRepository:
        async def create_once(self, record):
            notifications.append(dict(record))
            return True

    monkeypatch.setattr(
        routes.recommendation_service,
        "analysis_repository",
        analysis_repository,
    )
    monkeypatch.setattr(
        routes.recommendation_service,
        "recommendation_repository",
        recommendations,
    )
    monkeypatch.setattr(
        routes,
        "notification_service",
        NotificationService(FakeNotificationRepository()),
    )
    current_user = {
        "_id": "user-1",
        "skin_type": "oily",
        "skincare_goals": ["simple routine"],
        "allergies": [],
        "ingredient_restrictions": [],
    }
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: current_user

    try:
        generated = client.post("/api/recommendations/analysis-1")
        retrieved = client.get("/api/recommendations/analysis-1")
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert generated.status_code == 200
    assert retrieved.status_code == 200
    assert generated.json()["recommendation_id"] == retrieved.json()["recommendation_id"]
    assert generated.json()["profile_skin_type"] == "oily"
    assert len(recommendations.records) == 1
    assert len(notifications) == 1
    assert notifications[0]["notification_type"] == "recommendations_generated"
    assert notifications[0]["user_id"] == "user-1"
    assert notifications[0]["related_analysis_id"] == "analysis-1"


def test_notification_storage_failure_does_not_fail_recommendation(
    client,
    monkeypatch,
):
    import app.api.routes.recommendations as routes
    from app.services.notification import NotificationService

    class FailingNotificationRepository:
        async def create_once(self, record):
            raise RuntimeError("notification database unavailable")

    service, _ = make_service()
    monkeypatch.setattr(routes, "recommendation_service", service)
    monkeypatch.setattr(
        routes,
        "notification_service",
        NotificationService(FailingNotificationRepository()),
    )
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": "user-1",
        "skin_type": "normal",
    }

    try:
        response = client.post("/api/recommendations/analysis-1")
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 200


def test_invalid_recommendation_path_returns_422(client):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {"_id": "user-1"}

    try:
        response = client.post("/api/recommendations/" + ("x" * 129))
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 422


def test_nonexistent_analysis_id_returns_404_from_api(client, monkeypatch):
    import app.api.routes.recommendations as routes

    service, _ = make_service()
    monkeypatch.setattr(
        routes.recommendation_service,
        "analysis_repository",
        service.analysis_repository,
    )
    monkeypatch.setattr(
        routes.recommendation_service,
        "recommendation_repository",
        FakeRecommendationRepository(),
    )
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {"_id": "user-1"}

    try:
        response = client.post("/api/recommendations/missing")
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 404
    assert response.json()["error"] == "analysis_not_found"
