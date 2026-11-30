import pytest

from app.ingestion.exceptions import EmbeddingGenerationError
from app.ingestion.storage import LocalFileStorage
from app.services.ingestion_service import DocumentIngestionService


class WrongDimensionProvider:
    @property
    def dimension(self):
        return 384

    def embed_texts(self, texts):
        return [[0.1] * 100 for _ in texts]

    def embed_query(self, query):
        return [0.1] * 100


def test_rejects_wrong_embedding_dimension(tmp_path):
    service = DocumentIngestionService(
        storage=LocalFileStorage(tmp_path),
        embedding_provider=WrongDimensionProvider(),
    )

    with pytest.raises(
        EmbeddingGenerationError,
        match="incorrect vector dimension",
    ):
        service.prepare("sample.txt", b"Test document")

    # Failed processing must not leave a stored file.
    assert list(tmp_path.iterdir()) == []