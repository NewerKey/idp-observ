"""
Router that handles HTTP request/response and delegates the work
"""
import logging
from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse

from app.metrics import DEPLOYMENTS_COUNTER, LEAD_TIME_HISTOGRAM
from app.services.payload_service import (
    save_payload, 
    validate_jira_payload, 
    validate_gitlab_payload
)

from opentelemetry import context
from app.schemas.span_factory import get_span_factory, add_span_event
from app.schemas.unified_schema import EventType
from app.services.state_manager import get_state_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

# =============================================================================
# Webhook Endpoints
# =============================================================================
def process_jira_event(payload: dict):
    """Background task logic for Jira."""
    factory = get_span_factory()
    token = context.attach(context.Context()) # Detach ghost parents
    
    try:
        span, event = factory.create_span_from_webhook("jira", payload)
        
        filename = save_payload(f"jira_{event.event_type.value}", payload)
        add_span_event(span, "payload.saved", {"filename": filename})
        add_span_event(span, "processing.complete")
        
        factory.end_span_success(span)
        logger.info(f"Processed Jira Event: {event.jira_key}")
        
    except Exception as e:
        logger.error(f"Background processing failed for Jira: {e}", exc_info=True)
    finally:
        context.detach(token)

def process_gitlab_event(payload: dict):
    """Background task logic for GitLab (includes DORA metrics)."""
    factory = get_span_factory()
    state_manager = get_state_manager()
    token = context.attach(context.Context())
    
    try:
        span, event = factory.create_span_from_webhook("gitlab", payload)

        if span is None or event is None:
            logger.info("⚠️ GitLab event ignored: No associated Jira key found in branch/commit.")
            return # Stop the background task here
        
        # Save payload
        filename = save_payload(f"gitlab_{event.event_type.value}", payload)
        add_span_event(span, "payload.saved", {"filename": filename})
        
        # --- DORA METRICS LOGIC ---
        if event.event_type == EventType.COMMIT_PUSHED and event.jira_key:
            state_manager.record_first_commit(event.jira_key, event.timestamp)
            
        if event.event_type == EventType.DEPLOYMENT_COMPLETED:
            service = event.project or "unknown"
            status = event.status or "unknown"
            
            # Metric 1: Frequency
            if status in ["success", "failed"]:
                DEPLOYMENTS_COUNTER.labels(service_name=service, status=status).inc()
            
            # Metric 2: Lead Time
            if status == "success" and event.jira_key:
                commit_time = state_manager.get_and_clear_commit_time(event.jira_key)
                if commit_time:
                    lead_time = (event.timestamp - commit_time).total_seconds()
                    if lead_time >= 0:
                        LEAD_TIME_HISTOGRAM.labels(service_name=service, jira_key=event.jira_key).observe(lead_time)

        factory.end_span_success(span)
        logger.info(f"Processed GitLab Event for {event.jira_key}")

    except Exception as e:
        logger.error(f"Background processing failed for GitLab: {e}", exc_info=True)
    finally:
        context.detach(token)


@router.post("/jira")
async def receive_jira_webhook(request: Request, background_tasks: BackgroundTasks):
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    # Fast Validation
    is_valid, error = validate_jira_payload(payload)
    if not is_valid:
        logger.warning(f"Invalid Jira payload: {error}")
        # Return 200 to prevent Jira from disabling hooks, but log error
        return JSONResponse(status_code=200, content={"status": "ignored", "reason": error})

    # Fire and Forget
    background_tasks.add_task(process_jira_event, payload)
    
    return {"status": "accepted", "message": "Processing in background"}

@router.post("/gitlab")
async def receive_gitlab_webhook(request: Request, background_tasks: BackgroundTasks):
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    is_valid, error = validate_gitlab_payload(payload)
    if not is_valid:
        logger.warning(f"Invalid GitLab payload: {error}")
        return JSONResponse(status_code=200, content={"status": "ignored", "reason": error})

    background_tasks.add_task(process_gitlab_event, payload)
    
    return {"status": "accepted", "message": "Processing in background"}

# DEBUG ENDPOINTS (Thesis Utilities)

@router.get("/debug/state")
async def get_workflow_state():
    """
    View the current in-memory state of DORA metrics tracking.
    Shows which Jira keys have a 'First Commit' recorded but no deployment yet.
    """
    manager = get_state_manager()
    state = manager.get_all_state()
    
    return {
        "count": len(state),
        "active_workflows": state,
        "message": "These keys are waiting for a deployment event to calculate Lead Time."
    }

@router.post("/debug/reset")
async def reset_state():
    """
    Reset the internal state manager.
    Useful when starting a new experiment run for the thesis.
    """
    manager = get_state_manager()
    manager.reset()
    
    # Also reset the Prometheus counters if you want a true clean slate
    # (Optional: depends if you want to clear historical metrics too)
    from app.metrics import DEPLOYMENTS_COUNTER, LEAD_TIME_HISTOGRAM
    # Note: Prometheus client doesn't easily support clearing all metrics without restart,
    # but clearing our app state ensures no OLD commits trigger NEW lead times.
    
    return {"status": "reset", "message": "Workflow state cleared."}