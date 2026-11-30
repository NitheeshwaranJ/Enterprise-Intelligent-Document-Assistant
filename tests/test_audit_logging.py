from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.db.models import AuditLog, Document, User
from app.db.session import get_session_factory
from app.ingestion.storage import LocalFileStorage
from app.services.ingestion_service import DocumentIngestionService
from tests.fakes import FakeEmbeddingProvider


@pytest.fixture
def audit_context(tmp_path):
    factory = get_session_factory()
    owner_id = uuid4()
    email = f"{owner_id}@audit-test.local"

    with factory.begin() as db:
        db.add(User(id=owner_id, email=email))

    service = DocumentIngestionService(
        storage=LocalFileStorage(tmp_path),
        embedding_provider=FakeEmbeddingProvider(),
    )

    yield {
        "factory": factory,
        "owner_id": owner_id,
        "service": service,
        "storage_path": tmp_path,
    }

    with factory.begin() as db:
        db.execute(
            delete(AuditLog).where(
                AuditLog.actor_user_id == owner_id
            )
        )
        db.execute(
            delete(Document).where(
                Document.owner_id == owner_id
            )
        )
        db.execute(
            delete(User).where(User.id == owner_id)
        )


def test_successful_upload_persists_audit_record(audit_context):
    factory = audit_context["factory"]
    owner_id = audit_context["owner_id"]
    service = audit_context["service"]

    document_content = b"Confidential policy content for audit test."

    with factory() as db:
        result = service.ingest(
            filename="policy.txt",
            content=document_content,
            db=db,
            owner_id=owner_id,
        )

    with factory() as db:
        records = db.scalars(
            select(AuditLog).where(
                AuditLog.resource_id == result.document_id
            )
        ).all()

        assert len(records) == 1

        record = records[0]
        assert record.actor_user_id == owner_id
        assert record.action == "document.uploaded"
        assert record.resource_type == "document"
        assert str(record.resource_id) == result.document_id
        assert record.details["version_number"] == 1
        assert record.details["file_size_bytes"] == len(document_content)
        assert record.details["chunk_count"] == 1

        assert "Confidential policy content" not in str(record.details)


def test_version_update_persists_audit_record(audit_context):
    factory = audit_context["factory"]
    owner_id = audit_context["owner_id"]
    service = audit_context["service"]

    with factory() as db:
        first_result = service.ingest(
            filename="policy.txt",
            content=b"Original policy version.",
            db=db,
            owner_id=owner_id,
        )

        second_result = service.ingest(
            filename="policy-updated.txt",
            content=b"Updated policy version.",
            db=db,
            owner_id=owner_id,
            document_id=__import__("uuid").UUID(
                first_result.document_id
            ),
        )

    with factory() as db:
        records = db.scalars(
            select(AuditLog)
            .where(AuditLog.resource_id == second_result.document_id)
            .order_by(AuditLog.created_at, AuditLog.id)
        ).all()

        assert len(records) == 2

        assert records[0].action == "document.uploaded"
        assert records[1].action == "document.version_updated"

        update_record = records[1]
        assert update_record.actor_user_id == owner_id
        assert update_record.resource_type == "document"
        assert str(update_record.resource_id) == second_result.document_id
        assert update_record.details["version_number"] == 2

        assert "Updated policy version" not in str(update_record.details)


def test_failed_ingestion_does_not_persist_success_audit(audit_context):
    factory = audit_context["factory"]
    owner_id = audit_context["owner_id"]

    class FailingStorage:
        def save(self, content, extension, version_id):
            raise OSError("Simulated storage failure")

        def delete(self, stored_filename):
            pass

    service = DocumentIngestionService(
        storage=FailingStorage(),
        embedding_provider=FakeEmbeddingProvider(),
    )

    with factory() as db:
        with pytest.raises(OSError, match="Simulated storage failure"):
            service.ingest(
                filename="failed.txt",
                content=b"Content for failed ingestion.",
                db=db,
                owner_id=owner_id,
            )

    with factory() as db:
        audit_count = len(
            db.scalars(
                select(AuditLog).where(
                    AuditLog.actor_user_id == owner_id
                )
            ).all()
        )

        document_count = len(
            db.scalars(
                select(Document).where(
                    Document.owner_id == owner_id
                )
            ).all()
        )

        assert audit_count == 0
        assert document_count == 0


def test_audit_details_exclude_document_content_and_prompt(audit_context):
    factory = audit_context["factory"]
    owner_id = audit_context["owner_id"]
    service = audit_context["service"]

    sensitive_content = (
        b"PRIVATE_DOCUMENT_TEXT_12345"
    )
    sensitive_prompt = "PRIVATE_PROMPT_TEXT_67890"

    with factory() as db:
        result = service.ingest(
            filename="private.txt",
            content=sensitive_content,
            db=db,
            owner_id=owner_id,
        )

    with factory() as db:
        record = db.scalar(
            select(AuditLog).where(
                AuditLog.resource_id == result.document_id
            )
        )

        assert record is not None

        details_text = str(record.details)

        assert sensitive_content.decode() not in details_text
        assert sensitive_prompt not in details_text

        assert set(record.details.keys()) == {
            "version_number",
            "file_size_bytes",
            "chunk_count",
        }
