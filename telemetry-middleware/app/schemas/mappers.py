"""
Payload Mappers (Robust Version)

Transforms raw webhook payloads from Jira and GitLab into UnifiedEvent instances.
This version uses explicit mapping to handle only the events and statuses
relevant to the thesis scope.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from app.schemas.correlation_engine import (
    generate_trace_id,
    generate_span_id,
    extract_jira_key,
)
from app.schemas.unified_schema import UnifiedEvent, EventType, EventSource

logger = logging.getLogger(__name__)


# ============================================================
# JIRA MAPPERS
# ============================================================

def map_jira_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map Jira webhook payload to a UnifiedEvent, handling only specific events.
    """
    logger.info("Mapping Jira event")
    
    # --- 1. Determine Event Type ---
    webhook_event_str = payload.get("webhookEvent", "")
    changelog = payload.get("changelog", {})
    
    event_type: Optional[EventType] = None
    
    if "issue_created" in webhook_event_str:
        event_type = EventType.ISSUE_CREATED
    elif "issue_updated" in webhook_event_str:
        # Only track status transitions
        is_status_change = any(
            item.get("fieldId") == "status" for item in changelog.get("items", [])
        )
        if is_status_change:
            event_type = EventType.ISSUE_TRANSITIONED
        else:
            logger.debug("Ignoring Jira issue update (not a status change)")
            return None
    else:
        logger.debug(f"Ignoring Jira webhook event: {webhook_event_str}")
        return None

    # --- 2. Extract Jira Key ---
    jira_key = extract_jira_key(payload, "jira")
    if not jira_key:
        logger.warning("No Jira key found in issue payload")
        return None
    
    logger.info(f"Extracted Jira key: {jira_key}")

    # --- 3. Generate IDs & Extract Fields ---
    trace_id = generate_trace_id(jira_key)
    span_id = generate_span_id()
    
    issue = payload.get("issue", {})
    fields = issue.get("fields", {})
    
    timestamp = _parse_jira_timestamp(payload.get("timestamp"))
    status = fields.get("status", {}).get("name")
    previous_status = _get_previous_status(changelog)

    # --- 4. Create Event ---
    event = UnifiedEvent(
        trace_id=trace_id,
        span_id=span_id,
        event_type=event_type,
        source=EventSource.JIRA,
        jira_key=jira_key,
        timestamp=timestamp,
        project=fields.get("project", {}).get("key", ""),
        user=payload.get("user", {}).get("displayName", ""),
        status=status,
        previous_status=previous_status,
        raw_payload=payload,
    )
    
    logger.info(f"Mapped Jira event: {event_type.value} | Key: {jira_key} | Status: {status}")
    return event


# ============================================================
# GITLAB MAPPERS
# ============================================================

def map_gitlab_push_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab Push webhook to UnifiedEvent.
    """
    logger.info("Mapping GitLab push event")
    
    try:
        jira_key = extract_jira_key(payload, "gitlab")
        if not jira_key:
            ref = payload.get("ref", "")
            logger.warning(f"No Jira key found in GitLab push (ref: {ref})")
            return None
        
        # Extract basic info
        trace_id = generate_trace_id(jira_key)
        span_id = generate_span_id()
        
        ref = payload.get("ref", "")
        commits = payload.get("commits", [])
        commit_sha = payload.get("after", "")
        
        # Determine timestamp (first commit time or now)
        timestamp = None
        if commits:
            first_commit = commits[0]
            timestamp = _parse_iso_timestamp(first_commit.get("timestamp"))
        
        if not timestamp:
            timestamp = datetime.now(timezone.utc)
        
        # User info
        user_data = payload.get("user_username") or payload.get("user_name") or "unknown"
        project_name = payload.get("project", {}).get("name", "unknown")
        
        event = UnifiedEvent(
            trace_id=trace_id,
            span_id=span_id,
            event_type=EventType.COMMIT_PUSHED,
            source=EventSource.GITLAB,
            jira_key=jira_key,
            project=project_name,
            user=user_data,
            timestamp=timestamp,
            ref=ref,
            commit_sha=commit_sha,
            raw_payload=payload,
        )
        
        logger.info(f"Mapped GitLab push event: Key: {jira_key} | Commits: {len(commits)}")
        return event
        
    except Exception as e:
        logger.error(f"Error mapping GitLab push event: {e}", exc_info=True)
        return None


def map_gitlab_pipeline_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab Pipeline webhook to UnifiedEvent.
    """
    logger.info("Mapping GitLab pipeline event")
    
    try:
        jira_key = extract_jira_key(payload, "gitlab")
        if not jira_key:
            ref = payload.get("object_attributes", {}).get("ref", "")
            logger.warning(f"No Jira key found in GitLab pipeline (ref: {ref})")
            return None
        
        obj_attrs = payload.get("object_attributes", {})
        if not obj_attrs:
            logger.warning("No object_attributes in GitLab pipeline payload")
            return None
        
        # Extract Fields
        trace_id = generate_trace_id(jira_key)
        span_id = generate_span_id()
        
        status = obj_attrs.get("status", "unknown")
        pipeline_id = obj_attrs.get("id")
        created_at_str = obj_attrs.get("created_at")
        timestamp = _parse_gitlab_timestamp(created_at_str)
        
        # Map Status to EventType
        if status in ["created", "pending", "running"]:
            event_type = EventType.PIPELINE_STARTED
        elif status in ["success", "failed", "canceled", "skipped"]:
            event_type = EventType.PIPELINE_COMPLETED
        else:
            logger.debug(f"Ignoring pipeline status: {status}")
            return None
        
        # User & Project info
        project_name = payload.get("project", {}).get("name", "unknown")
        user_data = payload.get("user", {})
        username = user_data.get("username") or user_data.get("name") or "unknown"

        event = UnifiedEvent(
            trace_id=trace_id,
            span_id=span_id,
            event_type=event_type,
            source=EventSource.GITLAB,
            jira_key=jira_key,
            project=project_name,
            user=username,
            timestamp=timestamp,
            ref=obj_attrs.get("ref", ""),
            commit_sha=obj_attrs.get("sha", ""),
            pipeline_id=str(pipeline_id) if pipeline_id else None,
            status=status,
            raw_payload=payload,
        )
        
        logger.info(f"Mapped GitLab pipeline event: {event_type.value} | Key: {jira_key} | Status: {status}")
        return event
        
    except Exception as e:
        logger.error(f"Error mapping GitLab pipeline event: {e}", exc_info=True)
        return None


