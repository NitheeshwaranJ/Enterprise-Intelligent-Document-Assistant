
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db.models import Conversation, Document, User
from app.db.session import get_session_factory
from app.main import app


@pytest.fixture
def authenticated_client():
    email = f"test-{uuid4().hex}@example.test"
    password = "Secure-Test-Password-123!"

    with TestClient(app) as client:
        response = client.post(
            "/auth/register",
            json={
                "email": email,
                "password": password,
            },
        )
        assert response.status_code == 201

        token = response.json()["access_token"]
        client.headers.update({
            "Authorization": f"Bearer {token}"
        })

        factory = get_session_factory()
        with factory() as db:
            user = db.query(User).filter_by(email=email).one()
            user_id = user.id

        try:
            yield client, user_id
        finally:
            with factory.begin() as db:
                db.execute(
                    delete(Document).where(
                        Document.owner_id == user_id
                    )
                )
                db.execute(
                    delete(Conversation).where(
                        Conversation.user_id == user_id
                    )
                )
                db.execute(
                    delete(User).where(User.id == user_id)
                )
