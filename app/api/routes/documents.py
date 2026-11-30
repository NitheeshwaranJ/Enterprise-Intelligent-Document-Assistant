
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_id
from app.core.rate_limit import rate_limit
from app.db.repositories.documents import DocumentRepository
from app.db.session import get_db
from app.ingestion.exceptions import (
    DocumentNotFoundError,
    DuplicateDocumentError,
    IngestionError,
)
from app.ingestion.validators import MAX_FILE_SIZE_BYTES
from app.services.ingestion_service import DocumentIngestionService

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)

ingestion_service = DocumentIngestionService()


def build_response(result):

    return {
        "document_id": result.document_id,
        "version_id": result.version_id,
        "version_number": result.version_number,
        "original_filename": result.original_filename,
        "stored_filename": result.stored_filename,
        "file_size_bytes": result.file_size_bytes,
        "total_chunks": len(result.chunks),
        "embedded_chunks": sum(
            chunk.embedding is not None
            for chunk in result.chunks
        ),
        "embedding_dimensions": (
            len(result.chunks[0].embedding)
            if result.chunks
            and result.chunks[0].embedding is not None
            else None
        ),
        "chunks": [
            {
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "word_count": chunk.word_count,
                "embedded": chunk.embedding is not None,
            }
            for chunk in result.chunks
        ],
    }


async def read_upload(file: UploadFile) -> bytes:

    content = await file.read(
        MAX_FILE_SIZE_BYTES + 1
    )

    return content


def handle_ingestion_error(exc: Exception):

    if isinstance(exc, DuplicateDocumentError):
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "existing_document_id": (
                    exc.existing_document_id
                ),
            },
        ) from exc

    if isinstance(exc, DocumentNotFoundError):
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    if isinstance(exc, IngestionError):
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    raise exc


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    allow_duplicate: bool = False,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):

    filename = file.filename or "unnamed"

    try:

        content = await read_upload(file)

        result = ingestion_service.ingest(
            filename=filename,
            content=content,
            db=db,
            owner_id=owner_id,
            allow_duplicate=allow_duplicate,
        )

        return build_response(result)

    except (
        DuplicateDocumentError,
        DocumentNotFoundError,
        IngestionError,
    ) as exc:

        handle_ingestion_error(exc)

    finally:
        await file.close()


@router.put("/{document_id}/content")
async def update_document(
    document_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):

    filename = file.filename or "unnamed"

    try:

        content = await read_upload(file)

        result = ingestion_service.ingest(
            filename=filename,
            content=content,
            db=db,
            owner_id=owner_id,
            document_id=document_id,
        )

        return build_response(result)

    except (
        DuplicateDocumentError,
        DocumentNotFoundError,
        IngestionError,
    ) as exc:

        handle_ingestion_error(exc)

    finally:
        await file.close()


@router.get("", response_model=list[dict])
def list_documents(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    return DocumentRepository.list_owned_documents(
        db=db,
        owner_id=owner_id,
        skip=skip,
        limit=limit,
    )


@router.get("/{document_id}")
def get_document(
    document_id: UUID,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    doc = DocumentRepository.get_owned_document(
        db=db,
        document_id=document_id,
        owner_id=owner_id,
    )
    if doc is None:
        raise HTTPException(
            status_code=404,
            detail="Document was not found.",
        )

    version = None
    if doc.current_version_id is not None:
        version = DocumentRepository.get_version(db, doc.current_version_id)

    return {
        "id": doc.id,
        "title": doc.title,
        "original_filename": doc.original_filename,
        "status": doc.status,
        "current_version_id": doc.current_version_id,
        "version_number": version.version_number if version else None,
        "file_size_bytes": version.file_size_bytes if version else None,
        "mime_type": version.mime_type if version else None,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }


@router.get("/{document_id}/versions")
def get_document_versions(
    document_id: UUID,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    doc = DocumentRepository.get_owned_document(
        db=db,
        document_id=document_id,
        owner_id=owner_id,
    )
    if doc is None:
        raise HTTPException(
            status_code=404,
            detail="Document was not found.",
        )

    versions = DocumentRepository.get_document_versions(
        db=db,
        document_id=document_id,
        owner_id=owner_id,
    )
    return [
        {
            "id": v.id,
            "version_number": v.version_number,
            "status": v.status,
            "file_size_bytes": v.file_size_bytes,
            "mime_type": v.mime_type,
            "created_at": v.created_at,
        }
        for v in versions
    ]


@router.delete("/{document_id}")
def delete_document(
    document_id: UUID,
    db: Session = Depends(get_db),
    owner_id: UUID = Depends(get_current_user_id),
):
    try:
        ingestion_service.delete_document(
            db=db,
            document_id=document_id,
            owner_id=owner_id,
        )
        return {
            "message": "Document deleted successfully",
            "document_id": document_id,
        }
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc
