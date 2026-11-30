
import hashlib
import mimetypes
from dataclasses import replace
from math import isfinite
from pathlib import Path
from uuid import UUID, uuid4

from app.core.observability import observe_operation

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    Document,
    DocumentChunk as DocumentChunkModel,
    DocumentVersion,
    MessageCitation,
)
from app.db.repositories.documents import DocumentRepository
from app.embeddings.local import LocalEmbeddingProvider
from app.embeddings.provider import EmbeddingProvider
from app.ingestion.chunker import split_into_chunks
from app.ingestion.exceptions import (
    DocumentNotFoundError,
    DuplicateDocumentError,
    EmbeddingGenerationError,
)
from app.ingestion.extractors import extract_document
from app.ingestion.schemas import (
    DocumentChunk,
    IngestionResult,
    PreparedIngestion,
)
from app.ingestion.storage import LocalFileStorage
from app.ingestion.validators import validate_document


class DocumentIngestionService:

    def __init__(
        self,
        storage: LocalFileStorage | None = None,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:

        self.storage = storage or LocalFileStorage()
        self.embedding_provider = embedding_provider

    def _get_embedding_provider(self) -> EmbeddingProvider:

        if self.embedding_provider is None:
            self.embedding_provider = LocalEmbeddingProvider()

        return self.embedding_provider

    def _embed_chunks(
        self,
        chunks: list[DocumentChunk],
    ) -> list[DocumentChunk]:

        if not chunks:
            raise EmbeddingGenerationError(
                "No chunks are available for embedding."
            )

        provider = self._get_embedding_provider()

        try:
            vectors = provider.embed_texts(
                [chunk.content for chunk in chunks]
            )
        except Exception as exc:
            raise EmbeddingGenerationError(
                "Unable to generate document embeddings."
            ) from exc

        if len(vectors) != len(chunks):
            raise EmbeddingGenerationError(
                "Incorrect number of embedding vectors returned."
            )

        embedded_chunks = []

        for chunk, vector in zip(chunks, vectors):

            if len(vector) != provider.dimension:
                raise EmbeddingGenerationError(
                    "An embedding has an incorrect vector dimension."
                )

            if not all(
                isinstance(value, (int, float))
                and isfinite(value)
                for value in vector
            ):
                raise EmbeddingGenerationError(
                    "An embedding contains invalid numerical values."
                )

            embedded_chunks.append(
                replace(
                    chunk,
                    embedding=[float(value) for value in vector],
                )
            )

        return embedded_chunks

    def prepare(
        self,
        filename: str,
        content: bytes,
    ) -> PreparedIngestion:

        safe_filename = Path(filename).name

        extension = validate_document(
            safe_filename,
            content,
        )

        pages = extract_document(
            extension,
            content,
        )

        chunks = split_into_chunks(pages)

        embedded_chunks = self._embed_chunks(chunks)

        provider = self._get_embedding_provider()

        return PreparedIngestion(
            original_filename=safe_filename,
            extension=extension,
            file_size_bytes=len(content),
            content_hash=hashlib.sha256(content).hexdigest(),
            mime_type=(
                mimetypes.guess_type(safe_filename)[0]
                or "application/octet-stream"
            ),
            embedding_model=getattr(
                provider,
                "MODEL_NAME",
                provider.__class__.__name__,
            ),
            page_count=len(pages),
            chunks=embedded_chunks,
        )

    @observe_operation("document.ingest")
    def ingest(
        self,
        filename: str,
        content: bytes,
        db: Session,
        owner_id: UUID,
        document_id: UUID | None = None,
        allow_duplicate: bool = False,
    ) -> IngestionResult:

        is_new_document = document_id is None

        prepared = self.prepare(
            filename,
            content,
        )

        version_id = uuid4()
        stored_filename = None
        if db.in_transaction():
            db.rollback()
        try:

            with db.begin():

                # Serialize duplicate checks for the same owner and hash.
                # PostgreSQL transaction-level advisory lock.
                if not allow_duplicate:

                    lock_key = (
                        f"{owner_id}:{prepared.content_hash}"
                    )

                    db.execute(
                        select(
                            func.pg_advisory_xact_lock(
                                func.hashtextextended(lock_key, 0)
                            )
                        )
                    )

                    duplicate_id = (
                        DocumentRepository.find_duplicate(
                            db=db,
                            owner_id=owner_id,
                            content_hash=prepared.content_hash,
                            exclude_document_id=document_id,
                        )
                    )

                    if duplicate_id is not None:
                        raise DuplicateDocumentError(
                            str(duplicate_id)
                        )

                # Create a new logical document or load an existing
                # document for an explicit version update.
                if document_id is None:

                    document_id = uuid4()

                    document = Document(
                        id=document_id,
                        owner_id=owner_id,
                        title=Path(
                            prepared.original_filename
                        ).stem[:500],
                        original_filename=(
                            prepared.original_filename
                        ),
                        current_version_id=None,
                        status="processing",
                    )

                    db.add(document)
                    db.flush()

                    version_number = 1

                else:

                    document = (
                        DocumentRepository.get_owned_document(
                            db=db,
                            document_id=document_id,
                            owner_id=owner_id,
                            lock=True,
                        )
                    )

                    if document is None:
                        raise DocumentNotFoundError(
                            "Document was not found."
                        )

                    version_number = (
                        DocumentRepository.get_next_version_number(
                            db,
                            document.id,
                        )
                    )

                # Save the original file using its version UUID.
                stored_filename = self.storage.save(
                    content=content,
                    extension=prepared.extension,
                    version_id=version_id,
                )

                version = DocumentVersion(
                    id=version_id,
                    document_id=document.id,
                    version_number=version_number,
                    file_path=stored_filename,
                    content_hash=prepared.content_hash,
                    file_size_bytes=prepared.file_size_bytes,
                    mime_type=prepared.mime_type,
                    author=None,
                    extracted_metadata={
                        "original_filename": (
                            prepared.original_filename
                        ),
                        "extension": prepared.extension,
                        "page_count": prepared.page_count,
                        "chunk_count": len(prepared.chunks),
                    },
                    embedding_model=prepared.embedding_model,
                    status="processing",
                )

                db.add(version)
                db.flush()

                # Persist chunks, embeddings and PostgreSQL full-text
                # search vectors.
                chunk_rows = []

                for chunk in prepared.chunks:

                    chunk_rows.append(
                        DocumentChunkModel(
                            document_version_id=version.id,
                            chunk_index=chunk.chunk_index,
                            content=chunk.content,
                            page_number=chunk.page_number,
                            section_path=None,
                            token_count=None,
                            embedding=chunk.embedding,
                            search_vector=func.to_tsvector(
                                "english",
                                chunk.content,
                            ),
                        )
                    )

                db.add_all(chunk_rows)
                db.flush()

                # Only promote after all chunks have been persisted.
                if document.current_version_id is not None:

                    previous_version = (
                        DocumentRepository.get_version(
                            db,
                            document.current_version_id,
                        )
                    )

                    if previous_version is not None:
                        previous_version.status = "superseded"

                version.status = "ready"

                document.current_version_id = version.id
                document.status = "ready"
                document.original_filename = (
                    prepared.original_filename
                )

                # Record the successful operation in the same
                # transaction as the document and its new version.
                db.add(
                    AuditLog(
                        actor_user_id=owner_id,
                        action=(
                            "document.uploaded"
                            if is_new_document
                            else "document.version_updated"
                        ),
                        resource_type="document",
                        resource_id=document.id,
                        details={
                            "version_number": version_number,
                            "file_size_bytes": prepared.file_size_bytes,
                            "chunk_count": len(prepared.chunks),
                        },
                    )
                )

                db.flush()

        except Exception:

            # Database transaction has rolled back.
            # Remove the new file so it cannot become an orphan.
            if stored_filename is not None:
                try:
                    self.storage.delete(stored_filename)
                except OSError:
                    # Preserve the original database exception.
                    pass

            raise

        return IngestionResult(
            document_id=str(document_id),
            version_id=str(version_id),
            version_number=version_number,
            original_filename=prepared.original_filename,
            stored_filename=stored_filename,
            file_size_bytes=prepared.file_size_bytes,
            chunks=prepared.chunks,
        )

    @observe_operation("document.delete")
    def delete_document(
        self,
        db: Session,
        document_id: UUID,
        owner_id: UUID,
    ) -> bool:
        if db.in_transaction():
            db.rollback()

        stored_files: list[str] = []

        with db.begin():
            document = DocumentRepository.get_owned_document(
                db=db,
                document_id=document_id,
                owner_id=owner_id,
                lock=True,
            )

            if document is None:
                raise DocumentNotFoundError("Document was not found.")

            versions = db.scalars(
                select(DocumentVersion).where(
                    DocumentVersion.document_id == document.id
                )
            ).all()

            stored_files = [v.file_path for v in versions if v.file_path]

            chunk_ids_subq = (
                select(DocumentChunkModel.id)
                .join(
                    DocumentVersion,
                    DocumentChunkModel.document_version_id == DocumentVersion.id,
                )
                .where(DocumentVersion.document_id == document.id)
            )

            db.execute(
                update(MessageCitation)
                .where(MessageCitation.chunk_id.in_(chunk_ids_subq))
                .values(source_deleted_at=func.now())
            )

            db.add(
                AuditLog(
                    actor_user_id=owner_id,
                    action="document.deleted",
                    resource_type="document",
                    resource_id=document.id,
                    details={
                        "document_title": document.title,
                        "version_count": len(versions),
                        "original_filename": document.original_filename,
                    },
                )
            )

            # Break circular reference before removing document
            document.current_version_id = None
            db.flush()

            db.delete(document)
            db.flush()

        for stored_file in stored_files:
            try:
                self.storage.delete(stored_file)
            except Exception:
                pass

        return True
