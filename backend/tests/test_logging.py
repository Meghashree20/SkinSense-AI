import json
import logging
import sys

from app.core.logging import StructuredLogFormatter


def test_structured_formatter_emits_safe_json_fields():
    record = logging.LogRecord(
        name="app.request",
        level=logging.INFO,
        pathname="middleware.py",
        lineno=12,
        msg="API request completed",
        args=(),
        exc_info=None,
    )
    record.event = "api_request"
    record.method = "GET"
    record.route = "/api/analysis/{analysis_id}"
    record.status_code = 200
    record.duration_ms = 1.5
    record.access_token = "do-not-log-this"
    try:
        raise RuntimeError("mongodb://user:secret@host")
    except RuntimeError:
        record.exc_info = sys.exc_info()

    encoded = StructuredLogFormatter().format(record)
    payload = json.loads(encoded)

    assert payload["event"] == "api_request"
    assert payload["route"] == "/api/analysis/{analysis_id}"
    assert payload["status_code"] == 200
    assert payload["exception_type"] == "RuntimeError"
    assert "secret" not in encoded
    assert "mongodb://" not in encoded
    assert "do-not-log-this" not in encoded
    assert "access_token" not in payload
