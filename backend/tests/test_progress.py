import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.schemas.progress import AnalysisComparisonRequest
from app.services.progress import ProgressService


USER_ID = "progress-user"
BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def analysis_record(
    analysis_id,
    timestamp,
    detection_count,
    *,
    user_id=USER_ID,
    model_version=None,
    checkpoint="best.pt",
    confidence_threshold=0.25,
    device="cpu",
    confidences=None,
):
    confidences = confidences if confidences is not None else [
        0.8 for _ in range(detection_count)
    ]
    return {
        "analysis_id": analysis_id,
        "user_id": user_id,
        "timestamp": timestamp,
        "condition": "acne",
        "detection_count": detection_count,
        "detections": [
            {"class": "acne", "confidence": value}
            for value in confidences
        ],
        "model": {
            "name": "YOLO11n",
            "checkpoint": checkpoint,
            "device": device,
            "confidence_threshold": confidence_threshold,
        },
        "model_version": model_version,
        "image_id": f"image-{analysis_id}",
    }


class FakeAnalysisRepository:
    def __init__(self, records=None):
        self.records = list(records or [])

    async def list_by_user(self, user_id, page, limit):
        owned = [record for record in self.records if record["user_id"] == user_id]
        owned.sort(
            key=lambda record: (record["timestamp"], record["analysis_id"]),
            reverse=True,
        )
        start = (page - 1) * limit
        return deepcopy(owned[start : start + limit]), len(owned)

    async def list_chronologically_by_user(self, user_id, page, limit):
        owned = [record for record in self.records if record["user_id"] == user_id]
        owned.sort(key=lambda record: (record["timestamp"], record["analysis_id"]))
        start = (page - 1) * limit
        return deepcopy(owned[start : start + limit]), len(owned)

    async def first_by_user(self, user_id):
        owned = [record for record in self.records if record["user_id"] == user_id]
        if not owned:
            return None
        return deepcopy(min(
            owned,
            key=lambda record: (record["timestamp"], record["analysis_id"]),
        ))

    async def get_by_id(self, analysis_id, user_id):
        for record in self.records:
            if (
                record["analysis_id"] == analysis_id
                and record["user_id"] == user_id
            ):
                return deepcopy(record)
        return None


class FakeRecommendationRepository:
    def __init__(self, records=None):
        self.records = list(records or [])

    async def list_by_analysis_ids(self, analysis_ids, user_id):
        return deepcopy([
            record
            for record in self.records
            if record["analysis_id"] in analysis_ids
            and record["user_id"] == user_id
        ])


def progress_service(records=None, recommendations=None):
    return ProgressService(
        analysis_repository=FakeAnalysisRepository(records),
        recommendation_repository=FakeRecommendationRepository(recommendations),
    )


@pytest.fixture
def progress_api_setup(client, monkeypatch):
    import app.api.routes.progress as progress_routes

    analysis_repository = FakeAnalysisRepository()
    recommendation_repository = FakeRecommendationRepository()
    monkeypatch.setattr(
        progress_routes.progress_service,
        "analysis_repository",
        analysis_repository,
    )
    monkeypatch.setattr(
        progress_routes.progress_service,
        "recommendation_repository",
        recommendation_repository,
    )
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": USER_ID,
    }
    yield analysis_repository, recommendation_repository
    client.app.dependency_overrides.clear()
    client.app.dependency_overrides.update(previous_overrides)


def test_empty_history_and_summary_return_empty_values(client, progress_api_setup):
    _ = progress_api_setup
    history = client.get("/api/progress/history")
    summary = client.get("/api/progress/summary")

    assert history.status_code == 200
    assert history.json()["items"] == []
    assert history.json()["total"] == 0
    assert summary.status_code == 200
    assert summary.json()["total_analyses"] == 0
    assert summary.json()["first_analysis_date"] is None
    assert summary.json()["latest_detection_count"] is None


def test_history_is_chronological_paginated_and_user_scoped(
    client,
    progress_api_setup,
):
    analysis_repository, _ = progress_api_setup
    analysis_repository.records.extend([
        analysis_record("third", BASE_TIME + timedelta(days=2), 3),
        analysis_record("other", BASE_TIME + timedelta(days=1), 8, user_id="other"),
        analysis_record("first", BASE_TIME, 1),
        analysis_record("second", BASE_TIME + timedelta(days=1), 2),
    ])

    first_page = client.get("/api/progress/history?page=1&limit=2")
    second_page = client.get("/api/progress/history?page=2&limit=2")

    assert first_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["total_pages"] == 2
    assert [item["analysis_id"] for item in first_page.json()["items"]] == [
        "first",
        "second",
    ]
    assert [item["analysis_id"] for item in second_page.json()["items"]] == [
        "third"
    ]
    assert all(item["analysis_id"] != "other" for item in first_page.json()["items"])


