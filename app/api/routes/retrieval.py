
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_id
from app.db.models import Document, DocumentChunk, DocumentVersion
from app.db.session import get_db
from app.ingestion.exceptions import EmbeddingGenerationError
from app.services.retrieval_evaluation import evaluate_retrieval
from app.services.retrieval_service import RetrievalService


router = APIRouter(
    prefix="/retrieval",
    tags=["Retrieval"],
)

retrieval_service = RetrievalService()


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


class DenseSearchRequest(SearchRequest):
    min_similarity: float | None = Field(
        default=None,
        ge=-1.0,
        le=1.0,
        allow_inf_nan=False,
    )


class FullTextSearchRequest(SearchRequest):
    min_text_rank: float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
    )


class HybridSearchRequest(SearchRequest):
    min_rrf_score: float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
    )
    min_similarity: float | None = Field(
        default=None,
        ge=-1.0,
        le=1.0,
        allow_inf_nan=False,
    )
    min_text_rank: float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
    )


class RetrievalEvaluationRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    relevant_chunk_ids: list[UUID] = Field(
        min_length=1,
        max_length=100,
    )
    method: Literal["dense", "full_text", "hybrid"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=20)


def handle_search_error(exc: Exception):
    if isinstance(exc, EmbeddingGenerationError):
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    if isinstance(exc, ValueError):
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    raise exc


def validate_relevant_chunk_ownership(
    db: Session,
    owner_id: UUID,
    relevant_chunk_ids: list[UUID],
) -> None:
    """
    Evaluation labels must refer to chunks that the authenticated
    user can currently retrieve.

    This prevents evaluation against another user's chunks or
    superseded document versions.
    """
    requested_ids = set(relevant_chunk_ids)

    statement = (
        select(DocumentChunk.id)
        .join(
            DocumentVersion,
            DocumentChunk.document_version_id == DocumentVersion.id,
        )
        .join(
            Document,
            DocumentVersion.document_id == Document.id,
        )
        .where(
            DocumentChunk.id.in_(requested_ids),
            Document.owner_id == owner_id,
            Document.status == "ready",
            DocumentVersion.status == "ready",
            Document.current_version_id == DocumentVersion.id,
        )
    )

    available_ids = set(db.scalars(statement).all())

    if available_ids != requested_ids:
        raise HTTPException(
            status_code=404,
            detail=(
                "One or more relevant chunks are unavailable "
                "for evaluation."
            ),
        )


@router.post("/search")
def dense_search(
    request: DenseSearchRequest,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    try:
        results = retrieval_service.search(
            db=db,
            owner_id=owner_id,
            query=request.query,
            top_k=request.top_k,
            min_similarity=request.min_similarity,
        )

        return {
            "query": request.query.strip(),
            "retrieval_method": "dense_vector",
            "top_k": request.top_k,
            "total_results": len(results),
            "results": results,
        }

    except (EmbeddingGenerationError, ValueError) as exc:
        handle_search_error(exc)


@router.post("/full-text")
def full_text_search(
    request: FullTextSearchRequest,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    try:
        results = retrieval_service.search_full_text(
            db=db,
            owner_id=owner_id,
            query=request.query,
            top_k=request.top_k,
            min_text_rank=request.min_text_rank,
        )

        return {
            "query": request.query.strip(),
            "retrieval_method": "postgresql_full_text",
            "top_k": request.top_k,
            "total_results": len(results),
            "results": results,
        }

    except (EmbeddingGenerationError, ValueError) as exc:
        handle_search_error(exc)


@router.post("/hybrid")
def hybrid_search(
    request: HybridSearchRequest,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    try:
        results = retrieval_service.search_hybrid(
            db=db,
            owner_id=owner_id,
            query=request.query,
            top_k=request.top_k,
            min_rrf_score=request.min_rrf_score,
            min_similarity=request.min_similarity,
            min_text_rank=request.min_text_rank,
        )

        return {
            "query": request.query.strip(),
            "retrieval_method": "hybrid_rrf",
            "top_k": request.top_k,
            "total_results": len(results),
            "results": results,
        }

    except (EmbeddingGenerationError, ValueError) as exc:
        handle_search_error(exc)


@router.post("/evaluate")
def evaluate_search(
    request: RetrievalEvaluationRequest,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    try:
        validate_relevant_chunk_ownership(
            db=db,
            owner_id=owner_id,
            relevant_chunk_ids=request.relevant_chunk_ids,
        )

        if request.method == "dense":
            results = retrieval_service.search(
                db=db,
                owner_id=owner_id,
                query=request.query,
                top_k=request.top_k,
            )

        elif request.method == "full_text":
            results = retrieval_service.search_full_text(
                db=db,
                owner_id=owner_id,
                query=request.query,
                top_k=request.top_k,
            )

        else:
            results = retrieval_service.search_hybrid(
                db=db,
                owner_id=owner_id,
                query=request.query,
                top_k=request.top_k,
            )

        metrics = evaluate_retrieval(
            retrieved_chunk_ids=[
                result["chunk_id"]
                for result in results
            ],
            relevant_chunk_ids=[
                str(chunk_id)
                for chunk_id in request.relevant_chunk_ids
            ],
            k=request.top_k,
        )

        return {
            "query": request.query.strip(),
            "retrieval_method": request.method,
            "metrics": metrics,
        }

    except (EmbeddingGenerationError, ValueError) as exc:
        handle_search_error(exc)
