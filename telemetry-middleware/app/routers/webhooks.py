"""
Webhook Router - Receives and processes Jira/GitLab webhooks

Creates OpenTelemetry spans with deterministic trace context for each
webhook event, enabling unified observability across the delivery workflow.

"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse

from app.schemas.span_factory import get_span_factory
from app.schemas.unified_schema import UnifiedEvent

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

# Directory for saving payloads (for debugging/analysis)
PAYLOAD_DIR = Path("captured_payloads")
PAYLOAD_DIR.mkdir(exist_ok=True)


def save_payload(source: str, payload: dict) -> str:
    """Save webhook payload to file for debugging."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"{source}_{timestamp}.json"
    filepath = PAYLOAD_DIR / filename
    
    with open(filepath, "w") as f:
        json.dump(payload, f, indent=2, default=str)
    
    return filename


@router.post("/jira")
async def receive_jira_webhook(request: Request):
    """
    Receive Jira webhook events.
    
    Creates a span with deterministic TraceID based on the Jira issue key.
    All events for the same issue will appear in the same trace in Jaeger.
    
    Supported events:
    - jira:issue_created
    - jira:issue_updated
    """
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {e}")
    
    # Save payload for debugging
    filename = save_payload("jira", payload)
    
    # Get span factory and create span
    factory = get_span_factory()
    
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
        
    except Exception as e:
        logger.error(f"❌ Error processing Jira webhook: {e}")
        # Try to end span with error if it was created
        raise HTTPException(status_code=500, detail=str(e))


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
    """
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {e}")
    
    # Determine event type from payload
    object_kind = payload.get("object_kind", "unknown")
    
    # Save payload for debugging
    filename = save_payload(f"gitlab_{object_kind}", payload)
    
    # Get span factory and create span
    factory = get_span_factory()
    
    try:
        span, event = factory.create_span_from_webhook("gitlab", payload)
        
        # Add processing event
        span.add_event("Webhook payload saved", {"filename": filename})
        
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
        
    except Exception as e:
        logger.error(f"❌ Error processing GitLab webhook: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/debug")
async def debug_webhook(request: Request):
    """
    Debug endpoint - echoes the payload without processing.
    
    Use this to inspect webhook payloads before implementing handlers.
    """
    try:
        payload = await request.json()
    except Exception:
        payload = {"error": "Could not parse JSON", "body": await request.body()}
    
    filename = save_payload("debug", payload)
    
    return {
        "status": "debug",
        "filename": filename,
        "headers": dict(request.headers),
        "payload_keys": list(payload.keys()) if isinstance(payload, dict) else None,
        "payload": payload,
    }


@router.get("/payloads")
async def list_payloads():
    """List all captured webhook payloads."""
    files = sorted(PAYLOAD_DIR.glob("*.json"), reverse=True)
    return {
        "count": len(files),
        "files": [f.name for f in files[:50]],  # Last 50
    }


@router.get("/payloads/{filename}")
async def get_payload(filename: str):
    """Get a specific captured payload."""
    filepath = PAYLOAD_DIR / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Payload not found")
    
    with open(filepath) as f:
        return json.load(f)


@router.get("/test-correlation/{jira_key}")
async def test_correlation(jira_key: str):
    """
    Test endpoint to verify deterministic correlation.
    
    Creates a test span with the given Jira key to verify
    the TraceID generation is working correctly.
    
    Example: GET /webhook/test-correlation/TE-14
    """
    from app.schemas.correlation_engine import CorrelationEngine
    from opentelemetry import trace
    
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
