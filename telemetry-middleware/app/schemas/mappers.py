"""
Payload Mappers (Robust Version)

Transforms raw webhook payloads from Jira and GitLab into UnifiedEvent instances.
This version uses explicit mapping to handle only the events and statuses
relevant to the thesis scope, preventing errors from unexpected payload structures.
"""

import logging
from datetime import datetime, timezone
from typing import Optional
import re

from .correlation_engine import (
    CorrelationEngine,
    generate_trace_id,
    generate_span_id,
    extract_jira_key,
    JIRA_KEY_PATTERN,
)
from .unified_schema import UnifiedEvent, EventType, EventSource

logger = logging.getLogger(__name__)


def map_jira_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map Jira webhook payload to a UnifiedEvent, handling only specific events.
    """
    logger.info("🔄 Mapping Jira event")
    
    # --- 1. Determine Event Type and decide if we should process it ---
    webhook_event_str = payload.get("webhookEvent", "")
    changelog = payload.get("changelog", {})
    
    event_type: Optional[EventType] = None
    if "issue_created" in webhook_event_str:
        event_type = EventType.ISSUE_CREATED
    elif "issue_updated" in webhook_event_str:
        # Check if this update is a status transition
        is_status_change = any(
            item.get("fieldId") == "status" for item in changelog.get("items", [])
        )
        if is_status_change:
            event_type = EventType.ISSUE_TRANSITIONED
        else:
            # For this thesis, we only care about creation and status changes.
            # We can ignore simple updates (e.g., description change).
            logger.debug("Ignoring Jira issue update (not a status change)")
            return None
    else:
        # Ignore all other event types (e.g., comment_created, issue_deleted)
        logger.debug(f"Ignoring Jira webhook event: {webhook_event_str}")
        return None

    # --- 2. Extract Jira Key ---
    jira_key = extract_jira_key(payload, "jira")
    
    if not jira_key:
        logger.warning("No Jira key found in issue payload")
        return None
    
    logger.info(f"✅ Extracted Jira key: {jira_key}")

    # --- 3. Generate deterministic IDs ---
    trace_id = generate_trace_id(jira_key)
    span_id = generate_span_id()

    # --- 4. Extract common fields ---
    issue = payload.get("issue", {})
    fields = issue.get("fields", {})
    timestamp = _parse_jira_timestamp(payload.get("timestamp"))
    status = fields.get("status", {}).get("name")
    previous_status = _get_previous_status(changelog)

    # --- 5. Create the event ---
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
    
    logger.info(f"✅ Mapped Jira event: {event_type.value} | Jira: {jira_key} | Status: {status}")
    return event


def map_gitlab_push_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab Push webhook to UnifiedEvent.
    
    Extracts Jira key from branch name or commit message.
    Records first commit timestamp for Lead Time calculation.
    """
    logger.info("🔄 Mapping GitLab push event")
    
    try:
        # Extract Jira key using the correlation engine
        jira_key = extract_jira_key(payload, "gitlab")
        
        if not jira_key:
            ref = payload.get("ref", "")
            logger.warning(f"No Jira key found in GitLab push (ref: {ref})")
            return None
        
        logger.info(f"✅ Extracted Jira key: {jira_key}")
        
        # Generate deterministic IDs
        trace_id = generate_trace_id(jira_key)
        span_id = generate_span_id()
        
        # Extract ref and commit info
        ref = payload.get("ref", "")
        commits = payload.get("commits", [])
        commit_sha = payload.get("after", "")  # The SHA after the push
        
        # Use first commit's timestamp if available
        timestamp = None
        if commits:
            first_commit = commits[0]
            timestamp_str = first_commit.get("timestamp")
            if timestamp_str:
                timestamp = _parse_iso_timestamp(timestamp_str)
        
        if not timestamp:
            timestamp = datetime.now(timezone.utc)
        
        # Extract project and user info
        project = payload.get("project", {})
        project_name = project.get("name", "unknown")
        
        user_data = payload.get("user_username") or payload.get("user_name", "unknown")
        
        # Create UnifiedEvent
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
        
        logger.info(f"✅ Mapped GitLab push event: Jira: {jira_key} | Commits: {len(commits)} | Ref: {ref}")
        return event
        
    except Exception as e:
        logger.error(f"❌ Error mapping GitLab push event: {e}", exc_info=True)
        return None


def map_gitlab_mr_event(payload: dict) -> Optional[UnifiedEvent]:
    """Map GitLab merge request webhook to a UnifiedEvent."""
    logger.info("🔄 Mapping GitLab MR event")
    
    # Extract Jira key using correlation engine
    jira_key = extract_jira_key(payload, "gitlab")
    
    if not jira_key:
        obj_attrs = payload.get("object_attributes", {})
        source_branch = obj_attrs.get("source_branch", "")
        logger.warning(f"No Jira key found in GitLab MR (branch: {source_branch})")
        return None
    
    logger.info(f"✅ Extracted Jira key: {jira_key}")

    obj_attrs = payload.get("object_attributes", {})
    action = obj_attrs.get("action")

    # Explicitly handle only the actions we care about
    if action == "open":
        event_type = EventType.MR_OPENED
    elif action == "merge":
        event_type = EventType.MR_MERGED
    else:
        # Ignore other actions like 'close', 'reopen', 'update', 'approved'
        logger.debug(f"Ignoring MR action: {action}")
        return None

    # Generate deterministic IDs
    trace_id = generate_trace_id(jira_key)
    span_id = generate_span_id()

    timestamp = _parse_iso_timestamp(obj_attrs.get("updated_at"))

    event = UnifiedEvent(
        trace_id=trace_id,
        span_id=span_id,
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("path_with_namespace", ""),
        user=payload.get("user", {}).get("name", ""),
        ref=obj_attrs.get("source_branch"),
        commit_sha=obj_attrs.get("merge_commit_sha"),
        status=obj_attrs.get("state"),  # 'opened', 'merged'
        raw_payload=payload,
    )
    
    logger.info(f"✅ Mapped GitLab MR event: {event_type.value} | Jira: {jira_key}")
    return event