def test_history_includes_owned_saved_recommendation_reference_only(
    client,
    progress_api_setup,
):
    analysis_repository, recommendation_repository = progress_api_setup
    analysis_repository.records.append(
        analysis_record("with-rec", BASE_TIME, 1)
    )
    recommendation_repository.records.extend([
        {
            "recommendation_id": "rec-own",
            "analysis_id": "with-rec",
            "user_id": USER_ID,
            "created_at": BASE_TIME + timedelta(hours=1),
            "knowledge_base_version": "1.1.0",
            "ingredient_recommendations": [{"name": "Salicylic acid"}],
        },
        {
            "recommendation_id": "rec-other",
            "analysis_id": "with-rec",
            "user_id": "other",
            "created_at": BASE_TIME,
            "ingredient_recommendations": [{"name": "Private"}],
        },
    ])

    response = client.get("/api/progress/history")

    assert response.status_code == 200
    recommendation = response.json()["items"][0]["recommendation"]
    assert recommendation["recommendation_id"] == "rec-own"
    assert recommendation["ingredient_names"] == ["Salicylic acid"]
    assert recommendation["retrieval_url"] == "/api/recommendations/with-rec"


def test_history_returns_null_recommendation_when_none_was_saved(
    client,
    progress_api_setup,
):
    analysis_repository, _ = progress_api_setup
    analysis_repository.records.append(analysis_record("no-rec", BASE_TIME, 0))

    response = client.get("/api/progress/history")

    assert response.status_code == 200
    assert response.json()["items"][0]["recommendation"] is None


def test_compare_returns_count_percentage_time_and_confidence_changes():
    records = [
        analysis_record(
            "early",
            BASE_TIME,
            4,
            confidences=[0.6, 0.8, 0.7, 0.9],
        ),
        analysis_record(
            "late",
            BASE_TIME + timedelta(days=10),
            2,
            confidences=[0.8, 0.9],
        ),
    ]
    service = progress_service(records)

    result = asyncio.run(
        service.compare(
            AnalysisComparisonRequest(
                analysis_id_1="late",
                analysis_id_2="early",
            ),
            USER_ID,
        )
    )

    assert result.earlier_analysis.analysis_id == "early"
    assert result.later_analysis.analysis_id == "late"
    assert result.detection_count_change == -2
    assert result.absolute_detection_count_difference == 2
    assert result.percentage_change == -50
    assert result.time_interval_days == 10
    assert result.average_confidence_change == pytest.approx(0.1)
    assert result.model_comparison_status == "model_metadata_unverified"


def test_compare_api_returns_saved_analysis_metrics(client, progress_api_setup):
    analysis_repository, _ = progress_api_setup
    analysis_repository.records.extend([
        analysis_record("api-earlier", BASE_TIME, 2),
        analysis_record(
            "api-later",
            BASE_TIME + timedelta(days=4),
            3,
        ),
    ])

    response = client.get(
        "/api/progress/compare/api-earlier/api-later"
    )

    assert response.status_code == 200
    result = response.json()
    assert result["earlier_analysis"]["analysis_id"] == "api-earlier"
    assert result["later_analysis"]["analysis_id"] == "api-later"
    assert result["detection_count_change"] == 1
    assert result["percentage_change"] == 50
    assert result["model_comparison_status"] == "model_metadata_unverified"


def test_summary_api_returns_first_latest_and_detection_change(
    client,
    progress_api_setup,
):
    analysis_repository, _ = progress_api_setup
    analysis_repository.records.extend([
        analysis_record("summary-first", BASE_TIME, 5),
        analysis_record(
            "summary-previous",
            BASE_TIME + timedelta(days=1),
            4,
        ),
        analysis_record(
            "summary-latest",
            BASE_TIME + timedelta(days=2),
            2,
        ),
    ])

    response = client.get("/api/progress/summary")

    assert response.status_code == 200
    result = response.json()
    assert result["total_analyses"] == 3
    assert result["latest_detection_count"] == 2
    assert result["previous_detection_count"] == 4
    assert result["detection_count_change"] == -2
    assert result["percentage_change"] == -50


