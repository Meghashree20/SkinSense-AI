"""GET /health and application startup."""

import logging
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient


def test_health_reports_process_and_mongodb(client):
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["api"] == "ok"
    assert body["service"] == "Skin Analysis API"
    assert body["environment"] == "test"
    assert body["mongodb"] in {"connected", "unavailable"}
    if body["mongodb"] == "connected":
        assert body["status"] == "ok"
    else:
        assert body["status"] == "degraded"
    assert "mongodb://" not in response.text


def test_openapi_lists_health(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health" in response.json()["paths"]


def test_cors_allows_configured_frontend_origin(client):
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_does_not_reflect_unknown_origin(client):
    response = client.get("/health", headers={"Origin": "https://unknown.example"})

    assert "access-control-allow-origin" not in response.headers


def test_request_log_uses_route_template_not_resource_id(client, caplog):
    caplog.set_level(logging.INFO, logger="app.request")
    response = client.get("/api/analysis/private-record-id")

    assert response.status_code == 401
    request_records = [
        record
        for record in caplog.records
        if record.name == "app.request" and getattr(record, "event", None) == "api_request"
    ]
    assert request_records
    assert request_records[-1].route == "/api/analysis/{analysis_id}"
    assert "private-record-id" not in caplog.text


def test_index_initialization_failure_aborts_startup_and_closes_database(
    monkeypatch,
    caplog,
):
    import app.main as main_module

    database = type(
        "FailingDatabase",
        (),
        {
            "connect": AsyncMock(return_value=True),
            "ensure_indexes": AsyncMock(
                side_effect=RuntimeError("mongodb://user:secret@host")
            ),
            "disconnect": AsyncMock(),
        },
    )()
    monkeypatch.setattr(main_module, "mongo", database)

    with pytest.raises(RuntimeError):
        with TestClient(main_module.create_app()):
            pass

    database.disconnect.assert_awaited_once()
    assert "secret" not in caplog.text
    assert "mongodb://" not in caplog.text
