
from math import isfinite
from uuid import UUID

from app.core.observability import observe_operation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentChunk, DocumentVersion
from app.embeddings.local import LocalEmbeddingProvider
from app.embeddings.provider import EmbeddingProvider
from app.ingestion.exceptions import EmbeddingGenerationError


class RetrievalService:
    def __init__(
        self,
        embedding_provider: EmbeddingProvider | None = None,
        rrf_k: int = 60,
        candidate_multiplier: int = 4,
    ) -> None:
        if rrf_k < 1:
            raise ValueError("rrf_k must be positive.")

        if candidate_multiplier < 1:
            raise ValueError(
                "candidate_multiplier must be positive."
            )

        self.embedding_provider = embedding_provider
        self.rrf_k = rrf_k
        self.candidate_multiplier = candidate_multiplier

    def _get_embedding_provider(self) -> EmbeddingProvider:
        if self.embedding_provider is None:
            self.embedding_provider = LocalEmbeddingProvider()

        return self.embedding_provider

    def _embed_query(self, query: str) -> list[float]:
        provider = self._get_embedding_provider()

        try:
            vectors = provider.embed_texts([query])
        except Exception as exc:
            raise EmbeddingGenerationError(
                "Unable to generate query embedding."
            ) from exc

        if len(vectors) != 1:
            raise EmbeddingGenerationError(
                "Query embedding provider returned an invalid result."
            )

        vector = vectors[0]

        if len(vector) != provider.dimension:
            raise EmbeddingGenerationError(
                "Query embedding has an incorrect vector dimension."
            )

        if not all(
            isinstance(value, (int, float)) and isfinite(value)
            for value in vector
        ):
            raise EmbeddingGenerationError(
                "Query embedding contains invalid numerical values."
            )

        return [float(value) for value in vector]

    @staticmethod
    def _validate_search(query: str, top_k: int) -> str:
        query = query.strip()

        if not query:
            raise ValueError("Search query cannot be empty.")

        if not 1 <= top_k <= 20:
            raise ValueError("top_k must be between 1 and 20.")

        return query

    @staticmethod
    def _validate_threshold(
        value: float | None,
        name: str,
        minimum: float | None = None,
        maximum: float | None = None,
    ) -> None:
        if value is None:
            return

        if not isfinite(value):
            raise ValueError(f"{name} must be a finite number.")

        if minimum is not None and value < minimum:
            raise ValueError(
                f"{name} must be greater than or equal to {minimum}."
            )

        if maximum is not None and value > maximum:
            raise ValueError(
                f"{name} must be less than or equal to {maximum}."
            )

    @staticmethod
    def _base_query(owner_id: UUID):
        """
        Central security boundary for retrieval.

        Only the owner's ready documents and their current ready
        versions are eligible for retrieval.
        """
        return (
            select(DocumentChunk, DocumentVersion, Document)
            .join(
                DocumentVersion,
                DocumentChunk.document_version_id == DocumentVersion.id,
            )
            .join(
                Document,
                DocumentVersion.document_id == Document.id,
            )
            .where(
                Document.owner_id == owner_id,
                Document.status == "ready",
                DocumentVersion.status == "ready",
                Document.current_version_id == DocumentVersion.id,
            )
        )

    @staticmethod
    def _format_result(
        chunk,
        version,
        document,
        score: float,
        score_name: str,
    ) -> dict:
        return {
            "document_id": str(document.id),
            "version_id": str(version.id),
            "document_title": document.title,
            "original_filename": document.original_filename,
            "version_number": version.version_number,
            "chunk_id": str(chunk.id),
            "chunk_index": chunk.chunk_index,
            "page_number": chunk.page_number,
            "content": chunk.content,
            score_name: round(float(score), 6),
        }

    def _dense_candidates(
        self,
        db: Session,
        owner_id: UUID,
        query: str,
        candidate_k: int,
        min_similarity: float | None = None,
    ) -> list[dict]:
        self._validate_threshold(
            min_similarity,
            "min_similarity",
            minimum=-1.0,
            maximum=1.0,
        )

        query_embedding = self._embed_query(query)

        distance = DocumentChunk.embedding.cosine_distance(
            query_embedding
        )

        statement = (
            self._base_query(owner_id)
            .add_columns(distance.label("distance"))
            .where(DocumentChunk.embedding.is_not(None))
        )

        if min_similarity is not None:
            statement = statement.where(
                distance <= 1.0 - min_similarity
            )

        statement = (
            statement
            .order_by(distance.asc())
            .limit(candidate_k)
        )

        rows = db.execute(statement).all()

        return [
            self._format_result(
                chunk,
                version,
                document,
                1.0 - float(distance_value),
                "similarity",
            )
            for chunk, version, document, distance_value in rows
        ]

    def _full_text_candidates(
        self,
        db: Session,
        owner_id: UUID,
        query: str,
        candidate_k: int,
        min_text_rank: float | None = None,
    ) -> list[dict]:
        self._validate_threshold(
            min_text_rank,
            "min_text_rank",
            minimum=0.0,
        )

        text_query = func.plainto_tsquery("english", query)

        rank = func.ts_rank_cd(
            DocumentChunk.search_vector,
            text_query,
        )

        statement = (
            self._base_query(owner_id)
            .add_columns(rank.label("rank"))
            .where(
                DocumentChunk.search_vector.is_not(None),
                DocumentChunk.search_vector.op("@@")(text_query),
            )
        )

        if min_text_rank is not None:
            statement = statement.where(rank >= min_text_rank)

        statement = (
            statement
            .order_by(rank.desc())
            .limit(candidate_k)
        )

        rows = db.execute(statement).all()

        return [
            self._format_result(
                chunk,
                version,
                document,
                rank_value,
                "text_rank",
            )
            for chunk, version, document, rank_value in rows
        ]

    @observe_operation("retrieval.dense")
    def search(
        self,
        db: Session,
        owner_id: UUID,
        query: str,
        top_k: int = 5,
        min_similarity: float | None = None,
    ) -> list[dict]:
        query = self._validate_search(query, top_k)

        return self._dense_candidates(
            db=db,
            owner_id=owner_id,
            query=query,
            candidate_k=top_k,
            min_similarity=min_similarity,
        )

    @observe_operation("retrieval.full_text")
    def search_full_text(
        self,
        db: Session,
        owner_id: UUID,
        query: str,
        top_k: int = 5,
        min_text_rank: float | None = None,
    ) -> list[dict]:
        query = self._validate_search(query, top_k)

        return self._full_text_candidates(
            db=db,
            owner_id=owner_id,
            query=query,
            candidate_k=top_k,
            min_text_rank=min_text_rank,
        )

    @staticmethod
    def fuse_ranked_results(
        dense_results: list[dict],
        text_results: list[dict],
        rrf_k: int = 60,
    ) -> list[dict]:
        """
        Reciprocal Rank Fusion.

        RRF score = sum(1 / (rrf_k + rank))

        Duplicate chunk IDs within an individual source are ignored.
        A chunk appearing in both sources receives one contribution
        from each source.
        """
        if rrf_k < 1:
            raise ValueError("rrf_k must be positive.")

        fused: dict[str, dict] = {}

        for source_name, results in (
            ("dense", dense_results),
            ("full_text", text_results),
        ):
            seen_in_source: set[str] = set()
            source_rank = 0

            for result in results:
                chunk_id = result["chunk_id"]

                if chunk_id in seen_in_source:
                    continue

                seen_in_source.add(chunk_id)
                source_rank += 1

                if chunk_id not in fused:
                    fused[chunk_id] = {
                        **result,
                        "rrf_score": 0.0,
                        "retrieval_sources": [],
                    }

                entry = fused[chunk_id]

                entry["rrf_score"] += (
                    1.0 / (rrf_k + source_rank)
                )

                if source_name not in entry["retrieval_sources"]:
                    entry["retrieval_sources"].append(source_name)

                if source_name == "dense":
                    entry["similarity"] = result.get("similarity")

                if source_name == "full_text":
                    entry["text_rank"] = result.get("text_rank")

        ranked_results = sorted(
            fused.values(),
            key=lambda item: (
                -item["rrf_score"],
                item["chunk_id"],
            ),
        )

        for position, result in enumerate(ranked_results, start=1):
            result["hybrid_rank"] = position
            result["rrf_score"] = round(
                result["rrf_score"],
                8,
            )

        return ranked_results

    @observe_operation("retrieval.hybrid")
    def search_hybrid(
        self,
        db: Session,
        owner_id: UUID,
        query: str,
        top_k: int = 5,
        min_rrf_score: float | None = None,
        min_similarity: float | None = None,
        min_text_rank: float | None = None,
    ) -> list[dict]:
        query = self._validate_search(query, top_k)

        self._validate_threshold(
            min_rrf_score,
            "min_rrf_score",
            minimum=0.0,
        )

        candidate_k = min(
            top_k * self.candidate_multiplier,
            100,
        )

        dense_results = self._dense_candidates(
            db=db,
            owner_id=owner_id,
            query=query,
            candidate_k=candidate_k,
            min_similarity=min_similarity,
        )

        text_results = self._full_text_candidates(
            db=db,
            owner_id=owner_id,
            query=query,
            candidate_k=candidate_k,
            min_text_rank=min_text_rank,
        )

        fused_results = self.fuse_ranked_results(
            dense_results=dense_results,
            text_results=text_results,
            rrf_k=self.rrf_k,
        )

        if min_rrf_score is not None:
            fused_results = [
                result
                for result in fused_results
                if result["rrf_score"] >= min_rrf_score
            ]

        return fused_results[:top_k]
