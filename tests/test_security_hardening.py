from io import BytesIO
import zipfile
import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import SlidingWindowRateLimiter
from app.ingestion.exceptions import InvalidDocumentError
from app.ingestion.validators import validate_document
from app.main import app


def test_security_response_headers():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-XSS-Protection"] == "1; mode=block"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "X-Request-ID" in response.headers


def test_sliding_window_rate_limiter_blocks_excess_requests():
    limiter = SlidingWindowRateLimiter(requests_limit=3, window_seconds=60)
    key = "test_client_ip"

    # First 3 requests allowed
    assert limiter.is_allowed(key) == (True, 0)
    assert limiter.is_allowed(key) == (True, 0)
    assert limiter.is_allowed(key) == (True, 0)

    # 4th request blocked
    allowed, retry_after = limiter.is_allowed(key)
    assert allowed is False
    assert retry_after > 0

    # Other clients not affected
    assert limiter.is_allowed("other_client_ip") == (True, 0)


def test_docx_zip_bomb_uncompressed_size_limit():
    # Construct a ZIP exceeding MAX_DOCX_UNCOMPRESSED_BYTES (50MB) with repeating zeros
    bio = BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as zf:
        # Create a 55MB file inside
        zf.writestr("[Content_Types].xml", b"<xml></xml>")
        zf.writestr("word/document.xml", b"a" * (55 * 1024 * 1024))

    content = bio.getvalue()
    with pytest.raises(InvalidDocumentError, match="safety limits"):
        validate_document("malicious.docx", content)


def test_docx_invalid_path_traversal():
    bio = BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("../evil.xml", b"malicious")
        zf.writestr("[Content_Types].xml", b"<xml></xml>")
        zf.writestr("word/document.xml", b"<xml></xml>")

    content = bio.getvalue()
    with pytest.raises(InvalidDocumentError, match="invalid entry paths"):
        validate_document("traversal.docx", content)
