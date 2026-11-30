from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db.session import get_db

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """
    Check whether the application is responding.
    """
    return {
        "status": "ok",
        "service": "enterprise-rag-assistant",
    }


@router.get("/health/ready", tags=["Health"])
def readiness_check(db: Session = Depends(get_db)) -> dict:
    """
    Verify that PostgreSQL and pgvector extension are operational.
    """
    try:
        db.execute(text("SELECT 1"))
        vector_ext = db.execute(
            text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
        if not vector_ext:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="pgvector extension is missing.",
            )
        return {
            "status": "ready",
            "database": "connected",
            "vector_extension": "enabled",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database readiness check failed: {str(exc)}",
        ) from exc
