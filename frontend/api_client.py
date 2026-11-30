"""HTTP API client for EIDA Frontend communication with FastAPI backend."""

import os
from typing import Any
import requests


class EIDAClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("BACKEND_URL", "http://localhost:8000")).rstrip("/")

    def _headers(self, token: str | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def health(self) -> dict[str, Any]:
        try:
            res = requests.get(f"{self.base_url}/health", timeout=5)
            return res.json() if res.status_code == 200 else {"status": "error"}
        except Exception as exc:
            return {"status": "unreachable", "error": str(exc)}

    def readiness(self) -> dict[str, Any]:
        try:
            res = requests.get(f"{self.base_url}/health/ready", timeout=5)
            return res.json() if res.status_code == 200 else {"status": "unready"}
        except Exception as exc:
            return {"status": "unreachable", "error": str(exc)}

    def login(self, email: str, password: str) -> tuple[bool, Any]:
        try:
            res = requests.post(
                f"{self.base_url}/auth/login",
                json={"email": email, "password": password},
                timeout=10,
            )
            if res.status_code == 200:
                return True, res.json()
            error = res.json().get("detail", "Login failed")
            return False, error
        except Exception as exc:
            return False, str(exc)

    def register(self, email: str, password: str) -> tuple[bool, Any]:
        try:
            res = requests.post(
                f"{self.base_url}/auth/register",
                json={"email": email, "password": password},
                timeout=10,
            )
            if res.status_code == 201:
                return True, res.json()
            error = res.json().get("detail", "Registration failed")
            return False, error
        except Exception as exc:
            return False, str(exc)

    def get_me(self, token: str) -> tuple[bool, Any]:
        try:
            res = requests.get(
                f"{self.base_url}/auth/me",
                headers=self._headers(token),
                timeout=5,
            )
            if res.status_code == 200:
                return True, res.json()
            return False, "Failed to load user profile"
        except Exception as exc:
            return False, str(exc)

    def list_documents(self, token: str, skip: int = 0, limit: int = 50) -> list[dict]:
        try:
            res = requests.get(
                f"{self.base_url}/documents",
                headers=self._headers(token),
                params={"skip": skip, "limit": limit},
                timeout=10,
            )
            return res.json() if res.status_code == 200 else []
        except Exception:
            return []

    def get_document(self, token: str, document_id: str) -> dict | None:
        try:
            res = requests.get(
                f"{self.base_url}/documents/{document_id}",
                headers=self._headers(token),
                timeout=10,
            )
            return res.json() if res.status_code == 200 else None
        except Exception:
            return None

    def get_document_versions(self, token: str, document_id: str) -> list[dict]:
        try:
            res = requests.get(
                f"{self.base_url}/documents/{document_id}/versions",
                headers=self._headers(token),
                timeout=10,
            )
            return res.json() if res.status_code == 200 else []
        except Exception:
            return []

    def upload_document(
        self,
        token: str,
        filename: str,
        content: bytes,
        allow_duplicate: bool = False,
    ) -> tuple[bool, Any]:
        try:
            files = {"file": (filename, content)}
            res = requests.post(
                f"{self.base_url}/documents/upload",
                headers=self._headers(token),
                params={"allow_duplicate": allow_duplicate},
                files=files,
                timeout=60,
            )
            if res.status_code == 200:
                return True, res.json()
            detail = res.json().get("detail", "Upload failed")
            return False, detail
        except Exception as exc:
            return False, str(exc)

    def update_document(
        self,
        token: str,
        document_id: str,
        filename: str,
        content: bytes,
    ) -> tuple[bool, Any]:
        try:
            files = {"file": (filename, content)}
            res = requests.put(
                f"{self.base_url}/documents/{document_id}/content",
                headers=self._headers(token),
                files=files,
                timeout=60,
            )
            if res.status_code == 200:
                return True, res.json()
            detail = res.json().get("detail", "Update failed")
            return False, detail
        except Exception as exc:
            return False, str(exc)

    def delete_document(self, token: str, document_id: str) -> tuple[bool, Any]:
        try:
            res = requests.delete(
                f"{self.base_url}/documents/{document_id}",
                headers=self._headers(token),
                timeout=10,
            )
            if res.status_code == 200:
                return True, res.json()
            detail = res.json().get("detail", "Deletion failed")
            return False, detail
        except Exception as exc:
            return False, str(exc)

    def ask_question(
        self,
        token: str,
        question: str,
        conversation_id: str | None = None,
        top_k: int = 5,
    ) -> tuple[bool, Any]:
        try:
            payload: dict[str, Any] = {
                "question": question,
                "top_k": top_k,
            }
            if conversation_id:
                payload["conversation_id"] = conversation_id

            res = requests.post(
                f"{self.base_url}/chat/ask",
                headers=self._headers(token),
                json=payload,
                timeout=60,
            )
            if res.status_code == 200:
                return True, res.json()
            detail = res.json().get("detail", "Chat request failed")
            return False, detail
        except Exception as exc:
            return False, str(exc)

    def list_conversations(self, token: str) -> list[dict]:
        try:
            res = requests.get(
                f"{self.base_url}/chat/conversations",
                headers=self._headers(token),
                timeout=10,
            )
            return res.json() if res.status_code == 200 else []
        except Exception:
            return []

    def get_conversation(self, token: str, conversation_id: str) -> dict | None:
        try:
            res = requests.get(
                f"{self.base_url}/chat/conversations/{conversation_id}",
                headers=self._headers(token),
                timeout=10,
            )
            return res.json() if res.status_code == 200 else None
        except Exception:
            return None

    def delete_conversation(self, token: str, conversation_id: str) -> tuple[bool, Any]:
        try:
            res = requests.delete(
                f"{self.base_url}/chat/conversations/{conversation_id}",
                headers=self._headers(token),
                timeout=10,
            )
            if res.status_code == 200:
                return True, res.json()
            detail = res.json().get("detail", "Delete conversation failed")
            return False, detail
        except Exception as exc:
            return False, str(exc)
