from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_id
from app.db.models import (
    Conversation,
    Message,
    MessageCitation,
)
from app.db.session import get_db
from app.services.generation.generation_service import (
    AnswerGenerationService,
)
from app.services.llm.base import (
    LLMOutputError,
    LLMProviderError,
)
from app.services.llm.gemini_provider import GeminiProvider
from app.services.retrieval_service import RetrievalService


router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)

retrieval_service = RetrievalService()

generation_service = AnswerGenerationService(
    provider=GeminiProvider(),
)


class ChatRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=4000,
    )
    conversation_id: UUID | None = None
    top_k: int = Field(
        default=5,
        ge=1,
        le=10,
    )


class CitationResponse(BaseModel):
    chunk_id: str
    document_title: str
    version_number: int
    page_number: int | None
    chunk_index: int


class ChatResponse(BaseModel):
    conversation_id: UUID
    message_id: UUID
    answer: str
    abstained: bool
    citations: list[CitationResponse]


@router.post(
    "/ask",
    response_model=ChatResponse,
)
def ask_question(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Question cannot be empty.",
        )

    conversation = None
    conversation_history = []

    if request.conversation_id is not None:
        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id == request.conversation_id,
                Conversation.user_id == current_user_id,
            )
        )

        if conversation is None:
            raise HTTPException(
                status_code=404,
                detail="Conversation not found.",
            )

        recent_messages = db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.asc())
        ).all()[-6:]
        for msg in recent_messages:
            conversation_history.append({
                "role": msg.role,
                "content": msg.content,
            })

    try:
        retrieved_chunks = retrieval_service.search_hybrid(
            db=db,
            owner_id=current_user_id,
            query=question,
            top_k=request.top_k,
        )

        generated = generation_service.generate(
            question=question,
            retrieved_chunks=retrieved_chunks,
            history=conversation_history,
        )

    except LLMProviderError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="The answer generation service is unavailable.",
        ) from None

    except LLMOutputError:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="The answer generation service returned an invalid response.",
        ) from None

    except Exception:
        db.rollback()
        raise

    try:
        if conversation is None:
            conversation = Conversation(
                user_id=current_user_id,
                title=question[:100],
            )
            db.add(conversation)
            db.flush()
        else:
            conversation.updated_at = func.now()

        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=question,
        )

        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=generated.answer,
        )

        db.add_all([
            user_message,
            assistant_message,
        ])

        db.flush()

        citation_rows = []

        for source in generated.citations:
            citation_rows.append(
                MessageCitation(
                    message_id=assistant_message.id,
                    chunk_id=UUID(source.chunk_id),
                    document_title_snapshot=(
                        source.document_title
                    ),
                    version_number_snapshot=(
                        source.version_number
                    ),
                    page_number=source.page_number,
                    chunk_index=source.chunk_index,
                )
            )

        if citation_rows:
            db.add_all(citation_rows)

        db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            message_id=assistant_message.id,
            answer=generated.answer,
            abstained=generated.abstained,
            citations=[
                CitationResponse(
                    chunk_id=source.chunk_id,
                    document_title=source.document_title,
                    version_number=source.version_number,
                    page_number=source.page_number,
                    chunk_index=source.chunk_index,
                )
                for source in generated.citations
            ],
        )

    except Exception:
        db.rollback()
        raise


@router.get("/conversations", response_model=list[dict])
def list_conversations(
    db: Session = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == current_user_id)
        .order_by(Conversation.updated_at.desc())
    )
    conversations = db.scalars(stmt).all()
    results = []
    for conv in conversations:
        msg_count = db.scalar(
            select(func.count(Message.id)).where(
                Message.conversation_id == conv.id
            )
        ) or 0
        results.append({
            "id": conv.id,
            "title": conv.title or "Untitled Conversation",
            "message_count": msg_count,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
        })
    return results


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user_id,
        )
    )
    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
    ).all()

    msg_list = []
    for msg in messages:
        citations = []
        if msg.role == "assistant":
            c_rows = db.scalars(
                select(MessageCitation).where(
                    MessageCitation.message_id == msg.id
                )
            ).all()
            for c in c_rows:
                citations.append({
                    "chunk_id": str(c.chunk_id) if c.chunk_id else None,
                    "document_title": c.document_title_snapshot,
                    "version_number": c.version_number_snapshot,
                    "page_number": c.page_number,
                    "chunk_index": c.chunk_index,
                })

        msg_list.append({
            "id": msg.id,
            "role": msg.role,
            "content": msg.content,
            "created_at": msg.created_at,
            "citations": citations,
        })

    return {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "messages": msg_list,
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user_id,
        )
    )
    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    try:
        db.delete(conversation)
        db.commit()
        return {
            "message": "Conversation deleted successfully",
            "conversation_id": conversation_id,
        }
    except Exception:
        db.rollback()
        raise