def map_gitlab_deployment_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab deployment webhook to a UnifiedEvent.
    """
    logger.info("Mapping GitLab deployment event")
    
    try:
        jira_key = extract_jira_key(payload, "gitlab")
        if not jira_key:
            ref = payload.get("ref", "")
            logger.warning(f"No Jira key found in GitLab deployment (ref: {ref})")
            return None
        
        status = payload.get("status")
        
        if status in ["created", "running"]:
            event_type = EventType.DEPLOYMENT_STARTED
        elif status in ["success", "failed", "canceled"]:
            event_type = EventType.DEPLOYMENT_COMPLETED
        else:
            logger.debug(f"Ignoring deployment status: {status}")
            return None

        trace_id = generate_trace_id(jira_key)
        span_id = generate_span_id()
        timestamp = _parse_gitlab_timestamp(payload.get("status_changed_at"))
        
        # FIX: Capture the variable first to satisfy Pylance
        commit_url = payload.get("commit_url")
        commit_sha = None
        if commit_url and isinstance(commit_url, str):
            commit_sha = commit_url.split('/')[-1]
        
        event = UnifiedEvent(
            trace_id=trace_id,
            span_id=span_id,
            event_type=event_type,
            source=EventSource.GITLAB,
            jira_key=jira_key,
            timestamp=timestamp,
            project=payload.get("project", {}).get("path_with_namespace", ""),
            user=payload.get("user", {}).get("name", ""),
            status=status,
            environment=payload.get("environment"),
            ref=payload.get("ref"),
            commit_sha=commit_sha,
            raw_payload=payload,
        )
        
        logger.info(f"Mapped GitLab deployment event: {event_type.value} | Key: {jira_key} | Status: {status}")
        return event

    except Exception as e:
        logger.error(f"Error mapping GitLab deployment event: {e}", exc_info=True)
        return None


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def _get_previous_status(changelog: dict) -> Optional[str]:
    """Extract previous status from a Jira changelog."""
    for item in changelog.get("items", []):
        if item.get("fieldId") == "status":
            return item.get("fromString")
    return None


def _parse_jira_timestamp(timestamp_ms: Optional[int]) -> datetime:
    """Parse Jira timestamp (milliseconds since epoch)."""
    if timestamp_ms:
        return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
    return datetime.now(timezone.utc)


def _parse_iso_timestamp(ts_str: Optional[str]) -> datetime:
    """Parse ISO 8601 timestamp formats from GitLab."""
    if not ts_str:
        return datetime.now(timezone.utc)
    try:
        # Normalize ISO string (GitLab sometimes sends "Z", sometimes offsets)
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        logger.warning(f"Failed to parse timestamp: {ts_str}")
        return datetime.now(timezone.utc)


def _parse_gitlab_timestamp(ts_str: Optional[str]) -> datetime:
    """
    Parse GitLab's specific timestamp format.
    Examples: "2025-12-21 18:58:24 +0000" or "2025-12-21 18:58:24 UTC"
    """
    if not ts_str:
        return datetime.now(timezone.utc)
    
    # Normalize "UTC" to "+0000" for strptime %z compatibility
    ts_str_clean = ts_str.replace(" UTC", " +0000")
    
    try:
        dt = datetime.strptime(ts_str_clean, "%Y-%m-%d %H:%M:%S %z")
        return dt.astimezone(timezone.utc)
    except (ValueError, AttributeError):
        # Fallback to ISO parser if format differs
        return _parse_iso_timestamp(ts_str)