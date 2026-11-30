
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db.models import User
from app.db.session import get_session_factory
from app.main import app


@pytest.fixture
def auth_client():
    with TestClient(app) as client:
        yield client


def register_user(client):
    email = f"auth-{uuid4().hex}@example.test"
    password = "Secure-Test-Password-123!"

    response = client.post(
        "/auth/register",
        json={
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 201

    return email, password, response.json()["access_token"]


def delete_user(email):
    factory = get_session_factory()

    with factory.begin() as db:
        db.execute(
            delete(User).where(User.email == email)
        )


def test_register_creates_user_and_returns_token(auth_client):
    email, password, token = register_user(auth_client)

    try:
        response = auth_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        assert response.json()["email"] == email
        assert response.json()["is_active"] is True

        factory = get_session_factory()
        with factory() as db:
            user = db.query(User).filter_by(email=email).one()
            assert user.password_hash != password
            assert user.password_hash is not None
    finally:
        delete_user(email)


def test_duplicate_registration_is_rejected(auth_client):
    email, password, _ = register_user(auth_client)

    try:
        response = auth_client.post(
            "/auth/register",
            json={"email": email, "password": password},
        )

        assert response.status_code == 409
    finally:
        delete_user(email)


def test_login_returns_valid_token(auth_client):
    email, password, _ = register_user(auth_client)

    try:
        response = auth_client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )

        assert response.status_code == 200
        assert response.json()["token_type"] == "bearer"
        assert response.json()["access_token"]
        assert response.json()["expires_in"] > 0
    finally:
        delete_user(email)


def test_login_rejects_wrong_password(auth_client):
    email, _, _ = register_user(auth_client)

    try:
        response = auth_client.post(
            "/auth/login",
            json={
                "email": email,
                "password": "Incorrect-Password-123!",
            },
        )

        assert response.status_code == 401
    finally:
        delete_user(email)


def test_protected_chat_endpoint_rejects_missing_token(auth_client):
    response = auth_client.post(
        "/chat/ask",
        json={"question": "What is the leave policy?"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_invalid_token(auth_client):
    response = auth_client.get(
        "/auth/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401


def test_inactive_user_cannot_login(auth_client):
    email, _, _ = register_user(auth_client)

    try:
        factory = get_session_factory()

        with factory.begin() as db:
            user = db.query(User).filter_by(email=email).one()
            user.is_active = False

        response = auth_client.post(
            "/auth/login",
            json={
                "email": email,
                "password": "Secure-Test-Password-123!",
            },
        )

        assert response.status_code == 401
    finally:
        delete_user(email)


def test_registration_rejects_short_password(auth_client):
    response = auth_client.post(
        "/auth/register",
        json={
            "email": f"short-{uuid4().hex}@example.test",
            "password": "short",
        },
    )

    assert response.status_code == 422