def test_zero_baseline_has_no_percentage_change():
    service = progress_service([
        analysis_record("zero", BASE_TIME, 0),
        analysis_record("later", BASE_TIME + timedelta(days=1), 2),
    ])

    result = asyncio.run(
        service.compare(
            AnalysisComparisonRequest(
                analysis_id_1="zero",
                analysis_id_2="later",
            ),
            USER_ID,
        )
    )

    assert result.detection_count_change == 2
    assert result.absolute_detection_count_difference == 2
    assert result.percentage_change is None
    assert any("zero" in note for note in result.notes)


def test_identical_analysis_ids_are_rejected():
    service = progress_service([
        analysis_record("same", BASE_TIME, 1),
    ])

    with pytest.raises(AppError) as exc:
        asyncio.run(
            service.compare(
                AnalysisComparisonRequest(
                    analysis_id_1="same",
                    analysis_id_2="same",
                ),
                USER_ID,
            )
        )

    assert exc.value.status_code == 422
    assert exc.value.code == "identical_analyses"


def test_comparison_request_rejects_blank_analysis_ids():
    with pytest.raises(ValueError):
        AnalysisComparisonRequest(
            analysis_id_1="   ",
            analysis_id_2="valid",
        )


@pytest.mark.parametrize(
    ("analysis_id_1", "analysis_id_2"),
    [("missing", "later"), ("other-user-record", "later")],
)
def test_missing_or_unowned_analysis_returns_same_not_found(
    analysis_id_1,
    analysis_id_2,
):
    service = progress_service([
        analysis_record("later", BASE_TIME + timedelta(days=1), 1),
        analysis_record(
            "other-user-record",
            BASE_TIME,
            2,
            user_id="other",
        ),
    ])

    with pytest.raises(AppError) as exc:
        asyncio.run(
            service.compare(
                AnalysisComparisonRequest(
                    analysis_id_1=analysis_id_1,
                    analysis_id_2=analysis_id_2,
                ),
                USER_ID,
            )
        )

    assert exc.value.status_code == 404
    assert exc.value.code == "analysis_not_found"


def test_different_model_versions_are_rejected_without_comparing_counts():
    service = progress_service([
        analysis_record("v1", BASE_TIME, 4, model_version="v1"),
        analysis_record(
            "v2",
            BASE_TIME + timedelta(days=1),
            1,
            model_version="v2",
        ),
    ])

    with pytest.raises(AppError) as exc:
        asyncio.run(
            service.compare(
                AnalysisComparisonRequest(
                    analysis_id_1="v1",
                    analysis_id_2="v2",
                ),
                USER_ID,
            )
        )

    assert exc.value.status_code == 409
    assert "different model versions" in exc.value.message


def test_different_confidence_thresholds_are_not_compared():
    service = progress_service([
        analysis_record("threshold-1", BASE_TIME, 4, model_version="v1"),
        analysis_record(
            "threshold-2",
            BASE_TIME + timedelta(days=1),
            2,
            model_version="v1",
            confidence_threshold=0.5,
        ),
    ])

    with pytest.raises(AppError) as exc:
        asyncio.run(
            service.compare(
                AnalysisComparisonRequest(
                    analysis_id_1="threshold-1",
                    analysis_id_2="threshold-2",
                ),
                USER_ID,
            )
        )

    assert exc.value.status_code == 409


def test_missing_threshold_metadata_is_not_compared():
    service = progress_service([
        analysis_record(
            "threshold-missing-1",
            BASE_TIME,
            4,
            confidence_threshold=None,
        ),
        analysis_record(
            "threshold-missing-2",
            BASE_TIME + timedelta(days=1),
            2,
            confidence_threshold=None,
        ),
    ])

    with pytest.raises(AppError) as exc:
        asyncio.run(
            service.compare(
                AnalysisComparisonRequest(
                    analysis_id_1="threshold-missing-1",
                    analysis_id_2="threshold-missing-2",
                ),
                USER_ID,
            )
        )

    assert exc.value.status_code == 409
    assert "confidence-threshold metadata is missing" in exc.value.message.casefold()


