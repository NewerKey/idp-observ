"""
Payload Mappers

Transform raw webhook payloads from Jira and GitLab into
UnifiedEvent instances.
"""

from datetime import datetime, timezone
from typing import Optional

from .correlation_engine import (
    generate_trace_id,
    generate_span_id,
    extract_jira_key,
)
from .unified_schema import UnifiedEvent, EventType, EventSource


def map_jira_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map Jira webhook payload to UnifiedEvent.
    
    Handles:
    - jira:issue_created
    - jira:issue_updated
    - Status transitions
    """
    jira_key = extract_jira_key(payload, "jira")
    if not jira_key:
        return None
    
    webhook_event = payload.get("webhookEvent", "")
    issue = payload.get("issue", {})
    fields = issue.get("fields", {})
    changelog = payload.get("changelog", {})
    
    # Determine event type
    event_type = _determine_jira_event_type(webhook_event, changelog)
    
    # Parse timestamp (Jira sends milliseconds)
    timestamp = _parse_jira_timestamp(payload.get("timestamp"))
    
    # Extract status info
    status = fields.get("status", {}).get("name")
    previous_status = _get_previous_status(changelog)
    
    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.JIRA,
        jira_key=jira_key,
        timestamp=timestamp,
        project=fields.get("project", {}).get("key", ""),
        user=payload.get("user", {}).get("displayName", ""),
        status=status,
        previous_status=previous_status,
    )


def map_gitlab_push_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab push webhook to UnifiedEvent.
    
    Detects:
    - New branch creation (before = 40 zeros)
    - Regular commit pushes
    """
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None
    
    before = payload.get("before", "")
    is_new_branch = before == "0" * 40
    
    timestamp = _get_push_timestamp(payload)
    
    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=EventType.BRANCH_CREATED if is_new_branch else EventType.COMMIT_PUSHED,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("name", ""),
        user=payload.get("user_name", ""),
        ref=payload.get("ref", ""),
        commit_sha=payload.get("after"),
    )


def map_gitlab_mr_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab merge request webhook to UnifiedEvent.
    
    Tracks:
    - MR opened
    - MR merged
    """
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None
    
    obj_attrs = payload.get("object_attributes", {})
    action = obj_attrs.get("action", "")
    state = obj_attrs.get("state", "")
    
    if action == "open":
        event_type = EventType.MR_OPENED
    elif action == "merge" or state == "merged":
        event_type = EventType.MR_MERGED
    else:
        return None  # Skip other MR events
    
    timestamp = _parse_gitlab_timestamp(obj_attrs.get("updated_at"))
    
    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("name", ""),
        user=payload.get("user", {}).get("name", ""),
        ref=obj_attrs.get("source_branch"),
        commit_sha=obj_attrs.get("merge_commit_sha"),
    )


def map_gitlab_pipeline_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab pipeline webhook to UnifiedEvent.
    
    Tracks:
    - Pipeline started (pending/running)
    - Pipeline completed (success/failed)
    """
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None
    
    obj_attrs = payload.get("object_attributes", {})
    status = obj_attrs.get("status", "")
    
    if status in ["pending", "running"]:
        event_type = EventType.PIPELINE_STARTED
    else:
        event_type = EventType.PIPELINE_COMPLETED
    
    timestamp = _parse_gitlab_timestamp(obj_attrs.get("created_at"))
    
    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("name", ""),
        user=payload.get("user", {}).get("name", ""),
        status=status,
        ref=obj_attrs.get("ref"),
        commit_sha=obj_attrs.get("sha"),
        pipeline_id=str(obj_attrs.get("id")),
    )


def map_gitlab_deployment_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab deployment webhook to UnifiedEvent.
    
    This is KEY for Lead Time calculation - deployment to production
    marks the end of the Lead Time for Changes metric.
    """
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None
    
    status = payload.get("status", "")
    
    if status in ["created", "running"]:
        event_type = EventType.DEPLOYMENT_STARTED
    else:
        event_type = EventType.DEPLOYMENT_COMPLETED
    
    timestamp = _parse_deployment_timestamp(payload.get("status_changed_at"))
    
    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("name", ""),
        user=payload.get("user", {}).get("name", ""),
        status=status,
        environment=payload.get("environment"),
        ref=payload.get("ref"),
        commit_sha=payload.get("short_sha"),
    )


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def _determine_jira_event_type(webhook_event: str, changelog: dict) -> EventType:
    """Determine the specific Jira event type."""
    if "issue_created" in webhook_event:
        return EventType.ISSUE_CREATED
    
    if changelog.get("items"):
        status_change = next(
            (item for item in changelog["items"] if item.get("field") == "status"),
            None
        )
        if status_change:
            return EventType.ISSUE_TRANSITIONED
    
    return EventType.ISSUE_UPDATED


def _parse_jira_timestamp(timestamp_ms: Optional[int]) -> datetime:
    """Parse Jira timestamp (milliseconds since epoch)."""
    if timestamp_ms:
        return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
    return datetime.now(timezone.utc)


def _get_previous_status(changelog: dict) -> Optional[str]:
    """Extract previous status from changelog."""
    if changelog.get("items"):
        status_item = next(
            (item for item in changelog["items"] if item.get("field") == "status"),
            None
        )
        if status_item:
            return status_item.get("fromString")
    return None


def _get_push_timestamp(payload: dict) -> datetime:
    """Get timestamp from push event (uses latest commit)."""
    commits = payload.get("commits", [])
    if commits:
        ts_str = commits[-1].get("timestamp", "")
        if ts_str:
            return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def _parse_gitlab_timestamp(ts_str: Optional[str]) -> datetime:
    """Parse GitLab timestamp format."""
    if ts_str:
        # Handle format: "2025-12-13 18:51:33 UTC"
        try:
            # Replace UTC with +00:00 for proper parsing
            normalized = ts_str.replace(" UTC", "+00:00").replace(" ", "T", 1)
            return datetime.fromisoformat(normalized)
        except ValueError:
            try:
                return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except ValueError:
                pass
    return datetime.now(timezone.utc)


def _parse_deployment_timestamp(ts_str: Optional[str]) -> datetime:
    """Parse deployment timestamp format."""
    if ts_str:
        # Handle format: "2025-12-13 18:52:26 +0000"
        try:
            return datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S %z")
        except ValueError:
            pass
    return datetime.now(timezone.utc)
