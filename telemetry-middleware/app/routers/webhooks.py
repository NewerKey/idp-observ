"""
Webhook Receiver Endpoints (Enhanced for Testing)

Receives webhook events from Jira and GitLab, logs full payloads,
and saves them to files for analysis.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Request, HTTPException
from typing import Any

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


def save_payload(source: str, event_type: str, payload: dict) -> str:
    """Save webhook payload to file for analysis."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{source}_{event_type}_{timestamp}.json"
    filepath = PAYLOAD_DIR / filename
    
    with open(filepath, "w") as f:
        json.dump(payload, f, indent=2, default=str)
    
    logger.info(f"💾 Payload saved to: {filepath}")
    return str(filepath)


@router.post("/jira")
async def receive_jira_webhook(request: Request) -> dict[str, Any]:
    """
    Receive webhook events from Jira.
    
    Jira sends events for issue creation, updates, transitions, etc.
    This endpoint extracts the Jira key and generates a deterministic TraceID.
    """
    try:
        payload = await request.json()
        
        # Extract event details
        webhook_event = payload.get("webhookEvent", "unknown")
        issue = payload.get("issue", {})
        issue_key = issue.get("key", "unknown")
        issue_summary = issue.get("fields", {}).get("summary", "No summary")
        
        # Log detailed info
        logger.info("=" * 60)
        logger.info(f"📥 JIRA WEBHOOK RECEIVED")
        logger.info(f"   Event Type: {webhook_event}")
        logger.info(f"   Issue Key:  {issue_key}")
        logger.info(f"   Summary:    {issue_summary}")
        logger.info("=" * 60)
        
        # Save payload for analysis
        saved_path = save_payload("jira", webhook_event.replace(":", "_"), payload)
        
        # Log full payload in debug mode
        logger.debug(f"Full payload: {json.dumps(payload, indent=2, default=str)}")
        
        return {
            "status": "received",
            "source": "jira",
            "event_type": webhook_event,
            "issue_key": issue_key,
            "saved_to": saved_path,
            "message": f"Successfully received {webhook_event} for {issue_key}"
        }
        
    except Exception as e:
        logger.error(f"❌ Error processing Jira webhook: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/gitlab")
async def receive_gitlab_webhook(request: Request) -> dict[str, Any]:
    """
    Receive webhook events from GitLab.
    
    GitLab sends events for pushes, merge requests, pipeline status, 
    and deployments.
    """
    try:
        payload = await request.json()
        
        # Determine event type
        object_kind = payload.get("object_kind", "unknown")
        
        # Extract relevant info based on event type
        details = {}
        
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
        
        # Log detailed info
        logger.info("=" * 60)
        logger.info(f"📥 GITLAB WEBHOOK RECEIVED")
        logger.info(f"   Event Type: {object_kind}")
        for key, value in details.items():
            logger.info(f"   {key}: {value}")
        logger.info("=" * 60)
        
        # Save payload for analysis
        saved_path = save_payload("gitlab", object_kind, payload)
        
        return {
            "status": "received",
            "source": "gitlab",
            "event_type": object_kind,
            "details": details,
            "saved_to": saved_path,
            "message": f"Successfully received {object_kind} event"
        }
        
    except Exception as e:
        logger.error(f"❌ Error processing GitLab webhook: {e}")
        raise HTTPException(status_code=400, detail=str(e))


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