def test_missing_confidence_values_are_not_fabricated():
    first = analysis_record("first", BASE_TIME, 1)
    second = analysis_record(
        "second",
        BASE_TIME + timedelta(days=1),
        1,
        confidences=[],
    )
    second["detections"] = [{"class": "acne"}]

    result = __import__("asyncio").run(
        progress_service([first, second]).compare(
            AnalysisComparisonRequest(
                analysis_id_1="first",
                analysis_id_2="second",
            ),
            USER_ID,
        )
    )

    assert result.average_confidence_change is None
    assert result.comparison_available is True
    assert any("confidence" in note for note in result.notes)


def test_summary_uses_real_first_latest_and_previous_analysis():
    service = progress_service([
        analysis_record("first", BASE_TIME, 5),
        analysis_record("previous", BASE_TIME + timedelta(days=1), 4),
        analysis_record("latest", BASE_TIME + timedelta(days=2), 2),
    ])

    result = asyncio.run(service.summary(USER_ID))

    assert result.total_analyses == 3
    assert result.first_analysis_date == BASE_TIME
    assert result.latest_analysis_date == BASE_TIME + timedelta(days=2)
    assert result.latest_detection_count == 2
    assert result.previous_detection_count == 4
    assert result.detection_count_change == -2
    assert result.percentage_change == -50


def test_summary_handles_zero_previous_count():
    service = progress_service([
        analysis_record("previous", BASE_TIME, 0),
        analysis_record("latest", BASE_TIME + timedelta(days=1), 2),
    ])

    result = asyncio.run(service.summary(USER_ID))

    assert result.detection_count_change == 2
    assert result.percentage_change is None


def test_summary_does_not_compare_different_model_versions():
    service = progress_service([
        analysis_record("v1", BASE_TIME, 4, model_version="v1"),
        analysis_record(
            "v2",
            BASE_TIME + timedelta(days=1),
            1,
            model_version="v2",
        ),
    ])

    result = asyncio.run(service.summary(USER_ID))

    assert result.model_comparison_status == "not_comparable"
    assert result.detection_count_change is None
    assert result.percentage_change is None
    assert any("different model versions" in note for note in result.notes)


def test_chart_data_is_chronological_and_preserves_missing_confidence(
    client,
    progress_api_setup,
):
    analysis_repository, _ = progress_api_setup
    missing_confidence = analysis_record(
        "chart-second",
        BASE_TIME + timedelta(days=1),
        1,
    )
    missing_confidence["detections"] = [{"class": "acne"}]
    analysis_repository.records.extend([
        analysis_record("chart-later", BASE_TIME + timedelta(days=2), 2),
        missing_confidence,
        analysis_record("chart-first", BASE_TIME, 0),
    ])

    response = client.get("/api/progress/chart-data")

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["analysis_id"] for item in items] == [
        "chart-first",
        "chart-second",
        "chart-later",
    ]
    assert items[0]["average_confidence"] is None
    assert items[1]["average_confidence"] is None
    assert items[0]["detection_count"] == 0


@pytest.mark.parametrize(
    "path",
    [
        "/api/progress/history",
        "/api/progress/summary",
        "/api/progress/chart-data",
        "/api/progress/compare/a/b",
    ],
)
def test_progress_endpoints_require_authentication(client, path):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides.pop(get_current_user, None)

    try:
        response = client.get(path)
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "url",
    [
        "/api/progress/history?page=0",
        "/api/progress/history?limit=101",
        "/api/progress/chart-data?page=0",
        "/api/progress/compare/%20/b",
    ],
)
def test_progress_pagination_inputs_are_validated(
    client,
    request,
    url,
):
    request.getfixturevalue("progress_api_setup")
    assert client.get(url).status_code == 422


def test_progress_database_errors_are_not_exposed(client, request, monkeypatch):
    import app.api.routes.progress as progress_routes

    request.getfixturevalue("progress_api_setup")

    monkeypatch.setattr(
        progress_routes.progress_service.analysis_repository,
        "list_chronologically_by_user",
        AsyncMock(side_effect=RuntimeError("private database detail")),
    )

    response = client.get("/api/progress/history")

    assert response.status_code == 503
    assert "private database detail" not in response.text


def test_analysis_repository_has_no_user_data_crossing_in_fake():
    repository = FakeAnalysisRepository([
        analysis_record("owned", BASE_TIME, 1),
        analysis_record("private", BASE_TIME, 1, user_id="different-user"),
    ])

    records, total = asyncio.run(
        repository.list_chronologically_by_user(USER_ID, 1, 10)
    )

    assert total == 1
    assert [record["analysis_id"] for record in records] == ["owned"]
