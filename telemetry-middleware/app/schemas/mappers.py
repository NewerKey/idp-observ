"""
Payload Mappers (Robust Version)

Transforms raw webhook payloads from Jira and GitLab into UnifiedEvent instances.
This version uses explicit mapping to handle only the events and statuses
relevant to the thesis scope, preventing errors from unexpected payload structures.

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
    Map Jira webhook payload to a UnifiedEvent, handling only specific events.
    """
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
            return None
    else:
        # Ignore all other event types (e.g., comment_created, issue_deleted)
        return None

    # --- 2. Extract Jira Key ---
    jira_key = extract_jira_key(payload, "jira")
    if not jira_key:
        return None

    # --- 3. Extract common fields ---
    issue = payload.get("issue", {})
    fields = issue.get("fields", {})
    timestamp = _parse_jira_timestamp(payload.get("timestamp"))
    status = fields.get("status", {}).get("name")
    previous_status = _get_previous_status(changelog)

    # --- 4. Create the event ---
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
        raw_payload=payload, # For debugging
    )


def map_gitlab_push_event(payload: dict) -> Optional[UnifiedEvent]:
    """Map GitLab push webhook to a UnifiedEvent."""
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None

    before_sha = payload.get("before", "")
    # A new branch is created when the 'before' SHA is all zeros
    is_new_branch = before_sha == "0" * 40
    event_type = EventType.BRANCH_CREATED if is_new_branch else EventType.COMMIT_PUSHED

    timestamp = _get_push_timestamp(payload)

    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("path_with_namespace", ""),
        user=payload.get("user_name", ""),
        ref=payload.get("ref", ""),
        commit_sha=payload.get("after"),
        raw_payload=payload,
    )


def map_gitlab_mr_event(payload: dict) -> Optional[UnifiedEvent]:
    """Map GitLab merge request webhook to a UnifiedEvent."""
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None

    obj_attrs = payload.get("object_attributes", {})
    action = obj_attrs.get("action")

    # Explicitly handle only the actions we care about
    if action == "open":
        event_type = EventType.MR_OPENED
    elif action == "merge":
        event_type = EventType.MR_MERGED
    else:
        # Ignore other actions like 'close', 'reopen', 'update', 'approved'
        return None

    timestamp = _parse_iso_timestamp(obj_attrs.get("updated_at"))

    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("path_with_namespace", ""),
        user=payload.get("user", {}).get("name", ""),
        ref=obj_attrs.get("source_branch"),
        commit_sha=obj_attrs.get("merge_commit_sha"),
        status=obj_attrs.get("state"), # 'opened', 'merged'
        raw_payload=payload,
    )


def map_gitlab_pipeline_event(payload: dict) -> Optional[UnifiedEvent]:
    """Map GitLab pipeline webhook to a UnifiedEvent."""
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None

    obj_attrs = payload.get("object_attributes", {})
    status = obj_attrs.get("status")

    # Explicitly map status to event type
    if status in ["pending", "running"]:
        event_type = EventType.PIPELINE_STARTED
    elif status in ["success", "failed", "canceled"]:
        event_type = EventType.PIPELINE_COMPLETED
    else:
        # Ignore other statuses like 'created', 'waiting_for_resource'
        return None

    timestamp = _parse_iso_timestamp(obj_attrs.get("finished_at") or obj_attrs.get("created_at"))

    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("path_with_namespace", ""),
        user=payload.get("user", {}).get("name", ""),
        status=status,
        ref=obj_attrs.get("ref"),
        commit_sha=obj_attrs.get("sha"),
        pipeline_id=str(obj_attrs.get("id")),
        raw_payload=payload,
    )


def map_gitlab_deployment_event(payload: dict) -> Optional[UnifiedEvent]:
    """
    Map GitLab deployment webhook to a UnifiedEvent.
    This is KEY for Lead Time for Changes calculation.
    """
    jira_key = extract_jira_key(payload, "gitlab")
    if not jira_key:
        return None

    status = payload.get("status")

    # Explicitly map status to event type
    if status in ["created", "running"]:
        event_type = EventType.DEPLOYMENT_STARTED
    elif status in ["success", "failed", "canceled"]:
        event_type = EventType.DEPLOYMENT_COMPLETED
    else:
        # Ignore other statuses like 'skipped'
        return None

    timestamp = _parse_iso_timestamp(payload.get("status_changed_at"))

    return UnifiedEvent(
        trace_id=generate_trace_id(jira_key),
        span_id=generate_span_id(),
        event_type=event_type,
        source=EventSource.GITLAB,
        jira_key=jira_key,
        timestamp=timestamp,
        project=payload.get("project", {}).get("path_with_namespace", ""),
        user=payload.get("user", {}).get("name", ""),
        status=status,
        environment=payload.get("environment"),
        ref=payload.get("ref"),
        commit_sha=payload.get("commit_url", "").split('/')[-1],
        raw_payload=payload,
    )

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

def _get_push_timestamp(payload: dict) -> datetime:
    """Get timestamp from a push event (uses the latest commit)."""
    commits = payload.get("commits", [])
    if commits:
        # The last commit in the list is the most recent one
        ts_str = commits[-1].get("timestamp")
        if ts_str:
            return _parse_iso_timestamp(ts_str)
    return datetime.now(timezone.utc)

def _parse_iso_timestamp(ts_str: Optional[str]) -> datetime:
    """Parse various ISO 8601 timestamp formats from GitLab."""
    if not ts_str:
        return datetime.now(timezone.utc)
    try:
        # Handles formats like "2021-01-20T13:00:00Z" or "...-06:00"
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except ValueError:
        try:
            # Handles format "2021-01-20 13:00:00 UTC"
            ts_str_fixed = ts_str.replace(" UTC", "+00:00").replace(" ", "T")
            return datetime.fromisoformat(ts_str_fixed)
        except ValueError:
            # Fallback for other unexpected formats
            return datetime.now(timezone.utc)
