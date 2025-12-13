"""
Webhook Receiver Endpoints with Unified Signal Processing

Receives webhook events from Jira and GitLab, transforms them into
UnifiedEvents using deterministic trace correlation, logs full payloads,
and saves them to files for analysis.

"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Request, HTTPException, Header

from app.schemas.correlation_engine import extract_jira_key
from app.schemas.unified_schema import UnifiedEvent
from app.schemas.mappers import (
    map_jira_event,
    map_gitlab_push_event,
    map_gitlab_mr_event,
    map_gitlab_pipeline_event,
    map_gitlab_deployment_event,
)


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Create directory for captured payloads
PAYLOAD_DIR = Path("captured_payloads")
PAYLOAD_DIR.mkdir(exist_ok=True)

router = APIRouter()


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def save_payload(source: str, event_type: str, payload: dict) -> str:
    """Save webhook payload to file for analysis."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{source}_{event_type}_{timestamp}.json"
    filepath = PAYLOAD_DIR / filename
    
    with open(filepath, "w") as f:
        json.dump(payload, f, indent=2, default=str)
    
    logger.info(f"💾 Payload saved to: {filepath}")
    return str(filepath)


def _log_correlation(unified_event: UnifiedEvent, source: str) -> None:
    """Log correlation information for a unified event."""
    logger.info(
        f"🔗 {source.upper()} event correlated | "
        f"TraceID: {unified_event.trace_id[:16]}... | "
        f"JiraKey: {unified_event.jira_key} | "
        f"Type: {unified_event.event_type.value}"
    )


def _route_gitlab_event(payload: dict, object_kind: str) -> Optional[UnifiedEvent]:
    """
    Route GitLab webhook to the appropriate mapper.
    
    Args:
        payload: Raw webhook payload
        object_kind: GitLab event type (push, merge_request, pipeline, deployment)
        
    Returns:
        UnifiedEvent or None if not supported/no Jira key
    """
    mapper_map = {
        "push": map_gitlab_push_event,
        "merge_request": map_gitlab_mr_event,
        "pipeline": map_gitlab_pipeline_event,
        "deployment": map_gitlab_deployment_event,
    }
    
    mapper = mapper_map.get(object_kind)
    if mapper:
        return mapper(payload)
    
    return None


# ============================================================
# JIRA WEBHOOK ENDPOINT
# ============================================================

@router.post("/jira")
async def receive_jira_webhook(request: Request) -> dict[str, Any]:
    """
    Receive webhook events from Jira.
    
    Jira sends events for issue creation, updates, transitions, etc.
    This endpoint:
    1. Extracts the Jira key
    2. Generates a deterministic TraceID (MD5 of Jira key)
    3. Transforms payload into a UnifiedEvent
    4. Saves payload for analysis
    """
    try:
        payload = await request.json()
        
        # Extract event details
        webhook_event = payload.get("webhookEvent", "unknown")
        issue = payload.get("issue", {})
        issue_key = issue.get("key", "unknown")
        issue_summary = issue.get("fields", {}).get("summary", "No summary")
        
        # Log receipt
        logger.info("=" * 60)
        logger.info(f"📥 JIRA WEBHOOK RECEIVED")
        logger.info(f"   Event Type: {webhook_event}")
        logger.info(f"   Issue Key:  {issue_key}")
        logger.info(f"   Summary:    {issue_summary}")
        
        # Transform to UnifiedEvent
        unified_event = map_jira_event(payload)
        
        # Build response
        response: dict[str, Any] = {
            "status": "received",
            "source": "jira",
            "event_type": webhook_event,
            "issue_key": issue_key,
        }
        
        if unified_event:
            _log_correlation(unified_event, "jira")
            
            # Add correlation info to response
            response["status"] = "processed"
            response["correlation"] = {
                "trace_id": unified_event.trace_id,
                "span_id": unified_event.span_id,
                "jira_key": unified_event.jira_key,
                "event_type": unified_event.event_type.value,
                "status": unified_event.status,
                "previous_status": unified_event.previous_status,
            }
            
            # TODO: Export to OpenTelemetry collector
            # await export_span(unified_event)
            
        else:
            logger.warning(f"⚠️ Could not create UnifiedEvent for {issue_key}")
            response["correlation"] = None
        
        logger.info("=" * 60)
        
        # Save payload for analysis
        saved_path = save_payload("jira", webhook_event.replace(":", "_"), payload)
        response["saved_to"] = saved_path
        
        return response
        
    except Exception as e:
        logger.error(f"❌ Error processing Jira webhook: {e}")
        raise HTTPException(status_code=400, detail=str(e))


# ============================================================
# GITLAB WEBHOOK ENDPOINT
# ============================================================

