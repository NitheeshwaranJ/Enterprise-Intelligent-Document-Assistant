
from sentence_transformers import SentenceTransformer


class LocalEmbeddingProvider:

    MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
    VECTOR_DIMENSION = 384

    def __init__(
        self,
        model_name: str = MODEL_NAME,
    ) -> None:

        self.model = SentenceTransformer(model_name)

        actual_dimension = self.model.get_embedding_dimension()

        if actual_dimension != self.VECTOR_DIMENSION:
            raise ValueError(
                f"Expected {self.VECTOR_DIMENSION} dimensions, "
                f"but model returned {actual_dimension}."
            )

    @property
    def dimension(self) -> int:
        return self.VECTOR_DIMENSION

    def embed_texts(
        self,
        texts: list[str],
    ) -> list[list[float]]:

        if not texts:
            return []

        if any(not text.strip() for text in texts):
            raise ValueError(
                "Embedding input cannot contain empty text."
            )

        vectors = self.model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

        return vectors.tolist()

    def embed_query(self, query: str) -> list[float]:

        if not query.strip():
            raise ValueError("Query cannot be empty.")

        return self.embed_texts([query])[0]
