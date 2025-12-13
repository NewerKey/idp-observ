"""
Health Check Endpoint
"""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health_check():
    """
    Health check endpoint.
    
    Returns:
        dict: Status indicating the service is healthy
    """
    return {"status": "ok", "service": "telemetry-middleware"}
