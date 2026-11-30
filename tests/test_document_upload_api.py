
from uuid import UUID

from sqlalchemy import delete, func, select

from tests.fakes import FakeEmbeddingProvider

from app.api.routes import documents
from app.db.models import (
    Document,
    DocumentVersion,
    DocumentChunk,
)
from app.db.session import get_session_factory
from app.ingestion.storage import LocalFileStorage
from app.services.ingestion_service import DocumentIngestionService


def test_upload_document_endpoint(
    tmp_path,
    monkeypatch,
    authenticated_client,
):
    client, owner_id = authenticated_client

    monkeypatch.setattr(
        documents,
        "ingestion_service",
        DocumentIngestionService(
            storage=LocalFileStorage(tmp_path),
            embedding_provider=FakeEmbeddingProvider(),
        ),
    )

    response = client.post(
        "/documents/upload",
        files={
            "file": (
                "sample.txt",
                b"Hello from EIDA",
                "text/plain",
            )
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["original_filename"] == "sample.txt"
    assert result["total_chunks"] == 1
    assert result["embedded_chunks"] == 1
    assert result["embedding_dimensions"] == 384
    assert result["chunks"][0]["chunk_index"] == 0
    assert result["chunks"][0]["word_count"] == 3
    assert result["chunks"][0]["embedded"] is True

    assert "content" not in result["chunks"][0]
    assert "embedding" not in result["chunks"][0]

    stored_file = tmp_path / result["stored_filename"]
    assert stored_file.exists()

    document_id = UUID(result["document_id"])
    version_id = UUID(result["version_id"])

    factory = get_session_factory()

    try:
        with factory() as db:
            document = db.get(
                Document,
                document_id,
            )

            version = db.get(
                DocumentVersion,
                version_id,
            )

            assert document is not None
            assert document.status == "ready"
            assert document.current_version_id == version_id
            assert document.owner_id == owner_id

            assert version is not None
            assert version.status == "ready"
            assert version.version_number == 1

            chunk_count = db.scalar(
                select(func.count()).select_from(
                    DocumentChunk
                ).where(
                    DocumentChunk.document_version_id
                    == version_id
                )
            )

            assert chunk_count == 1

    finally:
        # Clean up the integration-test document.
        with factory.begin() as db:
            db.execute(
                delete(Document).where(
                    Document.id == document_id
                )
            )

        stored_file.unlink(missing_ok=True)

    # Unsupported file types must still be rejected.
    invalid_response = client.post(
        "/documents/upload",
        files={
            "file": (
                "malware.exe",
                b"content",
                "application/octet-stream",
            )
        },
    )

    assert invalid_response.status_code == 400
