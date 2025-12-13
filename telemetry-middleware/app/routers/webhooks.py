"""
Webhook Receiver Endpoints

Receives webhook events from Jira and GitLab, maps them to
UnifiedEvent schema, and applies deterministic correlation.
"""

import logging
from fastapi import APIRouter, Request, HTTPException
from typing import Any

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/jira")
async def receive_jira_webhook(request: Request) -> dict[str, Any]:
    """
    Receive webhook events from Jira.
    
    Jira sends events for issue creation, updates, transitions, etc.
    This endpoint extracts the Jira key and generates a deterministic TraceID.
    
    Returns:
        dict: Acknowledgment with trace_id and event details
    """
    try:
        payload = await request.json()
        
        # Log the incoming event
        webhook_event = payload.get("webhookEvent", "unknown")
        issue_key = payload.get("issue", {}).get("key", "unknown")
        
        logger.info(f"📥 Jira webhook received: {webhook_event} for {issue_key}")
        
        # TODO : Map to UnifiedEvent and create span
        # TODO : Apply deterministic correlation
        
        return {
            "status": "received",
            "source": "jira",
            "event_type": webhook_event,
            "issue_key": issue_key,
            
        }
        
    except Exception as e:
        logger.error(f"❌ Error processing Jira webhook: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/gitlab")
async def receive_gitlab_webhook(request: Request) -> dict[str, Any]:
    """
    Receive webhook events from GitLab.
    
    GitLab sends events for pushes, merge requests, pipeline status, 
    and deployments. This endpoint extracts the Jira key from branch
    names or commit messages to correlate with the original issue.
    
    Returns:
        dict: Acknowledgment with trace_id and event details
    """
    try:
        payload = await request.json()
        
        # Determine event type from GitLab headers or payload
        object_kind = payload.get("object_kind", "unknown")
        
        # Extract relevant identifiers based on event type
        if object_kind == "push":
            ref = payload.get("ref", "")
            identifier = ref.split("/")[-1]  # Branch name
        elif object_kind == "pipeline":
            identifier = f"pipeline-{payload.get('object_attributes', {}).get('id', 'unknown')}"
        elif object_kind == "deployment":
            identifier = f"deployment-{payload.get('deployment_id', 'unknown')}"
        elif object_kind == "merge_request":
            identifier = payload.get("object_attributes", {}).get("source_branch", "unknown")
        else:
            identifier = "unknown"
        
        logger.info(f"📥 GitLab webhook received: {object_kind} - {identifier}")
        
        # TODO : Extract Jira key from branch/commit
        # TODO : Map to UnifiedEvent and create span
        # TODO : Apply deterministic correlation
        
        return {
            "status": "received",
            "source": "gitlab",
            "event_type": object_kind,
            "identifier": identifier,
            # trace_id will be added
        }
        
    except Exception as e:
        logger.error(f"❌ Error processing GitLab webhook: {e}")
        raise HTTPException(status_code=400, detail=str(e))
