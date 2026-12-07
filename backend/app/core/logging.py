"""Process-wide logging. Connection strings are never written to the log."""

import json
import logging
import sys
from datetime import datetime, timezone

_HANDLER_FLAG = "_skin_analysis_handler"
_STRUCTURED_FIELDS = (
    "event",
    "method",
    "route",
    "status_code",
    "duration_ms",
    "error_code",
    "exception_type",
    "notification_type",
    "environment",
    "service_version",
    "database",
)


class StructuredLogFormatter(logging.Formatter):
    """Emit JSON logs without serializing exception messages or request data."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(
            record.created,
            timezone.utc,
        ).isoformat(timespec="milliseconds")
        payload = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for field in _STRUCTURED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        if record.exc_info and record.exc_info[0]:
            payload["exception_type"] = record.exc_info[0].__name__

        return json.dumps(payload, ensure_ascii=True, separators=(",", ":"))


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    root.setLevel(level)

    if not any(getattr(handler, _HANDLER_FLAG, False) for handler in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        setattr(handler, _HANDLER_FLAG, True)
        handler.setFormatter(StructuredLogFormatter())
        root.addHandler(handler)

    for noisy in ("motor", "pymongo", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger("uvicorn.access").disabled = True
