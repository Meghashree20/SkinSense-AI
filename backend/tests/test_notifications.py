import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from pymongo.errors import PyMongoError

from app.core.dependencies import get_current_user
from app.services.notification import NotificationService

USER_ID = "notification-user"
OTHER_USER_ID = "another-notification-user"
BASE_TIME = datetime(2026, 12, 1, tzinfo=timezone.utc)


def notification_record(
    index,
    *,
    user_id=USER_ID,
    created_at=None,
    is_read=False,
):
    return {
        "notification_id": f"{index:032x}",
        "user_id": user_id,
        "notification_type": "analysis_completed",
        "title": "Skin analysis complete",
        "message": "Your acne analysis is ready to review.",
        "related_analysis_id": f"analysis-{index}",
        "event_key": f"analysis_completed:analysis-{index}",
        "is_read": is_read,
        "created_at": created_at or BASE_TIME + timedelta(minutes=index),
    }


class FakeNotificationRepository:
    def __init__(self):
        self.records = []

    async def create_once(self, record):
        key = (record["user_id"], record["event_key"])
        if any(
            (item["user_id"], item["event_key"]) == key
            for item in self.records
        ):
            return False
        self.records.append(deepcopy(record))
        return True

    async def list_by_user(self, user_id, page, limit):
        records = [
            item for item in self.records if item["user_id"] == user_id
        ]
        records.sort(key=lambda item: item["created_at"], reverse=True)
        start = (page - 1) * limit
        return deepcopy(records[start : start + limit]), len(records)

    async def unread_count_by_user(self, user_id):
        return sum(
            1
            for item in self.records
            if item["user_id"] == user_id and not item["is_read"]
        )

    async def mark_read_by_id(self, notification_id, user_id):
        for item in self.records:
            if (
                item["notification_id"] == notification_id
                and item["user_id"] == user_id
            ):
                item["is_read"] = True
                return True
        return False

    async def mark_all_read(self, user_id):
        updated = 0
        for item in self.records:
            if item["user_id"] == user_id and not item["is_read"]:
                item["is_read"] = True
                updated += 1
        return updated

    async def delete_by_id(self, notification_id, user_id):
        for item in list(self.records):
            if (
                item["notification_id"] == notification_id
                and item["user_id"] == user_id
            ):
                self.records.remove(item)
                return True
        return False


@pytest.fixture
def notification_api_setup(client, monkeypatch):
    import app.api.routes.notifications as notification_routes

    repository = FakeNotificationRepository()
    service = NotificationService(repository)
    monkeypatch.setattr(
        notification_routes,
        "notification_service",
        service,
    )
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": USER_ID,
    }
    yield repository, service
    client.app.dependency_overrides.clear()
    client.app.dependency_overrides.update(previous_overrides)


def test_notification_creation_is_idempotent_by_event():
    repository = FakeNotificationRepository()
    service = NotificationService(repository)

    asyncio.run(service.analysis_completed(USER_ID, "analysis-1"))
    asyncio.run(service.analysis_completed(USER_ID, "analysis-1"))
    asyncio.run(service.recommendations_generated(USER_ID, "analysis-1"))

    assert len(repository.records) == 2
    analysis_notice, recommendation_notice = repository.records
    assert analysis_notice["notification_type"] == "analysis_completed"
    assert analysis_notice["related_analysis_id"] == "analysis-1"
    assert analysis_notice["is_read"] is False
    assert analysis_notice["created_at"].tzinfo == timezone.utc
    assert recommendation_notice["notification_type"] == "recommendations_generated"


def test_notification_write_failure_is_logged_and_not_raised(caplog):
    class FailingRepository:
        async def create_once(self, record):
            raise PyMongoError("mongodb://private-user:private-password@host")

    service = NotificationService(FailingRepository())

    asyncio.run(service.analysis_completed(USER_ID, "analysis-1"))

    assert "Notification could not be saved" in caplog.text
    assert "private-password" not in caplog.text


def test_list_is_paginated_newest_first_and_user_scoped(
    client,
    notification_api_setup,
):
    repository, _ = notification_api_setup
    repository.records.extend([
        notification_record(1),
        notification_record(2, created_at=BASE_TIME + timedelta(days=2)),
        notification_record(3, created_at=BASE_TIME + timedelta(days=1)),
        notification_record(
            4,
            user_id=OTHER_USER_ID,
            created_at=BASE_TIME + timedelta(days=3),
        ),
    ])

    first_page = client.get("/api/notifications?page=1&limit=2")
    second_page = client.get("/api/notifications?page=2&limit=2")

    assert first_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["total_pages"] == 2
    assert [
        item["notification_id"] for item in first_page.json()["items"]
    ] == [f"{2:032x}", f"{3:032x}"]
    assert [
        item["notification_id"] for item in second_page.json()["items"]
    ] == [f"{1:032x}"]
    assert "user_id" not in first_page.json()["items"][0]
    assert "event_key" not in first_page.json()["items"][0]