def map_gitlab_pipeline_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab Pipeline webhook to UnifiedEvent.
    
    Extracts Jira key from ref (branch/tag name).
    Handles pipeline start, running, success, and failure events.
    """
    logger.info("🔄 Mapping GitLab pipeline event")
    
    try:
        # Extract Jira key using correlation engine
        jira_key = extract_jira_key(payload, "gitlab")
        
        if not jira_key:
            obj_attrs = payload.get("object_attributes", {})
            ref = obj_attrs.get("ref", "")
            logger.warning(f"No Jira key found in GitLab pipeline (ref: {ref})")
            return None
        
        logger.info(f"✅ Extracted Jira key: {jira_key}")
        
        # Generate deterministic IDs
        trace_id = generate_trace_id(jira_key)
        span_id = generate_span_id()
        
        # Extract object_attributes
        obj_attrs = payload.get("object_attributes", {})
        if not obj_attrs:
            logger.warning("No object_attributes in GitLab pipeline payload")
            return None
        
        # Extract basic fields
        ref = obj_attrs.get("ref", "")
        commit_sha = obj_attrs.get("sha", "")
        status = obj_attrs.get("status", "unknown")
        pipeline_id = obj_attrs.get("id")
        
        # Extract project info
        project = payload.get("project", {})
        project_name = project.get("name", "unknown")
        
        # Extract user info
        user_data = payload.get("user", {})
        username = user_data.get("username", user_data.get("name", "unknown"))
        
        # Parse timestamp - GitLab format: "2025-12-21 11:26:56 UTC"
        created_at_str = obj_attrs.get("created_at")
        timestamp = _parse_gitlab_timestamp(created_at_str)
        
        # Determine event type based on pipeline status
        if status in ["created", "pending", "running"]:
            event_type = EventType.PIPELINE_STARTED
        elif status in ["success", "failed", "canceled", "skipped"]:
            event_type = EventType.PIPELINE_COMPLETED
        else:
            logger.debug(f"Ignoring pipeline status: {status}")
            return None
        
        # Create UnifiedEvent
        event = UnifiedEvent(
            trace_id=trace_id,
            span_id=span_id,
            event_type=event_type,
            source=EventSource.GITLAB,
            jira_key=jira_key,
            project=project_name,
            user=username,
            timestamp=timestamp,
            ref=ref,
            commit_sha=commit_sha,
            pipeline_id=str(pipeline_id) if pipeline_id else None,
            status=status,
            raw_payload=payload,
        )
        
        logger.info(f"✅ Mapped GitLab pipeline event: {event_type.value} | Jira: {jira_key} | Pipeline: {pipeline_id} | Status: {status}")
        return event
        
    except Exception as e:
        logger.error(f"❌ Error mapping GitLab pipeline event: {e}", exc_info=True)
        return None


def map_gitlab_deployment_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab deployment webhook to a UnifiedEvent.
    This is KEY for Lead Time for Changes calculation.
    """
    logger.info("🔄 Mapping GitLab deployment event")
    
    # Extract Jira key using correlation engine
    jira_key = extract_jira_key(payload, "gitlab")
    
    if not jira_key:
        ref = payload.get("ref", "")
        logger.warning(f"No Jira key found in GitLab deployment (ref: {ref})")
        return None
    
    logger.info(f"✅ Extracted Jira key: {jira_key}")

    status = payload.get("status")

    # Explicitly map status to event type
    if status in ["created", "running"]:
        event_type = EventType.DEPLOYMENT_STARTED
    elif status in ["success", "failed", "canceled"]:
        event_type = EventType.DEPLOYMENT_COMPLETED
    else:
        # Ignore other statuses like 'skipped'
        logger.debug(f"Ignoring deployment status: {status}")
        return None

    # Generate deterministic IDs
    trace_id = generate_trace_id(jira_key)
    span_id = generate_span_id()

    timestamp = _parse_gitlab_timestamp(payload.get("status_changed_at"))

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
        commit_sha=payload.get("commit_url", "").split('/')[-1] if payload.get("commit_url") else None,
        raw_payload=payload,
    )
    
    logger.info(f"✅ Mapped GitLab deployment event: {event_type.value} | Jira: {jira_key} | Status: {status}")
    return event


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
        # Handles formats like "2021-01-20T13:00:00Z" or "...-06:00"
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        logger.warning(f"Failed to parse timestamp: {ts_str}")
        return datetime.now(timezone.utc)


def _parse_gitlab_timestamp(ts_str: Optional[str]) -> datetime:
    """Parse GitLab's specific timestamp format: '2025-12-21 18:58:24 +0000'"""
    if not ts_str:
        return datetime.now(timezone.utc)
    
    try:
        # GitLab format: "2025-12-21 18:58:24 +0000" or "2025-12-21 18:58:24 UTC"
        # Note: %z (lowercase) handles numeric timezones like +0000, +0100
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S %z")
        return dt.astimezone(timezone.utc)  # Convert to UTC
    except (ValueError, AttributeError):
        # Fallback to ISO parser for other formats
        logger.warning(f"Failed to parse GitLab timestamp, trying ISO format: {ts_str}")
        return _parse_iso_timestamp(ts_str)