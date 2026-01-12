"""
Webhook Router - Receives and processes Jira/GitLab webhooks

Creates OpenTelemetry spans with deterministic trace context for each
webhook event, enabling unified observability across the delivery workflow.

TE-38: Enhanced with proper error handling and input validation.
TE-54: Added Prometheus metrics for DORA tracking
TE-Fix: Added Context detachment to prevent 'Ghost Parents' from Ngrok headers.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple


from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram

# --- Fix: Import context to sever links to Ngrok Headers
from opentelemetry import trace, context

from app.schemas.span_factory import get_span_factory, add_span_event
from app.schemas.unified_schema import UnifiedEvent, EventType
from app.services.state_manager import get_state_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

# Directory for saving payloads (for debugging/analysis)
PAYLOAD_DIR = Path("captured_payloads")
PAYLOAD_DIR.mkdir(exist_ok=True)


# This counter will track the number of deployments, our first DORA metric.
DEPLOYMENTS_COUNTER = Counter(
    "dora_deployments_total",
    "Total number of deployments",
    ["service_name", "status"]
)


# Histogram for Lead Time (Prometheus)
LEAD_TIME_BUCKETS = [300, 900, 3600, 14400, 86400, 259200, 604800]
LEAD_TIME_HISTOGRAM = Histogram(
    "dora_lead_time_for_change_seconds",
    "Distribution of lead time for changes (first commit to deploy)",
    ["service_name"],
    buckets=LEAD_TIME_BUCKETS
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
    """
    try:
        payload = await request.json()
    except Exception as e:
        logger.warning(f"⚠️ Jira webhook: Failed to parse body - {e}")
        raise HTTPException(status_code=400, detail=f"Failed to parse request body: {str(e)}")

    factory = get_span_factory()
    span = None

    # --- Ghost Parent Fix: Detach Context ---
    # We attach an empty Context so the factory creates a ROOT span,
    # ignoring any headers sent by Ngrok or Jira.

    token = context.attach(context.Context())
    
    try:
        # --- Step 1: Create the span ---
        span, event = factory.create_span_from_webhook("jira", payload)
        
        # --- Step 2: Add structured processing events ---
        add_span_event(span, "payload.validated")
        
        filename = save_payload(f"jira_{event.event_type.value}", payload)
        add_span_event(span, "payload.saved", {"filename": filename})

        # --- Step 3: Finalize and end the span ---
        add_span_event(span, "processing.complete")
        factory.end_span_success(span)
        
        return JSONResponse(
            status_code=200,
            content={
                "status": "received",
                "trace_id": event.trace_id,
                "jaeger_url": f"http://localhost:16686/trace/{event.trace_id}",
            }
        )
        
    except Exception as e:
        logger.error(f"❌ Error processing Jira webhook: {e}", exc_info=True)
        if span is not None:
            add_span_event(span, "processing.failed", {"error": str(e)})
            factory.end_span_error(span, e)
        
        raise HTTPException(
            status_code=500,
            detail="Internal error processing webhook. Check server logs."
        )
    finally:
        context.detach(token)

@router.post("/gitlab")
async def receive_gitlab_webhook(request: Request):
    """
    Receive GitLab webhook events.
    """
    try:
        payload = await request.json()
    except Exception as e:
        logger.warning(f"⚠️ GitLab webhook: Failed to parse body - {e}")
        raise HTTPException(status_code=400, detail=f"Failed to parse request body: {str(e)}")
    
    factory = get_span_factory()
    state_manager = get_state_manager()
    span = None

    token = context.attach(context.Context())
    
    try:
        # --- Step 1: Create the span (this now adds correlation events) ---
        span, event = factory.create_span_from_webhook("gitlab", payload)
        
        # --- Step 2: Add structured processing events ---
        add_span_event(span, "payload.validated")
        
        filename = save_payload(f"gitlab_{event.event_type.value}", payload)
        add_span_event(span, "payload.saved", {"filename": filename})
        
        # --- Step 3: Increment DORA metric for deployment events ---
        if event.event_type == EventType.COMMIT_PUSHED and event.jira_key and event.timestamp:
            add_span_event(span, "lead_time.start.candidate")
            state_manager.record_first_commit(event.jira_key, event.timestamp)
                                              
        if event.event_type == EventType.DEPLOYMENT_COMPLETED:
            service_name = event.project or "unknown_service"
            status = event.status or "unknown"
            
            # 1. Increment deployment frequency counter
            if status in ["success", "failed"]:
                DEPLOYMENTS_COUNTER.labels(service_name=service_name, status=status).inc()
                add_span_event(
                    span, 
                    "metric.incremented", 
                    {"metric.name": "dora_deployments_total", "status": status}
                )

            # 2. On SUCCESS, calculate and record lead time
            if status == "success" and event.jira_key and event.timestamp:
                add_span_event(span, "lead_time.end.received")
                commit_time = state_manager.get_and_clear_commit_time(event.jira_key)
                
                if commit_time:
                    lead_time_seconds = (event.timestamp - commit_time).total_seconds()
                    
                    # Ensure lead time is not negative
                    if lead_time_seconds >= 0:
                        LEAD_TIME_HISTOGRAM.labels(service_name=service_name).observe(lead_time_seconds)
                        add_span_event(
                            span, 
                            "metric.observed",
                            {
                                "metric.name": "dora_lead_time_for_change_seconds",
                                "value": lead_time_seconds,
                                "service.name": service_name
                            }
                        )
                    else:
                        add_span_event(span, "lead_time.calculation.failed", {"reason": "Negative lead time calculated, check clock sync."})
                else:
                    add_span_event(span, "lead_time.calculation.failed", {"reason": "Start commit time not found in state manager."})
        
        
        # --- Step 4: Finalize and end the span ---
        add_span_event(span, "processing.complete")
        factory.end_span_success(span)
        
        return JSONResponse(
            status_code=200,
            content={
                "status": "received",
                "trace_id": event.trace_id,
                "jaeger_url": f"http://localhost:16686/trace/{event.trace_id}",
            }
        )
        
    except Exception as e:
        logger.error(f"❌ Error processing GitLab webhook: {e}", exc_info=True)
        if span is not None:
            # Add the error as an event on the span for visibility in Jaeger
            add_span_event(span, "processing.failed", {"error": str(e)})
            factory.end_span_error(span, e)
        
        raise HTTPException(
            status_code=500,
            detail="Internal error processing webhook. Check server logs."
        )
    finally:
        context.detach(token)
    
"""
@router.post("/debug")
async def debug_webhook(request: Request):
    #Debug endpoint - echoes the payload without processing.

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

"""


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
    """
    # Validate jira_key format (basic check)
    if not jira_key or len(jira_key) > 50:
        raise HTTPException(status_code=400, detail="Invalid Jira key format")
    
    from app.schemas.correlation_engine import CorrelationEngine    
    try:
        engine = CorrelationEngine()
        trace_id = engine.generate_trace_id(jira_key)
        span_id = engine.generate_span_id()
        
        # Create a test span
        factory = get_span_factory()
        tracer = trace.get_tracer("telemetry-middleware")
        
        # --- Ghost Parent Fix ---
        # Explicitly pass empty context here since we are calling start_as_current_span directly
        with tracer.start_as_current_span(
            f"test.correlation.{jira_key}", 
            context=context.Context()
        ) as span:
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