@router.post("/gitlab")
async def receive_gitlab_webhook(
    request: Request,
    x_gitlab_event: str = Header(None, alias="X-Gitlab-Event"),
) -> dict[str, Any]:
    """
    Receive webhook events from GitLab.
    
    GitLab sends events for pushes, merge requests, pipeline status, 
    and deployments. This endpoint:
    1. Extracts Jira key from branch/commit/MR
    2. Generates deterministic TraceID
    3. Transforms payload into UnifiedEvent
    4. Saves payload for analysis
    """
    try:
        payload = await request.json()
        
        # Determine event type
        object_kind = payload.get("object_kind", "unknown")
        event_name = x_gitlab_event or object_kind
        
        # Extract relevant info based on event type (for logging)
        details = _extract_gitlab_details(payload, object_kind)
        
        # Log receipt
        logger.info("=" * 60)
        logger.info(f"📥 GITLAB WEBHOOK RECEIVED")
        logger.info(f"   Event Type: {object_kind}")
        for key, value in details.items():
            logger.info(f"   {key}: {value}")
        
        # Transform to UnifiedEvent
        unified_event = _route_gitlab_event(payload, object_kind)
        
        # Build response
        response: dict[str, Any] = {
            "status": "received",
            "source": "gitlab",
            "event_type": object_kind,
            "details": details,
        }
        
        if unified_event:
            _log_correlation(unified_event, "gitlab")
            
            # Add correlation info to response
            response["status"] = "processed"
            response["correlation"] = {
                "trace_id": unified_event.trace_id,
                "span_id": unified_event.span_id,
                "jira_key": unified_event.jira_key,
                "event_type": unified_event.event_type.value,
                "ref": unified_event.ref,
                "commit_sha": unified_event.commit_sha,
                "environment": unified_event.environment,
            }
            
            # TODO: Export to OpenTelemetry collector
            # await export_span(unified_event)
            
        else:
            jira_key = extract_jira_key(payload, "gitlab")
            if not jira_key:
                logger.warning(f"⚠️ No Jira key found in {object_kind} event")
                response["correlation"] = None
                response["correlation_reason"] = "no_jira_key_found"
            else:
                logger.info(f"ℹ️ Unsupported event type: {object_kind}")
                response["correlation"] = None
                response["correlation_reason"] = "unsupported_event_type"
        
        logger.info("=" * 60)
        
        # Save payload for analysis
        saved_path = save_payload("gitlab", object_kind, payload)
        response["saved_to"] = saved_path
        
        return response
        
    except Exception as e:
        logger.error(f"❌ Error processing GitLab webhook: {e}")
        raise HTTPException(status_code=400, detail=str(e))


def _extract_gitlab_details(payload: dict, object_kind: str) -> dict[str, Any]:
    """Extract human-readable details from GitLab payload for logging."""
    details: dict[str, Any] = {}
    
    if object_kind == "push":
        ref = payload.get("ref", "")
        branch = ref.split("/")[-1]
        commits = payload.get("commits", [])
        details = {
            "branch": branch,
            "commit_count": len(commits),
            "last_commit": commits[-1].get("message", "")[:50] if commits else "N/A"
        }
        
    elif object_kind == "pipeline":
        attrs = payload.get("object_attributes", {})
        details = {
            "pipeline_id": attrs.get("id"),
            "status": attrs.get("status"),
            "ref": attrs.get("ref"),
            "source": attrs.get("source")
        }
        
    elif object_kind == "deployment":
        details = {
            "deployment_id": payload.get("deployment_id"),
            "status": payload.get("status"),
            "environment": payload.get("environment")
        }
        
    elif object_kind == "merge_request":
        attrs = payload.get("object_attributes", {})
        details = {
            "mr_id": attrs.get("iid"),
            "title": attrs.get("title", "")[:50],
            "source_branch": attrs.get("source_branch"),
            "target_branch": attrs.get("target_branch"),
            "state": attrs.get("state")
        }
    
    return details


# ============================================================
# PAYLOAD MANAGEMENT ENDPOINTS
# ============================================================

@router.get("/payloads")
async def list_captured_payloads() -> dict[str, Any]:
    """List all captured webhook payloads."""
    files = list(PAYLOAD_DIR.glob("*.json"))
    return {
        "count": len(files),
        "payloads": [
            {
                "filename": f.name,
                "size_bytes": f.stat().st_size,
                "created": datetime.fromtimestamp(f.stat().st_ctime).isoformat()
            }
            for f in sorted(files, key=lambda x: x.stat().st_ctime, reverse=True)
        ]
    }


@router.get("/payloads/{filename}")
async def get_captured_payload(filename: str) -> dict[str, Any]:
    """Retrieve a specific captured payload."""
    filepath = PAYLOAD_DIR / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail=f"Payload {filename} not found")
    
    with open(filepath) as f:
        return json.load(f)


# ============================================================
# DEBUG ENDPOINT
# ============================================================

@router.post("/debug")
async def debug_webhook(request: Request) -> dict[str, Any]:
    """
    Debug endpoint that echoes the received payload.
    
    Useful for inspecting webhook payloads during development.
    """
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    
    headers = dict(request.headers)
    
    return {
        "status": "debug",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "headers": headers,
        "payload": payload,
    }
