
import json
from uuid import UUID

from fastapi.testclient import TestClient

from app.main import app


def test_request_middleware_returns_request_id():
    client = TestClient(app)

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "X-Request-ID" in response.headers

    request_id = response.headers["X-Request-ID"]
    UUID(request_id)


def test_request_middleware_logs_structured_event(caplog):
    caplog.set_level("INFO", logger="eida.request")

    client = TestClient(app)
    response = client.get("/openapi.json")

    assert response.status_code == 200

    matching_records = [
        record
        for record in caplog.records
        if record.name == "eida.request"
    ]

    assert matching_records

    event = json.loads(matching_records[-1].message)

    assert event["event"] == "http_request"
    assert event["method"] == "GET"
    assert event["route"] == "/openapi.json"
    assert event["status_code"] == 200
    assert event["duration_ms"] >= 0
    UUID(event["request_id"])
