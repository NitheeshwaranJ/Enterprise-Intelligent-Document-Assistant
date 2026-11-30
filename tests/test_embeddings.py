import pytest

from app.embeddings.provider import EmbeddingProvider


class FakeEmbeddingProvider:
    @property
    def dimension(self) -> int:
        return 384

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * self.dimension for _ in texts]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


def test_embedding_provider_interface():
    provider: EmbeddingProvider = FakeEmbeddingProvider()

    assert provider.dimension == 384


def test_embed_multiple_texts():
    provider = FakeEmbeddingProvider()

    vectors = provider.embed_texts(["Document one", "Document two"])

    assert len(vectors) == 2
    assert len(vectors[0]) == 384
    assert len(vectors[1]) == 384


def test_embed_query():
    provider = FakeEmbeddingProvider()

    vector = provider.embed_query("What is enterprise RAG?")

    assert len(vector) == 384


def test_empty_text_list():
    provider = FakeEmbeddingProvider()

    assert provider.embed_texts([]) == []


def test_empty_query_is_rejected():
    from app.embeddings.local import LocalEmbeddingProvider

    # Bypass model loading: validation should happen before model inference.
    provider = LocalEmbeddingProvider.__new__(LocalEmbeddingProvider)

    with pytest.raises(ValueError, match="Query cannot be empty"):
        provider.embed_query("")