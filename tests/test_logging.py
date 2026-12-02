import json
import logging

from uptime_monitor.logging_setup import JsonFormatter, correlation_id_var


def test_formatter_redacts_sensitive_fields_and_adds_correlation_id() -> None:
    record = logging.makeLogRecord(
        {
            "msg": "login",
            "levelno": logging.INFO,
            "levelname": "INFO",
            "name": "test",
            "fields": {"password": "hunter2", "Authorization": "Bearer abc", "path": "/auth/login"},
        }
    )
    token = correlation_id_var.set("abc123")
    try:
        data = json.loads(JsonFormatter().format(record))
    finally:
        correlation_id_var.reset(token)

    assert data["fields"] == {"password": "***", "Authorization": "***", "path": "/auth/login"}
    assert data["correlation_id"] == "abc123"
    assert "hunter2" not in json.dumps(data)