def test_unread_count_is_user_scoped(client, notification_api_setup):
    repository, _ = notification_api_setup
    repository.records.extend([
        notification_record(1),
        notification_record(2, is_read=True),
        notification_record(3, user_id=OTHER_USER_ID),
    ])

    response = client.get("/api/notifications/unread-count")

    assert response.status_code == 200
    assert response.json()["unread_count"] == 1


def test_naive_mongodb_datetime_is_serialized_as_utc(
    client,
    notification_api_setup,
):
    repository, _ = notification_api_setup
    record = notification_record(1)
    record["created_at"] = datetime(2026, 12, 1, 12, 0)
    repository.records.append(record)

    response = client.get("/api/notifications")

    returned_at = datetime.fromisoformat(
        response.json()["items"][0]["created_at"].replace("Z", "+00:00")
    )
    assert response.status_code == 200
    assert returned_at.utcoffset() == timedelta(0)


def test_mark_read_is_idempotent_and_owner_scoped(
    client,
    notification_api_setup,
):
    repository, _ = notification_api_setup
    record = notification_record(1)
    repository.records.append(record)
    notification_id = record["notification_id"]

    first = client.patch(
        f"/api/notifications/{notification_id}/read",
    )
    second = client.patch(
        f"/api/notifications/{notification_id}/read",
    )
    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": OTHER_USER_ID,
    }
    other_user = client.patch(
        f"/api/notifications/{notification_id}/read",
    )

    assert first.status_code == 200
    assert first.json()["is_read"] is True
    assert second.status_code == 200
    assert other_user.status_code == 404
    assert record["is_read"] is True


def test_mark_all_read_only_updates_current_users_notifications(
    client,
    notification_api_setup,
):
    repository, _ = notification_api_setup
    repository.records.extend([
        notification_record(1),
        notification_record(2),
        notification_record(3, user_id=OTHER_USER_ID),
    ])

    response = client.patch("/api/notifications/read-all")

    assert response.status_code == 200
    assert response.json()["updated_count"] == 2
    assert repository.records[2]["is_read"] is False


def test_delete_is_owner_scoped(client, notification_api_setup):
    repository, _ = notification_api_setup
    own = notification_record(1)
    other = notification_record(2, user_id=OTHER_USER_ID)
    repository.records.extend([own, other])

    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": OTHER_USER_ID,
    }
    denied = client.delete(
        f"/api/notifications/{own['notification_id']}",
    )
    assert denied.status_code == 404

    client.app.dependency_overrides[get_current_user] = lambda: {
        "_id": USER_ID,
    }
    deleted = client.delete(
        f"/api/notifications/{own['notification_id']}",
    )

    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert own not in repository.records
    assert other in repository.records


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/notifications"),
        ("get", "/api/notifications/unread-count"),
        ("patch", "/api/notifications/0123456789abcdef0123456789abcdef/read"),
        ("patch", "/api/notifications/read-all"),
        ("delete", "/api/notifications/0123456789abcdef0123456789abcdef"),
    ],
)
def test_notification_routes_require_authentication(
    client,
    method,
    path,
):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides.pop(get_current_user, None)

    try:
        response = client.request(method, path)
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 401


def test_notification_parameters_are_validated(
    client,
    notification_api_setup,
):
    _ = notification_api_setup
    invalid_page = client.get("/api/notifications?page=0")
    invalid_limit = client.get("/api/notifications?limit=101")
    invalid_id = client.patch("/api/notifications/not-a-uuid/read")

    assert invalid_page.status_code == 422
    assert invalid_limit.status_code == 422
    assert invalid_id.status_code == 422


def test_database_failure_returns_safe_error_for_notification_api(
    client,
    notification_api_setup,
    monkeypatch,
):
    import app.api.routes.notifications as notification_routes

    async def fail(*args, **kwargs):
        raise PyMongoError("mongodb://private-user:private-password@host")

    monkeypatch.setattr(
        notification_routes.notification_service,
        "list_by_user",
        fail,
    )

    response = client.get("/api/notifications")

    assert response.status_code == 503
    assert response.json()["error"] == "database_unavailable"
    assert "private-password" not in response.text
