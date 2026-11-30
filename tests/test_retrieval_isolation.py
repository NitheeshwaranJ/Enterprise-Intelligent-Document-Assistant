
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.db.models import (
    Document,
    DocumentChunk,
    DocumentVersion,
    User,
)
from app.db.session import get_session_factory
from app.services.retrieval_service import RetrievalService
from tests.fakes import FakeEmbeddingProvider


@pytest.fixture
def retrieval_dataset():
    factory = get_session_factory()

    user_a_id = uuid4()
    user_b_id = uuid4()

    document_a_id = uuid4()
    document_b_id = uuid4()

    old_version_id = uuid4()
    current_version_id = uuid4()
    other_user_version_id = uuid4()

    old_chunk_id = uuid4()
    current_chunk_id = uuid4()
    other_user_chunk_id = uuid4()

    document_ids = [
        document_a_id,
        document_b_id,
    ]

    user_ids = [
        user_a_id,
        user_b_id,
    ]

    try:
        with factory.begin() as db:
            db.add_all([
                User(
                    id=user_a_id,
                    email=f"{user_a_id}@retrieval-test.local",
                ),
                User(
                    id=user_b_id,
                    email=f"{user_b_id}@retrieval-test.local",
                ),
            ])

            db.flush()

            document_a = Document(
                id=document_a_id,
                owner_id=user_a_id,
                title="User A test document",
                original_filename="user-a.txt",
                current_version_id=None,
                status="ready",
            )

            document_b = Document(
                id=document_b_id,
                owner_id=user_b_id,
                title="User B test document",
                original_filename="user-b.txt",
                current_version_id=None,
                status="ready",
            )

            db.add_all([
                document_a,
                document_b,
            ])

            db.flush()

            old_version = DocumentVersion(
                id=old_version_id,
                document_id=document_a_id,
                version_number=1,
                file_path=f"test/{old_version_id}.txt",
                content_hash=hashlib.sha256(
                    b"user-a-old-version"
                ).hexdigest(),
                file_size_bytes=1,
                mime_type="text/plain",
                status="superseded",
            )

            current_version = DocumentVersion(
                id=current_version_id,
                document_id=document_a_id,
                version_number=2,
                file_path=f"test/{current_version_id}.txt",
                content_hash=hashlib.sha256(
                    b"user-a-current-version"
                ).hexdigest(),
                file_size_bytes=1,
                mime_type="text/plain",
                status="ready",
            )

            other_user_version = DocumentVersion(
                id=other_user_version_id,
                document_id=document_b_id,
                version_number=1,
                file_path=f"test/{other_user_version_id}.txt",
                content_hash=hashlib.sha256(
                    b"user-b-version"
                ).hexdigest(),
                file_size_bytes=1,
                mime_type="text/plain",
                status="ready",
            )

            db.add_all([
                old_version,
                current_version,
                other_user_version,
            ])

            db.flush()

            document_a.current_version_id = current_version_id
            document_b.current_version_id = other_user_version_id

            db.add_all([
                DocumentChunk(
                    id=old_chunk_id,
                    document_version_id=old_version_id,
                    chunk_index=0,
                    content="Old version content for User A",
                    embedding=[0.1] * 384,
                ),
                DocumentChunk(
                    id=current_chunk_id,
                    document_version_id=current_version_id,
                    chunk_index=0,
                    content="Current version content for User A",
                    embedding=[0.1] * 384,
                ),
                DocumentChunk(
                    id=other_user_chunk_id,
                    document_version_id=other_user_version_id,
                    chunk_index=0,
                    content="Private content belonging to User B",
                    embedding=[0.1] * 384,
                ),
            ])

        yield {
            "owner_a": user_a_id,
            "owner_b": user_b_id,
            "old_chunk": str(old_chunk_id),
            "current_chunk": str(current_chunk_id),
            "other_user_chunk": str(other_user_chunk_id),
        }

    finally:
        # Delete test documents first. Database cascades remove
        # their versions and chunks.
        with factory.begin() as db:
            db.execute(
                delete(Document).where(
                    Document.id.in_(document_ids)
                )
            )

            db.execute(
                delete(User).where(
                    User.id.in_(user_ids)
                )
            )


def test_retrieval_enforces_owner_and_current_version(
    retrieval_dataset,
):
    service = RetrievalService(
        embedding_provider=FakeEmbeddingProvider(),
    )

    factory = get_session_factory()

    with factory() as db:
        results = service.search(
            db=db,
            owner_id=retrieval_dataset["owner_a"],
            query="test document content",
            top_k=20,
        )

    returned_chunk_ids = {
        result["chunk_id"]
        for result in results
    }

    assert returned_chunk_ids == {
        retrieval_dataset["current_chunk"],
    }

    assert (
        retrieval_dataset["old_chunk"]
        not in returned_chunk_ids
    )

    assert (
        retrieval_dataset["other_user_chunk"]
        not in returned_chunk_ids
    )
