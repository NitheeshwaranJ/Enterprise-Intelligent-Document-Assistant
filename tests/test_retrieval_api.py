import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user_id
from app.api.routes import retrieval as retrieval_route
from app.main import app
from tests.test_retrieval_isolation import retrieval_dataset


@pytest.fixture
def retrieval_api_client(retrieval_dataset):
    app.dependency_overrides[get_current_user_id] = (
        lambda: retrieval_dataset["owner_a"]
    )

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


class FakeRetrievalService:
    def __init__(self, chunk_id):
        self.chunk_id = chunk_id

    def search(self, **kwargs):
        return [{"chunk_id": self.chunk_id}]


def test_evaluate_endpoint_returns_retrieval_metrics(
    retrieval_api_client,
    retrieval_dataset,
    monkeypatch,
):
    monkeypatch.setattr(
        retrieval_route,
        "retrieval_service",
        FakeRetrievalService(retrieval_dataset["current_chunk"]),
    )

    response = retrieval_api_client.post(
        "/retrieval/evaluate",
        json={
            "query": "annual leave policy",
            "relevant_chunk_ids": [
                retrieval_dataset["current_chunk"]
            ],
            "method": "dense",
            "top_k": 5,
        },
    )

    assert response.status_code == 200

    body = response.json()

    assert body["retrieval_method"] == "dense"
    assert body["query"] == "annual leave policy"
    assert body["metrics"]["precision_at_k"] == pytest.approx(0.2)
    assert body["metrics"]["recall_at_k"] == 1.0
    assert body["metrics"]["mrr"] == 1.0


@pytest.mark.parametrize(
    "chunk_key",
    ["old_chunk", "other_user_chunk"],
)
def test_evaluate_endpoint_rejects_unavailable_chunks(
    retrieval_api_client,
    retrieval_dataset,
    monkeypatch,
    chunk_key,
):
    class UnexpectedRetrievalService:
        def search(self, **kwargs):
            pytest.fail("Retrieval must not run for unavailable chunks.")

    monkeypatch.setattr(
        retrieval_route,
        "retrieval_service",
        UnexpectedRetrievalService(),
    )

    response = retrieval_api_client.post(
        "/retrieval/evaluate",
        json={
            "query": "test query",
            "relevant_chunk_ids": [
                retrieval_dataset[chunk_key]
            ],
            "method": "dense",
            "top_k": 5,
        },
    )

    assert response.status_code == 404
    assert "unavailable" in response.json()["detail"]


def test_evaluate_endpoint_rejects_invalid_chunk_uuid(
    retrieval_api_client,
):
    response = retrieval_api_client.post(
        "/retrieval/evaluate",
        json={
            "query": "test query",
            "relevant_chunk_ids": ["not-a-valid-uuid"],
            "method": "dense",
            "top_k": 5,
        },
    )

    assert response.status_code == 422


def test_evaluate_endpoint_rejects_invalid_top_k(
    retrieval_api_client,
    retrieval_dataset,
):
    response = retrieval_api_client.post(
        "/retrieval/evaluate",
        json={
            "query": "test query",
            "relevant_chunk_ids": [
                retrieval_dataset["current_chunk"]
            ],
            "method": "dense",
            "top_k": 25,
        },
    )

    assert response.status_code == 422
