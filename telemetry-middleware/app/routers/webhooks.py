"""
Router that handles incoming webhooks from Jira and GitLab.
Includes background processing for DORA metrics with trace correlation awareness.
"""
import logging
from fastapi import APIRouter, Request, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse

from app.services.payload_service import (
    validate_gitlab_payload,
    validate_jira_payload,
)
from app.services.webhook_auth import verify_gitlab_token, verify_jira_secret
from app.services.webhooks_processor import process_webhook_event
from app.services.state_manager import get_state_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

# Background Task Wrappers
# =============================================================================

def process_jira_event(payload: dict):
    """Background task wrapper for Jira webhooks."""
    process_webhook_event(
        source="jira",
        payload=payload,
        event_type_prefix="jira"
    )

def process_gitlab_event(payload: dict):
    """Background task wrapper for GitLab webhooks."""
    process_webhook_event(
        source="gitlab",
        payload=payload,
        event_type_prefix="gitlab"
    )

# HTTP Endpoints
# =============================================================================

@router.post("/jira")
async def receive_jira_webhook(
    request: Request,
    background_tasks: BackgroundTasks
):
    """
    Receive and validate Jira webhook, then process in background.
    Returns 200 immediately to prevent timeout.
    """
    if not verify_jira_secret(request):
        logger.warning("Rejected Jira webhook: missing or invalid shared secret")
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    
    # Fast validation (synchronous)
    is_valid, error = validate_jira_payload(payload)
    if not is_valid:
        logger.warning(f"Invalid Jira payload: {error}")
        return JSONResponse(
            status_code=200,
            content={"status": "ignored", "reason": error}
        )
    
    background_tasks.add_task(process_jira_event, payload)
    
    return {
        "status": "accepted",
        "message": "Processing in background"
    }

@router.post("/gitlab")
async def receive_gitlab_webhook(
    request: Request,
    background_tasks: BackgroundTasks
):
    """
    Receive and validate GitLab webhook, then process in background.
    Returns 200 immediately to prevent timeout.
    """
    if not verify_gitlab_token(request):
        logger.warning("Rejected GitLab webhook: missing or invalid X-Gitlab-Token")
        raise HTTPException(status_code=401, detail="Invalid webhook token")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    
    # Fast validation (synchronous)
    is_valid, error = validate_gitlab_payload(payload)
    if not is_valid:
        logger.warning(f"Invalid GitLab payload: {error}")
        return JSONResponse(
            status_code=200,
            content={"status": "ignored", "reason": error}
        )
    
    background_tasks.add_task(process_gitlab_event, payload)
    
    return {
        "status": "accepted",
        "message": "Processing in background"
    }

# =============================================================================
# Debug Endpoints (Thesis Utilities)
# =============================================================================

@router.get("/debug/state")
async def get_workflow_state():
    """View current in-memory state of DORA metrics tracking."""
    manager = get_state_manager()
    state = manager.get_all_state()
    
    return {
        "count": state.get("count", 0),
        "active_workflows": state.get("active_workflows", {}),
        "message": "Workflows waiting for deployment events with matching Trace IDs.",
        "note": "Control group will show Trace ID mismatches. Experimental will show matches."
    }

@router.post("/debug/reset")
async def reset_state():
    """Reset the internal state manager."""
    manager = get_state_manager()
    manager.reset()
    
    logger.info("🔄 State manager manually reset via debug endpoint")
    
    return {
        "status": "reset",
        "message": "Workflow state cleared. Ready for new experiment run."
    }