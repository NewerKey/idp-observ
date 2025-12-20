"""
Webhook Router - Receives and processes Jira/GitLab webhooks

Creates OpenTelemetry spans with deterministic trace context for each
webhook event, enabling unified observability across the delivery workflow.

TE-38: Enhanced with proper error handling and input validation.
TE-54: Added Prometheus metrics for DORA tracking
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse

from prometheus_client import Counter

from app.schemas.span_factory import get_span_factory
from app.schemas.unified_schema import UnifiedEvent

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

# Directory for saving payloads (for debugging/analysis)
PAYLOAD_DIR = Path("captured_payloads")
PAYLOAD_DIR.mkdir(exist_ok=True)


# This counter will track the number of deployments, our first DORA metric.
# The labels allow us to slice the data by service and result status.
DEPLOYMENTS_COUNTER = Counter(
    "dora_deployments_total",
    "Total number of deployments",
    ["service_name", "status"]
)

# =============================================================================
# Helper Functions
# =============================================================================

def save_payload(source: str, payload: dict) -> str:
    """Save webhook payload to file for debugging."""
    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{source}_{timestamp}.json"
        filepath = PAYLOAD_DIR / filename
        
        with open(filepath, "w") as f:
            json.dump(payload, f, indent=2, default=str)
        
        return filename
    except Exception as e:
        logger.warning(f"Failed to save payload: {e}")
        return "save_failed"


def validate_jira_payload(payload: dict) -> Tuple[bool, Optional[str]]:
    """
    Validate Jira webhook payload has required fields.
    
    Returns:
        (is_valid, error_message)
    """
    if not isinstance(payload, dict):
        return False, "Payload must be a JSON object"
    
    if "issue" not in payload:
        return False, "Missing required field: issue"
    
    issue = payload.get("issue", {})
    if not isinstance(issue, dict):
        return False, "Field 'issue' must be an object"
    
    if "key" not in issue:
        return False, "Missing required field: issue.key"
    
    return True, None


def validate_gitlab_payload(payload: dict) -> Tuple[bool, Optional[str]]:
    """
    Validate GitLab webhook payload has required fields.
    
    Returns:
        (is_valid, error_message)
    """
    if not isinstance(payload, dict):
        return False, "Payload must be a JSON object"
    
    # GitLab payloads should have object_kind or event_type
    if "object_kind" not in payload and "event_type" not in payload:
        return False, "Missing required field: object_kind or event_type"
    
    return True, None


# =============================================================================
# Webhook Endpoints
# =============================================================================

@router.post("/jira")
async def receive_jira_webhook(request: Request):
    """
    Receive Jira webhook events.
    
    Creates a span with deterministic TraceID based on the Jira issue key.
    All events for the same issue will appear in the same trace in Jaeger.
    
    Supported events:
    - jira:issue_created
    - jira:issue_updated
    
    Error Handling (TE-38):
    - 400: Invalid JSON or missing required fields
    - 500: Internal processing error (span creation failed)
    - 200: Success
    """
    # --- Step 1: Parse JSON ---
    try:
        payload = await request.json()
    except json.JSONDecodeError as e:
        logger.warning(f"⚠️ Jira webhook: Invalid JSON - {e}")
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {str(e)}")
    except Exception as e:
        logger.warning(f"⚠️ Jira webhook: Failed to parse body - {e}")
        raise HTTPException(status_code=400, detail=f"Failed to parse request body: {str(e)}")
    
    # --- Step 2: Validate required fields ---
    is_valid, error_msg = validate_jira_payload(payload)
    if not is_valid:
        logger.warning(f"⚠️ Jira webhook: Validation failed - {error_msg}")
        raise HTTPException(status_code=400, detail=error_msg)
    
    # --- Step 3: Save payload for debugging ---
    filename = save_payload("jira", payload)
    
    # --- Step 4: Create span with error handling ---
    factory = get_span_factory()
    span = None
    
    try:
        span, event = factory.create_span_from_webhook("jira", payload)
        
        # Add processing event
        span.add_event("Webhook payload saved", {"filename": filename})
        
        # Log the correlation
        logger.info(
            f"🎫 Jira webhook received | "
            f"Event: {event.event_type.value} | "
            f"Key: {event.jira_key} | "
            f"TraceID: {event.trace_id[:8]}..."
        )
        
        # End span successfully
        factory.end_span_success(span)
        
        return JSONResponse(
            status_code=200,
            content={
                "status": "received",
                "source": "jira",
                "event_type": event.event_type.value,
                "jira_key": event.jira_key,
                "trace_id": event.trace_id,
                "span_id": event.span_id,
                "filename": filename,
                "jaeger_url": f"http://localhost:16686/trace/{event.trace_id}",
            }
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions (validation errors)
        raise
    except Exception as e:
        # Log the full error with stack trace
        logger.error(f"❌ Error processing Jira webhook: {e}", exc_info=True)
        
        # Try to end span with error if it was created
        if span is not None:
            try:
                factory.end_span_error(span, e)
            except Exception:
                pass  # Don't fail on cleanup
        
        # Return 500 but don't crash the service
        raise HTTPException(
            status_code=500, 
            detail="Internal error processing webhook. Check server logs."
        )


@router.post("/gitlab")
async def receive_gitlab_webhook(request: Request):
    """
    Receive GitLab webhook events.
    
    Extracts Jira key from branch names, commit messages, or MR titles
    to create spans with deterministic TraceIDs.
    
    Supported events:
    - Push events (branch creation, commits)
    - Merge request events (opened, merged)
    - Pipeline events (started, completed)
    - Deployment events (started, completed)
    
    Error Handling (TE-38):
    - 400: Invalid JSON or missing required fields
    - 500: Internal processing error
    - 200: Success (even if no Jira key found - logged as warning)
    """
    # --- Step 1: Parse JSON ---
    try:
        payload = await request.json()
    except json.JSONDecodeError as e:
        logger.warning(f"⚠️ GitLab webhook: Invalid JSON - {e}")
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {str(e)}")
    except Exception as e:
        logger.warning(f"⚠️ GitLab webhook: Failed to parse body - {e}")
        raise HTTPException(status_code=400, detail=f"Failed to parse request body: {str(e)}")
    
    # --- Step 2: Validate required fields ---
    is_valid, error_msg = validate_gitlab_payload(payload)
    if not is_valid:
        logger.warning(f"⚠️ GitLab webhook: Validation failed - {error_msg}")
        raise HTTPException(status_code=400, detail=error_msg)
    
    # --- Step 3: Determine event type and save payload ---
    object_kind = payload.get("object_kind", payload.get("event_type", "unknown"))
    filename = save_payload(f"gitlab_{object_kind}", payload)
    
    # --- Step 4: Create span with error handling ---
    factory = get_span_factory()
    span = None
    
    try:
        span, event = factory.create_span_from_webhook("gitlab", payload)
        
        # Add processing event
        span.add_event("Webhook payload saved", {"filename": filename})

        # Increment DORA metric for deployment events ---
        if event.event_type == UnifiedEvent.EventType.GITLAB_DEPLOYMENT:
            service_name = event.service_name or "unknown_service"
            status = event.status or "unknown"

            if status in ["success", "failed"]:
                DEPLOYMENTS_COUNTER.labels(service_name=service_name, status=status).inc()
                logger.info(f"📈 Incremented dora_deployments_total | service: {service_name}, status: {status}")
        
        # Check if we found a Jira key
        if event.jira_key:
            logger.info(
                f"🦊 GitLab webhook received | "
                f"Event: {event.event_type.value} | "
                f"Key: {event.jira_key} | "
                f"TraceID: {event.trace_id[:8]}..."
            )
        else:
            logger.warning(
                f"⚠️ GitLab webhook without Jira key | "
                f"Event: {event.event_type.value} | "
                f"TraceID: {event.trace_id[:8]}... (random)"
            )
        
        # End span successfully
        factory.end_span_success(span)
        
        return JSONResponse(
            status_code=200,
            content={
                "status": "received",
                "source": "gitlab",
                "object_kind": object_kind,
                "event_type": event.event_type.value,
                "jira_key": event.jira_key,
                "trace_id": event.trace_id,
                "span_id": event.span_id,
                "correlated": event.jira_key is not None,
                "filename": filename,
                "jaeger_url": f"http://localhost:16686/trace/{event.trace_id}",
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Error processing GitLab webhook: {e}", exc_info=True)
        
        if span is not None:
            try:
                factory.end_span_error(span, e)
            except Exception:
                pass
        
        raise HTTPException(
            status_code=500,
            detail="Internal error processing webhook. Check server logs."
        )


@router.post("/debug")
async def debug_webhook(request: Request):
    """
    Debug endpoint - echoes the payload without processing.
    
    Use this to inspect webhook payloads before implementing handlers.
    Always returns 200 to avoid webhook retry loops.
    """
    try:
        payload = await request.json()
    except Exception as e:
        # For debug endpoint, still return 200 with error info
        body = await request.body()
        payload = {
            "parse_error": str(e),
            "raw_body": body.decode('utf-8', errors='replace')[:1000]
        }
    
    filename = save_payload("debug", payload)
    
    return JSONResponse(
        status_code=200,
        content={
            "status": "debug",
            "filename": filename,
            "headers": dict(request.headers),
            "payload_keys": list(payload.keys()) if isinstance(payload, dict) else None,
            "payload": payload,
        }
    )


@router.get("/payloads")
async def list_payloads():
    """List all captured webhook payloads."""
    try:
        files = sorted(PAYLOAD_DIR.glob("*.json"), reverse=True)
        return {
            "count": len(files),
            "files": [f.name for f in files[:50]],  # Last 50
        }
    except Exception as e:
        logger.error(f"Failed to list payloads: {e}")
        return {"count": 0, "files": [], "error": str(e)}


@router.get("/payloads/{filename}")
async def get_payload(filename: str):
    """Get a specific captured payload."""
    # Security: prevent path traversal
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    
    filepath = PAYLOAD_DIR / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Payload not found")
    
    try:
        with open(filepath) as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to read payload {filename}: {e}")
        raise HTTPException(status_code=500, detail="Failed to read payload file")


@router.get("/test-correlation/{jira_key}")
async def test_correlation(jira_key: str):
    """
    Test endpoint to verify deterministic correlation.
    
    Creates a test span with the given Jira key to verify
    the TraceID generation is working correctly.
    
    Example: GET /webhooks/test-correlation/TE-14
    """
    # Validate jira_key format (basic check)
    if not jira_key or len(jira_key) > 50:
        raise HTTPException(status_code=400, detail="Invalid Jira key format")
    
    from app.schemas.correlation_engine import CorrelationEngine
    from opentelemetry import trace
    
    try:
        engine = CorrelationEngine()
        trace_id = engine.generate_trace_id(jira_key)
        span_id = engine.generate_span_id()
        
        # Create a test span
        factory = get_span_factory()
        tracer = trace.get_tracer("telemetry-middleware")
        
        with tracer.start_as_current_span(f"test.correlation.{jira_key}") as span:
            span.set_attribute("jira.key", jira_key)
            span.set_attribute("test.trace_id", trace_id)
            span.set_attribute("test.purpose", "Verify deterministic correlation")
            span.add_event(f"Testing correlation for {jira_key}")
        
        return {
            "jira_key": jira_key,
            "trace_id": trace_id,
            "span_id": span_id,
            "message": f"TraceID for {jira_key} will always be {trace_id}",
            "verify": "Send multiple webhooks with this Jira key - they should share this TraceID",
            "jaeger_url": f"http://localhost:16686/trace/{trace_id}",
        }
    except Exception as e:
        logger.error(f"Test correlation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
