from uuid import UUID, uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes import documents
from app.db.models import AuditLog, Document, DocumentChunk, DocumentVersion, User
from app.db.session import get_session_factory
from app.ingestion.storage import LocalFileStorage
from app.main import app
from app.services.ingestion_service import DocumentIngestionService
from tests.fakes import FakeEmbeddingProvider


def test_document_full_lifecycle_and_cross_tenant_isolation(
    tmp_path,
    monkeypatch,
    authenticated_client,
):
    client1, user1_id = authenticated_client

    monkeypatch.setattr(
        documents,
        "ingestion_service",
        DocumentIngestionService(
            storage=LocalFileStorage(tmp_path),
            embedding_provider=FakeEmbeddingProvider(),
        ),
    )

    # 1. Upload a document for user 1
    upload_res = client1.post(
        "/documents/upload",
        files={
            "file": (
                "policy.txt",
                b"Company Annual Leave Policy: All employees get 25 days.",
                "text/plain",
            )
        },
    )
    assert upload_res.status_code == 200
    doc_data = upload_res.json()
    doc_id = doc_data["document_id"]
    stored_filename1 = doc_data["stored_filename"]
    assert (tmp_path / stored_filename1).exists()

    # 2. List documents for user 1
    list_res = client1.get("/documents")
    assert list_res.status_code == 200
    docs = list_res.json()
    assert any(d["id"] == doc_id for d in docs)
    target_doc = next(d for d in docs if d["id"] == doc_id)
    assert target_doc["version_count"] == 1
    assert target_doc["title"] == "policy"

    # 3. Get document details
    detail_res = client1.get(f"/documents/{doc_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["id"] == doc_id
    assert detail_res.json()["version_number"] == 1

    # 4. Update document to version 2
    update_res = client1.put(
        f"/documents/{doc_id}/content",
        files={
            "file": (
                "policy_v2.txt",
                b"Company Annual Leave Policy: All employees get 30 days.",
                "text/plain",
            )
        },
    )
    assert update_res.status_code == 200
    v2_data = update_res.json()
    assert v2_data["version_number"] == 2
    stored_filename2 = v2_data["stored_filename"]
    assert (tmp_path / stored_filename2).exists()

    # 5. List versions
    versions_res = client1.get(f"/documents/{doc_id}/versions")
    assert versions_res.status_code == 200
    versions = versions_res.json()
    assert len(versions) == 2
    assert versions[0]["version_number"] == 2
    assert versions[1]["version_number"] == 1

    # 6. Test Cross-Tenant Isolation with user 2
    user2_email = f"user2-{uuid4().hex}@example.test"
    reg2 = client1.post(
        "/auth/register",
        json={"email": user2_email, "password": "Secure-Password-123!"},
    )
    assert reg2.status_code == 201
    user2_token = reg2.json()["access_token"]

    with TestClient(app) as client2:
        client2.headers.update({"Authorization": f"Bearer {user2_token}"})

        # User 2 list documents should NOT see User 1's document
        user2_list = client2.get("/documents")
        assert user2_list.status_code == 200
        assert all(d["id"] != doc_id for d in user2_list.json())

        # User 2 cannot get User 1's document
        assert client2.get(f"/documents/{doc_id}").status_code == 404

        # User 2 cannot get User 1's versions
        assert client2.get(f"/documents/{doc_id}/versions").status_code == 404

        # User 2 cannot update User 1's document
        user2_update = client2.put(
            f"/documents/{doc_id}/content",
            files={"file": ("hack.txt", b"hacked", "text/plain")},
        )
        assert user2_update.status_code == 404

        # User 2 cannot delete User 1's document
        assert client2.delete(f"/documents/{doc_id}").status_code == 404

    # 7. User 1 deletes their own document
    del_res = client1.delete(f"/documents/{doc_id}")
    assert del_res.status_code == 200

    # Verify physical files are cleaned up
    assert not (tmp_path / stored_filename1).exists()
    assert not (tmp_path / stored_filename2).exists()

    # Verify document is gone from DB
    factory = get_session_factory()
    with factory() as db:
        assert db.get(Document, UUID(doc_id)) is None
        chunks = db.scalars(
            select(DocumentChunk).where(
                DocumentChunk.document_version_id.in_([
                    UUID(versions[0]["id"]),
                    UUID(versions[1]["id"]),
                ])
            )
        ).all()
        assert len(chunks) == 0

        # Verify audit log was created
        audit_log = db.scalars(
            select(AuditLog).where(
                AuditLog.action == "document.deleted",
                AuditLog.resource_id == UUID(doc_id),
            )
        ).first()
        assert audit_log is not None
        assert audit_log.actor_user_id == user1_id
