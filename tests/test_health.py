
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_check_returns_success():
    response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "ok",
        "service": "enterprise-rag-assistant",
    }


def test_readiness_check_returns_ready():
    response = client.get("/health/ready")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["database"] == "connected"
    assert data["vector_extension"] == "enabled"
