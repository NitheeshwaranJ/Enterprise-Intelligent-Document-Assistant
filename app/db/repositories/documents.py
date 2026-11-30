
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentVersion


class DocumentRepository:

    @staticmethod
    def find_duplicate(
        db: Session,
        owner_id: UUID,
        content_hash: str,
        exclude_document_id: UUID | None = None,
    ) -> UUID | None:

        statement = (
            select(Document.id)
            .join(
                DocumentVersion,
                DocumentVersion.document_id == Document.id,
            )
            .where(
                Document.owner_id == owner_id,
                DocumentVersion.content_hash == content_hash,
                DocumentVersion.status.in_(["ready", "superseded"]),
            )
            .limit(1)
        )

        if exclude_document_id is not None:
            statement = statement.where(
                Document.id != exclude_document_id
            )

        return db.scalar(statement)

    @staticmethod
    def get_owned_document(
        db: Session,
        document_id: UUID,
        owner_id: UUID,
        lock: bool = False,
    ) -> Document | None:

        statement = select(Document).where(
            Document.id == document_id,
            Document.owner_id == owner_id,
        )

        if lock:
            statement = statement.with_for_update()

        return db.scalar(statement)

    @staticmethod
    def get_next_version_number(
        db: Session,
        document_id: UUID,
    ) -> int:

        current_number = db.scalar(
            select(func.max(DocumentVersion.version_number)).where(
                DocumentVersion.document_id == document_id
            )
        )

        return (current_number or 0) + 1

    @staticmethod
    def get_version(
        db: Session,
        version_id: UUID,
    ) -> DocumentVersion | None:

        return db.get(DocumentVersion, version_id)

    @staticmethod
    def list_owned_documents(
        db: Session,
        owner_id: UUID,
        skip: int = 0,
        limit: int = 50,
    ) -> list[dict]:
        version_count_subq = (
            select(
                DocumentVersion.document_id,
                func.count(DocumentVersion.id).label("version_count"),
            )
            .group_by(DocumentVersion.document_id)
            .subquery()
        )

        statement = (
            select(
                Document,
                DocumentVersion,
                func.coalesce(version_count_subq.c.version_count, 0).label("version_count"),
            )
            .outerjoin(
                DocumentVersion,
                Document.current_version_id == DocumentVersion.id,
            )
            .outerjoin(
                version_count_subq,
                Document.id == version_count_subq.c.document_id,
            )
            .where(Document.owner_id == owner_id)
            .order_by(Document.updated_at.desc())
            .offset(skip)
            .limit(limit)
        )

        rows = db.execute(statement).all()
        results = []
        for doc, ver, vcount in rows:
            results.append({
                "id": doc.id,
                "title": doc.title,
                "original_filename": doc.original_filename,
                "status": doc.status,
                "current_version_id": doc.current_version_id,
                "version_number": ver.version_number if ver else None,
                "version_count": int(vcount),
                "file_size_bytes": ver.file_size_bytes if ver else None,
                "mime_type": ver.mime_type if ver else None,
                "created_at": doc.created_at,
                "updated_at": doc.updated_at,
            })
        return results

    @staticmethod
    def get_document_versions(
        db: Session,
        document_id: UUID,
        owner_id: UUID,
    ) -> list[DocumentVersion]:
        statement = (
            select(DocumentVersion)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                Document.id == document_id,
                Document.owner_id == owner_id,
            )
            .order_by(DocumentVersion.version_number.desc())
        )
        return list(db.scalars(statement).all())
